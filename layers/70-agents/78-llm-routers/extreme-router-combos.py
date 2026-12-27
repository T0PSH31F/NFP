#!/usr/bin/env python3
"""Converge ExtremeRouter settings, provider nodes, keys, and fleet combos idempotently.

ExtremeRouter reads SQLite at startup, so this runs before podman-extreme-router.service.
"""

import argparse
import datetime
import json
import os
import shutil
import sqlite3
import sys
import uuid

MAGNITUDE_LUFFY_QWEN4_35B = (
    "magnitude/hf:huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/"
    "unsloth/UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf"
)
MAGNITUDE_SANJI_LFM25_8B = (
    "magnitude-sanji/hf:mradermacher/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3-i1-GGUF/"
    "LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3.i1-Q4_K_M.gguf"
)
MAGNITUDE_SANJI_QWEN35_2B = (
    "magnitude-sanji/hf:mradermacher/Qwen3.5-2B-MoE-A1.3B-abliterated-i1-GGUF/"
    "Qwen3.5-2B-MoE-A1.3B-abliterated.i1-Q6_K.gguf"
)

FLEET_COMBOS = {
    "hermes-file-organizer": {
        "context_length": 131072,
        "models": [
            "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
            "llamacpp/huihui_ai/qwen2.5-abliterate:7b",
            "nanogpt/z-ai/glm-5.3-flash-uncensored",
            "nanogpt/deepseek/deepseek-v4.1-flash-1017-uncensored",
            "chutes/dealignai/GLM-5.3-Flash-UNCENSORED-TEE",
            "chutes/dealignai/DeepSeek-V4.1-Flash-1017-UNCENSORED-TEE",
            "groq/qwen/qwen3.8-27b",
            "openrouter/openrouter/free",
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 30000,
        },
    },
    "fleet-uncensored": {
        "context_length": 131072,
        "models": [
            "nanogpt/z-ai/glm-5.3-flash-uncensored",
            "nanogpt/deepseek/deepseek-v4.1-flash-1017-uncensored",
            "nanogpt/deepseek/deepseek-v4.1-flash-uncensored",
            "nanogpt/qwen/qwen4-35b-a3b-abliterated",
            "openrouter/openrouter/free",
            "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
            "llamacpp/huihui_ai/qwen2.5-abliterate:7b",
            MAGNITUDE_SANJI_LFM25_8B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 20000,
        },
    },
    "fleet-architect": {
        "context_length": 131072,
        "models": [
            "gemini/gemini-3.1-pro-preview",
            "nanogpt/moonshotai/kimi-k2.7-code",
            "nanogpt/deepseek-ai/DeepSeek-R1-0528",
            "nanogpt/z-ai/glm-5.1",
            "nanogpt/nvidia/nemotron-3-ultra-550b-a55b",
            "gemini/gemini-3-flash-preview",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "mistral/magistral-medium-latest",
            "mistral/codestral-latest",
            "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 20000,
        },
    },
    "fleet-fast-workers": {
        "context_length": 131072,
        "models": [
            "groq/qwen/qwen3.8-27b",
            "nanogpt/z-ai/glm-5.3-flash",
            "nanogpt/minimax/minimax-m3.1-flash",
            "groq/openai/gpt-oss-120b",
            "nanogpt/openai/gpt-oss-120b",
            "openrouter/openrouter/free",
            "cf/@cf/zai-org/glm-4.7-flash",
            "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "cerebras/gpt-oss-120b",
            "ghm/openai/gpt-4o-mini",
            "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
            MAGNITUDE_SANJI_LFM25_8B,
            MAGNITUDE_SANJI_QWEN35_2B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 12000,
        },
    },
    "magnitude-qwen4-35b": {
        "models": [
            MAGNITUDE_LUFFY_QWEN4_35B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 120000,
        },
    },
    "magnitude-lfm25-8b": {
        "models": [
            MAGNITUDE_SANJI_LFM25_8B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 45000,
        },
    },
    "magnitude-qwen35-2b": {
        "models": [
            MAGNITUDE_SANJI_QWEN35_2B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 30000,
        },
    },
    "fleet-local-moe": {
        "models": [
            MAGNITUDE_SANJI_LFM25_8B,
            MAGNITUDE_LUFFY_QWEN4_35B,
            MAGNITUDE_SANJI_QWEN35_2B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 60000,
        },
    },
    "fleet-local-uncensored": {
        "context_length": 32768,
        "models": [
            MAGNITUDE_SANJI_LFM25_8B,
            "llamacpp/huihui_ai/qwen2.5-abliterate:7b",
            "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
            "llamacpp/mannix/llama3.1-8b-abliterated:latest",
            MAGNITUDE_SANJI_QWEN35_2B,
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 45000,
        },
    },
}

# Legacy combos converged with NanoGPT subscription + live free-tier model IDs
FREE_ADDITIONS = {
    "Coding": [
        "nanogpt/moonshotai/kimi-k2.7-code",
        "nanogpt/mistralai/devstral-2-123b-instruct-2512",
        "nanogpt/z-ai/glm-5.3-flash",
        "cf/@cf/zai-org/glm-4.7-flash",
        "openrouter/openrouter/free",
        "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
        "groq/openai/gpt-oss-120b",
        "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
    ],
    "Research": [
        "nanogpt/deepseek-ai/DeepSeek-R1-0528",
        "nanogpt/nvidia/nemotron-3-ultra-550b-a55b",
        "nanogpt/moonshotai/kimi-k2.6",
        "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
        "openrouter/openrouter/free",
    ],
    "Free": [
        "nanogpt/z-ai/glm-5.3-flash",
        "nanogpt/openai/gpt-oss-120b",
        "cf/@cf/zai-org/glm-4.7-flash",
        "openrouter/openrouter/free",
        "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
        "groq/openai/gpt-oss-120b",
        "llamacpp/huihui_ai/qwen3.5-abliterated:4b",
    ],
    "Judge": [
        "gemini/gemini-3.1-pro-preview",
        "nanogpt/deepseek-ai/DeepSeek-R1-0528",
        "nanogpt/nvidia/nemotron-3-ultra-550b-a55b",
        "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
    ],
    "Penny-Pincher": [
        "nanogpt/z-ai/glm-5.3-flash",
        "groq/openai/gpt-oss-120b",
        "cf/@cf/zai-org/glm-4.7-flash",
    ],
    "DailyDrive": [
        "nanogpt/z-ai/glm-5.3-flash",
        "nanogpt/moonshotai/kimi-k2.6",
        "nanogpt/minimax/minimax-m4",
        "groq/openai/gpt-oss-120b",
        "openrouter/openrouter/free",
    ],
    "deepseek-swarm": [
        "nanogpt/deepseek/deepseek-v4.1-flash-1017-uncensored",
        "nanogpt/deepseek-chat",
        "chutes/dealignai/DeepSeek-V4.1-Flash-1017-UNCENSORED-TEE",
        "openrouter/openrouter/free",
    ],
}


def read_env(path: str) -> dict:
    out = {}
    if not path or not os.path.exists(path):
        return out
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def ensure_api_key(con: sqlite3.Connection, key_file: str, machine_id_file: str, dry_run: bool) -> int:
    if not key_file or not os.path.exists(key_file):
        return 0
    with open(key_file, "r", encoding="utf-8") as fh:
        api_key = fh.read().strip()
    if not api_key:
        return 0
    has_table = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='apiKeys'"
    ).fetchone()
    if not has_table:
        return 0
    row = con.execute("SELECT id, isActive FROM apiKeys WHERE key = ?", (api_key,)).fetchone()
    if row:
        if row[1] == 1:
            return 0
        if not dry_run:
            con.execute("UPDATE apiKeys SET isActive = 1 WHERE id = ?", (row[0],))
        return 1

    machine_id = "nfp-host"
    if machine_id_file and os.path.exists(machine_id_file):
        with open(machine_id_file, "r", encoding="utf-8") as fh:
            mid = fh.read().strip()
            if mid:
                machine_id = mid
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if not dry_run:
        con.execute(
            "INSERT INTO apiKeys(id, key, name, machineId, allowedModels, isActive, createdAt) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (str(uuid.uuid4()), api_key, "NFP SOPS Key", machine_id, None, now),
        )
    return 1


def _is_stale_lock(data: dict, now_dt: datetime.datetime, max_age_s: int = 3600) -> bool:
    if data.get("errorCode") not in (400, 429):
        return False
    raw = data.get("lastErrorAt")
    if not raw or not isinstance(raw, str):
        return False
    try:
        ts = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=datetime.timezone.utc)
    return (now_dt - ts).total_seconds() >= max_age_s


def ensure_nodes_and_connections(
    con: sqlite3.Connection,
    env: dict,
    llama_url: str,
    dry_run: bool,
    magnitude_url: str = "",
    sanji_magnitude_url: str = "",
) -> tuple[int, dict]:
    changed = 0
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    node_specs = [
        ("Chutes", "chutes", "https://llm.chutes.ai/v1"),
        ("GitHubModels", "ghm", "https://models.github.ai/inference"),
        ("LocalLlama", "llamacpp", llama_url),
        ("NanoGPT", "nanogpt", "https://nano-gpt.com/api/subscription/v1"),
    ]
    if magnitude_url:
        node_specs.append(("LocalMagnitude", "magnitude", magnitude_url))
    if sanji_magnitude_url:
        node_specs.append(("SanjiMagnitude", "magnitude-sanji", sanji_magnitude_url))
    rows = con.execute("SELECT id, name, data FROM providerNodes").fetchall()
    node_ids = {}
    for name, prefix, base_url in node_specs:
        found = None
        for nid, nname, ndata in rows:
            d = json.loads(ndata or "{}")
            if d.get("prefix") == prefix or nname == name:
                found = (nid, d)
                break
        if found:
            nid, d = found
            node_ids[prefix] = nid
            if d.get("baseUrl") != base_url:
                d["baseUrl"] = base_url
                d["prefix"] = prefix
                d.setdefault("apiType", "chat")
                if not dry_run:
                    con.execute("UPDATE providerNodes SET data = ?, updatedAt = ? WHERE id = ?", (json.dumps(d), now, nid))
                changed += 1
        else:
            nid = f"openai-compatible-chat-{uuid.uuid4()}"
            node_ids[prefix] = nid
            d = {"prefix": prefix, "apiType": "chat", "baseUrl": base_url}
            if not dry_run:
                con.execute(
                    "INSERT INTO providerNodes(id, type, name, data, createdAt, updatedAt) VALUES (?, 'openai-compatible', ?, ?, ?, ?)",
                    (nid, name, json.dumps(d), now, now),
                )
            changed += 1

    conn_specs = [
        (node_ids["chutes"], "WE77", env.get("CHUTES_API_KEY_WE77", ""), 1),
        (node_ids["chutes"], "LL", env.get("CHUTES_API_KEY_LL", ""), 2),
        (node_ids["ghm"], "T0PSH31F", env.get("GITHUB_MODELS_API", ""), 1),
        (node_ids["llamacpp"], "luffy-local", "local-no-key-needed", 1),
        ("mistral", "LL", env.get("MISTRAL_API_KEY_2", ""), 2),
        ("cerebras", "LL", env.get("CEREBRAS_API_KEY_LL", ""), 2),
        ("groq", "LL", env.get("GROQ_API_KEY_LL", ""), 1),
        ("nvidia", "LL", env.get("NVIDIA_API_KEY_LL", ""), 1),
    ]
    if "magnitude" in node_ids:
        conn_specs.append((node_ids["magnitude"], "luffy-local", "local-no-key-needed", 2))
    if "magnitude-sanji" in node_ids:
        conn_specs.append((node_ids["magnitude-sanji"], "sanji-local", "local-no-key-needed", 2))
    existing_conns = con.execute("SELECT id, provider, name, data FROM providerConnections").fetchall()
    # Sync providerSpecificData.baseUrl on existing connections for custom nodes (e.g. NanoGPT subscription URL)
    url_by_node_id = {node_ids[p]: u for _, p, u in node_specs if p in node_ids}
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    for cid, cprov, cname, cdata in existing_conns:
        expected_url = url_by_node_id.get(cprov)
        if not expected_url:
            continue
        d = json.loads(cdata or "{}")
        dirty = False
        psd = d.setdefault("providerSpecificData", {})
        if psd.get("baseUrl") != expected_url:
            psd["baseUrl"] = expected_url
            dirty = True
        if d.get("testStatus") == "unavailable" and (dirty or _is_stale_lock(d, now_dt)):
            d["testStatus"] = "active"
            d.pop("backoffLevel", None)
            d.pop("errorCode", None)
            for k in [k for k in d if k.startswith("modelLock_")]:
                d.pop(k, None)
            dirty = True
        if dirty:
            if not dry_run:
                con.execute(
                    "UPDATE providerConnections SET data = ?, isActive = 1, updatedAt = ? WHERE id = ?",
                    (json.dumps(d), now, cid),
                )
            changed += 1
    for provider_id, cname, api_key, prio in conn_specs:
        if not api_key:
            continue
        match = next((r for r in existing_conns if r[1] == provider_id and r[2] == cname), None)
        if match:
            d = json.loads(match[3] or "{}")
            if d.get("apiKey") != api_key:
                d["apiKey"] = api_key
                if not dry_run:
                    con.execute("UPDATE providerConnections SET data = ?, isActive = 1, updatedAt = ? WHERE id = ?", (json.dumps(d), now, match[0]))
                changed += 1
        else:
            psd = {"connectionProxyEnabled": False, "connectionProxyUrl": "", "connectionNoProxy": ""}
            if provider_id in url_by_node_id:
                psd["baseUrl"] = url_by_node_id[provider_id]
            d = {"apiKey": api_key, "testStatus": "active", "providerSpecificData": psd}
            if not dry_run:
                con.execute(
                    "INSERT INTO providerConnections(id, provider, authType, name, email, priority, isActive, data, createdAt, updatedAt) "
                    "VALUES (?, ?, 'apikey', ?, NULL, ?, 1, ?, ?, ?)",
                    (str(uuid.uuid4()), provider_id, cname, prio, json.dumps(d), now, now),
                )
            changed += 1
    return changed, node_ids


def ensure_settings(con: sqlite3.Connection, node_ids: dict, dry_run: bool) -> int:
    row = con.execute("SELECT id, data FROM settings LIMIT 1").fetchone()
    if not row:
        return 0
    data = json.loads(row[1] or "{}")
    ps = dict(data.get("providerStrategies") or {})
    for p in ["gemini", "groq", "cerebras", "mistral", "nvidia", "cloudflare-ai", node_ids.get("chutes"), node_ids.get("ghm")]:
        if p:
            ps[p] = {"fallbackStrategy": "round-robin", "stickyRoundRobinLimit": 1}
    data["providerStrategies"] = ps
    data["rtkEnabled"] = True
    data["fallbackStrategy"] = "round-robin"
    data["comboStrategy"] = "fallback"
    data["comboStickyRoundRobinLimit"] = 1
    data["stickyRoundRobinLimit"] = 1
    data["circuitBreaker"] = {
        "enabled": True,
        "failureThreshold": 3,
        "windowMs": 60000,
        "cooldownMs": 30000,
        "halfOpenMaxCalls": 1,
    }
    if not dry_run:
        con.execute("UPDATE settings SET data = ? WHERE id = ?", (json.dumps(data), row[0]))
    return 1


def resolve_combo_models(models: list, node_ids: dict) -> list:
    out = []
    for m in models:
        prefix, sep, rest = m.partition("/")
        if sep and prefix in node_ids and node_ids[prefix]:
            out.append(f"{node_ids[prefix]}/{rest}")
        else:
            out.append(m)
    return out


def converge_fleet_combos(con: sqlite3.Connection, node_ids: dict, dry_run: bool) -> int:
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    cols = {r[1] for r in con.execute("PRAGMA table_info(combos)").fetchall()}
    has_ctx = "context_length" in cols
    existing = {r[1]: r[0] for r in con.execute("SELECT id, name FROM combos").fetchall()}
    changed = 0
    for name, spec in FLEET_COMBOS.items():
        resolved_models = resolve_combo_models(spec["models"], node_ids)
        ctx_len = spec.get("context_length", 131072)
        if name in existing:
            if not dry_run:
                if has_ctx:
                    con.execute(
                        "UPDATE combos SET kind = 'llm', models = ?, strategyConfig = ?, context_length = ?, revision = revision + 1, updatedAt = ? WHERE id = ?",
                        (json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), ctx_len, now, existing[name]),
                    )
                else:
                    con.execute(
                        "UPDATE combos SET kind = 'llm', models = ?, strategyConfig = ?, revision = revision + 1, updatedAt = ? WHERE id = ?",
                        (json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), now, existing[name]),
                    )
        else:
            if not dry_run:
                if has_ctx:
                    con.execute(
                        "INSERT INTO combos(id, name, kind, models, strategyConfig, context_length, revision, createdAt, updatedAt) "
                        "VALUES (?, ?, 'llm', ?, ?, ?, 1, ?, ?)",
                        (str(uuid.uuid4()), name, json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), ctx_len, now, now),
                    )
                else:
                    con.execute(
                        "INSERT INTO combos(id, name, kind, models, strategyConfig, revision, createdAt, updatedAt) "
                        "VALUES (?, ?, 'llm', ?, ?, 1, ?, ?)",
                        (str(uuid.uuid4()), name, json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), now, now),
                    )
        changed += 1
    return changed


def seed_missing_combos(con: sqlite3.Connection, node_ids: dict, dry_run: bool) -> int:
    existing = {r[1]: r[0] for r in con.execute("SELECT id, name FROM combos").fetchall()}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    converged = 0
    for name, models in FREE_ADDITIONS.items():
        resolved_models = resolve_combo_models(models, node_ids)
        if name in existing:
            if not dry_run:
                con.execute(
                    "UPDATE combos SET models = ?, revision = revision + 1, updatedAt = ? WHERE id = ?",
                    (json.dumps(resolved_models), now, existing[name]),
                )
        else:
            if not dry_run:
                con.execute(
                    "INSERT INTO combos(id, name, kind, models, strategyConfig, revision, createdAt, updatedAt) "
                    "VALUES (?, ?, 'simple', ?, '{}', 1, ?, ?)",
                    (str(uuid.uuid4()), name, json.dumps(resolved_models), now, now),
                )
        converged += 1
    return converged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--api-key-file", default="")
    ap.add_argument("--machine-id-file", default="")
    ap.add_argument("--env-file", default="")
    ap.add_argument("--llama-url", default="http://host.containers.internal:8091/v1")
    ap.add_argument("--magnitude-url", default="")
    ap.add_argument("--sanji-magnitude-url", default="")
    ap.add_argument("--seed-missing-combos", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print(f"db not found at {args.db}; nothing to do")
        return 0

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"{args.db}.bak-{stamp}"
    if not args.dry_run:
        shutil.copy2(args.db, backup)
        print(f"backup: {backup}")

    env = read_env(args.env_file)
    con = sqlite3.connect(args.db)
    changed = ensure_api_key(con, args.api_key_file, args.machine_id_file, args.dry_run)
    c_nodes, node_ids = ensure_nodes_and_connections(
        con, env, args.llama_url, args.dry_run, args.magnitude_url, args.sanji_magnitude_url
    )
    changed += c_nodes
    changed += ensure_settings(con, node_ids, args.dry_run)
    changed += converge_fleet_combos(con, node_ids, args.dry_run)
    if args.seed_missing_combos:
        changed += seed_missing_combos(con, node_ids, args.dry_run)

    if not args.dry_run:
        con.commit()
    con.close()
    print(f"extreme-router converged (changes={changed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
