#!/usr/bin/env python3
"""Periodic SMART and Btrfs health checker with delta-aware alerts and Prometheus metrics."""

from __future__ import annotations

import json
import os
import pwd
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


IGNORED_PREFIXES = ("zram", "loop", "ram", "sr", "fd")
ATA_TRACKED_IDS = {
    5: "reallocated",
    187: "reported_uncorr",
    197: "pending",
    198: "offline_uncorr",
    199: "crc_errors",
}
BTRFS_STAT_RE = re.compile(r"^\[(.+?)\]\.([A-Za-z0-9_]+)\s+(\d+)\s*$")


def run_cmd(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def parse_attr_val(attr: dict[str, Any]) -> int:
    raw = attr.get("raw") or {}
    val = raw.get("value")
    if isinstance(val, int) and 0 <= val < (1 << 32):
        return val
    text = str(raw.get("string") or "0").strip().split()[0]
    try:
        return int(text)
    except ValueError:
        return 0


def discover_disks(lsblk_bin: str) -> list[dict[str, str]]:
    res = run_cmd([lsblk_bin, "-dn", "-J", "-o", "NAME,TYPE,TRAN,MODEL,SERIAL"], timeout=15)
    if res.returncode != 0:
        raise RuntimeError(f"lsblk failed ({res.returncode}): {res.stderr.strip()}")
    payload = json.loads(res.stdout or "{}")
    disks: list[dict[str, str]] = []
    for dev in payload.get("blockdevices", []):
        name = dev.get("name") or ""
        if dev.get("type") != "disk" or name.startswith(IGNORED_PREFIXES):
            continue
        disks.append(
            {
                "name": name,
                "path": f"/dev/{name}",
                "tran": (dev.get("tran") or "").lower(),
                "model": (dev.get("model") or "").strip(),
                "serial": (dev.get("serial") or "").strip(),
            }
        )
    return disks


def invoke_smartctl(smartctl_bin: str, path: str, extra: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    cmd = [smartctl_bin, "--health", "--attributes", "--info", "--json=c"]
    if extra:
        cmd.extend(extra)
    cmd.append(path)
    res = run_cmd(cmd, timeout=25)
    try:
        data = json.loads(res.stdout or "{}")
    except json.JSONDecodeError:
        data = {}
    return res.returncode, data


def probe_smart(smartctl_bin: str, disk: dict[str, str]) -> dict[str, Any]:
    rc, data = invoke_smartctl(smartctl_bin, disk["path"])
    if "smart_status" not in data and disk["tran"] == "usb":
        rc_sat, data_sat = invoke_smartctl(smartctl_bin, disk["path"], ["-d", "sat"])
        if data_sat.get("smart_status") is not None or data_sat.get("ata_smart_attributes") is not None:
            rc, data = rc_sat, data_sat

    smart_status = data.get("smart_status") or {}
    passed = smart_status.get("passed")
    if rc & 24:
        passed = False

    temp = (data.get("temperature") or {}).get("current")
    poh = (data.get("power_on_time") or {}).get("hours")
    metrics: dict[str, int] = {
        "reallocated": 0,
        "reported_uncorr": 0,
        "pending": 0,
        "offline_uncorr": 0,
        "crc_errors": 0,
        "nvme_critical_warning": 0,
        "nvme_media_errors": 0,
        "nvme_percentage_used": 0,
    }
    failing_attrs: list[str] = []

    for attr in (data.get("ata_smart_attributes") or {}).get("table", []):
        attr_id = attr.get("id")
        if attr_id in ATA_TRACKED_IDS:
            metrics[ATA_TRACKED_IDS[attr_id]] = parse_attr_val(attr)
        if attr.get("when_failed") == "now":
            failing_attrs.append(str(attr.get("name") or f"id_{attr_id}"))

    nvme_log = data.get("nvme_smart_health_information_log") or {}
    if nvme_log:
        metrics["nvme_critical_warning"] = int(nvme_log.get("critical_warning") or 0)
        metrics["nvme_media_errors"] = int(nvme_log.get("media_errors") or 0)
        metrics["nvme_percentage_used"] = int(nvme_log.get("percentage_used") or 0)
        if temp is None and nvme_log.get("temperature") is not None:
            temp = int(nvme_log["temperature"])

    return {
        "path": disk["path"],
        "name": disk["name"],
        "model": (data.get("model_name") or disk["model"] or "unknown").strip(),
        "serial": (data.get("serial_number") or disk["serial"] or "unknown").strip(),
        "smart_supported": passed is not None or bool(nvme_log) or bool(data.get("ata_smart_attributes")),
        "passed": passed,
        "temp_c": int(temp) if isinstance(temp, (int, float)) else None,
        "power_on_hours": int(poh) if isinstance(poh, (int, float)) else None,
        "metrics": metrics,
        "failing_attrs": failing_attrs,
    }


def discover_btrfs_mounts() -> list[str]:
    by_dev: dict[int, str] = {}
    with open("/proc/mounts", "r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) < 3 or parts[2] != "btrfs":
                continue
            mnt = parts[1].replace("\\040", " ")
            try:
                st_dev = os.stat(mnt).st_dev
            except OSError:
                continue
            prev = by_dev.get(st_dev)
            if prev is None or len(mnt) < len(prev):
                by_dev[st_dev] = mnt
    return sorted(by_dev.values())


def probe_btrfs_stats(btrfs_bin: str, mounts: list[str]) -> dict[str, dict[str, dict[str, int]]]:
    results: dict[str, dict[str, dict[str, int]]] = {}
    for mnt in mounts:
        res = run_cmd([btrfs_bin, "device", "stats", mnt], timeout=20)
        if res.returncode not in (0, 1):
            continue
        devs: dict[str, dict[str, int]] = {}
        for line in res.stdout.splitlines():
            match = BTRFS_STAT_RE.match(line.strip())
            if not match:
                continue
            dev, kind, val_str = match.groups()
            devs.setdefault(dev, {})[kind] = int(val_str)
        if devs:
            results[mnt] = devs
    return results


def prom_escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace("\n", " ").replace('"', '\\"')


def write_prometheus_metrics(
    prom_file: Path,
    disks: list[dict[str, Any]],
    btrfs_stats: dict[str, dict[str, dict[str, int]]],
    btrfs_deltas: dict[str, dict[str, dict[str, int]]],
    active_alerts: int,
    now_ts: int,
) -> None:
    lines: list[str] = [
        "# HELP nfp_disk_smart_healthy SMART overall health status (1=passed, 0=failed)",
        "# TYPE nfp_disk_smart_healthy gauge",
    ]
    metric_specs = [
        ("nfp_disk_smart_reallocated_sectors", "Reallocated sector count", "reallocated"),
        ("nfp_disk_smart_pending_sectors", "Current pending sector count", "pending"),
        ("nfp_disk_smart_uncorrectable_sectors", "Offline/reported uncorrectable sectors", "offline_uncorr"),
        ("nfp_disk_smart_crc_errors", "UDMA CRC error count", "crc_errors"),
        ("nfp_disk_smart_nvme_media_errors", "NVMe media and data integrity errors", "nvme_media_errors"),
        ("nfp_disk_smart_nvme_percentage_used", "NVMe estimated endurance used percentage", "nvme_percentage_used"),
    ]

    for d in disks:
        if not d["smart_supported"]:
            continue
        labels = (
            f'device="{prom_escape(d["path"])}",'
            f'model="{prom_escape(d["model"])}",'
            f'serial="{prom_escape(d["serial"])}"'
        )
        healthy = 1 if d["passed"] is not False else 0
        lines.append(f"nfp_disk_smart_healthy{{{labels}}} {healthy}")

    for prom_name, help_text, key in metric_specs:
        lines.extend([f"# HELP {prom_name} {help_text}", f"# TYPE {prom_name} gauge"])
        for d in disks:
            if not d["smart_supported"]:
                continue
            labels = (
                f'device="{prom_escape(d["path"])}",'
                f'model="{prom_escape(d["model"])}",'
                f'serial="{prom_escape(d["serial"])}"'
            )
            val = d["metrics"][key]
            if key == "offline_uncorr":
                val = max(val, d["metrics"]["reported_uncorr"])
            lines.append(f"{prom_name}{{{labels}}} {val}")

    lines.extend(
        [
            "# HELP nfp_disk_temperature_celsius Current disk temperature in Celsius",
            "# TYPE nfp_disk_temperature_celsius gauge",
        ]
    )
    for d in disks:
        if d["temp_c"] is None:
            continue
        labels = f'device="{prom_escape(d["path"])}",model="{prom_escape(d["model"])}",serial="{prom_escape(d["serial"])}"'
        lines.append(f"nfp_disk_temperature_celsius{{{labels}}} {d['temp_c']}")

    lines.extend(
        [
            "# HELP nfp_disk_power_on_hours Disk cumulative power-on hours",
            "# TYPE nfp_disk_power_on_hours counter",
        ]
    )
    for d in disks:
        if d["power_on_hours"] is None:
            continue
        labels = f'device="{prom_escape(d["path"])}",model="{prom_escape(d["model"])}",serial="{prom_escape(d["serial"])}"'
        lines.append(f"nfp_disk_power_on_hours{{{labels}}} {d['power_on_hours']}")

    lines.extend(
        [
            "# HELP nfp_btrfs_device_errors_total Btrfs device error counters from btrfs device stats",
            "# TYPE nfp_btrfs_device_errors_total counter",
        ]
    )
    for mnt, devs in btrfs_stats.items():
        for dev, kinds in devs.items():
            for kind, count in kinds.items():
                labels = f'mount="{prom_escape(mnt)}",device="{prom_escape(dev)}",kind="{prom_escape(kind)}"'
                lines.append(f"nfp_btrfs_device_errors_total{{{labels}}} {count}")

    lines.extend(
        [
            "# HELP nfp_btrfs_device_errors_delta Btrfs device error increase since previous check",
            "# TYPE nfp_btrfs_device_errors_delta gauge",
        ]
    )
    for mnt, devs in btrfs_deltas.items():
        for dev, kinds in devs.items():
            for kind, delta in kinds.items():
                labels = f'mount="{prom_escape(mnt)}",device="{prom_escape(dev)}",kind="{prom_escape(kind)}"'
                lines.append(f"nfp_btrfs_device_errors_delta{{{labels}}} {delta}")

    lines.extend(
        [
            "# HELP nfp_disk_health_alerts_active Active disk warning or failure conditions",
            "# TYPE nfp_disk_health_alerts_active gauge",
            f"nfp_disk_health_alerts_active {active_alerts}",
            "# HELP nfp_disk_health_last_run_timestamp Unix epoch of last disk health check",
            "# TYPE nfp_disk_health_last_run_timestamp gauge",
            f"nfp_disk_health_last_run_timestamp {now_ts}",
        ]
    )

    prom_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = prom_file.with_suffix(".prom.tmp")
    tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(tmp_path, 0o644)
    os.replace(tmp_path, prom_file)


def send_ntfy(ntfy_url: str, title: str, body: str, priority: str) -> None:
    if not ntfy_url:
        return
    req = urllib.request.Request(
        ntfy_url,
        data=body.encode("utf-8"),
        method="POST",
        headers={
            "Title": title,
            "Priority": priority,
            "Tags": "rotating_light,hard_disk" if priority == "urgent" else "warning,hard_disk",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8):
            pass
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"WARN: Failed sending ntfy alert to {ntfy_url}: {exc}", file=sys.stderr)


def send_desktop_alerts(notify_bin: str, title: str, body: str, urgent: bool) -> None:
    if not notify_bin or not os.path.exists(notify_bin):
        return
    run_user = Path("/run/user")
    if not run_user.exists():
        return
    urgency = "critical" if urgent else "normal"
    for bus in run_user.glob("*/bus"):
        try:
            uid = int(bus.parent.name)
            pw = pwd.getpwuid(uid)
        except (ValueError, KeyError):
            continue
        try:
            subprocess.run(
                [notify_bin, "-u", urgency, title, body],
                user=uid,
                group=pw.pw_gid,
                env={"DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}"},
                capture_output=True,
                timeout=5,
                check=False,
            )
        except Exception:
            pass


def evaluate(
    disks: list[dict[str, Any]],
    btrfs_stats: dict[str, dict[str, dict[str, int]]],
    prev_state: dict[str, Any],
    temp_warn_c: int,
    temp_crit_c: int,
    nvme_wear_warn_pct: int,
) -> tuple[list[str], list[str], dict[str, dict[str, dict[str, int]]]]:
    urgent: list[str] = []
    warnings: list[str] = []
    prev_disks: dict[str, Any] = prev_state.get("disks", {})
    prev_btrfs: dict[str, Any] = prev_state.get("btrfs", {})
    btrfs_deltas: dict[str, dict[str, dict[str, int]]] = {}

    for d in disks:
        if not d["smart_supported"]:
            continue
        key = d["serial"] if d["serial"] != "unknown" else d["path"]
        old = prev_disks.get(key, {})
        old_metrics = old.get("metrics", {})
        m = d["metrics"]
        label = f"{d['path']} ({d['model']} / {d['serial']})"

        if d["passed"] is False:
            msg = f"SMART FAILED on {label}"
            if d["failing_attrs"]:
                msg += f" [{', '.join(d['failing_attrs'])}]"
            warnings.append(msg)
            if old.get("passed") is not False:
                urgent.append(msg)

        delta_notes: list[str] = []
        nonzero_notes: list[str] = []
        for field in (
            "reallocated",
            "pending",
            "offline_uncorr",
            "reported_uncorr",
            "crc_errors",
            "nvme_critical_warning",
            "nvme_media_errors",
        ):
            cur_v = m[field]
            prev_v = int(old_metrics.get(field, 0))
            if key in prev_disks and cur_v > prev_v:
                delta_notes.append(f"{field}: {prev_v}->{cur_v}")
            if cur_v > 0:
                nonzero_notes.append(f"{field}={cur_v}")

        if delta_notes:
            urgent.append(f"SMART errors increased on {label}: {', '.join(delta_notes)}")
        if nonzero_notes:
            warnings.append(f"Non-zero SMART counters on {label}: {', '.join(nonzero_notes)}")

        if d["temp_c"] is not None:
            if d["temp_c"] >= temp_crit_c:
                msg = f"Disk temperature CRITICAL on {label}: {d['temp_c']}C (>= {temp_crit_c}C)"
                urgent.append(msg)
                warnings.append(msg)
            elif d["temp_c"] >= temp_warn_c:
                warnings.append(f"Disk temperature HIGH on {label}: {d['temp_c']}C (>= {temp_warn_c}C)")

        if m["nvme_percentage_used"] >= 100:
            msg = f"NVMe endurance exhausted on {label}: {m['nvme_percentage_used']}% used"
            urgent.append(msg)
            warnings.append(msg)
        elif m["nvme_percentage_used"] >= nvme_wear_warn_pct:
            warnings.append(f"NVMe wear warning on {label}: {m['nvme_percentage_used']}% used")

    for mnt, devs in btrfs_stats.items():
        btrfs_deltas[mnt] = {}
        old_mnt = prev_btrfs.get(mnt, {})
        for dev, kinds in devs.items():
            btrfs_deltas[mnt][dev] = {}
            old_dev = old_mnt.get(dev, {})
            nonzero_btrfs: list[str] = []
            inc_btrfs: list[str] = []
            for kind, count in kinds.items():
                prev_count = int(old_dev.get(kind, 0))
                delta = max(0, count - prev_count) if dev in old_mnt else 0
                btrfs_deltas[mnt][dev][kind] = delta
                if delta > 0:
                    inc_btrfs.append(f"{kind}: {prev_count}->{count}")
                if count > 0:
                    nonzero_btrfs.append(f"{kind}={count}")
            if inc_btrfs:
                urgent.append(f"Btrfs errors INCREASED on {mnt} ({dev}): {', '.join(inc_btrfs)}")
            if nonzero_btrfs:
                warnings.append(f"Btrfs cumulative errors on {mnt} ({dev}): {', '.join(nonzero_btrfs)}")

    return urgent, warnings, btrfs_deltas


def main() -> int:
    lsblk_bin = os.environ.get("LSBLK_BIN", "lsblk")
    smartctl_bin = os.environ.get("SMARTCTL_BIN", "smartctl")
    btrfs_bin = os.environ.get("BTRFS_BIN", "btrfs")
    notify_bin = os.environ.get("NOTIFY_SEND_BIN", "")
    ntfy_url = os.environ.get("NTFY_URL", "").strip()
    state_file = Path(os.environ.get("STATE_FILE", "/var/lib/disk-health/state.json"))
    prom_file = Path(os.environ.get("PROM_FILE", "/var/lib/node-exporter-textfile/disk-health.prom"))
    temp_warn_c = int(os.environ.get("TEMP_WARN_C", "50"))
    temp_crit_c = int(os.environ.get("TEMP_CRIT_C", "55"))
    nvme_wear_warn_pct = int(os.environ.get("NVME_WEAR_WARN_PCT", "90"))
    cooldown_sec = int(os.environ.get("COOLDOWN_HOURS", "24")) * 3600
    desktop_notify = os.environ.get("DESKTOP_NOTIFY", "1") == "1"

    now_ts = int(time.time())
    host = socket.gethostname()

    prev_state: dict[str, Any] = {}
    if state_file.exists():
        try:
            prev_state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prev_state = {}

    disks = [probe_smart(smartctl_bin, d) for d in discover_disks(lsblk_bin)]
    btrfs_mounts = discover_btrfs_mounts()
    btrfs_stats = probe_btrfs_stats(btrfs_bin, btrfs_mounts)
    urgent, warnings, btrfs_deltas = evaluate(
        disks, btrfs_stats, prev_state, temp_warn_c, temp_crit_c, nvme_wear_warn_pct
    )

    write_prometheus_metrics(prom_file, disks, btrfs_stats, btrfs_deltas, len(warnings), now_ts)

    last_alert_ts = int(prev_state.get("last_alert_ts") or 0)
    should_notify = bool(urgent) or (bool(warnings) and (now_ts - last_alert_ts) >= cooldown_sec)

    if urgent or warnings:
        header = "CRITICAL DISK HEALTH ALERT" if urgent else "Disk Health Warning"
        lines = (urgent or warnings)[:12]
        body = "\n".join(f"- {item}" for item in lines)
        print(f"[{host}] {header}:\n{body}", file=sys.stderr)
        if should_notify:
            title = f"[{host}] {header}"
            priority = "urgent" if urgent else "high"
            send_ntfy(ntfy_url, title, body, priority)
            if desktop_notify:
                send_desktop_alerts(notify_bin, title, body, bool(urgent))
            last_alert_ts = now_ts
    else:
        print(
            f"[{host}] Disk health OK: {len(disks)} disk(s), {len(btrfs_mounts)} Btrfs mount(s) checked."
        )
        last_alert_ts = 0

    new_disks_state = {
        (d["serial"] if d["serial"] != "unknown" else d["path"]): {
            "path": d["path"],
            "model": d["model"],
            "passed": d["passed"],
            "metrics": d["metrics"],
        }
        for d in disks
        if d["smart_supported"]
    }
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "last_run_ts": now_ts,
                "last_alert_ts": last_alert_ts,
                "disks": new_disks_state,
                "btrfs": btrfs_stats,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
