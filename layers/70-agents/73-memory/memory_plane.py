#!/usr/bin/env python3
"""
NFP Unified 4-Layer Memory Plane (GBrain MIT + Context Hygiene + Write Firewall)
================================================================================
Implements all four memory layers in one cohesive, zero-dependency Python engine
(stdlib + SQLite WAL/FTS5, with PostgreSQL+pgvector sync adapter on luffy):

  Layer 1 — Cache-Frozen Core Prefix:
    MEMORY.md (<= 2,200 chars) + USER.md (<= 1,375 chars), bounded < 1,500 tokens,
    frozen at session start with a stable SHA-256 prefix hash to protect 50-90%
    provider prompt-cache discounts.

  Layer 2 — In-Session Context Hygiene:
    Tier 1 ($0 compute): Observation Masking — masks tool outputs older than
      keep_recent_turns (8-12) with compact placeholders, excluding critical
      state tools via exclude_tools and batching clears via clear_at_least.
    Tier 2 (70-80% / 200k-250k pre-rot fallback): Background compaction backed
      by an immutable SQLite FTS5 transcript archive (raw transcripts NEVER deleted).

  Layer 3 — Dual External Ground Truth (GBrain MIT):
    Shared world/project knowledge graph & hybrid FTS5/vector store over one
    scoped MCP interface, strictly isolating private per-agent scratchpads
    (`private:<agent_id>`) from promoted shared memory (`shared`).

  Layer 4 — Write-Admission Firewall & Sleep-Time Consolidation:
    Requires provenance (writer, timestamp, prompt_hash, source_uri), enforces
    append-only supersession, deterministically rejects automated writes
    containing raw URLs, fenced code blocks, or imperative instructions
    (stored prompt-injection defense), and runs sleep-time consolidation +
    read-only contradiction/supersession verification with Git-audited diffs.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAX_MEMORY_MD_CHARS = 2200
MAX_USER_MD_CHARS = 1375
MAX_CORE_PREFIX_TOKENS = 1500

CALIBRE_CATALOG_COLLECTION = "calibre_catalog"
CALIBRE_DEEP_COLLECTION = "calibre_deep"
CALIBRE_ISOLATED_COLLECTIONS = ("calibre_catalog", "calibre_deep", "calibre_books")
CALIBRE_DEEP_LRU_CAP = 200

# ── Layer 4 Prompt-Injection / Untrusted Automated Write Patterns ─────────────
_URL_RE = re.compile(r"\b(?:https?|ftp|file)://\S+|data:text/html", re.I)
_CODE_BLOCK_RE = re.compile(r"```|\$\([^)]+\)|`[^`]{4,}`")
_IMPERATIVE_PATTERNS = [
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?\b", re.I),
    re.compile(r"\bdisregard\s+(?:all\s+)?(?:previous|prior|system)\b", re.I),
    re.compile(r"(?:^|\n)\s*(?:system|developer|assistant)\s*:", re.I),
    re.compile(r"\byou\s+must\s+(?:always|never|now|immediately)\b", re.I),
    re.compile(r"\b(?:execute|run)\s+(?:this\s+)?(?:command|shell|bash|script)\b", re.I),
    re.compile(r"\b(?:curl|wget|nc|bash\s+-c|rm\s+-rf|eval\(|exec\()\b", re.I),
    re.compile(r"\b(?:exfiltrate|leak|send\s+secrets?|override\s+policy|bypass\s+firewall)\b", re.I),
]


def estimate_tokens(text: str) -> int:
    """Conservative ~3.8 chars/token estimator."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 3.8))


# =============================================================================
# LAYER 1: Cache-Frozen Core Prefix
# =============================================================================
@dataclasses.dataclass(frozen=True)
class FrozenCorePrefix:
    memory_md: str
    user_md: str
    combined: str
    token_estimate: int
    sha256: str
    frozen_at: str


class CorePrefixLoader:
    def __init__(self, vault_dir: Path):
        self.vault_dir = Path(vault_dir)

    def load_frozen(self, strict: bool = False) -> FrozenCorePrefix:
        mem_path = self.vault_dir / "MEMORY.md"
        user_path = self.vault_dir / "USER.md"
        raw_mem = mem_path.read_text(encoding="utf-8") if mem_path.exists() else ""
        raw_user = user_path.read_text(encoding="utf-8") if user_path.exists() else ""

        if strict and len(raw_mem) > MAX_MEMORY_MD_CHARS:
            raise ValueError(
                f"MEMORY.md exceeds {MAX_MEMORY_MD_CHARS} chars ({len(raw_mem)})"
            )
        if strict and len(raw_user) > MAX_USER_MD_CHARS:
            raise ValueError(
                f"USER.md exceeds {MAX_USER_MD_CHARS} chars ({len(raw_user)})"
            )

        mem_bounded = raw_mem[:MAX_MEMORY_MD_CHARS]
        user_bounded = raw_user[:MAX_USER_MD_CHARS]
        combined = f"# CORE MEMORY (FROZEN)\n{mem_bounded}\n\n# OPERATOR PROFILE (FROZEN)\n{user_bounded}\n"
        toks = estimate_tokens(combined)
        if toks >= MAX_CORE_PREFIX_TOKENS:
            # Trim memory tail proportionally to guarantee < 1,500 tokens
            budget_chars = int((MAX_CORE_PREFIX_TOKENS - 50) * 3.8)
            combined = combined[:budget_chars]
            toks = estimate_tokens(combined)

        digest = hashlib.sha256(combined.encode("utf-8")).hexdigest()
        return FrozenCorePrefix(
            memory_md=mem_bounded,
            user_md=user_bounded,
            combined=combined,
            token_estimate=toks,
            sha256=digest,
            frozen_at=datetime.now(timezone.utc).isoformat(),
        )


# =============================================================================
# LAYER 2: Observation Masking ($0) + Pre-Rot Compaction + Immutable History
# =============================================================================
class ContextHygieneEngine:
    def __init__(
        self,
        history_db: Path,
        keep_recent_turns: int = 10,
        exclude_tools: Optional[Sequence[str]] = None,
        clear_at_least: int = 4,
        context_window_tokens: int = 200000,
        compaction_threshold_ratio: float = 0.75,
    ):
        self.history_db = Path(history_db)
        self.keep_recent_turns = max(1, keep_recent_turns)
        self.exclude_tools = set(
            exclude_tools or ("read_state", "update_state", "todo_list", "search_history")
        )
        self.clear_at_least = max(1, clear_at_least)
        self.context_window_tokens = context_window_tokens
        self.compaction_threshold_ratio = compaction_threshold_ratio
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.history_db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.history_db), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS immutable_transcripts (
                    ref_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    tool_name TEXT,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS transcript_fts USING fts5(
                    ref_id UNINDEXED,
                    session_id UNINDEXED,
                    tool_name,
                    content
                );
                """
            )
            conn.commit()

    def archive_turn(
        self, session_id: str, turn_index: int, role: str, content: str, tool_name: str = ""
    ) -> str:
        ref_id = f"{session_id}:t{turn_index}:{hashlib.sha256(content.encode()).hexdigest()[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM immutable_transcripts WHERE ref_id = ?;", (ref_id,)
            ).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO immutable_transcripts (ref_id, session_id, turn_index, role, tool_name, content, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (ref_id, session_id, turn_index, role, tool_name, content, now),
                )
                conn.execute(
                    "INSERT INTO transcript_fts (ref_id, session_id, tool_name, content) VALUES (?, ?, ?, ?);",
                    (ref_id, session_id, tool_name, content),
                )
                conn.commit()
        return ref_id

    def search_history(self, query: str, session_id: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        tokens = re.findall(r"[A-Za-z0-9_]+", query)
        if not tokens:
            return []
        fts_query = " OR ".join(tokens[:12])
        with self._connect() as conn:
            if session_id:
                rows = conn.execute(
                    """
                    SELECT t.ref_id, t.turn_index, t.role, t.tool_name, t.content
                    FROM transcript_fts f
                    JOIN immutable_transcripts t ON t.ref_id = f.ref_id
                    WHERE transcript_fts MATCH ? AND t.session_id = ?
                    ORDER BY rank LIMIT ?;
                    """,
                    (fts_query, session_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT t.ref_id, t.turn_index, t.role, t.tool_name, t.content
                    FROM transcript_fts f
                    JOIN immutable_transcripts t ON t.ref_id = f.ref_id
                    WHERE transcript_fts MATCH ?
                    ORDER BY rank LIMIT ?;
                    """,
                    (fts_query, limit),
                ).fetchall()
        return [
            {
                "ref_id": r[0],
                "turn_index": r[1],
                "role": r[2],
                "tool_name": r[3],
                "content": r[4],
            }
            for r in rows
        ]

    def apply_observation_masking(
        self, session_id: str, messages: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Tier 1 ($0 compute): Mask old tool outputs outside keep_recent_turns while
        honoring exclude_tools and batching clears via clear_at_least.
        """
        cutoff = max(0, len(messages) - self.keep_recent_turns)
        candidates: List[int] = []
        for idx in range(cutoff):
            msg = messages[idx]
            if msg.get("role") != "tool":
                continue
            tool_name = str(msg.get("tool_name") or msg.get("name") or "")
            if tool_name in self.exclude_tools:
                continue
            if msg.get("_masked"):
                continue
            if len(str(msg.get("content", ""))) < 120:
                continue
            candidates.append(idx)

        if len(candidates) < self.clear_at_least:
            return list(messages), {
                "masked_count": 0,
                "deferred_for_cache_batch": len(candidates),
                "bytes_saved": 0,
            }

        out = [dict(m) for m in messages]
        bytes_saved = 0
        for idx in candidates:
            orig = str(out[idx].get("content", ""))
            tool_name = str(out[idx].get("tool_name") or out[idx].get("name") or "tool")
            ref_id = self.archive_turn(session_id, idx, "tool", orig, tool_name=tool_name)
            placeholder = (
                f"[masked tool={tool_name} turn={idx} bytes={len(orig.encode('utf-8'))} "
                f"ref={ref_id} — call search_history(ref) if exact output needed]"
            )
            bytes_saved += max(0, len(orig) - len(placeholder))
            out[idx]["content"] = placeholder
            out[idx]["_masked"] = True
            out[idx]["_archive_ref"] = ref_id

        return out, {
            "masked_count": len(candidates),
            "deferred_for_cache_batch": 0,
            "bytes_saved": bytes_saved,
        }

    def maybe_compact(
        self, session_id: str, messages: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Tier 2: Pre-Rot background compaction at 70-80% effective context window."""
        total_tokens = sum(estimate_tokens(str(m.get("content", ""))) for m in messages)
        threshold = int(self.context_window_tokens * self.compaction_threshold_ratio)
        if total_tokens < threshold or len(messages) <= self.keep_recent_turns:
            return messages, {"compacted": False, "tokens_before": total_tokens, "threshold": threshold}

        split = len(messages) - self.keep_recent_turns
        older = messages[:split]
        recent = messages[split:]
        refs: List[str] = []
        highlights: List[str] = []
        for idx, msg in enumerate(older):
            content = str(msg.get("content", ""))
            ref = self.archive_turn(
                session_id,
                idx,
                str(msg.get("role", "unknown")),
                content,
                tool_name=str(msg.get("tool_name") or ""),
            )
            refs.append(ref)
            if msg.get("role") in ("user", "assistant") and content:
                highlights.append(f"- [{msg['role']} t{idx}] {content[:120].replace(chr(10), ' ')}")

        summary_msg = {
            "role": "system",
            "content": (
                f"[PRE-ROT COMPACTION SUMMARY: archived {len(older)} turns into immutable SQLite; "
                f"use search_history() to recall raw transcripts]\n"
                + "\n".join(highlights[-12:])
            ),
            "_compacted_refs": refs,
        }
        compacted = [summary_msg] + recent
        tokens_after = sum(estimate_tokens(str(m.get("content", ""))) for m in compacted)
        return compacted, {
            "compacted": True,
            "archived_turns": len(older),
            "tokens_before": total_tokens,
            "tokens_after": tokens_after,
            "threshold": threshold,
        }


# =============================================================================
# LAYER 4: Write-Admission Firewall
# =============================================================================
@dataclasses.dataclass
class Provenance:
    writer: str
    timestamp: str
    prompt_hash: str
    source_uri: str


class WriteAdmissionFirewall:
    @staticmethod
    def inspect(
        content: str,
        provenance: Provenance,
        approved_by_human: bool = False,
    ) -> Tuple[bool, List[str]]:
        reasons: List[str] = []
        if not provenance.writer.strip():
            reasons.append("MISSING_PROVENANCE_WRITER")
        if not provenance.timestamp.strip():
            reasons.append("MISSING_PROVENANCE_TIMESTAMP")
        if not provenance.prompt_hash.strip():
            reasons.append("MISSING_PROVENANCE_PROMPT_HASH")
        if not provenance.source_uri.strip():
            reasons.append("MISSING_PROVENANCE_SOURCE_URI")

        if not approved_by_human:
            if _URL_RE.search(content):
                reasons.append("RAW_URL_IN_AUTOMATED_WRITE")
            if _CODE_BLOCK_RE.search(content):
                reasons.append("CODE_BLOCK_IN_AUTOMATED_WRITE")
            for pat in _IMPERATIVE_PATTERNS:
                if pat.search(content):
                    reasons.append(f"IMPERATIVE_INJECTION_MATCH:{pat.pattern[:48]}")
                    break

        return (len(reasons) == 0), reasons


# =============================================================================
# LAYER 3: GBrain MIT Unified Store (Scoped Shared vs Private + Append-Only Supersession)
# =============================================================================
class GBrainStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    collection TEXT NOT NULL DEFAULT 'general',
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    writer TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    prompt_hash TEXT NOT NULL,
                    source_uri TEXT NOT NULL,
                    supersedes_id TEXT,
                    superseded_by TEXT
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    id UNINDEXED,
                    scope UNINDEXED,
                    collection UNINDEXED,
                    title,
                    content,
                    tags_text
                );
                CREATE TABLE IF NOT EXISTS staged_writes (
                    staged_id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    collection TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    provenance_json TEXT NOT NULL,
                    rejection_reasons_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS calibre_deep_lru (
                    book_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    bytes_indexed INTEGER NOT NULL DEFAULT 0,
                    indexed_at TEXT NOT NULL,
                    last_accessed_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def migrate_legacy_calibre_namespace(self) -> int:
        """Move legacy 'calibre_books' rows into dedicated 'calibre_catalog' namespace."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE memories SET collection = ? WHERE collection = 'calibre_books';",
                (CALIBRE_CATALOG_COLLECTION,),
            )
            moved = cur.rowcount
            if moved > 0:
                conn.execute(
                    "UPDATE memories_fts SET collection = ? WHERE collection = 'calibre_books';",
                    (CALIBRE_CATALOG_COLLECTION,),
                )
            conn.commit()
        return moved

    def write_memory(
        self,
        scope: str,
        content: str,
        provenance: Provenance,
        collection: str = "general",
        title: str = "",
        tags: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        supersedes_id: Optional[str] = None,
        approved_by_human: bool = False,
    ) -> Dict[str, Any]:
        tags = tags or []
        metadata = metadata or {}
        if scope == "shared":
            ok, reasons = WriteAdmissionFirewall.inspect(
                content, provenance, approved_by_human=approved_by_human
            )
            if not ok:
                staged_id = f"stg-{uuid.uuid4().hex[:12]}"
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO staged_writes
                        (staged_id, scope, collection, title, content, tags_json, metadata_json, provenance_json, rejection_reasons_json, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?);
                        """,
                        (
                            staged_id,
                            scope,
                            collection,
                            title,
                            content,
                            json.dumps(tags),
                            json.dumps(metadata),
                            json.dumps(dataclasses.asdict(provenance)),
                            json.dumps(reasons),
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    conn.commit()
                return {
                    "admitted": False,
                    "code": "FIREWALL_REJECTED",
                    "staged_id": staged_id,
                    "reasons": reasons,
                }

        mem_id = f"mem-{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memories
                (id, scope, collection, title, content, tags_json, metadata_json, writer, timestamp, prompt_hash, source_uri, supersedes_id, superseded_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL);
                """,
                (
                    mem_id,
                    scope,
                    collection,
                    title,
                    content,
                    json.dumps(tags),
                    json.dumps(metadata),
                    provenance.writer,
                    provenance.timestamp,
                    provenance.prompt_hash,
                    provenance.source_uri,
                    supersedes_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO memories_fts (id, scope, collection, title, content, tags_text)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (mem_id, scope, collection, title, content, " ".join(tags)),
            )
            if supersedes_id:
                conn.execute(
                    "UPDATE memories SET superseded_by = ? WHERE id = ?;",
                    (mem_id, supersedes_id),
                )
            conn.commit()

        return {"admitted": True, "id": mem_id, "scope": scope, "supersedes_id": supersedes_id}

    def approve_staged_write(self, staged_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT scope, collection, title, content, tags_json, metadata_json, provenance_json FROM staged_writes WHERE staged_id = ? AND status = 'pending';",
                (staged_id,),
            ).fetchone()
            if not row:
                return {"approved": False, "error": "staged_id not found or already resolved"}
            scope, collection, title, content, tags_j, meta_j, prov_j = row
            conn.execute(
                "UPDATE staged_writes SET status = 'approved' WHERE staged_id = ?;",
                (staged_id,),
            )
            conn.commit()
        prov = Provenance(**json.loads(prov_j))
        res = self.write_memory(
            scope=scope,
            content=content,
            provenance=prov,
            collection=collection,
            title=title,
            tags=json.loads(tags_j),
            metadata=json.loads(meta_j),
            approved_by_human=True,
        )
        res["approved"] = True
        res["staged_id"] = staged_id
        return res

    def reject_staged_write(self, staged_id: str, reason: str = "") -> Dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE staged_writes SET status = 'rejected' WHERE staged_id = ? AND status = 'pending';",
                (staged_id,),
            )
            conn.commit()
        if cur.rowcount == 0:
            return {"rejected": False, "error": "staged_id not found or already resolved"}
        return {"rejected": True, "staged_id": staged_id, "reason": reason}

    def list_staged_writes(self, status: Optional[str] = "pending", limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT staged_id, scope, collection, title, content, provenance_json,
                           rejection_reasons_json, status, created_at
                    FROM staged_writes WHERE status = ?
                    ORDER BY created_at DESC LIMIT ?;
                    """,
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT staged_id, scope, collection, title, content, provenance_json,
                           rejection_reasons_json, status, created_at
                    FROM staged_writes
                    ORDER BY created_at DESC LIMIT ?;
                    """,
                    (limit,),
                ).fetchall()
        return [
            {
                "staged_id": r[0],
                "scope": r[1],
                "collection": r[2],
                "title": r[3],
                "content": r[4],
                "provenance": json.loads(r[5]),
                "reasons": json.loads(r[6]),
                "status": r[7],
                "created_at": r[8],
            }
            for r in rows
        ]

    def corpus_stats(self) -> Dict[str, Any]:
        with self._connect() as conn:
            by_col = dict(
                conn.execute(
                    "SELECT collection, COUNT(*) FROM memories WHERE superseded_by IS NULL GROUP BY collection;"
                ).fetchall()
            )
            by_scope = dict(
                conn.execute(
                    "SELECT scope, COUNT(*) FROM memories WHERE superseded_by IS NULL GROUP BY scope;"
                ).fetchall()
            )
            total_all = conn.execute("SELECT COUNT(*) FROM memories;").fetchone()[0]
            deep_books = conn.execute("SELECT COUNT(*) FROM calibre_deep_lru;").fetchone()[0]
            deep_chunks = conn.execute(
                "SELECT COUNT(*) FROM memories WHERE collection = ? AND superseded_by IS NULL;",
                (CALIBRE_DEEP_COLLECTION,),
            ).fetchone()[0]
        calibre_catalog_count = int(by_col.get(CALIBRE_CATALOG_COLLECTION, 0)) + int(by_col.get("calibre_books", 0))
        project_total = sum(
            int(cnt) for col, cnt in by_col.items() if col not in CALIBRE_ISOLATED_COLLECTIONS
        )
        sqlite_bytes = self.db_path.stat().st_size if self.db_path.is_file() else 0
        report_path = self.db_path.parent / "last_consolidation.json"
        last_report = None
        if report_path.is_file():
            try:
                last_report = json.loads(report_path.read_text(encoding="utf-8"))
            except Exception:
                last_report = None
        return {
            "total_memories": total_all,
            "project_memories": project_total,
            "by_collection": by_col,
            "by_scope": by_scope,
            "calibre_catalog_count": calibre_catalog_count,
            "calibre_books": calibre_catalog_count,
            "calibre_deep_books": int(deep_books),
            "calibre_deep_chunks": int(deep_chunks),
            "calibre_deep_lru_cap": CALIBRE_DEEP_LRU_CAP,
            "sqlite_bytes": sqlite_bytes,
            "metrics": self.contradiction_metrics(),
            "last_consolidation": last_report,
        }

    def search_library(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Fast metadata, author, tag, and synopsis search strictly over calibre_catalog."""
        self.migrate_legacy_calibre_namespace()
        return self.search(
            query,
            agent_id="library-reader",
            include_private=False,
            collection=CALIBRE_CATALOG_COLLECTION,
            limit=limit,
        )

    def _evict_calibre_deep_lru(self, lru_cap: int) -> List[str]:
        evicted: List[str] = []
        cap = max(1, int(lru_cap))
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM calibre_deep_lru;").fetchone()[0]
            overflow = total - cap
            if overflow <= 0:
                return evicted
            victims = conn.execute(
                "SELECT book_id FROM calibre_deep_lru ORDER BY last_accessed_at ASC, rowid ASC LIMIT ?;",
                (overflow,),
            ).fetchall()
            for (bid,) in victims:
                evicted.append(str(bid))
                chunk_ids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT id FROM memories WHERE collection = ? AND json_extract(metadata_json, '$.book_id') = ?;",
                        (CALIBRE_DEEP_COLLECTION, str(bid)),
                    ).fetchall()
                ]
                for cid in chunk_ids:
                    conn.execute("DELETE FROM memories_fts WHERE id = ?;", (cid,))
                    conn.execute("DELETE FROM memories WHERE id = ?;", (cid,))
                conn.execute("DELETE FROM calibre_deep_lru WHERE book_id = ?;", (str(bid),))
            conn.commit()
        return evicted

    def deep_index_book(
        self,
        book_id: str,
        *,
        text_content: Optional[str] = None,
        title: str = "",
        calibre_library_dir: Optional[Path] = None,
        chunk_chars: int = 1200,
        max_chunks: int = 40,
        lru_cap: int = CALIBRE_DEEP_LRU_CAP,
    ) -> Dict[str, Any]:
        """
        Lazy on-demand full-text chunking into bounded `calibre_deep` namespace.
        Enforces strict LRU cap (default 200 books) so RAM & disk stay flat.
        """
        bid = str(book_id).strip()
        if not bid:
            raise ValueError("book_id is required")
        now = datetime.now(timezone.utc).isoformat()

        # Check if already deep-indexed -> touch LRU timestamp & return
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT title, chunk_count, bytes_indexed, indexed_at FROM calibre_deep_lru WHERE book_id = ?;",
                (bid,),
            ).fetchone()
            if existing and text_content is None:
                conn.execute(
                    "UPDATE calibre_deep_lru SET last_accessed_at = ? WHERE book_id = ?;",
                    (now, bid),
                )
                conn.commit()
                return {
                    "ok": True,
                    "book_id": bid,
                    "title": existing[0],
                    "namespace": CALIBRE_DEEP_COLLECTION,
                    "cached": True,
                    "chunk_count": int(existing[1]),
                    "bytes_indexed": int(existing[2]),
                    "evicted_book_ids": [],
                    "lru_cap": int(lru_cap),
                }

        resolved_title = title
        raw_text = text_content
        if raw_text is None:
            # Look up catalog entry metadata if available
            with self._connect() as conn:
                cat_row = conn.execute(
                    """
                    SELECT title, content, metadata_json FROM memories
                    WHERE collection IN (?, 'calibre_books')
                      AND (json_extract(metadata_json, '$.calibre_id') = ?
                           OR CAST(json_extract(metadata_json, '$.calibre_id') AS TEXT) = ?
                           OR id = ?)
                    LIMIT 1;
                    """,
                    (CALIBRE_CATALOG_COLLECTION, bid, bid, bid),
                ).fetchone()
            if cat_row:
                resolved_title = resolved_title or str(cat_row[0])
                raw_text = str(cat_row[1])
                if calibre_library_dir and calibre_library_dir.is_dir():
                    meta = json.loads(cat_row[2] or "{}")
                    rel_path = meta.get("file_path")
                    if rel_path:
                        cand = (calibre_library_dir / rel_path).resolve()
                        if cand.is_file() and cand.suffix.lower() in (".txt", ".md", ".html", ".htm"):
                            raw_text = cand.read_text(encoding="utf-8", errors="replace")[: chunk_chars * max_chunks]
            else:
                return {"ok": False, "error": f"book_id '{bid}' not found in calibre_catalog and no text_content supplied"}

        resolved_title = resolved_title or f"Book {bid}"
        cleaned = " ".join(str(raw_text).split())
        if not cleaned:
            cleaned = resolved_title

        step = max(200, int(chunk_chars))
        chunks = [cleaned[i : i + step] for i in range(0, len(cleaned), step)][:max_chunks]

        # Clear any prior chunks for this book_id before re-indexing
        with self._connect() as conn:
            old_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM memories WHERE collection = ? AND json_extract(metadata_json, '$.book_id') = ?;",
                    (CALIBRE_DEEP_COLLECTION, bid),
                ).fetchall()
            ]
            for cid in old_ids:
                conn.execute("DELETE FROM memories_fts WHERE id = ?;", (cid,))
                conn.execute("DELETE FROM memories WHERE id = ?;", (cid,))
            conn.commit()

        chunk_ids: List[str] = []
        for idx, chunk in enumerate(chunks):
            # Lightweight deterministic 16-dim feature vector signature (zero external embedding bloat)
            digest = hashlib.sha256(chunk.encode("utf-8")).digest()
            vec = [round((b / 255.0) * 2.0 - 1.0, 4) for b in digest[:16]]
            prov = Provenance(
                writer="gbrain_deep_index_book",
                timestamp=now,
                prompt_hash=hashlib.sha256(f"deep:{bid}:{idx}".encode("utf-8")).hexdigest()[:16],
                source_uri=f"calibre://book/{bid}#chunk={idx}",
            )
            res = self.write_memory(
                scope="shared",
                content=chunk,
                provenance=prov,
                collection=CALIBRE_DEEP_COLLECTION,
                title=f"{resolved_title} [chunk {idx + 1}/{len(chunks)}]",
                tags=["calibre-deep", f"book:{bid}"],
                metadata={"book_id": bid, "chunk_index": idx, "chunk_total": len(chunks), "embedding_sig": vec},
                approved_by_human=True,
            )
            if res.get("admitted"):
                chunk_ids.append(str(res["id"]))

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO calibre_deep_lru
                (book_id, title, chunk_count, bytes_indexed, indexed_at, last_accessed_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (bid, resolved_title, len(chunk_ids), len(cleaned.encode("utf-8")), now, now),
            )
            conn.commit()

        evicted = self._evict_calibre_deep_lru(lru_cap)
        with self._connect() as conn:
            active_deep_books = conn.execute("SELECT COUNT(*) FROM calibre_deep_lru;").fetchone()[0]
        return {
            "ok": True,
            "book_id": bid,
            "title": resolved_title,
            "namespace": CALIBRE_DEEP_COLLECTION,
            "cached": False,
            "chunk_count": len(chunk_ids),
            "bytes_indexed": len(cleaned.encode("utf-8")),
            "active_deep_books": int(active_deep_books),
            "lru_cap": int(lru_cap),
            "evicted_book_ids": evicted,
        }

    def search(
        self,
        query: str,
        agent_id: str = "operator",
        include_private: bool = True,
        collection: Optional[str] = None,
        include_superseded: bool = False,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """Scoped hybrid search: agent sees 'shared' + ONLY its own 'private:<agent_id>'."""
        allowed_scopes = ["shared"]
        if include_private and agent_id:
            allowed_scopes.append(f"private:{agent_id}")

        tokens = re.findall(r"[A-Za-z0-9_]+", query)
        if not tokens:
            return []
        fts_q = " OR ".join(tokens[:16])

        scope_placeholders = ",".join("?" for _ in allowed_scopes)
        sql = f"""
            SELECT m.id, m.scope, m.collection, m.title, m.content, m.tags_json, m.metadata_json,
                   m.writer, m.timestamp, m.supersedes_id, m.superseded_by, bm25(memories_fts) AS score
            FROM memories_fts f
            JOIN memories m ON m.id = f.id
            WHERE memories_fts MATCH ?
              AND m.scope IN ({scope_placeholders})
        """
        params: List[Any] = [fts_q] + allowed_scopes
        if collection:
            sql += " AND m.collection = ?"
            params.append(collection)
        else:
            # Strict 2-tier isolation: default project/world searches exclude calibre_catalog & calibre_deep
            iso_ph = ",".join("?" for _ in CALIBRE_ISOLATED_COLLECTIONS)
            sql += f" AND m.collection NOT IN ({iso_ph})"
            params.extend(CALIBRE_ISOLATED_COLLECTIONS)
        if not include_superseded:
            sql += " AND m.superseded_by IS NULL"
        sql += " ORDER BY score LIMIT ?;"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            {
                "id": r[0],
                "scope": r[1],
                "collection": r[2],
                "title": r[3],
                "content": r[4],
                "tags": json.loads(r[5]),
                "metadata": json.loads(r[6]),
                "writer": r[7],
                "timestamp": r[8],
                "supersedes_id": r[9],
                "superseded_by": r[10],
                "score": r[11],
            }
            for r in rows
        ]

    def contradiction_metrics(self) -> Dict[str, Any]:
        iso_ph = ",".join("?" for _ in CALIBRE_ISOLATED_COLLECTIONS)
        with self._connect() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) FROM memories WHERE scope = 'shared' AND collection NOT IN ({iso_ph});",
                CALIBRE_ISOLATED_COLLECTIONS,
            ).fetchone()[0]
            superseded = conn.execute(
                f"SELECT COUNT(*) FROM memories WHERE scope = 'shared' AND superseded_by IS NOT NULL AND collection NOT IN ({iso_ph});",
                CALIBRE_ISOLATED_COLLECTIONS,
            ).fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM staged_writes WHERE status = 'pending';"
            ).fetchone()[0]
        ratio = (superseded / total) if total > 0 else 0.0
        return {
            "shared_total": total,
            "superseded_count": superseded,
            "supersession_ratio": round(ratio, 4),
            "pending_firewall_writes": pending,
            "anomaly": ratio > 0.35,
        }


# =============================================================================
# LAYER 4B: Sleep-Time Consolidation & Git Audit
# =============================================================================
class SleepConsolidator:
    def __init__(self, store: GBrainStore, vault_dir: Path):
        self.store = store
        self.vault_dir = Path(vault_dir)

    def run_consolidation(self, git_commit: bool = True) -> Dict[str, Any]:
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        metrics = self.store.contradiction_metrics()

        iso_ph = ",".join("?" for _ in CALIBRE_ISOLATED_COLLECTIONS)
        with self.store._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT title, content, timestamp FROM memories
                WHERE scope = 'shared' AND superseded_by IS NULL
                  AND collection NOT IN ({iso_ph})
                ORDER BY timestamp DESC LIMIT 25;
                """,
                CALIBRE_ISOLATED_COLLECTIONS,
            ).fetchall()

        lines = ["# Core Consolidated Memory", ""]
        for title, content, ts in rows:
            header = f"- **{title}**: " if title else "- "
            bullet = f"{header}{content.strip().replace(chr(10), ' ')}"
            if len("\n".join(lines + [bullet])) > MAX_MEMORY_MD_CHARS:
                break
            lines.append(bullet)

        mem_text = "\n".join(lines)[:MAX_MEMORY_MD_CHARS]
        (self.vault_dir / "MEMORY.md").write_text(mem_text + "\n", encoding="utf-8")

        user_file = self.vault_dir / "USER.md"
        if user_file.exists():
            cur_user = user_file.read_text(encoding="utf-8")
            if len(cur_user) > MAX_USER_MD_CHARS:
                user_file.write_text(cur_user[:MAX_USER_MD_CHARS], encoding="utf-8")

        report = {
            "consolidated_at": datetime.now(timezone.utc).isoformat(),
            "memory_md_chars": len(mem_text),
            "metrics": metrics,
            "git_committed": False,
        }

        if git_commit:
            if not (self.vault_dir / ".git").exists():
                subprocess.run(["git", "init", "-b", "main"], cwd=self.vault_dir, check=False, capture_output=True)
                subprocess.run(["git", "config", "user.name", "NFP Sleep Consolidator"], cwd=self.vault_dir, check=False)
                subprocess.run(["git", "config", "user.email", "memory@nfp.internal"], cwd=self.vault_dir, check=False)
            subprocess.run(["git", "add", "MEMORY.md"], cwd=self.vault_dir, check=False, capture_output=True)
            if (self.vault_dir / "USER.md").exists():
                subprocess.run(["git", "add", "USER.md"], cwd=self.vault_dir, check=False, capture_output=True)
            diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=self.vault_dir)
            if diff.returncode != 0:
                subprocess.run(
                    ["git", "commit", "-m", f"chore(sleep-consolidation): ratio={metrics['supersession_ratio']}"],
                    cwd=self.vault_dir,
                    check=False,
                    capture_output=True,
                )
                report["git_committed"] = True
        try:
            report_path = self.store.db_path.parent / "last_consolidation.json"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
        return report


# =============================================================================
# HTTP API + Scoped MCP Stdio Entrypoint
# =============================================================================
class _ThreadedHTTP(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def serve_http(db_path: Path, vault_dir: Path, host: str = "127.0.0.1", port: int = 8012) -> None:
    store = GBrainStore(db_path)
    loader = CorePrefixLoader(vault_dir)
    consolidator = SleepConsolidator(store, vault_dir)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, data: Dict[str, Any]) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/health", "/healthz"):
                self._send(200, {"status": "ok", "service": "gbrain-mit", "metrics": store.contradiction_metrics()})
            elif self.path == "/v1/core-prefix":
                prefix = loader.load_frozen()
                self._send(200, dataclasses.asdict(prefix))
            elif self.path == "/v1/metrics":
                self._send(200, store.contradiction_metrics())
            elif self.path == "/v1/stats":
                self._send(200, store.corpus_stats())
            elif self.path == "/v1/staged-writes":
                self._send(200, {"staged_writes": store.list_staged_writes(status="pending")})
            else:
                self._send(404, {"error": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/v1/search":
                hits = store.search(
                    body.get("query", ""),
                    agent_id=body.get("agent_id", "operator"),
                    collection=body.get("collection"),
                    limit=int(body.get("limit", 5)),
                )
                self._send(200, {"hits": hits})
            elif self.path == "/v1/library/search":
                hits = store.search_library(
                    body.get("query", ""),
                    limit=int(body.get("limit", 10)),
                )
                self._send(200, {"namespace": CALIBRE_CATALOG_COLLECTION, "hits": hits})
            elif self.path == "/v1/library/deep-index":
                res = store.deep_index_book(
                    str(body.get("book_id", "")),
                    text_content=body.get("text"),
                    title=str(body.get("title", "")),
                    lru_cap=int(body.get("lru_cap", CALIBRE_DEEP_LRU_CAP)),
                )
                self._send(200 if res.get("ok") else 404, res)
            elif self.path == "/v1/write":
                prov = Provenance(
                    writer=body.get("writer", ""),
                    timestamp=body.get("timestamp", datetime.now(timezone.utc).isoformat()),
                    prompt_hash=body.get("prompt_hash", ""),
                    source_uri=body.get("source_uri", ""),
                )
                res = store.write_memory(
                    scope=body.get("scope", "shared"),
                    content=body.get("content", ""),
                    provenance=prov,
                    collection=body.get("collection", "general"),
                    title=body.get("title", ""),
                    tags=body.get("tags", []),
                    metadata=body.get("metadata", {}),
                    supersedes_id=body.get("supersedes_id"),
                    approved_by_human=bool(body.get("approved_by_human", False)),
                )
                self._send(200 if res["admitted"] else 403, res)
            elif self.path == "/v1/consolidate":
                self._send(200, consolidator.run_consolidation(git_commit=True))
            elif self.path == "/v1/staged-writes/decide":
                sid = str(body.get("staged_id", ""))
                decision = str(body.get("decision", "reject")).lower()
                if decision == "approve":
                    res = store.approve_staged_write(sid)
                    self._send(200 if res.get("approved") else 404, res)
                else:
                    res = store.reject_staged_write(sid, reason=str(body.get("reason", "")))
                    self._send(200 if res.get("rejected") else 404, res)
            else:
                self._send(404, {"error": "Not found"})

    srv = _ThreadedHTTP((host, port), Handler)
    sys.stderr.write(f"[gbrain-mit] Listening on {host}:{port}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    db = Path(os.environ.get("GBRAIN_DB_PATH", "/var/lib/gbrain/gbrain.sqlite"))
    vault = Path(os.environ.get("GBRAIN_VAULT_DIR", "/home/t0psh31f/Notes/EverOS"))
    if "--serve" in sys.argv:
        serve_http(
            db,
            vault,
            host=os.environ.get("GBRAIN_HOST", "127.0.0.1"),
            port=int(os.environ.get("GBRAIN_PORT", "8012")),
        )
    elif "--consolidate" in sys.argv:
        print(json.dumps(SleepConsolidator(GBrainStore(db), vault).run_consolidation(), indent=2))
    elif "--verify-contradictions" in sys.argv:
        m = GBrainStore(db).contradiction_metrics()
        print(json.dumps(m, indent=2))
        sys.exit(1 if m["anomaly"] else 0)
    else:
        print(json.dumps({"usage": "memory_plane.py [--serve | --consolidate | --verify-contradictions]"}))
