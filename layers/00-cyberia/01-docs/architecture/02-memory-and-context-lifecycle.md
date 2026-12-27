# 02. Unified 4-Layer Memory & Context Lifecycle

> **Canonical Ground Truth (Phase 4)** — Exact storage engines, isolation boundaries, and 2-tier Calibre Option A guarantees verified in `memory_plane.py`, `honcho.nix`, `gbrain-mcp.py`, and `layers/80-lib/83-packages/pi-durable/src/hooks.ts`.

![NFP 4-Layer Memory and Context Lifecycle](./diagrams/02-memory-and-context-lifecycle.svg)

---

## 1. Storage Engine Ground Truth (Zero Role Overlap)

| Layer | Component | Live Storage Engine | Network / Model Wiring | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| **Layer 1** | Core Prefix (`MEMORY.md`, `USER.md`, `SKILL.md`) | Git-tracked Markdown in `~/Notes/EverOS` & `layers/70-agents/79-skills/` | Frozen at session start (`SHA-256` verified by `:4005`) | Static high-value operator profile (`<= 1,375 chars`) & core memory (`<= 2,200 chars`, total `< 1,500 tokens`) preserving 50–90% prompt-cache discounts |
| **Layer 2A** | **Honcho (`:8000`)** | Containerized `honcho-api` + `honcho-deriver` backed by **PostgreSQL 16** (`honcho` DB) + **Redis (`127.0.0.1:6379`)** | Strictly loopback/`tailscale0` (`never 0.0.0.0`); deriver/dialectic/summary legs routed to `http://host.containers.internal:4005/v1` on **`tier-fast`** | Dialectic longitudinal user modeling & cross-agent session understanding (Hermes official `MemoryProvider` + `honcho_remote_mcp.py` for Pi/AGY) |
| **Layer 2B** | Context Hygiene (`pi-durable`) | Immutable SQLite FTS5 `search_history` + in-flight pre-model hook | Local `$0` compute inside Pi Durable TS kernel | Tier 1 **Observation Masking** masks tool outputs older than `10` turns (`excludeTools: ["todo_list", "list_tasks", "gbrain_search"]`, `clearAtLeastChars: 1200`); Tier 2 runs 70–80% pre-rot background compaction |
| **Layer 3A** | **GBrain MIT (`:8012`)** Project Vault | **SQLite WAL + FTS5 BM25** (`/var/lib/gbrain/gbrain.sqlite`, host Postgres `gbrain` DB provisioned on deploy) | Loopback/`tailscale0` via `gbrain-mcp.py` | Shared project/world knowledge (`scope = shared`) + private per-agent scratchpads (`private:<agent_id>`). Default `gbrain_search` strictly excludes `calibre_*` |
| **Layer 3B** | **2-Tier Calibre Library (Option A)** | `calibre_catalog` (metadata-only SQLite FTS5, **9,489 books = 12.23 MiB**, `0 B` Postgres HNSW) + `calibre_deep` (on-demand chunks, **`calibre_deep_lru` capped at 200 books**) | Scoped MCP tools `search_library` & `deep_index_book(book_id)` | Prevents 9,489 books from bloating Postgres RAM, polluting project search, or burning overnight Dream Cycle tokens |
| **Layer 4** | Write-Admission Firewall & Sleep Consolidation | SQLite `staged_writes` (GBrain) + `honcho_staged_writes.json` (Honcho) + systemd timers (`03:30` / `04:00`) | Audited in Unified Command Center View 5 (`https://gate.nfp.nix/?view=memory`) | Requires provenance (`writer`, `timestamp`, `prompt_hash`, `source_uri`), append-only supersession, blocks raw URLs / code fences / prompt-injection imperatives, and commits `MEMORY.md` diffs to Git while strictly skipping `calibre_*` |

---

## 2. Verified 9,489-Book Calibre Footprint Audit

Audited directly against `/Vegapunk_Records/CalibreLibrary/metadata.db` (`8.04 MiB`, `9,489` books) and GBrain's migrated SQLite store:

- **Row density:** `9,489` rows in `calibre_catalog`, average `232.2` chars/row, max `3,713` chars, total text `2.10 MiB` (`2,202,975` bytes) — **strictly metadata-only** (zero full-text book dumps).
- **SQLite table + FTS5 index sizes (`dbstat`):**
  - `memories`: `4.91 MiB` (`5,144,576` B)
  - `memories_fts_content`: `3.40 MiB` (`3,567,616` B)
  - `memories_fts_data`: `1.59 MiB` (`1,662,976` B)
  - `sqlite_autoindex_memories_1`: `0.25 MiB` (`258,048` B)
  - `memories_fts_docsize` + `memories_fts_idx`: `0.14 MiB` (`151,552` B)
  - Total post-migration SQLite DB: **`12.23 MiB`** (`12,820,480` B).
- **Postgres HNSW footprint:** **`0 B`** (no bulk vector index bloat).
- **Delta-only metadata sync:** `migrate_calibre_to_gbrain.py` hashes `(title, author, tags, summary)` per `calibre_id` into `metadata.metadata_hash` and skips unchanged rows on subsequent runs.

---

## 3. Maintainable Mermaid Source

```mermaid
flowchart TB
  subgraph L1["Layer 1: Cache-Frozen Core Prefix (< 1,500 tokens)"]
    M1["MEMORY.md <= 2,200 chars"]
    U1["USER.md <= 1,375 chars"]
    S1["SKILL.md Git-tracked loop"]
  end

  subgraph L2["Layer 2: Honcho Dialectic + Context Hygiene"]
    HON["Honcho :8000 + Redis :6379\nPostgres honcho DB\nLLM -> :4005/v1 (tier-fast)"]
    MASK["Pi Durable Observation Masking ($0)\nolderThanTurns=10 | clearAtLeastChars=1200\nexcludeTools=[todo_list,list_tasks,gbrain_search]"]
  end

  subgraph L3["Layer 3: GBrain MIT :8012 (SQLite WAL + FTS5)"]
    PROJ["Default Project/World Vault\n(gbrain_search excludes calibre_*)"]
    CAT["calibre_catalog (Metadata Only)\n9,489 books = 12.23 MiB | 0 B HNSW\nMCP: search_library"]
    DEEP["calibre_deep (On-Demand LRU)\nStrict cap: 200 books\nMCP: deep_index_book(book_id)"]
  end

  subgraph L4["Layer 4: Write-Admission Firewall & Sleep Consolidation"]
    FW["Provenance + Injection Firewall\nBlocks URLs / code fences / imperatives\n-> Command Center View 5 Approval Queue"]
    SLEEP["Overnight Sleep Consolidation (03:30)\n+ Contradiction Verifier (04:00)\nSTRICTLY SKIPS calibre_* -> Git MEMORY.md"]
  end

  M1 & U1 --> HON & MASK
  HON & MASK --> PROJ
  CAT -->|"on-demand single book"| DEEP
  PROJ & HON -->|"shared write proposal"| FW
  FW -->|"human approved"| PROJ
  PROJ --> SLEEP --> M1
```

---

## Related Docs

- [01. Fleet System Topology](./01-system-topology.md)
- [03. Governance & Security Boundaries](./03-governance-and-security-boundaries.md)
- [Daily Operating Playbook](../OPERATING_PLAYBOOK.md)
