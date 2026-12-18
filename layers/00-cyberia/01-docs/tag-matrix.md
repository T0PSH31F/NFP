# Machine × Tag Matrix (`tag-matrix.md`)

## Matrix Table

The table below maps active machines (`luffy`, `sanji`) against the active tags in `clan.nix` / `layers/90-profiles/tags/`. `z0r0` was retired 2026-12-11 (hardware merged into `luffy`; archived at `archive/machines/z0r0`) and `nami` was retired 2026-10-14 (`archive/machines/nami`).

`[X]` indicates the tag is enabled in `clan.nix` or `machines/<host>/default.nix`; `[ ]` indicates it is omitted.

| Tag | `luffy` | `sanji` | Assignment Rationale |
| :--- | :---: | :---: | :--- |
| `agent-orchestrator` | `[ ]` | `[X]` | Enabled on `sanji` for local orchestrator wiring (`hermes`, `pi`, `jarvis-pwa`, `polyfloor` client/gateway). |
| `ai-agent` | `[X]` | `[X]` | Enabled on `luffy` and `sanji` for agent tooling, MCP, and orchestrator wiring. |
| `ai-inference` | `[X]` | `[X]` | Hardware-accelerated local inference (Ollama CUDA on `sanji` RTX 1000 Ada and `luffy`). |
| `ai-router` | `[ ]` | `[X]` | Enabled on `sanji` for local `nfp-jev-classifier` (`:20127`) pre-flight proxy routing to `luffy`. |
| `ai-server` | `[X]` | `[ ]` | Enabled on `luffy` as central AI router & service host (`ExtremeRouter :20128`, `OmniRoute :20129`, `Langfuse :3005`). |
| `cache-server` | `[X]` | `[ ]` | Enabled on `luffy` to host Harmonia Nix binary cache (`:5000`) and `nixos-passthru-cache`. |
| `desktop` | `[X]` | `[X]` | Wayland (`umbriel` / `noctalia`), PipeWire audio, GUI apps, and `voxtype-onnx` dictation. |
| `development` | `[X]` | `[X]` | Enabled on both `luffy` and `sanji` for developer CLI tools, compilers, IDEs, and SDKs. |
| `gaming` | `[ ]` | `[X]` | Enabled on `sanji` (`machines/sanji/default.nix`) for Steam, GameMode, and Lutris. |
| `gpu-compute` | `[X]` | `[X]` | GPU compute workloads (RTX 1000 Ada on `sanji`, Quadro P620 on `luffy`). |
| `homelab` | `[X]` | `[ ]` | Enabled on `luffy` for Authentik, Vaultwarden, Home Assistant, SearXNG, Caddy, Headscale. |
| `intel-13th-gen` | `[ ]` | `[X]` | Enabled on `sanji` (Dell Precision 7680: i7-13850HX, Raptor Lake tuning). |
| `intel-9th-gen` | `[X]` | `[ ]` | Enabled on `luffy` (X299 i9-9980XE host profile). |
| `laptop` | `[ ]` | `[X]` | Enabled on `sanji` for portable power profiles and battery management. |
| `media` | `[X]` | `[ ]` | Enabled on `luffy` for media services (Jellyfin, `*arr` stack, Navidrome, Komga, Calibre-Web, Audiobookshelf). |
| `network-router` | `[X]` | `[ ]` | Enabled on `luffy` for Headscale mesh VPN coordination & AdGuard Home DNS. |
| `pkb-node` | `[X]` | `[ ]` | Central PKB (`brain-service :8010`), Honcho, and GNO vector storage on `luffy`. |
| `server` | `[X]` | `[ ]` | Enabled on `luffy` for server hardening and always-on services. |
| `workstation` | `[ ]` | `[X]` | Enabled on `sanji` for primary interactive workstation tooling. |

---

## Key Design Rationale

### Why `sanji` Keeps `16 GiB` RAM Lean
`sanji` runs a `16 GiB` Dell Precision 7680 workstation with `Ollama` occupying up to ~4.8 GiB of the RTX 1000 Ada's 6 GiB VRAM. Heavy PKB databases, LLM routers (`ExtremeRouter`, `OmniRoute`), and orchestrator servers (`Paperclip`, `AionUI`, `Mission Control`, `Polyfloor`) live on `luffy` (62 GiB RAM), while `voxtype-onnx` uses CPU AVX2 (`Parakeet TDT 0.6B v3 int8`) to avoid Intel iGPU UMA contention.

### Decommission History
- **`z0r0`** (retired 2026-12-11): i9-9980XE / 64 GB RAM / 1 TB NVMe merged into upgraded `luffy`; archived at `archive/machines/z0r0` and `archive/vars/per-machine/z0r0`.
- **`nami`** (decommissioned 2026-10-14): Alibaba ECS VPS archived at `archive/machines/nami`.
