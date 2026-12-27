# Tier 74 — AI Infrastructure & Sandboxing (`74-ai-infra`)

## Tier Purpose

The `74-ai-infra` tier owns local GPU inference (`pkgs.ollama-cuda` on `sanji`) and Brain-vs-Hands execution isolation: Host-Side Credential Injection Proxy (`:8115`), hardened `bwrap`/Podman sandboxes, and the opt-in `luffy` `microvm.nix` profile.

## Module Registry

| Module | Description | Option Path | Default Port(s) | Status |
| :--- | :--- | :--- | :--- | :--- |
| `ollama.nix` | Local GPU inference & embeddings (`pkgs.ollama-cuda` on `sanji` RTX 1000 Ada, `nfp.services.ollama.host = "sanji"`) | `services.ai-services.ollama` | `11434` | **Active (`sanji`)** |
| `credential-proxy.nix` | Host-Side Credential Injection Proxy (`__CRED_*__` placeholder swap on allowlisted HTTPS hosts, HTTP 403 default-deny egress) | `layers.layer-74.ai-infra.credential-proxy` | `8115` | **Active (`luffy`, `sanji`)** |
| `agent-sandbox.nix` | Hardened `bwrap` (Landlock/seccomp-ready) + rootless Podman execution sandbox + opt-in `luffy` `microvm.nix` scaffold | `layers.layer-74.ai-infra.agent-sandbox` | None | **Active** |
| `magnitude.nix` | Legacy local VRAM runtime (disabled to protect `sanji` 6 GB RTX 1000 Ada VRAM) | `services.magnitude-inference` | `11436` | Disabled (`enable = false`) |
| `llama-cpp.nix`, `llama-swap.nix`, `localai.nix` | Optional / legacy inference servers kept on disk (zero deletions) | `services.*` | `8101`, `8102` | Disabled (`enable = false`) |
