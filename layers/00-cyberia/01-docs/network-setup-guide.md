# Network Setup & Topology Guide — NFP Fleet

## Architecture Overview

```
                               ┌─────────────────────────────────────────┐
                               │   nami (nami) — Cloud Control Plane    │
                               │   Public IP: 47.254.90.69               │
                               │                                         │
                               │   • Headscale Control Plane (:8086)     │
                               │   • Caddy SSL Proxy (:80, :443)         │
                               │   • Tailscale Client                    │
                               │   • OmniRoute / Kong Gateway (:8090)    │
                               │   • Hermes / Mission Control            │
                               └────────────────────┬────────────────────┘
                                                    │
                                  Tailnet Mesh (100.64.0.0/10)
                                  MagicDNS Domain: nfp.nix
                                                    │
              ┌─────────────────────────────────────┴─────────────────────────────────────┐
              │                                                                           │
┌─────────────┴──────────────────────────┐                               ┌────────────────┴──────────────────────────┐
│  sanji — Workstation / Local Inference │                               │  luffy — Homelab / AI Router & PKB Hub    │
│  Tailnet IP: 100.64.0.6                │                               │  Tailnet IP: 100.64.0.3                   │
│  DNS: sanji.nfp.nix                    │                               │  DNS: luffy.nfp.nix                       │
│                                        │                               │                                           │
│  • Tailscale Client                    │                               │  • Headscale Control + AdGuard DNS        │
│  • Ollama CUDA + Jev (:20127 / :20130) │                               │  • ExtremeRouter (:20128) + Omni (:20129) │
│  • Hermes + Pi (:8089) + Jarvis PWA    │                               │  • Brain Service / Honcho / Harmonia      │
└────────────────────────────────────────┘                               └─────────────────────────────────────────┘
```

## Fleet Overlay Network Specification

- **Authoritative Control Plane: `luffy` (`luffy.nfp.nix`) running Headscale (`https://headscale.lovelain.duckdns.org` public bootstrap, `http://luffy.nfp.nix:8086` Tailnet).**
- **Client Overlay Daemon**: Standard `services.tailscale` clients targeting `--login-server=https://headscale.lovelain.duckdns.org` (bootstrap) then `nfp.nix` MagicDNS.
- **Domain & Addressing**: `*.nfp.nix` Tailnet MagicDNS within `100.64.0.0/10`; `*.lovelain.duckdns.org` public WAN/Caddy/ACME only.
- **Fleet Resolver**: AdGuard Home on `luffy` (`100.64.0.3:53` Tailnet, `192.168.1.54:53` LAN, `127.0.0.1:53` loopback) — WireGuard protects Tailnet transport, DoH/DoT protects upstream (quad9/cloudflare). `luffy` uses `127.0.0.1` + bootstrap `9.9.9.9` to avoid self-loop; others `--accept-dns=true`.
- **Polyfloor**: Tailnet-only `luffy.nfp.nix:7777` (bind `0.0.0.0`, Headscale ACL `tag:control-plane` + firewall `trustedInterfaces tailscale0`).
- **Decommissioned Overlays**: ZeroTier and Clan WireGuard have been fully decommissioned. Tailscale is the sole inter-node mesh.

## Node Inventory & Tailnet Mapping

| Node Name | Host Alias | Role / Purpose | Tailnet DNS | LAN IP | Open Ports | Tailnet Allowed Flows |
|-----------|------------|----------------|-------------|--------|------------|-----------------------|
| `luffy` | `luffy` | Homelab / Headscale+AdGuard / AI Router / PKB | `luffy.nfp.nix` | `192.168.1.54` | 22 (SSH), 41641 (Tailscale UDP) | Headscale, AdGuard, ExtremeRouter (`:20128`), OmniRoute (`:20129`), Brain Service (`:8010`), Honcho, Polyfloor (`:7777`) |
| `sanji` | `sanji` | Dell Precision 7680 Workstation / Inference | `sanji.nfp.nix` | `192.168.1.68` | 22 (SSH), 41641 (Tailscale UDP) | Tailnet client access; `nfp-jev-classifier` (`127.0.0.1:20127`), `jarvis-pwa` (`:8096`), `ollama` (`127.0.0.1:11434`) |
| `chopper` | `chopper` | Pixel 10 Pro XL Mobile Agent Node | `chopper.nfp.nix` | — | — | Tailnet client + Termux `phone-mcp` bridge |

> *Retired*: `z0r0` (2026-12-11, hardware merged into `luffy`) and `nami` (2026-10-14).

## ExtremeRouter & Scoping Guardrails

- `ExtremeRouter` (`:20128`) and `OmniRoute` (`:20129`) run centrally on `luffy` behind Tailnet firewalling (`tailscale0`).
- `nfp-jev-classifier` runs on `127.0.0.1:20127` on `sanji` and `luffy` as the zero-token pre-flight proxy.

## Emergency Out-of-Band Recovery Procedures

If Tailscale connectivity is lost on any node:

1. **Luffy Recovery**:
   - Access via direct physical LAN SSH: `ssh root@192.168.1.54`
   - Run manual authentication trigger:
     ```bash
     systemctl restart tailscaled
     tailscale up --login-server=https://headscale.lovelain.duckdns.org
     ```

2. **Sanji Recovery**:
   - Access via direct local workstation terminal or LAN SSH (`192.168.1.68`).

## Fleet Post-Rebuild Command Checklist

Run these validation steps after every `clan machines update`:

```bash
# 1. Execute automated tailnet verification suite
./layers/00-cyberia/06-scripts/validate-tailnet-mesh.sh

# 2. Check Headscale node list on luffy (authoritative control plane)
ssh root@luffy.nfp.nix "headscale nodes list"

# 3. Check client daemon status on sanji / luffy
tailscale status
tailscale dns status  # expect suffix nfp.nix, resolver 100.64.0.3 (AdGuard)

# 4. Verify inter-node endpoint reachability (Tailnet via nfp.nix, not lovelain)
curl -sf http://luffy.nfp.nix:8010/healthz    # Luffy Brain Service via Tailnet
curl -sf http://luffy.nfp.nix:7777/healthz    # Luffy Polyfloor via Tailnet
curl -sf http://luffy.nfp.nix:20128/v1/models # Luffy ExtremeRouter via Tailnet
curl -sf http://127.0.0.1:20127/health        # Local Jev Pre-Flight Proxy
# AdGuard verification
dig @100.64.0.3 example.com +short            # via AdGuard Tailnet DoH
dig @100.64.0.3 doubleclick.net +short        # → 0.0.0.0 (blocked)
```