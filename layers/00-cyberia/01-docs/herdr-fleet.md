# 🐑 Herdr Fleet Workspace Management Guide

Documentation for multi-machine persistent workspace management for AI coding agents and human operators across the Nix Flake Pirates (NFP) fleet.

---

## 🌐 Fleet Topology & Integration

Herdr (`programs.herdr.enable = true`) runs headless servers and interactive clients across all fleet machines over the Tailscale encrypted mesh:

```mermaid
graph TD
    subgraph Fleet [Herdr Fleet Mesh]
        Sanji["sanji (Workstation)<br/>Primary Workstation<br/>Herdr Client & Server"]
        Luffy["luffy (Homelab / AI Hub)<br/>Headscale Control Node & Builder<br/>Herdr Server & Client"]
        Chopper["chopper (Pixel 10 Pro XL)<br/>Mobile Agent Node<br/>Herdr Mobile / SSH"]
    end

    Sanji -->|herdr --machine luffy| Luffy
    Luffy -->|herdr --machine sanji| Sanji
    Sanji -->|herdr --machine chopper| Chopper
```

### 1. Registered Machines
All machines authenticate with mutual ED25519 public keys and strict host-key verification:

| Node Name | Tailnet Identity | Herdr ID | Status |
|---|---|---|---|
| **sanji** | `t0psh31f@sanji` | Local Controller | Active |
| **luffy** | `t0psh31f@luffy` | `41912e5dcd29ebd8091b4c8dddc7e75f` | Reachable |
| **chopper** | `chopper` | `f73630733ee5d3537ffa6e81168db32c` | Mobile Node |

---

## 🛠️ Remote Agent Management & Commands

### 1. Verification & Status Checks
```bash
# List all registered remote machines
herdr machine list

# Check machine reachability
herdr machine status
```

### 2. Remote Workspace & Agent Querying
Inspect remote agent activities and workspace trees on peer nodes without opening interactive SSH sessions:

```bash
# Query active workspaces on luffy
herdr --machine luffy workspace list

# Query active workspaces on sanji (from luffy)
herdr --machine sanji workspace list
```

### 3. Remote Interactive Attachment
Attach directly into a remote machine's persistent agent session with local keybindings:
```bash
# Attach to default session on luffy
herdr --machine luffy

# Attach to named session on sanji
herdr --machine sanji --session default
```

### 4. Machine Lifecycle Commands
```bash
# Register a new machine
herdr machine add <user>@<host> --label <name>

# Re-authenticate and verify connectivity
herdr machine reconnect <name>

# Rename or disable a machine
herdr machine rename <old> <new>
herdr machine disable <name>
```
