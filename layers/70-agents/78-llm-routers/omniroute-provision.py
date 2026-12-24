#!/usr/bin/env python3
"""Idempotently provision OmniRoute provider nodes, keys, settings, and fleet failover combos.

Runs from omniroute.service after `omniroute-ctl up` on luffy (:20129) or sanji (:20128).
Priority 1: luffy ExtremeRouter over Tailscale (`xr/fleet-*`).
Priority 2: direct SOPS API keys + local Ollama CUDA (sanji) / llama-server.
"""

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request

DIRECT_PROVIDERS = [
    ("chutes", "CHUTES_API_KEY_WE77", "Chutes WE77", 5),
    ("chutes", "CHUTES_API_KEY_LL", "Chutes LL", 6),
    ("groq", "GROQ_API_KEY", "Groq WE77", 5),
    ("groq", "GROQ_API_KEY_LL", "Groq LL", 6),
    ("cerebras", "CEREBRAS_API_KEY", "Cerebras WE77", 5),
    ("cerebras", "CEREBRAS_API_KEY_LL", "Cerebras LL", 6),
    ("mistral", "MISTRAL_API_KEY", "Mistral #1", 5),
    ("mistral", "MISTRAL_API_KEY_2", "Mistral #2", 6),
    ("nvidia", "NVIDIA_API_KEY", "Nvidia #1", 5),
    ("nvidia", "NVIDIA_API_KEY_LL", "Nvidia LL", 6),
    ("nous-research", "NOUS_API_KEY", "Nous", 5),
    ("openrouter", "OPENROUTER_API_KEY", "OpenRouter", 5),
    ("anthropic", "ANTHROPIC_API_KEY", "Anthropic", 5),
    ("gemini", "GEMINI_API_KEY", "Gemini WE77", 5),
    ("gemini", "GEMINI_API_KEY_LL", "Gemini LL", 6),
]


def read_env(path):
    out = {}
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


class Api:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _req(self, method, path, payload=None, timeout=20):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
                obj = json.loads(body) if body.strip() else {}
                return r.status, (obj if isinstance(obj, dict) else {"data": obj})
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(body) if body.strip() else {}
            except ValueError:
                parsed = {"raw": body[:200]}
            return e.code, (parsed if isinstance(parsed, dict) else {"data": parsed})
        except Exception as e:
            return 0, {"error": str(e)}

    def get(self, p): return self._req("GET", p)
    def post(self, p, payload): return self._req("POST", p, payload)
    def put(self, p, payload): return self._req("PUT", p, payload)
    def patch(self, p, payload): return self._req("PATCH", p, payload)


def wait_health(api, attempts=40):
    for _ in range(attempts):
        code, _ = api.get("/api/health")
        if code == 200:
            return True
        time.sleep(2)
    return False


def ensure_node(api, nodes, name, prefix, base_url):
    node = next((n for n in nodes if n.get("prefix") == prefix or n.get("name") == name), None)
    if node is None:
        code, data = api.post("/api/provider-nodes", {
            "name": name,
            "prefix": prefix,
            "apiType": "chat",
            "baseUrl": base_url,
        })
        node = data.get("node") if code in (200, 201) else None
        print(f"provision: node {name} create -> {code}")
    elif node.get("baseUrl") != base_url:
        payload = {"name": name, "prefix": prefix, "apiType": "chat", "baseUrl": base_url}
        code, data = api.put(f"/api/provider-nodes/{node['id']}", payload)
        if code == 405:
            code, data = api.patch(f"/api/provider-nodes/{node['id']}", {"baseUrl": base_url})
        print(f"provision: node {name} update baseUrl ({node.get('baseUrl')} -> {base_url}) -> {code}")
    return node


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:20129")
    ap.add_argument("--admin-password-file", required=True)
    ap.add_argument("--env-file", required=True)
    ap.add_argument("--luffy-url", default="http://100.64.0.3:20128/v1")
    ap.add_argument("--host-name", default="")
    ap.add_argument("--local-ollama-url", default="")
    ap.add_argument("--local-magnitude-url", default="")
    args = ap.parse_args()

    api = Api(args.base)
    if not wait_health(api):
        print("provision: OmniRoute never became healthy; skipping", file=sys.stderr)
        return 0

    try:
        password = open(args.admin_password_file, encoding="utf-8").read().strip()
    except OSError as e:
        print(f"provision: cannot read admin password: {e}", file=sys.stderr)
        return 0
    if not password:
        return 0

    code, _ = api.post("/api/auth/login", {"password": password})
    if code != 200:
        print(f"provision: login failed ({code})", file=sys.stderr)
        return 0

    env = read_env(args.env_file)
    upstream_key = env.get("EXTREMEROUTER_API_KEY", "")

    # 1. Provider Nodes (Primary luffy ExtremeRouter + Priority 2 direct nodes)
    code, data = api.get("/api/provider-nodes")
    nodes = data.get("nodes", []) if code == 200 else []
    xr_node = ensure_node(api, nodes, "ExtremeRouter", "xr", args.luffy_url)
    ghm_node = ensure_node(api, nodes, "GitHubModels", "ghm", "https://models.github.ai/inference")
    ollama_node = (
        ensure_node(api, nodes, "LocalOllama", "local-ollama", args.local_ollama_url)
        if args.local_ollama_url
        else None
    )
    magnitude_node = (
        ensure_node(api, nodes, "LocalMagnitude", "local-magnitude", args.local_magnitude_url)
        if args.local_magnitude_url
        else None
    )

    # 2. Connections
    code, data = api.get("/api/providers")
    conns = data.get("connections", []) if code == 200 else []
    have_pairs = {(c.get("provider"), c.get("name")) for c in conns if c.get("isActive")}

    def ensure_conn(provider, api_key, name, priority):
        if not provider or not api_key or (provider, name) in have_pairs:
            return
        code, _ = api.post("/api/providers", {
            "provider": provider,
            "name": name,
            "authType": "apikey",
            "apiKey": api_key,
            "isActive": True,
            "priority": priority,
        })
        if code in (200, 201):
            c2, d2 = api.get("/api/providers")
            for c in d2.get("connections", []):
                if c.get("provider") == provider and c.get("name") == name and not c.get("isActive"):
                    api.patch(f"/api/providers/{c['id']}", {"isActive": True})
            print(f"provision: connection {provider}/{name} -> {code}")

    if xr_node:
        ensure_conn(xr_node["id"], upstream_key, "ExtremeRouter", 1)
    if ghm_node:
        ensure_conn(ghm_node["id"], env.get("GITHUB_MODELS_API", ""), "GitHubModels", 5)
    if ollama_node:
        ensure_conn(ollama_node["id"], "ollama", "LocalOllama", 10)
    if magnitude_node:
        ensure_conn(magnitude_node["id"], "magnitude", "LocalMagnitude", 11)
    for pid, var, cname, prio in DIRECT_PROVIDERS:
        ensure_conn(pid, env.get(var, ""), cname, prio)

    # 3. Resilience & Round-Robin Settings
    api.patch("/api/settings", {
        "requestRetry": 1,
        "maxRetryIntervalSec": 12,
        "comboStrategy": "fallback",
        "comboStickyRoundRobinLimit": 1,
        "stickyRoundRobinLimit": 1,
    })

    # 4. Combos (Priority 1: luffy xr/* -> Priority 2: direct keys + local Magnitude / Ollama)
    mag_qwen4_35b_id = (
        "hf:huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/"
        "unsloth/UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf"
    )
    mag_lfm25_8b_id = (
        "hf:mradermacher/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3-i1-GGUF/"
        "LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3.i1-Q4_K_M.gguf"
    )
    mag_qwen35_2b_id = (
        "hf:mradermacher/Qwen3.5-2B-MoE-A1.3B-abliterated-i1-GGUF/"
        "Qwen3.5-2B-MoE-A1.3B-abliterated.i1-Q6_K.gguf"
    )
    is_sanji = args.host_name == "sanji"
    is_luffy = args.host_name == "luffy"

    local_uncensored = []
    local_fast = []
    if magnitude_node:
        if is_sanji:
            local_uncensored.append(f"local-magnitude/{mag_lfm25_8b_id}")
            local_fast.extend([f"local-magnitude/{mag_lfm25_8b_id}", f"local-magnitude/{mag_qwen35_2b_id}"])
        elif is_luffy:
            local_uncensored.append(f"local-magnitude/{mag_qwen4_35b_id}")
    if ollama_node:
        local_uncensored.extend(["local-ollama/huihui_ai/qwen3.5-abliterated:4b", "local-ollama/huihui_ai/qwen2.5-abliterate:7b"])
        local_fast.append("local-ollama/qwen3:4b")

    qwen4_legs = ([f"local-magnitude/{mag_qwen4_35b_id}"] if (magnitude_node and is_luffy) else []) + ["xr/magnitude-qwen4-35b"]
    lfm25_legs = ([f"local-magnitude/{mag_lfm25_8b_id}"] if (magnitude_node and is_sanji) else []) + ["xr/magnitude-lfm25-8b"]
    qwen35_legs = ([f"local-magnitude/{mag_qwen35_2b_id}"] if (magnitude_node and is_sanji) else []) + ["xr/magnitude-qwen35-2b"]

    desired_combos = {
        "fleet-uncensored": [
            "xr/fleet-uncensored",
            "chutes/dealignai/GLM-5.3-Flash-UNCENSORED-TEE",
            "chutes/dealignai/DeepSeek-V4.1-Flash-1017-UNCENSORED-TEE",
            "openrouter/openrouter/free",
            "nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b",
            *local_uncensored,
        ],
        "fleet-architect": [
            "xr/fleet-architect",
            "gemini/gemini-3-flash-preview",
            "gemini/gemini-3.1-pro-preview",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "mistral/magistral-medium-latest",
            "mistral/magistral-small-latest",
        ],
        "fleet-fast-workers": [
            "xr/fleet-fast-workers",
            "groq/openai/gpt-oss-120b",
            "groq/qwen/qwen3.8-27b",
            "cerebras/gpt-oss-120b",
            "ghm/openai/gpt-4o-mini",
            *local_fast,
        ],
        "Failover": [
            "xr/fleet-fast-workers",
            "groq/openai/gpt-oss-120b",
            "gemini/gemini-3-flash-preview",
            "openrouter/openrouter/free",
            *local_fast,
        ],
        "magnitude-qwen4-35b": qwen4_legs,
        "magnitude-lfm25-8b": lfm25_legs,
        "magnitude-qwen35-2b": qwen35_legs,
        "fleet-local-moe": [
            *lfm25_legs[:1],
            *qwen4_legs[:1],
            *qwen35_legs[:1],
            "xr/fleet-local-moe",
        ],
    }

    code, data = api.get("/api/combos")
    combos = data.get("combos", []) if code == 200 else []
    for cname, models in desired_combos.items():
        ex = next((c for c in combos if c.get("name") == cname), None)
        payload = {
            "name": cname,
            "models": models,
            "strategyConfig": {
                "fallbackStrategy": "fallback",
                "thinking": {"type": "off"},
                "workerCount": 1,
                "enableTelemetry": True,
            },
        }
        if ex:
            code, _ = api.patch(f"/api/combos/{ex['id']}", payload)
            print(f"provision: combo {cname} update -> {code}")
        else:
            code, _ = api.post("/api/combos", payload)
            print(f"provision: combo {cname} create -> {code}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
