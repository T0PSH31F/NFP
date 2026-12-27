#!/usr/bin/env python3
"""
Phase 3 GBrain (:8012) 2-Tier Calibre Isolation Verification (Option A):
  (a) Default `search` / `gbrain_search` excludes `calibre_catalog` and `calibre_deep`.
  (b) `search_library` returns fast metadata/author/tag/synopsis matches strictly from `calibre_catalog`.
  (c) `deep_index_book(book_id)` lazily chunks & indexes ONE book into `calibre_deep`
      and strictly enforces the bounded LRU cap (default 200 books).
  (d) Layer 4 overnight sleep-time consolidation strictly skips `calibre_*` namespaces.
  (e) Delta-only metadata sync skips unchanged entries on subsequent passes.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/73-memory"))
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/75-mcp"))

from memory_plane import (  # noqa: E402
    CALIBRE_CATALOG_COLLECTION,
    CALIBRE_DEEP_COLLECTION,
    CALIBRE_DEEP_LRU_CAP,
    GBrainStore,
    Provenance,
    SleepConsolidator,
)
from migrate_calibre_to_gbrain import REPRESENTATIVE_FIXTURE_BOOKS, migrate_books  # noqa: E402


def _load_gbrain_mcp():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "gbrain_mcp", str(REPO_ROOT / "layers/70-agents/75-mcp/gbrain-mcp.py")
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestGBrainCalibreTwoTierIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nfp-gbrain-iso-"))
        self.store = GBrainStore(self.tmp / "gbrain.sqlite")
        self.vault = self.tmp / "vault"
        self.vault.mkdir(parents=True, exist_ok=True)

        # Seed project memory (shared)
        self.store.write_memory(
            scope="shared",
            collection="projects",
            title="NFP Phase 3 Architecture",
            content="Unified Command Center runs on luffy port 3102 with Pi Durable Memos and Raft consensus notes.",
            provenance=Provenance(
                writer="test",
                timestamp="2026-12-27T00:00:00Z",
                prompt_hash="proj123",
                source_uri="nfp://docs/phase3",
            ),
            tags=["nfp", "command-center"],
            approved_by_human=True,
        )
        # Seed Calibre catalog via delta migrator
        self.mig1 = migrate_books(self.store, REPRESENTATIVE_FIXTURE_BOOKS)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_default_search_excludes_calibre_catalog_and_deep(self) -> None:
        # Query terms that appear in Calibre books ("Kleppmann", "NixOS flakes impermanence")
        hits = self.store.search("Kleppmann NixOS flakes impermanence Btrfs", agent_id="hermes", limit=10)
        self.assertEqual(hits, [], f"Default project search leaked Calibre books: {hits}")

        # Query term that appears in BOTH project and Calibre ("Raft consensus") -> ONLY project hit returned
        proj_hits = self.store.search("Raft consensus", agent_id="hermes", limit=10)
        self.assertEqual(len(proj_hits), 1)
        self.assertEqual(proj_hits[0]["collection"], "projects")

    def test_b_search_library_returns_calibre_catalog_matches(self) -> None:
        hits = self.store.search_library("Martin Kleppmann Raft consensus storage engines", limit=5)
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["collection"], CALIBRE_CATALOG_COLLECTION)
        self.assertIn("Designing Data-Intensive Applications", hits[0]["title"])

        # Verify MCP tool catalog exposes search_library & deep_index_book
        mcp = _load_gbrain_mcp()
        names = {t["name"] for t in mcp.TOOLS}
        self.assertIn("search_library", names)
        self.assertIn("deep_index_book", names)
        self.assertIn("gbrain_search", names)

    def test_c_deep_index_book_and_lru_cap_enforcement(self) -> None:
        self.assertEqual(CALIBRE_DEEP_LRU_CAP, 200)

        # Index 4 distinct books with lru_cap=3 -> oldest book (book 1) must be evicted
        for i in range(1, 5):
            res = self.store.deep_index_book(
                str(i),
                title=f"Deep Book {i}",
                text_content=f"Chapter 1 unique_deep_token_{i}. " + ("Architecture details. " * 60),
                chunk_chars=300,
                lru_cap=3,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["namespace"], CALIBRE_DEEP_COLLECTION)
            if i == 4:
                self.assertEqual(res["evicted_book_ids"], ["1"])
                self.assertEqual(res["active_deep_books"], 3)

        # Verify evicted book 1 is gone from calibre_deep while book 4 is searchable explicitly
        evicted_hits = self.store.search("unique_deep_token_1", collection=CALIBRE_DEEP_COLLECTION, limit=5)
        self.assertEqual(evicted_hits, [])
        active_hits = self.store.search("unique_deep_token_4", collection=CALIBRE_DEEP_COLLECTION, limit=5)
        self.assertGreaterEqual(len(active_hits), 1)

        # Confirm default project search STILL excludes calibre_deep
        leaked = self.store.search("unique_deep_token_4", agent_id="hermes", limit=5)
        self.assertEqual(leaked, [])

        # Confirm corpus_stats reports exact 2-tier split
        stats = self.store.corpus_stats()
        self.assertEqual(stats["project_memories"], 1)
        self.assertEqual(stats["calibre_catalog_count"], 5)
        self.assertEqual(stats["calibre_deep_books"], 3)
        self.assertEqual(stats["calibre_deep_lru_cap"], 200)

    def test_d_sleep_consolidation_skips_calibre_and_delta_sync_is_idempotent(self) -> None:
        # Index a deep book too to prove BOTH calibre_catalog and calibre_deep are skipped
        self.store.deep_index_book("1", text_content="Calibre full text secret_calibre_dream_leak", lru_cap=200)

        consolidator = SleepConsolidator(self.store, self.vault)
        report = consolidator.run_consolidation(git_commit=False)
        mem_md = (self.vault / "MEMORY.md").read_text(encoding="utf-8")

        self.assertIn("NFP Phase 3 Architecture", mem_md)
        self.assertNotIn("Designing Data-Intensive Applications", mem_md)
        self.assertNotIn("secret_calibre_dream_leak", mem_md)
        self.assertEqual(report["metrics"]["shared_total"], 1)

        # Delta-only metadata sync: second run skips all 5 unchanged books
        mig2 = migrate_books(self.store, REPRESENTATIVE_FIXTURE_BOOKS)
        self.assertEqual(mig2["migrated"], 0)
        self.assertEqual(mig2["skipped_unchanged"], 5)


if __name__ == "__main__":
    unittest.main()
