#!/usr/bin/env bash
# check-ports-drift.sh — Verify ports.md has no retired host assignments and matches Nix module defaults.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PORTS_MD="${REPO_ROOT}/layers/00-cyberia/01-docs/ports.md"

echo "==> Checking ports.md for retired host assignments (z0r0 / nami)..."
if grep -nE '^\| \*\*[0-9]+\*\*.*\|[[:space:]]*(z0r0|nami)[[:space:]]*\|' "${PORTS_MD}"; then
  echo "ERROR: Active port table in ports.md still assigns services to retired host z0r0 or nami!" >&2
  exit 1
fi

echo "==> Checking for stale :3003 freellmapi references in 70-agents/ and 75-mcp/..."
if grep -rn "3003/mcp\|3003/v1" "${REPO_ROOT}/layers/70-agents/" 2>/dev/null; then
  echo "ERROR: Stale :3003 endpoint reference found in layers/70-agents/!" >&2
  exit 1
fi

echo "==> Verifying key Nix module default ports against ports.md..."
check_port() {
  local name="$1"
  local nix_file="$2"
  local expected_port="$3"
  if ! grep -q "default = ${expected_port};" "${REPO_ROOT}/${nix_file}"; then
    echo "ERROR: ${nix_file} no longer defaults to port ${expected_port} (${name})" >&2
    exit 1
  fi
  if ! grep -qE "^\|\s*\*\*${expected_port}\*\*" "${PORTS_MD}"; then
    echo "ERROR: ports.md missing entry for ${name} on port ${expected_port}" >&2
    exit 1
  fi
}

check_port "ExtremeRouter" "layers/70-agents/78-llm-routers/extreme-router.nix" "20128"
check_port "Langfuse" "layers/20-services/26-monitoring/langfuse.nix" "3005"
check_port "Brain Service" "layers/70-agents/73-memory/brain-service.nix" "8010"
check_port "Polyfloor" "layers/70-agents/76-orchestrators/polyfloor.nix" "7777"

echo "PASS: ports.md and Nix module defaults are aligned."
