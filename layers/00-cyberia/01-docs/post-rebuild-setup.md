# Post-Rebuild Setup & Health Verification Guide

> Active Fleet Hosts: `sanji` (`100.64.0.6`, Dell Precision 7680 mobile workstation), `luffy` (`100.64.0.3`, X299 homelab / AI router / PKB hub), and `chopper` (`100.64.0.2`, Pixel 10 Pro XL mobile node).  
> Retired hosts: `z0r0` (2026-12-11, hardware merged into `luffy`), `nami` (2026-10-14).

---

## 1. ExtremeRouter & OmniRoute Verification (`luffy`)

ExtremeRouter (`:20128`) and OmniRoute (`:20129`) run on `luffy` and serve the Tailnet.

```bash
# Check ExtremeRouter models via Tailnet
curl -sf http://luffy.nfp.nix:20128/v1/models | jq '.data | length'

# Check OmniRoute health on luffy
curl -sf http://luffy.nfp.nix:20129/api/health
```

---

## 2. Jev System-1 Pre-Flight Proxy & Email Triage (`sanji` / `luffy`)

```bash
# Local Jev System-1 proxy (:20127)
curl -sf http://127.0.0.1:20127/health

# Jev classifier engine (:20130)
curl -sf http://127.0.0.1:20130/health
```

---

## 3. Hermes Agent & Pi Durable Daemon Verification (`sanji` / `luffy`)

Hermes operates from `layers/70-agents/71-harness/hermes/hermes.nix`, with `pi-durable-daemon` (`:8089`).

```bash
# Check service status
systemctl status hermes-agent hermes-dashboard pi-durable-daemon

# Check Hermes dashboard API
curl -sf http://127.0.0.1:9119/api/health

# Check Pi durable A2A health
curl -sf http://127.0.0.1:8089/healthz
```

---

## 4. Dictation (`voxtype-onnx` + Parakeet TDT v3) Verification (`sanji`)

```bash
systemctl --user status voxtype
voxtype info engines
```

---

## 5. Brain Service PKB Verification (`luffy`)

Brain Service RAG & PKB engine operates from `layers/70-agents/73-memory/brain-service.nix` on `luffy`.

```bash
curl -sf http://luffy.nfp.nix:8010/healthz
```

---

## 6. Multi-Machine Fleet Validation

```bash
./layers/00-cyberia/06-scripts/validate-services-and-homepage.sh --ci
./layers/00-cyberia/06-scripts/validate-tailnet-mesh.sh
```

---

## 7. Quick Reference Port Table

| Service | Host | Port | Endpoint URL |
|---------|------|------|--------------|
| ExtremeRouter | `luffy` | 20128 | `http://luffy.nfp.nix:20128` |
| OmniRoute | `luffy` | 20129 | `http://luffy.nfp.nix:20129` |
| Jev Pre-Flight Proxy | `sanji` / `luffy` | 20127 | `http://127.0.0.1:20127` |
| Jev Engine | `sanji` / `luffy` | 20130 | `http://127.0.0.1:20130` |
| Pi Durable Daemon | `sanji` / `luffy` | 8089 | `http://127.0.0.1:8089` |
| Hermes Gateway / Dashboard | `sanji` / `luffy` | 8085 / 9119 | `http://127.0.0.1:9119` |
| Jarvis PWA Command Center | `sanji` | 8096 | `http://sanji.nfp.nix:8096` |
| Brain Service PKB | `luffy` | 8010 | `http://luffy.nfp.nix:8010` |
| Langfuse | `luffy` | 3005 | `http://luffy.nfp.nix:3005` |
| Ollama LLM | `sanji` / `luffy` | 11434 | `http://127.0.0.1:11434` |
| Paperclip / AionUI / Mission Control | `luffy` | 3101 / 3006 / 3099 | `http://luffy.nfp.nix:3101` |
| Polyfloor API | `luffy` | 7777 | `http://luffy.nfp.nix:7777` |
| Grafana / VictoriaMetrics | `luffy` | 3008 / 8428 | `http://luffy.nfp.nix:3008` |
| Headscale Control | `luffy` | 8086 | `http://luffy.nfp.nix:8086` |
