# Tier 73 — Memory (`73-memory`)

## Tier Purpose

The `73-memory` tier implements NFP's **Unified 4-Layer Memory Plane** on `luffy` (zero role overlap):
- **Layer 1**: Cache-frozen `MEMORY.md` (`<= 2,200` chars) & `USER.md` (`<= 1,375` chars) in `~/Notes/EverOS`.
- **Layer 2**: **Honcho (`:8000` + Redis `127.0.0.1:6379`)** backed by PostgreSQL 16 (`honcho` DB), with deriver/dialectic/summary LLM calls routed via `http://host.containers.internal:4005/v1` on `tier-fast`.
- **Layer 3**: **GBrain MIT (`:8012`, SQLite WAL + FTS5)** project/world vault strictly isolated from the 2-tier Calibre library (`calibre_catalog` metadata-only `12.23 MiB` via `search_library`, plus lazy `deep_index_book(book_id)` into 200-book LRU `calibre_deep`).
- **Layer 4**: Write-Admission Firewall (`staged_writes` + `honcho_staged_writes.json`) & overnight Sleep Consolidation (`03:30`) + Contradiction Verifier (`04:00`), strictly skipping `calibre_*`.

*(Note: Langfuse MIT Core `:3005` was relocated to `layers/20-services/26-monitoring/langfuse.nix`.)*

## Module Registry

| Module | Description | Option Path | Default Port(s) | Status (`luffy`) |
| :--- | :--- | :--- | :--- | :--- |
| `gbrain.nix` + `memory_plane.py` | GBrain MIT 4-Layer Memory Server, 2-tier Calibre isolation, Write-Admission Firewall & Sleep timers | `layers.layer-73.memory.gbrain` | `8012` | **Active** |
| `honcho.nix` + `honcho_remote_mcp.py` | Layer 2 dialectic user-model API, deriver, Redis (tailnet/loopback only, `tier-fast` via `:4005/v1`) | `services.honcho` | `8000`, `6379` (loopback) | **Active** |
| `memory-vault.nix` | Git-audited Layer 1 core memory vault (`MEMORY.md`, `USER.md`) | `layers.layer-73.memory.memory-vault` | None | **Active** |
| `memory-governance.nix` | Layer 4 governance hooks | `layers.layer-73.memory.memory-governance` | None | **Active** |
| `brain-service.nix` | Legacy PKB RAG server (retains `ingest_calibre_ai.py` on disk) | `services.ai-services.brain-service` | `8010` | Disabled (`enable = false`) |
| `gno.nix` | Legacy GNO container | `layers.layer-73.memory.gno` | `3456` | Disabled (`enable = false`) |
