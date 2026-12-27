#!/usr/bin/env python3
"""
Zero-Loss Calibre -> GBrain (MIT) Corpus Migrator & 5-Query Retrieval Gate
==========================================================================
Amendment 6:
  Migrates the 208+ Calibre book corpus from brain-service / Calibre metadata.db
  into Layer 3 GBrain (MIT) on luffy, then runs 5 representative retrieval
  queries to verify parity BEFORE brain-service (:8010) may ever be retired.

Supports:
  - Live migration from Calibre SQLite metadata.db (/Vegapunk_Records/CalibreLibrary/metadata.db)
    and/or live brain-service Postgres/HTTP (/documents)
  - Deterministic --test-fixture mode for CI & offline verification
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from memory_plane import CALIBRE_CATALOG_COLLECTION, GBrainStore, Provenance  # noqa: E402

DEFAULT_CALIBRE_DB = Path("/Vegapunk_Records/CalibreLibrary/metadata.db")
DEFAULT_BRAIN_URL = "http://127.0.0.1:8010"
DEFAULT_GBRAIN_DB = Path(os.environ.get("GBRAIN_DB_PATH", "/var/lib/gbrain/gbrain.sqlite"))

# 5 representative technical/domain fixture queries (used with --test-fixture or fallback)
REPRESENTATIVE_FIXTURE_BOOKS = [
    {
        "title": "Designing Data-Intensive Applications",
        "author": "Martin Kleppmann",
        "tags": ["distributed-systems", "databases", "consensus", "replication"],
        "summary": "Deep architecture guide to storage engines, LSM-trees, B-trees, write-ahead logs, partitioning, Raft consensus, and stream processing.",
    },
    {
        "title": "NixOS & Flakes Declarative Systems Handbook",
        "author": "Ryan Yin",
        "tags": ["nixos", "flakes", "reproducibility", "linux"],
        "summary": "Complete handbook covering Nix derivations, flake inputs, Home Manager, impermanence on Btrfs, and declarative systemd hardening.",
    },
    {
        "title": "Building LLM Agents and Context Engineering",
        "author": "Chip Huyen",
        "tags": ["ai-engineering", "agents", "rag", "prompt-caching"],
        "summary": "Production patterns for prompt caching, observation masking, hybrid BM25 and pgvector RAG retrieval, evaluation gates, and LLM gateways.",
    },
    {
        "title": "Linux Kernel Networking and Firewall Hardening",
        "author": "Rami Rosen",
        "tags": ["security", "networking", "wireguard", "nftables"],
        "summary": "Kernel packet flow, WireGuard overlay meshes, nftables egress allowlists, Linux namespaces, Bubblewrap, and Firecracker microVM isolation.",
    },
    {
        "title": "Observability Engineering with OpenTelemetry",
        "author": "Charity Majors",
        "tags": ["observability", "opentelemetry", "tracing", "prometheus"],
        "summary": "High-cardinality structured traces, OTLP HTTP export pipelines, PII redaction processors, ClickHouse analytical storage, and SLO alerting.",
    },
]

FIXTURE_FIVE_QUERIES: List[Tuple[str, str]] = [
    ("Raft consensus write-ahead logs storage engines", "Designing Data-Intensive Applications"),
    ("NixOS flakes impermanence Btrfs declarative", "NixOS & Flakes Declarative Systems Handbook"),
    ("prompt caching observation masking pgvector RAG", "Building LLM Agents and Context Engineering"),
    ("WireGuard nftables egress allowlists Firecracker microVM", "Linux Kernel Networking and Firewall Hardening"),
    ("OpenTelemetry OTLP ClickHouse PII redaction", "Observability Engineering with OpenTelemetry"),
]


def load_calibre_books(calibre_db: Path) -> List[Dict[str, Any]]:
    if not calibre_db.exists():
        return []
    # Open immutable read-only copy via URI so Calibre locks never interfere
    conn = sqlite3.connect(f"file:{calibre_db}?mode=ro&immutable=1", uri=True)
    try:
        rows = conn.execute(
            """
            SELECT b.id, b.title, COALESCE(b.author_sort, 'Unknown'), COALESCE(c.text, ''),
                   COALESCE(GROUP_CONCAT(t.name, ','), '')
            FROM books b
            LEFT JOIN comments c ON c.book = b.id
            LEFT JOIN books_tags_link btl ON btl.book = b.id
            LEFT JOIN tags t ON t.id = btl.tag
            GROUP BY b.id
            ORDER BY b.id;
            """
        ).fetchall()
    finally:
        conn.close()

    books: List[Dict[str, Any]] = []
    for bid, title, author, comment, tags_csv in rows:
        clean_comment = " ".join(str(comment).split())[:1200]
        tags = [t.strip() for t in str(tags_csv).split(",") if t.strip()]
        books.append(
            {
                "calibre_id": bid,
                "title": str(title),
                "author": str(author),
                "tags": tags,
                "summary": clean_comment or f"Book '{title}' by {author}.",
            }
        )
    return books


def _book_metadata_hash(book: Dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "title": book.get("title", ""),
            "author": book.get("author", "Unknown"),
            "tags": sorted(book.get("tags", [])),
            "summary": book.get("summary", ""),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


def migrate_books(store: GBrainStore, books: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Delta-only metadata sync into dedicated `calibre_catalog` namespace (zero full-text parsing)."""
    store.migrate_legacy_calibre_namespace()
    now = datetime.now(timezone.utc).isoformat()
    existing_hashes: Dict[str, Tuple[str, str]] = {}
    with store._connect() as conn:
        for row_id, meta_j in conn.execute(
            "SELECT id, metadata_json FROM memories WHERE collection = ? AND superseded_by IS NULL;",
            (CALIBRE_CATALOG_COLLECTION,),
        ).fetchall():
            try:
                meta = json.loads(meta_j or "{}")
                cid = str(meta.get("calibre_id", ""))
                if cid:
                    existing_hashes[cid] = (str(row_id), str(meta.get("metadata_hash", "")))
            except Exception:
                continue

    migrated = 0
    skipped_unchanged = 0
    updated = 0
    for idx, book in enumerate(books):
        title = book["title"]
        author = book.get("author", "Unknown")
        summary = book.get("summary", "")
        calibre_id = book.get("calibre_id", idx + 1)
        mhash = _book_metadata_hash(book)
        prev = existing_hashes.get(str(calibre_id))
        if prev and prev[1] == mhash:
            skipped_unchanged += 1
            continue
        tags = list(book.get("tags", [])) + ["calibre-catalog"]
        content = f"Title: {title}. Author: {author}. Topics: {', '.join(tags)}. Summary: {summary}"
        prov = Provenance(
            writer="migrate_calibre_to_gbrain",
            timestamp=now,
            prompt_hash=hashlib.sha256(f"calibre:{calibre_id}:{mhash}".encode("utf-8")).hexdigest()[:16],
            source_uri=f"calibre://book/{calibre_id}",
        )
        res = store.write_memory(
            scope="shared",
            content=content,
            provenance=prov,
            collection=CALIBRE_CATALOG_COLLECTION,
            title=title,
            tags=tags,
            metadata={"author": author, "calibre_id": calibre_id, "metadata_hash": mhash},
            supersedes_id=prev[0] if prev else None,
            approved_by_human=True,
        )
        if res.get("admitted"):
            migrated += 1
            if prev:
                updated += 1
    return {
        "namespace": CALIBRE_CATALOG_COLLECTION,
        "total_input": len(books),
        "migrated": migrated,
        "updated": updated,
        "skipped_unchanged": skipped_unchanged,
    }


def run_five_query_verification(
    store: GBrainStore, queries: List[Tuple[str, str]]
) -> Tuple[bool, List[Dict[str, Any]]]:
    results: List[Dict[str, Any]] = []
    all_passed = True
    for query, expected_title_substr in queries:
        hits = store.search_library(query, limit=5)
        matched = any(expected_title_substr.lower() in h["title"].lower() for h in hits)
        if not matched:
            all_passed = False
        results.append(
            {
                "query": query,
                "expected": expected_title_substr,
                "matched": matched,
                "top_hit": hits[0]["title"] if hits else None,
                "hit_count": len(hits),
            }
        )
    return all_passed, results


def build_live_five_queries(books: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Pick 5 evenly spaced books from the migrated Calibre corpus and verify retrieval."""
    if len(books) < 5:
        return [(f"{b['title']} {b.get('author', '')}", b["title"]) for b in books]
    step = max(1, len(books) // 5)
    picks = [books[i * step] for i in range(5)]
    return [(f"{b['title']} {b.get('author', '')}", b["title"]) for b in picks]


def main() -> int:
    use_fixture = "--test-fixture" in sys.argv
    verify_only = "--verify-only" in sys.argv
    live_calibre = "--live-calibre" in sys.argv

    if use_fixture:
        with tempfile.TemporaryDirectory() as td:
            store = GBrainStore(Path(td) / "gbrain-fixture.sqlite")
            stats = migrate_books(store, REPRESENTATIVE_FIXTURE_BOOKS)
            ok, results = run_five_query_verification(store, FIXTURE_FIVE_QUERIES)
            print(json.dumps({"mode": "fixture", "stats": stats, "verified_5_of_5": ok, "queries": results}, indent=2))
            return 0 if ok and len(results) == 5 else 1

    if live_calibre:
        books = load_calibre_books(DEFAULT_CALIBRE_DB)
        if not books:
            print(json.dumps({"error": f"No books found in {DEFAULT_CALIBRE_DB}"}))
            return 1
        out_db = Path(os.environ.get("GBRAIN_DB_PATH", "/tmp/gbrain-calibre-staging.sqlite"))
        store = GBrainStore(out_db)
        stats = {"skipped_migration": True} if verify_only else migrate_books(store, books)
        queries = build_live_five_queries(books)
        ok, results = run_five_query_verification(store, queries)
        print(json.dumps({"mode": "live-calibre", "calibre_books_found": len(books), "db": str(out_db), "stats": stats, "verified_5_of_5": ok, "queries": results}, indent=2))
        return 0 if ok and len(results) == 5 else 1

    print("Usage: migrate_calibre_to_gbrain.py [--test-fixture | --live-calibre] [--verify-only]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
