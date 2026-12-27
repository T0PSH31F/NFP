# Tier 78 — Pluggable LLM Gateway & Inline Circuit Breakers (`78-llm-routers`)

## Tier Purpose

The `78-llm-routers` tier provides a single backend-agnostic OpenAI `/v1` entry point (`luffy:4005`, `tailscale0` + loopback) enforcing synchronous deterministic circuit breakers outside LLM control before forwarding to the configured gateway backend (`extremerouter` in NFP; pure MIT `litellm` preserved for Repo 2).

## Module Registry

| Module | Description | Option Path | Default Port(s) | Status |
| :--- | :--- | :--- | :--- | :--- |
| `guardrails.nix` + `guardrails.py` + `damage_control.py` | Synchronous Inline Circuit Breakers (`/v1/*` proxy: 3-retry semantic loop halt, `$3/$15` caps, `2.5x/5x` velocity, Global Pause, per-session Read-Only Kill Switch, fixed Memo-backed `damage_control.py`, OTel GenAI spans) | `layers.layer-78.llm-routers.guardrails` | `4005` | **Active (`luffy`)** |
| `gateway.nix` + `endpoints.nix` | Pluggable backend toggle (`extremerouter` \| `litellm` \| `direct`) and canonical `endpoints.llmGateway` resolver | `layers.layer-78.llm-routers.gateway` | `4005` | **Active (`luffy`, `sanji`)** |
| `extreme-router.nix` + `extreme-router-api-sync.py` | Hardened ExtremeRouter bound strictly to `127.0.0.1:20128` (`ExecStartPre` SQLite backups, declarative API sync, 70/20/10 `tier-fast`/`tier-ops`/`tier-frontier` + `sanji:11434` Ollama CUDA, OTel `:4318` Basic auth, prompt injectors disabled) | `layers.layer-78.llm-routers.extreme-router` | `20128` | **Active (`luffy`)** |
| `litellm.nix` | Pure MIT LiteLLM OSS gateway backed by host Postgres (preserved buildable & evaluated for Repo 2 `../agent-os-flake`) | `layers.layer-78.llm-routers.litellm` | `4000` | Preserved (`enable = false` on NFP) |
| `router-secrets.nix` | SOPS-encrypted provider API keys (tmpfs `/run/secrets` only) | `layers.layer-78.llm-routers.router-secrets` | None | **Active (`luffy`)** |
| `omniroute.nix`, `jev.nix` | Legacy duplicate router & `:20127` chat proxy (kept on disk, zero deletions) | `services.ai-services.omniroute`, `layers.layer-78.llm-routers.jev` | `20128`, `20127` | Disabled (`enable = false`) |
