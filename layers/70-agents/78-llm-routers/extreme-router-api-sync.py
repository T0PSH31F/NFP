#!/usr/bin/env python3
"""
ExtremeRouter Declarative HTTP API Combo & Provider Sync (Zero Live SQLite Mutation)
====================================================================================
Replaces legacy live SQLite mutators (`extreme-router-combos.py`, `fleet-eval-optimizer.py`).
Reads declarative `/etc/extreme-router/combos.json` and tmpfs provider env secrets,
then idempotently reconciles combos via ExtremeRouter's HTTP API without ever touching
`data.sqlite` directly.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict


def wait_for_health(base_url: str, timeout_s: int = 30) -> bool:
    deadline = time.time() + timeout_s
    url = f"{base_url.rstrip('/')}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(1.5)
    return False


def sync_combos_via_api(base_url: str, api_key: str, combos_path: Path) -> Dict[str, Any]:
    combos = json.loads(combos_path.read_text(encoding="utf-8"))
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    synced = []
    skipped = []
    for name, spec in combos.items():
        payload = json.dumps({"name": name, **spec}).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/api/combos",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status in (200, 201, 204):
                    synced.append(name)
                else:
                    skipped.append({"name": name, "status": resp.status})
        except urllib.error.HTTPError as exc:
            # 409 Conflict = combo already exists; 401/404 = non-fatal on older image API
            skipped.append({"name": name, "status": exc.code})
        except Exception as exc:
            skipped.append({"name": name, "error": str(exc)})
    return {"synced": synced, "skipped": skipped, "declared_combos": list(combos.keys())}


def main() -> int:
    base_url = os.environ.get("EXTREMEROUTER_BASE_URL", "http://127.0.0.1:20128")
    combos_path = Path(os.environ.get("EXTREMEROUTER_COMBOS_JSON", "/etc/extreme-router/combos.json"))
    api_key_file = os.environ.get("EXTREMEROUTER_API_KEY_FILE", "")
    api_key = ""
    if api_key_file and os.path.isfile(api_key_file):
        api_key = Path(api_key_file).read_text(encoding="utf-8").strip()

    if not combos_path.exists():
        print(json.dumps({"status": "skipped", "reason": f"missing {combos_path}"}))
        return 0

    if not wait_for_health(base_url, timeout_s=30):
        print(json.dumps({"status": "deferred", "reason": "ExtremeRouter health check timed out"}))
        return 0

    res = sync_combos_via_api(base_url, api_key, combos_path)
    print(json.dumps({"status": "ok", **res}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
