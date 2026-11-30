#!/usr/bin/env python3
"""Overseer Deploy: Zero-touch Clan/nixos-anywhere deployment and post-boot verification."""

import argparse
import subprocess
import sys
import urllib.error
import urllib.request


def check_endpoint(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=4.0) as resp:
            return resp.status < 500
    except urllib.error.HTTPError as exc:
        return exc.code < 500
    except Exception:
        return False


def main() -> int:
    p = argparse.ArgumentParser(description="Jarvis Overseer Deployment Runner")
    p.add_argument("machine", help="Clan machine name (e.g. sanji, luffy, z0r0)")
    p.add_argument("--host", default="127.0.0.1", help="Target host IP/DNS for health verification")
    p.add_argument("--dry-run", action="store_true", help="Print deployment command without executing")
    args = p.parse_args()

    cmd = ["clan", "machines", "update", args.machine]
    if args.dry_run:
        print("DRY-RUN:", " ".join(cmd))
        return 0

    proc = subprocess.run(cmd, text=True)
    if proc.returncode != 0:
        print(f"Deployment failed for {args.machine} (exit {proc.returncode})", file=sys.stderr)
        return proc.returncode

    ok_jev = check_endpoint(f"http://{args.host}:20130/health") or check_endpoint(f"http://{args.host}:20127/health")
    ok_pi = check_endpoint(f"http://{args.host}:8089/health")
    print(f"Post-deploy health on {args.host}: jev={ok_jev} pi_durable={ok_pi}")
    return 0 if (ok_jev or ok_pi) else 1


if __name__ == "__main__":
    raise SystemExit(main())
