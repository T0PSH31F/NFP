#!/usr/bin/env bash
# nfp-llm-doctor — Fleet LLM Router & CLI Harness Discovery Diagnostic
# Tests model discovery, authentication headers, and endpoint health for:
#   1. ExtremeRouter (luffy.nfp.nix:20128 or 127.0.0.1:20128) & OmniRoute (:20129)
#   2. Pi Coding Agent (~/.pi/agent/models.json + pi auth check + live /v1/models)
#   3. Hermes Agent (/etc/hermes/config.yaml + live /v1/models)
#   4. OpenCode (~/.config/opencode/opencode.json + live /v1/models)
#   5. Claude Code (~/.config/claude/settings.json + x-api-key /v1/models & /v1/messages)
#   6. Codex CLI (~/.config/codex/config.toml + /v1/models & /v1/responses)
# Exits non-zero if any harness fails discovery.

set -euo pipefail

PATH="/run/current-system/sw/bin:/etc/profiles/per-user/${USER:-t0psh31f}/bin:$HOME/.local/bin:$PATH"
PYTHON_BIN="$(command -v python3)"

ROUTER_URL="${NFP_ROUTER_URL:-http://127.0.0.1:20128}"
if ! curl -sf --max-time 2 "${ROUTER_URL}/api/health" >/dev/null 2>&1; then
  ROUTER_URL="http://luffy.nfp.nix:20128"
fi

OMNI_URL="${NFP_OMNIROUTE_URL:-http://127.0.0.1:20129}"
if ! curl -sf --max-time 2 "${OMNI_URL}/api/health" >/dev/null 2>&1; then
  OMNI_URL="http://luffy.nfp.nix:20129"
fi

SECRETS_DIR="${HOME}/.config/sops-nix/secrets"
SYSTEM_SECRETS_DIR="/run/secrets"

read_secret() {
  local name="$1"
  if [ -r "${SECRETS_DIR}/${name}" ]; then
    tr -d '\r\n' <"${SECRETS_DIR}/${name}"
  elif [ -r "${SYSTEM_SECRETS_DIR}/${name}" ]; then
    tr -d '\r\n' <"${SYSTEM_SECRETS_DIR}/${name}"
  else
    echo ""
  fi
}

FAILURES=0
PASSES=0

pass() {
  printf "  \033[32m[PASS]\033[0m %-18s %s\n" "$1" "$2"
  PASSES=$((PASSES + 1))
}

fail() {
  printf "  \033[31m[FAIL]\033[0m %-18s %s\n" "$1" "$2"
  FAILURES=$((FAILURES + 1))
}

probe_models() {
  local header_name="$1"
  local header_val="$2"
  local url="${3:-${ROUTER_URL}/v1/models}"
  "$PYTHON_BIN" - "$url" "$header_name" "$header_val" <<'PYEOF'
import json, sys, urllib.request, urllib.error
url, hname, hval = sys.argv[1], sys.argv[2], sys.argv[3]
req = urllib.request.Request(url, headers={hname: hval})
try:
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
        models = data.get("data", [])
        print(f"200:{len(models)}")
except urllib.error.HTTPError as e:
    print(f"{e.code}:0")
except Exception as e:
    print(f"ERR:0:{e}")
PYEOF
}

probe_route_exists() {
  local url="$1"
  local header_name="$2"
  local header_val="$3"
  "$PYTHON_BIN" - "$url" "$header_name" "$header_val" <<'PYEOF'
import sys, urllib.request, urllib.error
url, hname, hval = sys.argv[1], sys.argv[2], sys.argv[3]
req = urllib.request.Request(url, data=b"{}", headers={hname: hval, "Content-Type": "application/json"}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=8) as r:
        print(r.status)
except urllib.error.HTTPError as e:
    print(e.code)
except Exception as e:
    print(f"ERR:{e}")
PYEOF
}

echo "========================================================================"
echo " NFP LLM Doctor — Router & Harness Discovery Verification"
echo " ExtremeRouter: ${ROUTER_URL} | OmniRoute: ${OMNI_URL}"
echo "========================================================================"

# ── 0. ExtremeRouter & OmniRoute Health ────────────────────────────────
KEY_ER="$(read_secret extremerouter_api_key)"
KEY_OMNI="$(read_secret omniroute_api_key)"
if [ -z "$KEY_ER" ]; then
  fail "router-secrets" "Missing extremerouter_api_key in ${SECRETS_DIR} or ${SYSTEM_SECRETS_DIR}"
else
  RES_BEARER="$(probe_models "Authorization" "Bearer $KEY_ER")"
  C_BEARER="${RES_BEARER#*:}"
  if [[ $RES_BEARER == 200:* && ${C_BEARER%%:*} -gt 0 ]]; then
    pass "extreme-router" "Bearer=${C_BEARER} models (${ROUTER_URL})"
  else
    fail "extreme-router" "Probe failed: ${RES_BEARER}"
  fi
fi

if [ -n "$KEY_OMNI" ]; then
  RES_OMNI="$(probe_models "Authorization" "Bearer $KEY_OMNI" "${OMNI_URL}/v1/models")"
  C_OMNI="${RES_OMNI#*:}"
  if [[ $RES_OMNI == 200:* && ${C_OMNI%%:*} -gt 0 ]]; then
    pass "omniroute" "Bearer=${C_OMNI} models (${OMNI_URL})"
  else
    fail "omniroute" "Probe failed: ${RES_OMNI}"
  fi
fi

# ── 1. Pi Coding Agent ─────────────────────────────────────────────────
PI_MODELS_FILE="${HOME}/.pi/agent/models.json"
if [ ! -f "$PI_MODELS_FILE" ]; then
  fail "pi" "Missing ${PI_MODELS_FILE}"
elif [ -z "$KEY_ER" ]; then
  fail "pi" "Missing extremerouter_api_key secret"
else
  PI_CFG_COUNT="$(
    "$PYTHON_BIN" - "$PI_MODELS_FILE" <<'PYEOF'
import json, sys
with open(sys.argv[1]) as f:
    d = json.load(f)
p = d.get("providers", {}).get("extreme-router", {})
print(len(p.get("models", [])) if p.get("api") == "openai-completions" else 0)
PYEOF
  )"
  PI_LIVE="$(probe_models "Authorization" "Bearer $KEY_ER")"
  PI_LIVE_COUNT="${PI_LIVE#*:}"
  if [[ $PI_CFG_COUNT -gt 0 && $PI_LIVE == 200:* && ${PI_LIVE_COUNT%%:*} -gt 0 ]]; then
    pass "pi" "models.json=${PI_CFG_COUNT} models, /v1/models=${PI_LIVE_COUNT} models"
  else
    fail "pi" "cfg_models=${PI_CFG_COUNT}, live=${PI_LIVE}"
  fi
fi

# ── 2. Hermes Agent ────────────────────────────────────────────────────
HERMES_CFG="/etc/hermes/config.yaml"
if [ -f "${HOME}/.hermes/config.yaml" ]; then
  HERMES_CFG="${HOME}/.hermes/config.yaml"
fi
if [ -z "$KEY_ER" ]; then
  fail "hermes" "Missing extremerouter_api_key"
else
  H_LIVE="$(probe_models "Authorization" "Bearer $KEY_ER")"
  H_COUNT="${H_LIVE#*:}"
  if [[ $H_LIVE == 200:* && ${H_COUNT%%:*} -gt 0 ]]; then
    pass "hermes" "config=${HERMES_CFG}, /v1/models=${H_COUNT} models"
  else
    fail "hermes" "hermes=${H_LIVE}"
  fi
fi

# ── 3. OpenCode ────────────────────────────────────────────────────────
OPENCODE_CFG="${HOME}/.config/opencode/opencode.json"
if [ ! -f "$OPENCODE_CFG" ]; then
  fail "opencode" "Missing ${OPENCODE_CFG}"
elif [ -z "$KEY_ER" ]; then
  fail "opencode" "Missing extremerouter_api_key"
else
  OC_CFG_COUNT="$(
    "$PYTHON_BIN" - "$OPENCODE_CFG" <<'PYEOF'
import json, sys
with open(sys.argv[1]) as f:
    d = json.load(f)
p = d.get("provider", {}).get("extreme-router", {})
print(len(p.get("models", {})))
PYEOF
  )"
  OC_LIVE="$(probe_models "Authorization" "Bearer $KEY_ER")"
  OC_LIVE_COUNT="${OC_LIVE#*:}"
  if [[ $OC_CFG_COUNT -gt 0 && $OC_LIVE == 200:* && ${OC_LIVE_COUNT%%:*} -gt 0 ]]; then
    pass "opencode" "opencode.json extreme-router=${OC_CFG_COUNT} models, /v1/models=${OC_LIVE_COUNT} models"
  else
    fail "opencode" "cfg=${OC_CFG_COUNT}, live=${OC_LIVE}"
  fi
fi

# ── 4. Claude Code ─────────────────────────────────────────────────────
CLAUDE_CFG="${HOME}/.config/claude/settings.json"
if [ ! -f "$CLAUDE_CFG" ]; then
  fail "claude-code" "Missing ${CLAUDE_CFG}"
elif [ -z "$KEY_ER" ]; then
  fail "claude-code" "Missing extremerouter_api_key"
else
  CC_DISCOVERY="$(
    "$PYTHON_BIN" - "$CLAUDE_CFG" <<'PYEOF'
import json, sys
with open(sys.argv[1]) as f:
    d = json.load(f)
env = d.get("env", {})
print("1" if env.get("CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY") == "1" and env.get("ANTHROPIC_BASE_URL") else "0")
PYEOF
  )"
  CC_MODELS="$(probe_models "Authorization" "Bearer $KEY_ER")"
  CC_MODELS_COUNT="${CC_MODELS#*:}"
  CC_MSG_ROUTE="$(probe_route_exists "${ROUTER_URL}/v1/messages" "x-api-key" "$KEY_ER")"
  if [[ $CC_DISCOVERY == "1" && $CC_MODELS == 200:* && ${CC_MODELS_COUNT%%:*} -gt 0 && $CC_MSG_ROUTE != "404" && $CC_MSG_ROUTE != "401" && $CC_MSG_ROUTE != ERR* ]]; then
    pass "claude-code" "gateway_discovery=1, /v1/models=${CC_MODELS_COUNT} models, /v1/messages route=${CC_MSG_ROUTE}"
  else
    fail "claude-code" "discovery=${CC_DISCOVERY}, models=${CC_MODELS}, /v1/messages=${CC_MSG_ROUTE}"
  fi
fi

# ── 5. Codex CLI ───────────────────────────────────────────────────────
CODEX_CFG="${HOME}/.config/codex/config.toml"
if [ ! -f "$CODEX_CFG" ]; then
  fail "codex" "Missing ${CODEX_CFG}"
elif [ -z "$KEY_ER" ]; then
  fail "codex" "Missing extremerouter_api_key"
else
  HAS_RESPONSES="$(grep -c 'wire_api = "responses"' "$CODEX_CFG" || true)"
  CX_MODELS="$(probe_models "Authorization" "Bearer $KEY_ER")"
  CX_MODELS_COUNT="${CX_MODELS#*:}"
  CX_RESP_ROUTE="$(probe_route_exists "${ROUTER_URL}/v1/responses" "Authorization" "Bearer $KEY_ER")"
  if [[ $HAS_RESPONSES -gt 0 && $CX_MODELS == 200:* && ${CX_MODELS_COUNT%%:*} -gt 0 && $CX_RESP_ROUTE != "404" && $CX_RESP_ROUTE != "401" && $CX_RESP_ROUTE != ERR* ]]; then
    pass "codex" "wire_api=responses, Bearer /v1/models=${CX_MODELS_COUNT} models, /v1/responses route=${CX_RESP_ROUTE}"
  else
    fail "codex" "wire_api_responses=${HAS_RESPONSES}, models=${CX_MODELS}, /v1/responses=${CX_RESP_ROUTE}"
  fi
fi

# ── 6. Pi Durable 24/7 Daemon (:8089) ──────────────────────────────────
PI_DAEMON_HEALTH="$(curl -sf --max-time 3 "http://127.0.0.1:8089/healthz" 2>/dev/null || true)"
if [[ -n $PI_DAEMON_HEALTH ]] && echo "$PI_DAEMON_HEALTH" | grep -q '"status": "ok"'; then
  pass "pi-durable-daemon" "http://127.0.0.1:8089/healthz active (${PI_DAEMON_HEALTH})"
else
  fail "pi-durable-daemon" "http://127.0.0.1:8089/healthz unreachable"
fi

echo "------------------------------------------------------------------------"
echo " Summary: ${PASSES} passed, ${FAILURES} failed"
echo "========================================================================"

if [ "$FAILURES" -gt 0 ]; then
  exit 1
fi
exit 0
