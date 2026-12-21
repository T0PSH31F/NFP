#!/usr/bin/env python3
"""Provision an Oracle Cloud Always Free VM.Standard.A1.Flex instance with retry/backoff.

Designed to run from the declarative NixOS oci-retry.service / oci-retry.timer
(layers/20-services/27-automation/oci-retry.nix) or standalone.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def utc_now() -> float:
    return time.time()


def iso_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def log(level: str, msg: str) -> None:
    print(f"[{iso_now()}] [{level}] {msg}", flush=True)


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def run_oci(args: list[str], config_file: str | None) -> tuple[int, str, str]:
    cmd = ["oci"]
    if config_file:
        cmd.extend(["--config-file", config_file])
    cmd.extend(args)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout, proc.stderr


def send_matrix_notification(
    homeserver: str,
    room_id: str,
    token: str,
    body: str,
) -> bool:
    if not (homeserver and room_id and token):
        log("WARN", "Matrix notification skipped (missing homeserver, room_id, or token)")
        return False

    base = homeserver.rstrip("/")
    encoded_room = urllib.parse.quote(room_id, safe="")
    txn_id = f"oci-retry-{int(utc_now() * 1000)}"
    url = f"{base}/_matrix/client/v3/rooms/{encoded_room}/send/m.room.message/{txn_id}"
    payload = json.dumps({"msgtype": "m.text", "body": body}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    # Bypass agent/local HTTP proxies for loopback Matrix traffic.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                log("INFO", f"Matrix notification sent to {room_id}")
                return True
            log("ERROR", f"Matrix notification failed with HTTP {resp.status}")
            return False
    except urllib.error.URLError as exc:
        log("ERROR", f"Matrix notification failed: {exc}")
        return False


def read_token(token_env: str, token_file: str) -> str:
    if token_env:
        return token_env.strip()
    if token_file and Path(token_file).is_file():
        return Path(token_file).read_text(encoding="utf-8").strip()
    return ""


def get_availability_domains(
    compartment_id: str,
    configured: list[str],
    config_file: str | None,
) -> list[str]:
    if configured:
        return configured
    rc, out, err = run_oci(
        ["iam", "availability-domain", "list", "--compartment-id", compartment_id],
        config_file,
    )
    if rc != 0:
        raise RuntimeError(f"Failed to list availability domains: {err.strip() or out.strip()}")
    data = json.loads(out).get("data", [])
    ads = [item["name"] for item in data if item.get("name")]
    if not ads:
        raise RuntimeError("No availability domains returned by OCI")
    return ads


def find_existing_instance(
    compartment_id: str,
    display_name: str,
    config_file: str | None,
) -> dict[str, Any] | None:
    rc, out, err = run_oci(
        [
            "compute",
            "instance",
            "list",
            "--compartment-id",
            compartment_id,
            "--display-name",
            display_name,
        ],
        config_file,
    )
    if rc != 0:
        log("WARN", f"Could not check existing instances: {err.strip() or out.strip()}")
        return None
    for inst in json.loads(out).get("data", []):
        if inst.get("lifecycle-state") in {"PROVISIONING", "RUNNING", "STARTING"}:
            return inst
    return None


def find_image_id(
    compartment_id: str,
    os_name: str,
    os_version: str,
    shape: str,
    config_file: str | None,
) -> str:
    rc, out, err = run_oci(
        [
            "compute",
            "image",
            "list",
            "--compartment-id",
            compartment_id,
            "--operating-system",
            os_name,
            "--operating-system-version",
            os_version,
            "--shape",
            shape,
            "--sort-by",
            "TIMECREATED",
            "--sort-order",
            "DESC",
            "--limit",
            "1",
        ],
        config_file,
    )
    if rc != 0:
        raise RuntimeError(f"Failed to resolve image OCID: {err.strip() or out.strip()}")
    data = json.loads(out).get("data", [])
    if not data or not data[0].get("id"):
        raise RuntimeError(f"No image found for {os_name} {os_version} ({shape})")
    return data[0]["id"]


def disable_timer_if_requested() -> None:
    if not env_bool("OCI_DISABLE_TIMER_ON_SUCCESS", False):
        return
    if shutil.which("systemctl") is None:
        return
    subprocess.run(
        ["systemctl", "disable", "--now", "oci-retry.timer"],
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> int:
    state_dir = Path(os.environ.get("OCI_STATE_DIR", "/var/lib/oci-retry"))
    state_path = state_dir / "state.json"
    provisioned_path = state_dir / "provisioned.json"

    if provisioned_path.exists():
        log("INFO", f"Already provisioned ({provisioned_path}); exiting.")
        return 0

    if shutil.which("oci") is None:
        log("ERROR", "oci-cli (`oci`) not found on PATH")
        return 1

    compartment_id = os.environ.get("OCI_COMPARTMENT_ID", "").strip()
    subnet_id = os.environ.get("OCI_SUBNET_ID", "").strip()
    ssh_key_file = os.environ.get("OCI_SSH_AUTHORIZED_KEYS_FILE", "").strip()
    display_name = os.environ.get("OCI_DISPLAY_NAME", "nfp-arm-free").strip()
    shape = os.environ.get("OCI_SHAPE", "VM.Standard.A1.Flex").strip()
    ocpus = int(os.environ.get("OCI_OCPUS", "1"))
    memory_gb = int(os.environ.get("OCI_MEMORY_GB", "6"))
    boot_volume_gb = int(os.environ.get("OCI_BOOT_VOLUME_GB", "50"))
    os_name = os.environ.get("OCI_OS", "Canonical Ubuntu").strip()
    os_version = os.environ.get("OCI_OS_VERSION", "24.04").strip()
    assign_public_ip = env_bool("OCI_ASSIGN_PUBLIC_IP", True)
    config_file = os.environ.get("OCI_CONFIG_FILE", "").strip() or None
    configured_ads = [
        ad.strip()
        for ad in os.environ.get("OCI_AVAILABILITY_DOMAINS", "").split(",")
        if ad.strip()
    ]
    max_backoff = int(os.environ.get("OCI_MAX_BACKOFF_SECONDS", "3600"))
    base_backoff = int(os.environ.get("OCI_BASE_BACKOFF_SECONDS", "300"))
    matrix_homeserver = os.environ.get("MATRIX_HOMESERVER", "http://127.0.0.1:8008").strip()
    matrix_room_id = os.environ.get("MATRIX_ROOM_ID", "").strip()
    matrix_token = read_token(
        os.environ.get("MATRIX_ACCESS_TOKEN", ""),
        os.environ.get("MATRIX_TOKEN_FILE", ""),
    )

    if not compartment_id or not subnet_id:
        log("ERROR", "OCI_COMPARTMENT_ID and OCI_SUBNET_ID are required")
        return 1
    if not ssh_key_file or not Path(ssh_key_file).is_file():
        log("ERROR", f"OCI_SSH_AUTHORIZED_KEYS_FILE missing or unreadable: {ssh_key_file!r}")
        return 1

    state = load_json(state_path)
    next_attempt_at = float(state.get("next_attempt_at", 0))
    now = utc_now()
    if now < next_attempt_at:
        wait_s = int(next_attempt_at - now)
        log("INFO", f"In backoff window ({wait_s}s remaining, reason={state.get('last_reason', 'unknown')}); skipping.")
        return 0

    existing = find_existing_instance(compartment_id, display_name, config_file)
    if existing:
        record = {
            "status": "existing",
            "id": existing.get("id"),
            "display_name": existing.get("display-name"),
            "availability_domain": existing.get("availability-domain"),
            "lifecycle_state": existing.get("lifecycle-state"),
            "recorded_at": iso_now(),
        }
        save_json(provisioned_path, record)
        log("INFO", f"Instance already exists: {record['id']} ({record['lifecycle_state']})")
        send_matrix_notification(
            matrix_homeserver,
            matrix_room_id,
            matrix_token,
            f"OCI Always Free ARM instance already exists: {display_name} ({record['id']}, {record['availability_domain']}, state={record['lifecycle_state']}). Timer stopped.",
        )
        disable_timer_if_requested()
        return 0

    try:
        ads = get_availability_domains(compartment_id, configured_ads, config_file)
        image_id = os.environ.get("OCI_IMAGE_ID", "").strip() or find_image_id(
            compartment_id, os_name, os_version, shape, config_file
        )
    except Exception as exc:
        log("ERROR", str(exc))
        return 1

    shape_config = json.dumps({"ocpus": ocpus, "memoryInGBs": memory_gb})
    last_reason = ""
    rate_limited = False
    out_of_capacity = False

    for ad in ads:
        log("INFO", f"Attempting {shape} ({ocpus} OCPU, {memory_gb} GB) in {ad} (image {image_id})")
        rc, out, err = run_oci(
            [
                "compute",
                "instance",
                "launch",
                "--availability-domain",
                ad,
                "--compartment-id",
                compartment_id,
                "--display-name",
                display_name,
                "--image-id",
                image_id,
                "--shape",
                shape,
                "--shape-config",
                shape_config,
                "--subnet-id",
                subnet_id,
                "--assign-public-ip",
                "true" if assign_public_ip else "false",
                "--boot-volume-size-in-gbs",
                str(boot_volume_gb),
                "--ssh-authorized-keys-file",
                ssh_key_file,
            ],
            config_file,
        )
        combined = f"{out}\n{err}"

        if rc == 0:
            data = json.loads(out).get("data", {})
            record = {
                "status": "provisioned",
                "id": data.get("id"),
                "display_name": data.get("display-name", display_name),
                "availability_domain": ad,
                "lifecycle_state": data.get("lifecycle-state"),
                "image_id": image_id,
                "ocpus": ocpus,
                "memory_gb": memory_gb,
                "provisioned_at": iso_now(),
            }
            save_json(provisioned_path, record)
            log("INFO", f"SUCCESS: launched {record['id']} in {ad}")
            send_matrix_notification(
                matrix_homeserver,
                matrix_room_id,
                matrix_token,
                (
                    f"OCI Always Free ARM instance provisioned!\n"
                    f"Name: {record['display_name']}\n"
                    f"ID: {record['id']}\n"
                    f"AD: {ad}\n"
                    f"Shape: {shape} ({ocpus} OCPU / {memory_gb} GB RAM, {os_name} {os_version})\n"
                    f"Timer disabled."
                ),
            )
            disable_timer_if_requested()
            return 0

        if "TooManyRequests" in combined or "429" in combined:
            last_reason = "TooManyRequests"
            rate_limited = True
            log("WARN", f"TooManyRequests in {ad}; stopping AD sweep and backing off.")
            break

        if "OutOfHostCapacity" in combined or "Out of host capacity" in combined:
            last_reason = "OutOfHostCapacity"
            out_of_capacity = True
            log("WARN", f"OutOfHostCapacity in {ad}; trying next availability domain.")
            continue

        log("ERROR", f"Unexpected OCI error in {ad} (exit {rc}): {err.strip() or out.strip()}")
        return 1

    if rate_limited or out_of_capacity:
        streak = int(state.get("streak", 0)) + 1
        multiplier = 2 ** min(streak - 1, 6)
        # Milder backoff for OutOfHostCapacity, steeper for TooManyRequests.
        delay = min(base_backoff * multiplier, max_backoff)
        if rate_limited:
            delay = min(max(delay, base_backoff * 2), max_backoff)
        save_json(
            state_path,
            {
                "streak": streak,
                "last_reason": last_reason,
                "last_attempt_at": iso_now(),
                "next_attempt_at": utc_now() + delay,
                "backoff_seconds": delay,
            },
        )
        log("INFO", f"Backed off for {delay}s (streak={streak}, reason={last_reason}).")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
