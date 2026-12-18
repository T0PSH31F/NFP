#!/usr/bin/env python3
"""Selectively ingest AI/LLM/Agent books from Calibre metadata.db into Brain Service."""

import argparse
import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request
from pathlib import Path

AI_REGEX = re.compile(
    r"\b(artificial intelligence|machine learning|deep learning|llm|llms|large language model|ai agent|ai agents|agentic|"
    r"neural network|neural networks|generative ai|prompt engineering|langchain|langgraph|pytorch|tensorflow|"
    r"transformers|fine-tuning|vector database|rag|retrieval augmented|autonomous agent|reinforcement learning|tinyml|openai|chatgpt|claude)\b",
    re.IGNORECASE,
)


def find_ai_books(library_dir: Path) -> list[tuple[str, Path]]:
    db_path = library_dir / "metadata.db"
    if not db_path.exists():
        raise FileNotFoundError(f"Calibre metadata.db not found at {db_path}")

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = con.execute(
        """
        SELECT b.title, b.path, COALESCE(GROUP_CONCAT(t.name, ' '), '')
        FROM books b
        LEFT JOIN books_tags_link btl ON b.id = btl.book
        LEFT JOIN tags t ON btl.tag = t.id
        GROUP BY b.id
        ORDER BY b.id DESC
        """
    ).fetchall()
    con.close()

    seen_titles: set[str] = set()
    matches: list[tuple[str, Path]] = []
    for title, rel_path, tags in rows:
        if not AI_REGEX.search(f"{title} {tags}"):
            continue
        norm = re.sub(r"[^a-z0-9]+", "", title.lower())
        if norm in seen_titles:
            continue
        book_dir = library_dir / rel_path
        if not book_dir.is_dir():
            continue
        candidates = sorted(book_dir.glob("*.epub")) + sorted(book_dir.glob("*.pdf")) + sorted(book_dir.glob("*.md"))
        chosen = next((p for p in candidates if p.stat().st_size <= 95 * 1024 * 1024), None)
        if chosen:
            seen_titles.add(norm)
            matches.append((title, chosen))
    return matches


def main() -> int:
    p = argparse.ArgumentParser(description="Ingest AI/ML/LLM books from Calibre into Brain Service")
    p.add_argument("--library", default="/Vegapunk_Records/CalibreLibrary")
    p.add_argument("--brain-url", default=os.environ.get("BRAIN_URL", "http://127.0.0.1:8010"))
    p.add_argument("--limit", type=int, default=25, help="Max books to ingest in this pass (0 = all)")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    books = find_ai_books(Path(args.library))
    print(f"Found {len(books)} deduplicated AI/ML/LLM books in {args.library}")
    batch = books[: args.limit] if args.limit > 0 else books
    api_key = os.environ.get("BRAIN_API_KEY", "")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    ok, failed = 0, 0
    for idx, (title, path) in enumerate(batch, 1):
        if args.dry_run:
            print(f"[{idx}/{len(batch)}] DRY-RUN: {title} -> {path}")
            continue
        q = urllib.parse.urlencode({"path": str(path)})
        req = urllib.request.Request(f"{args.brain_url.rstrip('/')}/ingest/path?{q}", headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            ok += 1
            print(f"[{idx}/{len(batch)}] OK ({data.get('count', '?')} chunks): {title}")
        except Exception as exc:
            failed += 1
            print(f"[{idx}/{len(batch)}] FAIL: {title} ({exc})")

    if not args.dry_run:
        print(f"Summary: ingested={ok} failed={failed} total_matched={len(books)}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
