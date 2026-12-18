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

FLEET_COMBOS = {
    "fleet-uncensored": {
        "models": [
            "nanogpt/z-ai/glm-5.3-flash-uncensored",
            "chutes/dealignai/GLM-5.3-Flash-UNCENSORED-TEE",
            "chutes/dealignai/DeepSeek-V4.1-Flash-1017-UNCENSORED-TEE",
            "chutes/orcarouter/Qwen3.8-27B-Uncensored-TEE",
            "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "openrouter/openrouter/free",
            "llamacpp/qwen3-30b-a3b-abliterated",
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
        "models": [
            "gemini/gemini-3.1-pro-preview",
            "gemini/gemini-3-flash-preview",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "openrouter/openrouter/free",
            "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
            "groq/openai/gpt-oss-120b",
            "mistral/magistral-medium-latest",
            "mistral/codestral-latest",
            "llamacpp/qwen3-30b-a3b-abliterated",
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
        "models": [
            "groq/openai/gpt-oss-120b",
            "groq/qwen/qwen3.8-27b",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "cf/@cf/zai-org/glm-4.7-flash",
            "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "openrouter/openrouter/free",
            "cerebras/gpt-oss-120b",
            "cerebras/qwen-3.8-27b",
            "ghm/openai/gpt-4o-mini",
            "llamacpp/qwen3-30b-a3b-abliterated",
        ],
        "strategyConfig": {
            "fallbackStrategy": "fallback",
            "workerCount": 1,
            "enableTelemetry": True,
            "maxRetries": 1,
            "ttftTimeoutMs": 12000,
        },
    },
}

# Legacy combos preserved with live free-tier model IDs
FREE_ADDITIONS = {
    "Coding": [
        "cerebras/gpt-oss-120b",
        "groq/openai/gpt-oss-120b",
        "llamacpp/qwen3-30b-a3b-abliterated",
    ],
    "Research": [
        "groq/qwen/qwen3.8-27b",
        "cerebras/qwen-3.8-27b",
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    ],
    "Free": [
        "groq/openai/gpt-oss-120b",
        "cf/@cf/zai-org/glm-4.7-flash",
        "openrouter/openrouter/free",
        "llamacpp/qwen3-30b-a3b-abliterated",
    ],
    "Judge": [
        "gemini/gemini-3.1-pro-preview",
        "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
    ],
    "Penny-Pincher": [
        "groq/openai/gpt-oss-120b",
        "cf/@cf/zai-org/glm-4.7-flash",
    ],
    "DailyDrive": [
        "fleet-architect",
        "fleet-fast-workers",
    ],
    "deepseek-swarm": [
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


def ensure_nodes_and_connections(con: sqlite3.Connection, env: dict, llama_url: str, dry_run: bool) -> tuple[int, dict]:
    changed = 0
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    node_specs = [
        ("Chutes", "chutes", "https://llm.chutes.ai/v1"),
        ("GitHubModels", "ghm", "https://models.github.ai/inference"),
        ("LocalLlama", "llamacpp", llama_url),
        ("NanoGPT", "nanogpt", "https://nano-gpt.com/api/v1"),
    ]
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
    existing_conns = con.execute("SELECT id, provider, name, data FROM providerConnections").fetchall()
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
            d = {"apiKey": api_key, "testStatus": "active", "providerSpecificData": {"connectionProxyEnabled": False, "connectionProxyUrl": "", "connectionNoProxy": ""}}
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
    llama_id = node_ids.get("llamacpp", "")
    out = []
    for m in models:
        if m.startswith("llamacpp/") and llama_id:
            out.append(f"{llama_id}/{m.split('/', 1)[1]}")
        else:
            out.append(m)
    return out


def converge_fleet_combos(con: sqlite3.Connection, node_ids: dict, dry_run: bool) -> int:
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    existing = {r[1]: r[0] for r in con.execute("SELECT id, name FROM combos").fetchall()}
    changed = 0
    for name, spec in FLEET_COMBOS.items():
        resolved_models = resolve_combo_models(spec["models"], node_ids)
        if name in existing:
            if not dry_run:
                con.execute(
                    "UPDATE combos SET models = ?, strategyConfig = ?, revision = revision + 1, updatedAt = ? WHERE id = ?",
                    (json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), now, existing[name]),
                )
        else:
            if not dry_run:
                con.execute(
                    "INSERT INTO combos(id, name, kind, models, strategyConfig, revision, createdAt, updatedAt) "
                    "VALUES (?, ?, 'simple', ?, ?, 1, ?, ?)",
                    (str(uuid.uuid4()), name, json.dumps(resolved_models), json.dumps(spec["strategyConfig"]), now, now),
                )
        changed += 1
    return changed


def seed_missing_combos(con: sqlite3.Connection, dry_run: bool) -> int:
    existing_names = {r[0] for r in con.execute("SELECT name FROM combos").fetchall()}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    seeded = 0
    for name, models in FREE_ADDITIONS.items():
        if name in existing_names:
            continue
        if not dry_run:
            con.execute(
                "INSERT INTO combos(id, name, kind, models, strategyConfig, revision, createdAt, updatedAt) "
                "VALUES (?, ?, 'simple', ?, '{}', 1, ?, ?)",
                (str(uuid.uuid4()), name, json.dumps(models), now, now),
            )
        seeded += 1
    return seeded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--api-key-file", default="")
    ap.add_argument("--machine-id-file", default="")
    ap.add_argument("--env-file", default="")
    ap.add_argument("--llama-url", default="http://host.containers.internal:8091/v1")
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
    c_nodes, node_ids = ensure_nodes_and_connections(con, env, args.llama_url, args.dry_run)
    changed += c_nodes
    changed += ensure_settings(con, node_ids, args.dry_run)
    changed += converge_fleet_combos(con, node_ids, args.dry_run)
    if args.seed_missing_combos:
        changed += seed_missing_combos(con, args.dry_run)

    if not args.dry_run:
        con.commit()
    con.close()
    print(f"extreme-router converged (changes={changed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
