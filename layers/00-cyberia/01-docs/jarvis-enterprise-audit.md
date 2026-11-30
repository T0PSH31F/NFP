# Jarvis Enterprise Master Spec — NFP Implementation Outline & System Redundancy Audit

> **Reference Spec**: `/home/t0psh31f/Documents/Notes/jarvis-enterprise-master-spec-and-eval.md` (v2.1.0-ENT)  
> **Audit Policy**: Redundant or unused modules are **listed for human sign-off** before removal or disabling.

---

## 1. Jarvis Enterprise Architecture Outline in NFP

| Phase | Spec Deliverable | NFP Implementation | Status |
| :--- | :--- | :--- | :--- |
| **Phase 1** | `options.jarvis.*`, `jarvis.branding`, `jarvis-agent`, `jarvis-installer`, `bwrap`, customer template | [jarvis-core.nix](file:///home/t0psh31f/Clan/NFP/layers/10-system/11-foundation/jarvis-core.nix), [customers/template/](file:///home/t0psh31f/Clan/NFP/customers/template/configuration.nix) | Implemented |
| **Phase 2** | Gateway Mesh (`:20128` / `:20129`), cascade routing, RTK compression | [extreme-router.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/78-llm-routers/extreme-router.nix), [omniroute.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/78-llm-routers/omniroute.nix) | Active (`z0r0:20128`) |
| **Phase 3** | Jev System-1 (`:20127` / `:20130`), Damage Control, Pi Durable (`:8089`), A2UI 1-Tap Cards (`:8108`) | [jev.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/78-llm-routers/jev.nix), [damage_control.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/78-llm-routers/damage_control.py), [pi-durable-daemon.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/71-harness/pi-durable-daemon.py), [approval-ui.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/approval-ui.py), [nfp-todo-mcp.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/75-mcp/nfp-todo-mcp.py) | Active & Verified |
| **Phase 4** | Automated Evaluation Suite | [scripts/run_evals.py](file:///home/t0psh31f/Clan/NFP/scripts/run_evals.py) | Implemented & Passing (5/5) |
| **Phase 5** | Dual-Track RAG & Anchor Search | [rag-engine.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/73-memory/rag-engine.py) | Implemented & Verified |
| **Phase 6** | Multi-Channel Ingress & Setup Concierge | [scripts/setup_wizard.py](file:///home/t0psh31f/Clan/NFP/scripts/setup_wizard.py), [hermes.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/71-harness/hermes/hermes.nix) | Implemented |
| **Phase 7** | Web PWA Split-Workspace Command Center (`:8096`) | [jarvis-pwa.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/jarvis-pwa.py), [jarvis-pwa.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/jarvis-pwa.nix), [jarvis-contracts.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/jarvis-contracts.nix) | Implemented |
| **Phase 8** | Langfuse OTEL & Business ROI Parser | [langfuse.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/73-memory/langfuse.nix), [scripts/roi_parser.py](file:///home/t0psh31f/Clan/NFP/scripts/roi_parser.py) | Implemented & Verified |
| **Phase 9** | Provisioning, Overseer Deploy & Litestream WAL | [scripts/provision_customer.py](file:///home/t0psh31f/Clan/NFP/scripts/provision_customer.py), [scripts/overseer_deploy.py](file:///home/t0psh31f/Clan/NFP/layers/10-system/11-foundation/jarvis-core.nix) | Implemented |

---

## 2. System Redundancy & Unused-Service Audit (Pending Approval)

### A. LLM Routers (`layers/70-agents/78-llm-routers/`)
| Module | Current State | Finding | Recommended Action |
| :--- | :--- | :--- | :--- |
| `manifest.nix` | `enable = false` in `ai-router.nix` | Superseded by `extreme-router` (`:20128`) & `omniroute` (`:20129`) | **Archive / Remove** |
| `freellmapi.nix` | `enable = false` on `sanji` & `ai-router.nix` | Superseded by `DailyDrive` / `extreme-router` | **Archive / Remove** |
| `freellmpool.nix` | `enable = false` on `sanji` & `ai-router.nix` | Superseded by `extreme-router` | **Archive / Remove** |
| `litellm.nix` | Not enabled in active machine profiles | Redundant proxy alongside `extreme-router` & `omniroute` | **Archive / Remove** |
| `omniroute` on `sanji` | Configured in `machines/sanji/default.nix:124` | Port `:20129` not listening locally on `sanji`; `sanji` routes to `z0r0:20128` | **Audit / Disable on `sanji` if unused** |

### B. Dash / Desk UIs (`layers/70-agents/77-dash-desk-ui/`)
| Module | Current State | Finding | Recommended Action |
| :--- | :--- | :--- | :--- |
| `ollama-ui.nix` | Legacy web UI | Overlaps with `open-webui`, `jarvis-pwa`, and `opencode` | **Disable / Remove if unused** |
| `open-webui.nix` | `mkForce false` on `z0r0` | Disabled on primary AI server | **Keep disabled or prune** |
| `sillytavern.nix` | Optional persona UI | Non-essential unless actively used for RP/character testing | **Confirm keep or disable** |

### C. Memory & PKB (`layers/70-agents/73-memory/`)
| Module | Current State | Finding | Recommended Action |
| :--- | :--- | :--- | :--- |
| `brain-service.nix` + `honcho.nix` + `gno.nix` | Enabled on `luffy` (`pkb-node.nix`) | Active core memory stack | **Keep** |
| `context-forge.nix` | Port `:8000` | Overlaps with `brain-service` (`:20120`) + `rag-engine.py` | **Confirm keep or consolidate into `brain-service`** |

### D. AI Automation Pipelines (`layers/20-services/22-ai/`)
| Module | Current State | Finding | Recommended Action |
| :--- | :--- | :--- | :--- |
| `ad-hook-miner.nix` | `mkEnableOption` | Check if enabled on `luffy`; otherwise dormant | **Confirm keep or disable** |
| `lead-triage-webhook.nix` | `mkEnableOption` | Check if enabled on `luffy`; otherwise dormant | **Confirm keep or disable** |

---

## 3. Verification Commands

```bash
# 1. Automated Evaluation Suite (5/5 checks)
python3 scripts/run_evals.py

# 2. Live Business ROI Report (and optional A2UI card emission)
python3 scripts/roi_parser.py

# 3. Dual-Track RAG & Anchor Search
python3 layers/70-agents/73-memory/rag-engine.py "emit_approval_card" --track both

# 4. Customer Setup & Provisioning Dry-Run
python3 scripts/setup_wizard.py --non-interactive --output /tmp/intake.json
python3 scripts/provision_customer.py /tmp/intake.json --out-root /tmp/customers
python3 scripts/overseer_deploy.py sanji --dry-run
```
