#!/usr/bin/env python3
"""Jarvis First-Time Setup Concierge & Discovery Wizard."""

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_wizard(args: argparse.Namespace) -> int:
    if args.non_interactive:
        intake = {
            "slug": args.slug,
            "customer_name": args.customer_name,
            "product_name": args.product_name,
            "primary_color": args.primary_color,
            "support_contact": args.support_contact,
            "persona_name": args.persona_name,
            "deployment_target": args.target,
            "channels": [c.strip() for c in args.channels.split(",") if c.strip()],
            "swarms": [s.strip() for s in args.swarms.split(",") if s.strip()],
            "litestream_replica_url": args.litestream_url,
        }
    else:
        print("=== Jarvis Enterprise Setup Concierge ===")
        customer_name = input("1. Organization / Customer Name [Acme Corp]: ").strip() or "Acme Corp"
        slug = customer_name.lower().replace(" ", "-")
        product_name = input(f"   White-label Product Name [{customer_name} AI]: ").strip() or f"{customer_name} AI"
        channels = input("2. Ingress Channels (comma-separated) [voice,email,matrix]: ").strip() or "voice,email,matrix"
        swarms = input("3. Active Swarms [oncall,email_triage,lead_triage]: ").strip() or "oncall,email_triage,lead_triage"
        target = input("4. Deployment Target (bare-metal|proxmox-vm|container) [bare-metal]: ").strip() or "bare-metal"
        intake = {
            "slug": slug,
            "customer_name": customer_name,
            "product_name": product_name,
            "primary_color": "#0A2540",
            "support_contact": f"support@{slug}.example.com",
            "persona_name": "Concierge",
            "deployment_target": target,
            "channels": [c.strip() for c in channels.split(",") if c.strip()],
            "swarms": [s.strip() for s in swarms.split(",") if s.strip()],
            "litestream_replica_url": "",
        }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(intake, indent=2) + "\n", encoding="utf-8")

    env_template = out_path.with_suffix(".env.template")
    env_template.write_text(
        "# Encrypt with sops before deploying\n"
        f"JARVIS_CUSTOMER={intake['slug']}\n"
        "EXTREMEROUTER_API_KEY=\n"
        "LANGFUSE_PUBLIC_KEY=\n"
        "LANGFUSE_SECRET_KEY=\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_path} and {env_template}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Jarvis First-Time Setup Concierge")
    p.add_argument("--non-interactive", action="store_true")
    p.add_argument("--slug", default="acme-corp")
    p.add_argument("--customer-name", default="Acme Corp")
    p.add_argument("--product-name", default="Acme AI Manager")
    p.add_argument("--primary-color", default="#0A2540")
    p.add_argument("--support-contact", default="help@acmecorp.com")
    p.add_argument("--persona-name", default="Acme Concierge")
    p.add_argument("--target", choices=["bare-metal", "proxmox-vm", "container"], default="bare-metal")
    p.add_argument("--channels", default="voice,email,matrix")
    p.add_argument("--swarms", default="oncall,email_triage,lead_triage")
    p.add_argument("--litestream-url", default="")
    p.add_argument("--output", default=str(REPO_ROOT / "customers/template/intake.generated.json"))
    return run_wizard(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
