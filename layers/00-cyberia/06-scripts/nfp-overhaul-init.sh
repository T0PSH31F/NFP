#!/usr/bin/env bash
# Deterministic cold-start bootstrap & health verification for NFP Agentic Overhaul.
# Read-only check: verifies branch/git state, overhaul artifacts, toolchain, and NFP baseline.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "${ROOT_DIR}"

echo "==> [1/4] Git & Overhaul Harness Ground Truth"
echo "    Host:   $(hostname)"
echo "    Branch: $(git rev-parse --abbrev-ref HEAD)"
echo "    HEAD:   $(git log -n 1 --oneline)"
echo "    Recent commits:"
git log -n 5 --oneline | sed 's/^/      /'

echo "==> [2/4] Overhaul ADR & Local Tracking Artifacts"
if [ ! -s "layers/00-cyberia/01-docs/adr/0002-agentic-layer-overhaul-audit-and-adrs.md" ]; then
  echo "ERROR: missing archived ADR 0002" >&2
  exit 1
fi
if [ -s ".agent-overhaul/feature_list.json" ]; then
  jq -r '.features | group_by(.status) | map("\(.[0].status): \(length)") | join(", ")' .agent-overhaul/feature_list.json | sed 's/^/    Feature status: /'
else
  echo "    Local .agent-overhaul/ scratch not present (gitignored); canonical ADR 0002 verified."
fi

echo "==> [3/4] Core Toolchain Availability"
for bin in nix git jq python3 node npm agy hermes litellm starvox-64; do
  if command -v "${bin}" >/dev/null 2>&1; then
    printf "    %-12s %s\n" "${bin}:" "$(command -v "${bin}")"
  else
    printf "    %-12s MISSING\n" "${bin}:"
  fi
done

echo "==> [4/4] Repo Static Health (Non-Mutating)"
if [ -x ./layers/00-cyberia/06-scripts/nfp-check.sh ]; then
  ./layers/00-cyberia/06-scripts/nfp-check.sh status || true
fi

echo "==> Overhaul cold-start check complete."
