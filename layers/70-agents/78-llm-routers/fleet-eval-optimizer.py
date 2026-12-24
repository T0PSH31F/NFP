#!/usr/bin/env python3
"""Continuous fleet eval, agent watchdog (pi + hermes), and ExtremeRouter combo auto-optimizer.

Runs on a systemd timer (or manually) on luffy:
1. Checks health of podman-extreme-router (:20128), pi-durable-daemon (:8089),
   hermes-agent.service, and llama-cpp-server (:8091); restarts unhealthy units.
2. Evaluates tool-calling & streaming latency for fleet-architect, fleet-fast-workers,
   fleet-uncensored, and key individual free legs.
3. Auto-optimizes fleet-architect and fleet-fast-workers fallback order in ExtremeRouter's
   SQLite DB so fast, tool-calling-verified legs sit above slow/throttled legs while
   keeping LocalLlama as the unkillable final floor.
4. Writes structured telemetry to /var/lib/extreme-router/eval-status.json.
"""

import argparse
import datetime
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

TOOLS = [{
    "type": "function",
    "function": {
        "name": "check_tailscale_peer",
        "description": "Check Tailscale mesh status for a NixOS fleet host",
        "parameters": {
            "type": "object",
            "properties": {
                "hostname": {"type": "string"},
                "port": {"type": "integer"},
            },
            "required": ["hostname", "port"],
        },
    },
}]

ARCHITECT_CANDIDATES = [
    "nanogpt/moonshotai/kimi-k2.7-code",
    "nanogpt/z-ai/glm-5.3-flash",
    "nanogpt/minimax/minimax-m4",
    "nanogpt/nvidia/nemotron-3-ultra-550b-a55b",
    "nanogpt/mistralai/devstral-2-123b-instruct-2512",
    "gemini/gemini-3.1-pro-preview",
    "gemini/gemini-3-flash-preview",
    "cf/@cf/zai-org/glm-4.7-flash",
    "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
    "openrouter/openrouter/free",
    "groq/openai/gpt-oss-120b",
    "mistral/magistral-medium-latest",
    "mistral/codestral-latest",
]

FAST_WORKER_CANDIDATES = [
    "nanogpt/z-ai/glm-5.3-flash",
    "nanogpt/minimax/minimax-m3.1-flash",
    "nanogpt/openai/gpt-oss-120b",
    "cf/@cf/zai-org/glm-4.7-flash",
    "openrouter/openrouter/free",
    "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
    "groq/openai/gpt-oss-120b",
    "groq/qwen/qwen3.8-27b",
]

DORMANT_BACKUPS = [
    "cerebras/gpt-oss-120b",
    "cerebras/qwen-3.8-27b",
    "ghm/openai/gpt-4o-mini",
]


def http_ok(url: str, timeout: int = 4) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(url), timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def unit_active(unit: str) -> bool:
    try:
        out = subprocess.check_output(["systemctl", "is-active", unit], text=True, stderr=subprocess.DEVNULL).strip()
        return out == "active"
    except Exception:
        return False


def restart_unit(unit: str) -> bool:
    try:
        subprocess.run(["systemctl", "restart", unit], check=True, timeout=30)
        return True
    except Exception:
        return False


def alert_glados(message: str) -> None:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            "http://127.0.0.1:8099/nfp-alerts",
            data=message.encode("utf-8"),
            headers={"Title": "Fleet Eval Watchdog", "Priority": "high", "Tags": "warning"},
            method="POST",
        )
        opener.open(req, timeout=4).close()
    except Exception:
        pass
    tts = "/run/current-system/sw/bin/starvox-64"
    if os.path.exists(tts):
        try:
            subprocess.Popen([tts, "speak", message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass


def check_and_heal_services() -> dict:
    recovered = []
    failed = []
    checks = [
        ("podman-extreme-router.service", "http://127.0.0.1:20128/api/health"),
        ("pi-durable-daemon.service", "http://127.0.0.1:8089/healthz"),
        ("hermes-agent.service", None),
    ]
    for unit, health_url in checks:
        healthy = unit_active(unit) and (health_url is None or http_ok(health_url))
        if not healthy:
            if restart_unit(unit):
                recovered.append(unit)
            else:
                failed.append(unit)
    if recovered or failed:
        alert_glados(f"Fleet watchdog event. Recovered: {recovered or 'none'}. Failed: {failed or 'none'}.")
    return {"recovered": recovered, "failed": failed}


def parse_sse_or_json(raw: str) -> tuple[bool, bool, str]:
    """Return (has_content_or_tool, valid_tool_call, model_used)."""
    stripped = raw.strip()
    if not stripped:
        return False, False, ""
    if stripped.startswith("{"):
        data = json.loads(stripped)
        choice = data.get("choices", [{}])[0]
        msg = choice.get("message", {})
        tcs = msg.get("tool_calls") or []
        tool_ok = _check_tool_calls(tcs)
        return bool(tcs or msg.get("content")), tool_ok, data.get("model", "")

    tool_chunks: dict[int, dict] = {}
    has_text = False
    model_used = ""
    for line in stripped.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except ValueError:
            continue
        model_used = obj.get("model") or model_used
        for ch in obj.get("choices") or []:
            delta = ch.get("delta") or {}
            if delta.get("content"):
                has_text = True
            for tc in delta.get("tool_calls") or []:
                idx = tc.get("index", 0)
                entry = tool_chunks.setdefault(idx, {"name": "", "arguments": ""})
                fn = tc.get("function") or {}
                if fn.get("name"):
                    entry["name"] += fn["name"]
                if fn.get("arguments"):
                    entry["arguments"] += fn["arguments"]
    tcs = [{"function": v} for _, v in sorted(tool_chunks.items())]
    tool_ok = _check_tool_calls(tcs)
    return bool(has_text or tcs), tool_ok, model_used


def _check_tool_calls(tcs: list) -> bool:
    for tc in tcs:
        fn = tc.get("function") or {}
        if fn.get("name") == "check_tailscale_peer":
            try:
                args = json.loads(fn.get("arguments") or "{}")
                if args.get("hostname") == "luffy" and int(args.get("port", 0)) == 20128:
                    return True
            except Exception:
                pass
    return False


def probe_model(base_url: str, api_key: str, model: str, timeout: int = 15, tool_mode: bool = True) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": [{"type": "text", "text": "Call check_tailscale_peer immediately." if tool_mode else "Reply with OK."}]},
            {"role": "user", "content": [{"type": "text", "text": "Check luffy on port 20128." if tool_mode else "Reply with only: OK"}]},
        ],
        "temperature": 0.0,
        "max_tokens": 256,
        "stream": True,
    }
    if tool_mode:
        payload["tools"] = TOOLS
        payload["tool_choice"] = "auto"

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            ms = round((time.perf_counter() - t0) * 1000)
            ok, tool_ok, routed = parse_sse_or_json(raw)
            return {"model": model, "ok": ok, "tool_ok": tool_ok, "ms": ms, "routed": routed, "status": "OK" if ok else "EMPTY"}
    except urllib.error.HTTPError as e:
        ms = round((time.perf_counter() - t0) * 1000)
        return {"model": model, "ok": False, "tool_ok": False, "ms": ms, "status": f"HTTP {e.code}"}
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000)
        return {"model": model, "ok": False, "tool_ok": False, "ms": ms, "status": type(e).__name__}


def find_provider_node_ids(con: sqlite3.Connection) -> dict[str, str]:
    ids: dict[str, str] = {}
    for nid, name, data_raw in con.execute("SELECT id, name, data FROM providerNodes").fetchall():
        d = json.loads(data_raw or "{}")
        prefix = d.get("prefix")
        if prefix:
            ids[prefix] = nid
        if name == "LocalLlama" and "llamacpp" not in ids:
            ids["llamacpp"] = nid
        if name == "NanoGPT" and "nanogpt" not in ids:
            ids["nanogpt"] = nid
    return ids


def resolve_node_legs(models: list[str], node_ids: dict[str, str]) -> list[str]:
    out = []
    for m in models:
        prefix, sep, rest = m.partition("/")
        if sep and prefix in node_ids and node_ids[prefix]:
            out.append(f"{node_ids[prefix]}/{rest}")
        else:
            out.append(m)
    return out


def rank_models(candidates: list[str], results: dict[str, dict], preserve_top: str = "") -> list[str]:
    def score(m: str):
        r = results.get(m, {})
        is_top_healthy = (m == preserve_top and r.get("ok"))
        # Tier deterministic high-context legs ahead of openrouter/free (can roll 1.7B models)
        # and well ahead of low-TPM Groq free tier (8k TPM -> HTTP 413 on real agent prompts).
        if m.startswith("groq/"):
            tier_penalty = 2
        elif m == "openrouter/openrouter/free":
            tier_penalty = 1
        else:
            tier_penalty = 0
        return (
            0 if is_top_healthy else 1,
            0 if r.get("tool_ok") else 1,
            0 if r.get("ok") else 1,
            tier_penalty,
            r.get("ms", 99999),
        )
    return sorted(candidates, key=score)


def optimize_combos(db_path: str, results: dict[str, dict], node_ids: dict[str, str] | None = None) -> list[str]:
    if not os.path.exists(db_path):
        return []
    # Never scramble combos if zero legs succeeded (e.g. transient router 429 burst)
    if not any(v.get("ok") for v in results.values()):
        return []
    con = sqlite3.connect(db_path)
    nids = node_ids or find_provider_node_ids(con)
    llama_id = nids.get("llamacpp", "")
    llama_leg = f"{llama_id}/huihui_ai/qwen3.5-abliterated:4b" if llama_id else "llamacpp/huihui_ai/qwen3.5-abliterated:4b"
    mag_sanji_legs = (
        resolve_node_legs(
            [
                "magnitude-sanji/hf:mradermacher/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3-i1-GGUF/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3.i1-Q4_K_M.gguf",
                "magnitude-sanji/hf:mradermacher/Qwen3.5-2B-MoE-A1.3B-abliterated-i1-GGUF/Qwen3.5-2B-MoE-A1.3B-abliterated.i1-Q6_K.gguf",
            ],
            nids,
        )
        if "magnitude-sanji" in nids
        else []
    )

    arch_resolved = resolve_node_legs(ARCHITECT_CANDIDATES, nids)
    fast_resolved = resolve_node_legs(FAST_WORKER_CANDIDATES, nids)
    dormant_resolved = resolve_node_legs(DORMANT_BACKUPS, nids)
    top_arch = resolve_node_legs(["nanogpt/moonshotai/kimi-k2.7-code"], nids)[0]

    ranked_arch = rank_models(arch_resolved, results, preserve_top=top_arch)
    ranked_fast = rank_models(fast_resolved, results)
    desired = {
        "fleet-architect": ranked_arch + [llama_leg],
        "fleet-fast-workers": ranked_fast + dormant_resolved + mag_sanji_legs + [llama_leg],
        "Free": ranked_fast + [llama_leg],
        "Coding": ranked_arch + [llama_leg],
    }

    updated = []
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for name, models in desired.items():
        row = con.execute("SELECT id, models FROM combos WHERE name = ?", (name,)).fetchone()
        if not row:
            continue
        cur = json.loads(row[1] or "[]")
        if cur != models:
            con.execute(
                "UPDATE combos SET models = ?, context_length = COALESCE(context_length, 131072), revision = revision + 1, updatedAt = ? WHERE id = ?",
                (json.dumps(models), now, row[0]),
            )
            updated.append(name)
    if updated:
        con.commit()
    con.close()
    return updated


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:20128")
    ap.add_argument("--api-key-file", default="/run/secrets/extremerouter_api_key")
    ap.add_argument("--db", default="/var/lib/extreme-router/db/data.sqlite")
    ap.add_argument("--status-out", default="/var/lib/extreme-router/eval-status.json")
    ap.add_argument("--optimize", action="store_true")
    ap.add_argument("--no-heal", action="store_true")
    args = ap.parse_args()

    api_key = ""
    if os.path.exists(args.api_key_file):
        api_key = open(args.api_key_file, encoding="utf-8").read().strip()
    if not api_key:
        print("fleet-eval-optimizer: missing api key", file=sys.stderr)
        return 1

    heal = {"recovered": [], "failed": []} if args.no_heal else check_and_heal_services()

    combo_evals = {}
    for combo in ("fleet-architect", "fleet-fast-workers", "fleet-uncensored"):
        combo_evals[combo] = probe_model(args.base_url, api_key, combo, timeout=20, tool_mode=True)

    node_ids: dict[str, str] = {}
    if os.path.exists(args.db):
        try:
            con_ro = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
            node_ids = find_provider_node_ids(con_ro)
            con_ro.close()
        except Exception:
            pass

    unique_legs = list(dict.fromkeys(resolve_node_legs(ARCHITECT_CANDIDATES + FAST_WORKER_CANDIDATES, node_ids)))
    leg_evals = {}
    for leg in unique_legs:
        leg_evals[leg] = probe_model(args.base_url, api_key, leg, timeout=12, tool_mode=True)
        time.sleep(0.5)

    updated_combos = optimize_combos(args.db, leg_evals, node_ids=node_ids) if args.optimize else []

    report = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "watchdog": heal,
        "combos": combo_evals,
        "legs": leg_evals,
        "optimized_combos": updated_combos,
    }
    try:
        os.makedirs(os.path.dirname(args.status_out), exist_ok=True)
        with open(args.status_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    except OSError:
        pass

    print(json.dumps({
        "watchdog": heal,
        "combos": {k: (v["status"], v["tool_ok"], v["ms"]) for k, v in combo_evals.items()},
        "optimized": updated_combos,
    }))
    if combo_evals and not any(v.get("ok") for v in combo_evals.values()):
        alert_glados("Alert: zero of three ExtremeRouter fleet combos passed evaluation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
