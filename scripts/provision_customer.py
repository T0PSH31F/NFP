#!/usr/bin/env python3
"""Provision a customer NixOS profile in customers/<slug>/ from intake.json."""

import argparse
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = REPO_ROOT / "customers" / "template"


def provision(intake_path: Path, out_root: Path) -> Path:
    data = json.loads(intake_path.read_text(encoding="utf-8"))
    slug = re.sub(r"[^a-z0-9-]+", "-", data.get("slug", "customer").lower()).strip("-") or "customer"
    dest = out_root / slug
    dest.mkdir(parents=True, exist_ok=True)

    flake_src = (TEMPLATE_DIR / "flake.nix").read_text(encoding="utf-8")
    (dest / "flake.nix").write_text(flake_src.replace("customer-node", slug), encoding="utf-8")

    litestream_url = data.get("litestream_replica_url", "")
    config_nix = f"""{{ ... }}:
{{
  networking.hostName = "jarvis-{slug}";

  jarvis = {{
    enable = true;
    customerName = {json.dumps(data.get("customer_name", slug))};
    deploymentTarget = {json.dumps(data.get("deployment_target", "bare-metal"))};
    branding = {{
      enable = true;
      productName = {json.dumps(data.get("product_name", "Jarvis Enterprise"))};
      primaryColor = {json.dumps(data.get("primary_color", "#58a6ff"))};
      supportContact = {json.dumps(data.get("support_contact", "ops@nfp.internal"))};
      personaName = {json.dumps(data.get("persona_name", "GLaDOS"))};
    }};
    pwa.enable = true;
    core.enable = true;
    harness.enable = true;
    sandbox.enable = true;
    litestream = {{
      enable = {"true" if litestream_url else "false"};
      replicaUrl = {json.dumps(litestream_url)};
    }};
  }};
}}
"""
    (dest / "configuration.nix").write_text(config_nix, encoding="utf-8")
    return dest


def main() -> int:
    p = argparse.ArgumentParser(description="Provision Jarvis customer Nix profile from intake.json")
    p.add_argument("intake", help="Path to intake.json")
    p.add_argument("--out-root", default=str(REPO_ROOT / "customers"))
    args = p.parse_args()
    dest = provision(Path(args.intake), Path(args.out_root))
    print(f"Provisioned customer profile at {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
