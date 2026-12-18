#!/usr/bin/env python3
"""Import NFP SOPS secrets and Clan vars into Vaultwarden via Bitwarden CLI (`bw`) in-memory."""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SOPS_DIR = REPO_ROOT / "layers" / "00-cyberia" / "03-treasure" / "secrets"
SKIP_VAR_SUFFIXES = (".pub", "-hash", "state-version/version")
BW_BIN = os.environ.get("BW_BIN", "/run/current-system/sw/bin/bw")


def _run(cmd: list[str], input_text: str | None = None) -> str:
    proc = subprocess.run(cmd, input=input_text, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {proc.stderr.strip()}")
    return proc.stdout


def collect_sops_items() -> list[dict[str, str]]:
    """Decrypt all *.yaml files in 03-treasure/secrets/ in memory."""
    items: list[dict[str, str]] = []
    for yaml_file in sorted(SOPS_DIR.glob("*.yaml")):
        raw = _run(["sops", "-d", "--output-type", "json", str(yaml_file)])
        data = json.loads(raw)
        if not isinstance(data, dict):
            continue
        folder = f"NFP / SOPS / {yaml_file.stem}"
        for k, v in sorted(data.items()):
            val = json.dumps(v) if isinstance(v, (dict, list)) else str(v)
            items.append(
                {
                    "folder": folder,
                    "name": k,
                    "username": yaml_file.name,
                    "password": val,
                    "notes": f"Source: layers/00-cyberia/03-treasure/secrets/{yaml_file.name}",
                }
            )
    return items


def collect_clan_vars_items(machines: list[str]) -> list[dict[str, str]]:
    """Read secret clan vars for each machine via `clan vars list` + `clan vars get`."""
    items: list[dict[str, str]] = []
    for machine in machines:
        listing = _run(["clan", "vars", "list", machine])
        folder = f"NFP / Clan Vars / {machine}"
        for line in listing.splitlines():
            if ":" not in line:
                continue
            var_id = line.split(":", 1)[0].strip()
            if not var_id or var_id.endswith(SKIP_VAR_SUFFIXES):
                continue
            val = _run(["clan", "vars", "get", machine, var_id]).rstrip("\n")
            if not val:
                continue
            items.append(
                {
                    "folder": folder,
                    "name": var_id,
                    "username": f"{machine}:{var_id}",
                    "password": val,
                    "notes": f"Source: clan vars get {machine} {var_id}",
                }
            )
    return items


def ensure_folder(name: str, existing_folders: dict[str, str]) -> str:
    if name in existing_folders:
        return existing_folders[name]
    tpl = json.dumps({"name": name})
    encoded = base64.b64encode(tpl.encode("utf-8")).decode("ascii")
    created = json.loads(_run([BW_BIN, "create", "folder", encoded]))
    existing_folders[name] = created["id"]
    return created["id"]


def _ensure_bw_session() -> None:
    """Verify active Bitwarden session via `bw status`, prompting for login/unlock if needed."""
    status_raw = _run([BW_BIN, "status"])
    status = json.loads(status_raw).get("status", "unauthenticated")
    if status == "unlocked":
        return
    if status != "locked":
        os.environ.pop("BW_SESSION", None)
    cmd = [BW_BIN, "unlock", "--raw"] if status == "locked" else [BW_BIN, "login", "--raw"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError("Failed to obtain BW_SESSION from Bitwarden CLI.")
    os.environ["BW_SESSION"] = proc.stdout.strip()


def import_to_vaultwarden(items: list[dict[str, str]], dry_run: bool = False) -> None:
    if not dry_run:
        _ensure_bw_session()

    if dry_run:
        by_folder: dict[str, int] = {}
        for it in items:
            by_folder[it["folder"]] = by_folder.get(it["folder"], 0) + 1
        print(json.dumps({"dry_run": True, "total_items": len(items), "folders": by_folder}, indent=2))
        return

    _run([BW_BIN, "sync"])
    folders_raw = json.loads(_run([BW_BIN, "list", "folders"]))
    folder_map = {f["name"]: f["id"] for f in folders_raw if f.get("id")}

    existing_raw = json.loads(_run([BW_BIN, "list", "items"]))
    existing_keys = {(i.get("folderId"), i.get("name")) for i in existing_raw}

    created_count = 0
    skipped_count = 0

    for it in items:
        fid = ensure_folder(it["folder"], folder_map)
        if (fid, it["name"]) in existing_keys:
            skipped_count += 1
            continue

        payload: dict[str, Any] = {
            "type": 1,
            "folderId": fid,
            "name": it["name"],
            "notes": it["notes"],
            "login": {
                "username": it["username"],
                "password": it["password"],
            },
        }
        encoded = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
        _run([BW_BIN, "create", "item", encoded])
        created_count += 1

    _run([BW_BIN, "sync"])
    print(json.dumps({"created": created_count, "skipped_existing": skipped_count, "total_processed": len(items)}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="Import NFP SOPS + Clan Vars into Vaultwarden")
    parser.add_argument("--machines", nargs="+", default=["luffy", "sanji"])
    parser.add_argument("--dry-run", action="store_true", help="Count items without writing to Vaultwarden")
    args = parser.parse_args()

    items = collect_sops_items() + collect_clan_vars_items(args.machines)
    import_to_vaultwarden(items, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
