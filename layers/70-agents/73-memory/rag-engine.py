#!/usr/bin/env python3
"""Unified Dual-Track RAG & Anchor Search Engine for NFP / Jarvis.

Track 1 (Code): Routes code queries to ripgrep, ast-grep, or symbol matching.
Track 2 (PKB):  Queries EverOS/Notes Markdown, playbook rules, and Brain/OpenViking API.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
NOTES_DIR = Path(os.environ.get("NFP_NOTES_DIR", Path.home() / "Notes" / "EverOS"))
PLAYBOOK_PATH = REPO_ROOT / ".agents" / "memory" / "playbook.md"
BRAIN_URLS = [os.environ.get("BRAIN_URL", "http://127.0.0.1:20120"), "http://127.0.0.1:8000"]


def anchor_search(query: str, mode: str = "auto", root: Path = REPO_ROOT, limit: int = 12) -> dict[str, Any]:
    """Track 1: Deterministic code search via ast-grep / ripgrep."""
    hits: list[dict[str, Any]] = []
    chosen = mode
    if chosen == "auto":
        if re.search(r"[(){}\[\]$]", query) and shutil.which("ast-grep"):
            chosen = "ast"
        elif re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", query):
            chosen = "symbol"
        else:
            chosen = "literal"

    if chosen == "ast" and shutil.which("ast-grep"):
        res = subprocess.run(
            ["ast-grep", "--pattern", query, "--json", str(root / "layers")],
            capture_output=True, text=True, timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            try:
                for item in json.loads(res.stdout)[:limit]:
                    hits.append({
                        "file": item.get("file", ""),
                        "line": item.get("range", {}).get("start", {}).get("line", 0) + 1,
                        "text": item.get("text", "").strip()[:160],
                    })
            except Exception:
                pass
        return {"track": "anchor_search", "tool": "ast-grep", "mode": chosen, "hits": hits}

    pattern = rf"\b(def|class|fn|function)\s+{re.escape(query)}\b|{re.escape(query)}\s*=" if chosen == "symbol" else query
    cmd = ["rg", "-n", "--no-heading", "--max-count", "3", pattern, str(root / "layers")]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    for line in res.stdout.splitlines()[:limit]:
        parts = line.split(":", 2)
        if len(parts) == 3:
            hits.append({"file": parts[0], "line": int(parts[1]), "text": parts[2].strip()[:160]})
    return {"track": "anchor_search", "tool": "ripgrep", "mode": chosen, "hits": hits}


def _query_brain_api(query: str, top_k: int) -> list[dict[str, Any]]:
    for base in BRAIN_URLS:
        try:
            req = urllib.request.Request(
                f"{base}/query",
                data=json.dumps({"query": query, "top_k": top_k}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("results", data.get("chunks", []))[:top_k]
        except Exception:
            continue
    return []


def pkb_search(query: str, top_k: int = 5) -> dict[str, Any]:
    """Track 2: Hybrid PKB search across Brain API, playbook.md, and EverOS notes."""
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9_]{3,}", query)]
    candidates: list[tuple[float, dict[str, Any]]] = []

    for item in _query_brain_api(query, top_k):
        candidates.append((10.0, {"source": "brain-api", "snippet": str(item)[:240]}))

    search_files: list[Path] = []
    if PLAYBOOK_PATH.exists():
        search_files.append(PLAYBOOK_PATH)
    if NOTES_DIR.exists():
        search_files.extend(sorted(NOTES_DIR.rglob("*.md"))[:80])
    docs_dir = REPO_ROOT / "layers" / "00-cyberia" / "01-docs"
    if docs_dir.exists():
        search_files.extend(sorted(docs_dir.glob("*.md"))[:60])

    for path in search_files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        low = text.lower()
        score = sum(low.count(t) for t in terms)
        if score <= 0:
            continue
        first_idx = min((low.find(t) for t in terms if t in low), default=0)
        start = max(0, first_idx - 80)
        snippet = " ".join(text[start : start + 260].split())
        candidates.append((float(score), {"source": str(path), "score": score, "snippet": snippet}))

    candidates.sort(key=lambda x: x[0], reverse=True)
    return {"track": "pkb_hybrid", "query": query, "results": [c[1] for c in candidates[:top_k]]}


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Dual-Track RAG & Anchor Search Engine")
    parser.add_argument("query", help="Search query")
    parser.add_argument("--track", choices=["code", "pkb", "both"], default="both")
    parser.add_argument("--mode", choices=["auto", "symbol", "literal", "ast"], default="auto")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    out: dict[str, Any] = {}
    if args.track in ("code", "both"):
        out["code"] = anchor_search(args.query, mode=args.mode, limit=args.top_k)
    if args.track in ("pkb", "both"):
        out["pkb"] = pkb_search(args.query, top_k=args.top_k)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
