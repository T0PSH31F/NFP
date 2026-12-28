#!/usr/bin/env python3
"""Projects, Work Receipts, Grill-Me Decision Inbox, Starvox-64 Alerts & 6h Hermes Summaries.

Shared module imported by agent_oversight.py and invoked on a 6-hour systemd timer
(00:00, 06:00, 12:00, 18:00) to write Obsidian-ready summaries to ~/Notes/EverOS/summaries/.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SUMMARIES_DIR = Path(os.environ.get("HERMES_SUMMARIES_DIR", "/home/t0psh31f/Notes/EverOS/summaries"))
DECISIONS_DIR = Path(os.environ.get("HERMES_DECISIONS_DIR", "/home/t0psh31f/Notes/EverOS/decisions"))
AGENT_PROJECTS_ROOT = Path(os.environ.get("HERMES_PROJECTS_DIR", "/home/t0psh31f/Notes/EverOS/projects"))
STARVOX_BIN = Path(os.environ.get("STARVOX_64_BIN", "/run/current-system/sw/bin/starvox-64"))
GLADOS_TTS_BIN = Path(os.environ.get("GLADOS_TTS_BIN", "/home/t0psh31f/.local/bin/glados-tts-cli"))
NTFY_URL = os.environ.get("NTFY_OVERSIGHT_URL", "http://127.0.0.1:8099/nfp-oversight")
VOICE_URL = os.environ.get("STARVOX_64_URL", "http://127.0.0.1:8880").rstrip("/")


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp.{os.getpid()}.{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def speak_starvox(text: str, blocking: bool = False) -> dict[str, Any]:
    """Announce via Starvox-64 (:8880 active fleet persona) with GLaDOS fallback."""
    clean = re.sub(r"\s+", " ", text).strip()[:280]
    if not clean:
        return {"ok": False, "engine": "none"}

    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(k, None)

    for label, cmd in [
        ("starvox-64", [str(STARVOX_BIN), "speak", clean]),
        ("glados-tts-cli", [str(GLADOS_TTS_BIN), clean]),
    ]:
        if Path(cmd[0]).exists() and os.access(cmd[0], os.X_OK):
            try:
                if blocking:
                    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
                    if proc.returncode == 0:
                        return {"ok": True, "engine": label}
                else:
                    subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return {"ok": True, "engine": label}
            except Exception:
                continue
    return {"ok": False, "engine": "unavailable"}


def get_active_starvox_persona() -> dict[str, Any]:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{VOICE_URL}/v1/persona", timeout=2) as r:
            if r.status == 200:
                raw = json.loads(r.read().decode("utf-8", "replace"))
                inner = raw.get("persona") if isinstance(raw.get("persona"), dict) else raw
                return {
                    "id": inner.get("id") or raw.get("active_persona") or "glados",
                    "name": inner.get("name") or raw.get("active_persona") or "Starvox-64",
                    "universe": inner.get("universe", ""),
                    "tts_engine": inner.get("tts_engine", ""),
                }
    except Exception:
        pass
    return {"id": "unknown", "name": "Starvox-64"}


# ==============================================================================
# Projects, Goals, Subtasks & Receipts
# ==============================================================================
def _seed_projects() -> list[dict[str, Any]]:
    now = utc_now_iso()
    return [
        {
            "id": "proj-agent-fleet",
            "name": "NFP Automated Agent Fleet & Control Plane",
            "goal": "Operate a 24/7 self-healing, non-blocking Hermes + Pi + Jev + NanoGPT fleet under strict daily token budgets with full human oversight.",
            "repo_path": "/home/t0psh31f/Clan/NFP",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-nanogpt-routing",
                    "title": "Wire NanoGPT subscription into ExtremeRouter combos & 30m optimizer",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "Fixed line continuation in extreme-router.nix, synced connection baseUrl to /api/subscription/v1, added NanoGPT legs to fleet-eval-optimizer.py. 6/6 NanoGPT legs verified with tool calling.",
                        "files_changed": [
                            "layers/70-agents/78-llm-routers/extreme-router.nix",
                            "layers/70-agents/78-llm-routers/extreme-router-combos.py",
                            "layers/70-agents/78-llm-routers/fleet-eval-optimizer.py",
                        ],
                        "artifacts": ["eval-status.json (fleet-architect -> kimi-k2.7-code)"],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-hermes-yaml",
                    "title": "Fix Hermes /etc/hermes/config.yaml parse error, mcptoon serve & ratchet spin",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "Repaired line 280 YAML indentation, dropped invalid --format flag from mcptoon serve, paused 11MB ratchet loop, added 3-fail circuit breaker and daily bounded sessions.",
                        "files_changed": [
                            "layers/70-agents/71-harness/hermes/hermes.nix",
                            "layers/70-agents/76-orchestrators/hermes-ratchet.py",
                            "feature_list.json",
                        ],
                        "artifacts": ["1h prompt:completion ratio dropped 6,552:1 -> 52:1"],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-nod-install",
                    "title": "Install Nod by n8n Labs (v0.11.1) & declare NixOS module",
                    "owner": "agy",
                    "priority": "P1",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "SHA256-verified and installed io.n8n.Nod Flatpak on luffy, created declarative layers/70-agents/71-harness/nod.nix with optional :4310 self-host compose stack & clan vars.",
                        "files_changed": [
                            "layers/70-agents/71-harness/nod.nix",
                            "machines/luffy/default.nix",
                            "machines/sanji/default.nix",
                            "layers/00-cyberia/01-docs/ports.md",
                        ],
                        "artifacts": ["io.n8n.Nod (Flatpak)", "nod-desktop", "nod-install-desktop"],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-control-plane",
                    "title": "Deploy Agent Control Plane (:3102), receipts, grill-me inbox & 6h Starvox summaries",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "Deployed full sidebar Control Plane on luffy:3102 (agent-oversight.nfp.nix) with decimal-million token caps, runtime circuit breakers, work-stealing scheduler, project receipts, grill-me preference cards, and 6h Starvox-64 summaries.",
                        "files_changed": [
                            "layers/70-agents/77-dash-desk-ui/agent_oversight.py",
                            "layers/70-agents/77-dash-desk-ui/oversight_summary.py",
                            "layers/70-agents/77-dash-desk-ui/agent-oversight.nix",
                        ],
                        "artifacts": ["http://agent-oversight.nfp.nix", "hermes-6h-summary.timer"],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-sanji-deploy",
                    "title": "Deploy evaluated NFP updates & Nod Flatpak to sanji workstation",
                    "owner": "pi",
                    "priority": "P2",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-x402-wallet",
                    "title": "Provision X402_PAY_TO_ADDRESS for AgentaFlow Gateway (:8402)",
                    "owner": "pi",
                    "priority": "P1",
                    "state": "waiting_human",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
        {
            "id": "proj-books-factory",
            "name": "Autonomous Books Publishing Factory",
            "goal": "Produce, slop-audit, verify citations, render diagrams, compile, and launch all digital guides across Gumroad, agentaflow.space, KDP, and Etsy.",
            "repo_path": "/home/t0psh31f/Projects/Autonomous_Income/Books",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-book-sl",
                    "title": "Streaming Liberation Suite 2026 v1.2 — integrate RapidSeedbox & compile",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "Integrated RapidSeedbox partner link (aff=2347), cleared real-debrid placeholder, repaired figures symlink, passed QA gate with 0 placeholders.",
                        "files_changed": [
                            "Streaming_Liberation/book/01-Master-Manuscript/Streaming-Liberation-2026-Master-Guide.md",
                            "Streaming_Liberation/scripts/build_book.py",
                            "Streaming_Liberation/suite/7-Updates-And-Changelog/CHANGELOG_v1.2.md",
                        ],
                        "artifacts": [
                            "Streaming-Liberation-2026_6x9-print.pdf (202p)",
                            "Streaming-Liberation-2026_Letter-digital.pdf (153p)",
                            "Streaming-Liberation-2026.epub",
                            "Streaming-Liberation-Suite-2026-v1.2.zip (6.1M)",
                        ],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-book-crypto",
                    "title": "Zero-to-Stack Crypto Income Guide v1.0.0 — citations, D2 diagrams, compile",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "6,696 words across 5 chapters, 100/100 slop audit, 8/8 verified claims, 2 rendered D2 PNG diagrams, 0 raw placeholders.",
                        "files_changed": [
                            "crypto-zero-to-stack-guide/book.yaml",
                            "crypto-zero-to-stack-guide/roadmap.yaml",
                            "crypto-zero-to-stack-guide/claims.jsonl",
                            "crypto-zero-to-stack-guide/manuscript/*.md",
                        ],
                        "artifacts": [
                            "crypto-zero-to-stack-guide-v1.0.0.pdf (23p)",
                            "crypto-zero-to-stack-guide-v1.0.0.epub",
                            "crypto-zero-to-stack-guide-bundle-v1.0.0.zip",
                        ],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-book-promo",
                    "title": "Promo & Referral Chain Guide v1.0.0 — expand 7 chapters, citations, compile",
                    "owner": "agy",
                    "priority": "P0",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "antigravity",
                        "at": now,
                        "summary": "Expanded from 3,015 stub words to 12,495 words across 7 chapters, 100/100 slop audit, 8/8 verified claims, 2 rendered D2 SVG diagrams.",
                        "files_changed": [
                            "promo-chain-guide/book.yaml",
                            "promo-chain-guide/roadmap.yaml",
                            "promo-chain-guide/claims.jsonl",
                            "promo-chain-guide/manuscript/*.md",
                        ],
                        "artifacts": [
                            "promo-chain-guide-v1.0.0.pdf (42p)",
                            "promo-chain-guide-v1.0.0.epub",
                            "promo-chain-guide-bundle-v1.0.0.zip",
                        ],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-book-outbox",
                    "title": "HITL approval & storefront launch for Stealth Market Odds Pack ($29)",
                    "owner": "hermes",
                    "priority": "P1",
                    "state": "waiting_human",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-book-affiliates",
                    "title": "Harvest remaining partner links (Surfshark, Proton, PIA, TorGuard) when replies arrive",
                    "owner": "hermes",
                    "priority": "P2",
                    "state": "waiting_human",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
        {
            "id": "proj-crypto-ops",
            "name": "Agent 1 — Zero-Capital Crypto & Compounding Strategist",
            "goal": "Continuously discover, vet ROI/risk, compound zero-capital crypto into higher yield tiers, log receipts in crypto-ledger.md, and feed verified research into crypto-zero-to-stack-guide.",
            "repo_path": "/home/t0psh31f/Notes/EverOS",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-crypto-ledger",
                    "title": "Daily zero-capital crypto discovery & ledger update",
                    "owner": "pi",
                    "priority": "P1",
                    "state": "done",
                    "updated_at": now,
                    "receipt": {
                        "by": "pi",
                        "at": now,
                        "summary": "Completed scheduled pi-crypto cycle and appended vetted opportunities to ~/Notes/EverOS/crypto-ledger.md.",
                        "files_changed": ["~/Notes/EverOS/crypto-ledger.md"],
                        "artifacts": ["pi-crypto-cycle (every 2h)"],
                        "tokens_used": 0,
                    },
                },
                {
                    "id": "st-crypto-next",
                    "title": "Compile Tier 0->Tier 2 crypto compounding playbook into crypto-zero-to-stack-guide/research_feed.md",
                    "owner": "pi",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
        {
            "id": "proj-promo-ops",
            "name": "Agent 2 — Promo, Intro-Offer & Bankroll-Ladder Strategist",
            "goal": "Research regulated intro offers, free packs, referral chains, and matched-play bankroll compounding ($0 -> $100 -> $500 -> $2,000+) via Camoufox; queue exact Human-Hands Action Cards for phone/KYC steps and enrich promo-chain-guide.",
            "repo_path": "/home/t0psh31f/Projects/Autonomous_Income/Books/promo-chain-guide",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-promo-tier0",
                    "title": "Research & EV-rank top Tier 0 ($0 seed) free-pack, daily sweeps & zero-deposit referral offers into promo-ledger.md",
                    "owner": "hermes",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-promo-tier1",
                    "title": "Build Tier 1 ($100->$500) regulated Bet-&-Get & fintech welcome-offer sequence with playthrough math in promo-chain-guide/research_feed.md",
                    "owner": "hermes",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
        {
            "id": "proj-freelance-ops",
            "name": "Agent 3 — Freelance Automation & Fast-Payout Lead Hunter",
            "goal": "Source high-fit freelance automation, n8n/Nod, self-hosted AI & VPS install gigs with fast/upfront payouts; draft tailored proposals in freelance-pipeline.md and queue ready-to-send Human-Hands cards.",
            "repo_path": "/home/t0psh31f/Notes/EverOS",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-freelance-menu",
                    "title": "Finalize 4 productized fast-payout install packages (n8n/Nod, VPS/Tailscale, Private AI Router, Scrapers) in freelance-pipeline.md",
                    "owner": "hermes",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-freelance-scan",
                    "title": "Scan public automation boards & paid bounties for 3+ upfront/escrow gigs and draft tailored proposals",
                    "owner": "hermes",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
        {
            "id": "proj-web-storefront",
            "name": "Agent 4 — Digital Storefront (agentaflow.space) & Portfolio/Blog (lovelain.lol)",
            "goal": "Build and polish the agentaflow.space digital storefront (books + freelance packages) and enhance lovelain.lol with a crisp engineering portfolio, hire CTA, and technical blog/build-log.",
            "repo_path": "/home/t0psh31f/Projects/agentaflow-gateway",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "subtasks": [
                {
                    "id": "st-web-storefront-ui",
                    "title": "Build clean product catalog & landing storefront pages for agentaflow.space (3 compiled guides + 4 automation packages)",
                    "owner": "pi",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-web-lovelain-portfolio",
                    "title": "Add Services/Portfolio showcase, Hire CTA, and static Technical Blog section to lovelain.lol (layers/20-services/21-networking/portal/)",
                    "owner": "pi",
                    "priority": "P1",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
                {
                    "id": "st-web-first-posts",
                    "title": "Draft 2 grounded technical blog posts (NFP Zero-Marginal-Cost AI Fleet & Building an Autonomous Books Factory) for lovelain.lol",
                    "owner": "pi",
                    "priority": "P2",
                    "state": "queued",
                    "updated_at": now,
                    "receipt": None,
                },
            ],
        },
    ]


AGENT_FOLDER_MAP: dict[str, str] = {
    "proj-crypto-ops": "01-crypto-compounding",
    "proj-promo-ops": "02-promo-bankroll-ladder",
    "proj-freelance-ops": "03-freelance-automation",
    "proj-web-storefront": "04-storefront-and-portfolio",
    "proj-books-factory": "05-books-and-affiliates",
}


def record_agent_folder_update(project_id: str, title: str, by: str, body: str) -> str | None:
    """Write a dated update file into the agent's dedicated project folder (`updates/`) and append to `progress.md`."""
    folder_name = AGENT_FOLDER_MAP.get(project_id)
    if not folder_name:
        return None
    pdir = AGENT_PROJECTS_ROOT / folder_name
    try:
        for sub in ("notes", "updates", "work"):
            (pdir / sub).mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
        iso = utc_now_iso()
        upd_file = pdir / "updates" / f"{stamp}.md"
        upd_file.write_text(
            f"---\ndate: {iso}\nproject: {folder_name}\nagent: {by}\ntitle: {title}\n---\n\n"
            f"# {title}\n\n{body.strip()}\n",
            encoding="utf-8",
        )
        prog_file = pdir / "progress.md"
        one_liner = re.sub(r"\s+", " ", body).strip()[:220]
        with prog_file.open("a", encoding="utf-8") as fh:
            fh.write(f"- `{stamp}` **@{by}** — **{title}**: {one_liner} (`updates/{stamp}.md`)\n")
        return str(upd_file)
    except OSError:
        return None


def load_projects(data_dir: Path) -> list[dict[str, Any]]:
    p = data_dir / "projects.json"
    if not p.exists():
        seeded = _seed_projects()
        atomic_write_json(p, seeded)
        return seeded
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, list):
            return []
        # Ensure new core mission projects and dedicated agent folder paths stay synced
        existing_ids = {x.get("id") for x in d}
        changed = False
        for seed in _seed_projects():
            if seed["id"] not in existing_ids:
                d.append(seed)
                changed = True
        for item in d:
            fname = AGENT_FOLDER_MAP.get(item.get("id", ""))
            if fname:
                expected_folder = str(AGENT_PROJECTS_ROOT / fname)
                if item.get("notes_dir") != expected_folder:
                    item["notes_dir"] = expected_folder
                    changed = True
                if item.get("id") in ("proj-crypto-ops", "proj-promo-ops", "proj-freelance-ops") and item.get("repo_path") != expected_folder:
                    item["repo_path"] = expected_folder
                    changed = True
        if changed:
            atomic_write_json(p, d)
        return d
    except Exception:
        return []


def save_projects(data_dir: Path, projects: list[dict[str, Any]]) -> None:
    atomic_write_json(data_dir / "projects.json", projects)


def create_project(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    goal = str(payload.get("goal", "")).strip()
    if not name or not goal:
        raise ValueError("Project name and overall goal are required.")
    now = utc_now_iso()
    proj = {
        "id": f"proj-{uuid.uuid4().hex[:8]}",
        "name": name[:120],
        "goal": goal[:600],
        "repo_path": str(payload.get("repo_path", "/home/t0psh31f/Clan/NFP")).strip(),
        "status": "active",
        "created_at": now,
        "updated_at": now,
        "subtasks": [],
    }
    projects = load_projects(data_dir)
    projects.insert(0, proj)
    save_projects(data_dir, projects)
    return proj


def add_subtask(data_dir: Path, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ValueError("Subtask title is required.")
    projects = load_projects(data_dir)
    proj = next((x for x in projects if x["id"] == project_id), None)
    if not proj:
        raise ValueError(f"Project '{project_id}' not found.")
    now = utc_now_iso()
    st = {
        "id": f"st-{uuid.uuid4().hex[:8]}",
        "title": title[:160],
        "owner": str(payload.get("owner", "pi")).lower(),
        "priority": str(payload.get("priority", "P1")).upper(),
        "state": "queued",
        "updated_at": now,
        "receipt": None,
    }
    proj.setdefault("subtasks", []).append(st)
    proj["updated_at"] = now
    save_projects(data_dir, projects)
    return st


def complete_subtask_with_receipt(
    data_dir: Path,
    project_id: str,
    subtask_id: str,
    by: str,
    summary: str,
    files_changed: list[str] | None = None,
    artifacts: list[str] | None = None,
    tokens_used: int = 0,
    state: str = "done",
) -> dict[str, Any]:
    projects = load_projects(data_dir)
    proj = next((x for x in projects if x["id"] == project_id), None)
    if not proj:
        return {"ok": False, "error": f"Project '{project_id}' not found."}
    st = next((x for x in proj.get("subtasks", []) if x["id"] == subtask_id), None)
    if not st:
        return {"ok": False, "error": f"Subtask '{subtask_id}' not found."}
    now = utc_now_iso()
    st["state"] = state
    st["updated_at"] = now
    if state == "done" or summary:
        st["receipt"] = {
            "by": by or st.get("owner", "agent"),
            "at": now,
            "summary": summary or "Completed.",
            "files_changed": [f.strip() for f in (files_changed or []) if f.strip()],
            "artifacts": [a.strip() for a in (artifacts or []) if a.strip()],
            "tokens_used": int(tokens_used or 0),
        }
    proj["updated_at"] = now
    save_projects(data_dir, projects)
    return {"ok": True, "project": proj["name"], "subtask": st}


def append_project_receipt(
    data_dir: Path,
    project_id: str,
    title: str,
    by: str,
    summary: str,
    files_changed: list[str] | None = None,
    artifacts: list[str] | None = None,
    tokens_used: int = 0,
    state: str = "done",
) -> dict[str, Any]:
    """Append a standalone completed work receipt to a project (used by recurring standing missions & ratchet)."""
    projects = load_projects(data_dir)
    proj = next((x for x in projects if x["id"] == project_id), None)
    if not proj and projects:
        proj = projects[0]
    if not proj:
        return {"ok": False, "error": f"Project '{project_id}' not found."}
    now = utc_now_iso()
    st = {
        "id": f"st-{uuid.uuid4().hex[:8]}",
        "title": title[:160],
        "owner": (by or "pi").lower(),
        "priority": "P1",
        "state": state,
        "updated_at": now,
        "receipt": {
            "by": by or "pi",
            "at": now,
            "summary": summary[:600] or "Standing mission cycle completed.",
            "files_changed": [f.strip() for f in (files_changed or []) if f.strip()],
            "artifacts": [a.strip() for a in (artifacts or []) if a.strip()],
            "tokens_used": int(tokens_used or 0),
        },
    }
    sts = proj.setdefault("subtasks", [])
    sts.append(st)
    # Cap auto-generated standing receipts per project at 40 to prevent unbounded growth
    if len(sts) > 45:
        keep_open = [x for x in sts if x.get("state") != "done"]
        keep_done = [x for x in sts if x.get("state") == "done"][-35:]
        proj["subtasks"] = keep_open + keep_done
    proj["updated_at"] = now
    save_projects(data_dir, projects)
    return {"ok": True, "project": proj["name"], "subtask": st}


def enqueue_books_launch_subtasks(data_dir: Path, chosen_option: str) -> list[dict[str, Any]]:
    """Auto-seed concrete P1 launch-prep subtasks when Erik answers the Book Launch Priority grill-me interview."""
    c = chosen_option.lower()
    planned: list[tuple[str, str]] = []
    if "gumroad" in c or "agentaflow" in c or "all 4" in c:
        planned.append(("Prepare Gumroad & agentaflow.space launch kits (copy, tags, pricing, ZIP check) for Crypto & Promo Guides", "pi"))
    if "kdp" in c or "all 4" in c:
        planned.append(("Prepare Amazon KDP metadata, categories, 6x9 interior & cover specs for Streaming Liberation, Crypto & Promo Guides", "pi"))
    if "etsy" in c or "all 4" in c:
        planned.append(("Prepare Etsy digital download listing pack & preview mockups for all 3 compiled guides", "pi"))
    if "referral" in c or not planned:
        planned.append(("Audit assets/referral_links.yaml across Crypto & Promo Guides and stage swap checklist for Erik", "pi"))

    added: list[dict[str, Any]] = []
    projects = load_projects(data_dir)
    proj = next((p for p in projects if p["id"] == "proj-books-factory"), None)
    if not proj:
        return added
    existing_titles = {s["title"].lower() for s in proj.get("subtasks", [])}
    for title, owner in planned:
        if title.lower() not in existing_titles:
            added.append(add_subtask(data_dir, "proj-books-factory", {"title": title, "owner": owner, "priority": "P1"}))
    return added


def run_standing_mission(mission_name: str, data_dir: Path) -> dict[str, Any]:
    """Execute one bounded, budget-checked cycle of a recurring standing mission and record its receipt."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # Respect runtime budget circuit breaker
    try:
        with opener.open("http://127.0.0.1:3102/api/guardrails", timeout=3) as r:
            g = json.loads(r.read().decode("utf-8", "replace"))
            if g.get("pause_background_workers"):
                return {"ok": False, "skipped": True, "reason": f"Budget circuit breaker active: {'; '.join(g.get('reasons', []))}"}
    except Exception:
        pass

    day = datetime.date.today().isoformat()
    now_hhmm = datetime.datetime.now().strftime("%H:%M")

    if mission_name == "affiliate-hunter":
        pdir = AGENT_PROJECTS_ROOT / "05-books-and-affiliates"
        prompt = (
            f"STANDING MISSION: Hermes Affiliate Reply Hunter (Workspace: {pdir}).\n"
            f"Read {pdir}/mission.md. Keep all research notes in {pdir}/notes/ and working drafts in {pdir}/work/.\n"
            "1. Check Himalaya IMAP mailboxes `lovelainautomations` and `wrighterik77` (`himalaya envelope list --page-size 15`) "
            "for any new replies from Surfshark, Proton/PartnerStack, PIA/Kape, TorGuard, RapidSeedbox, UsenetJunction, or Newshosting.\n"
            "2. DO NOT solve CAPTCHAs or spin if no replies arrived.\n"
            "3. If a NEW affiliate approval URL arrived: log it in your workspace, integrate it into "
            "/home/t0psh31f/Projects/Autonomous_Income/Books/Streaming_Liberation if straightforward, and print `NEW_APPROVAL: <partner> <summary>`.\n"
            "4. Otherwise print a concise 2-line status summary of inbox findings and exit cleanly."
        )
        payload = json.dumps({
            "task": prompt,
            "session_id": f"hermes-affiliate-{day}",
            "cwd": str(pdir),
            "timeout": 200,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8089/v1/delegate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=220) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))
            output = str(res.get("output") or res.get("error") or "").strip()
            has_new = "NEW_APPROVAL:" in output
            summary = output[-380:] if output else f"Inbox checked ({res.get('status')})."
            upd = record_agent_folder_update("proj-books-factory", f"Affiliate Inbox Sweep ({day} {now_hhmm})", "hermes", output or summary)
            rec = append_project_receipt(
                data_dir,
                "proj-books-factory",
                f"Standing Affiliate Inbox Sweep ({day} {now_hhmm})",
                by="hermes",
                summary=summary,
                files_changed=[upd] if upd else [],
                artifacts=["himalaya:lovelainautomations", "himalaya:wrighterik77"],
            )
            if has_new:
                speak_starvox("Hermes affiliate hunter found a new partner approval in your inbox. Check Agent Oversight for details.", blocking=False)
            return {"ok": res.get("status") in ("completed", "accepted", "queued"), "mission": mission_name, "new_approval": has_new, "receipt": rec, "status": res.get("status")}
        except Exception as exc:
            return {"ok": False, "mission": mission_name, "error": str(exc)}

    if mission_name == "books-pipeline":
        books_root = Path("/home/t0psh31f/Projects/Autonomous_Income/Books")
        pytest_bin = books_root / ".venv/bin/pytest"
        checks: list[str] = []
        artifacts: list[str] = []
        ok_all = True
        if pytest_bin.exists():
            proc = subprocess.run([str(pytest_bin), "harness/tests/", "-q"], cwd=str(books_root), capture_output=True, text=True, timeout=30)
            last_ln = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr[:120]
            checks.append(f"pytest: {last_ln}")
            ok_all = ok_all and (proc.returncode == 0)
        for slug, subpath in [
            ("Streaming_Liberation", "Streaming_Liberation/build"),
            ("crypto-zero-to-stack-guide", "crypto-zero-to-stack-guide/dist"),
            ("promo-chain-guide", "promo-chain-guide/dist"),
        ]:
            d = books_root / subpath
            cnt = len([p for p in d.glob("*") if p.is_file() and p.suffix in (".pdf", ".epub", ".zip")]) if d.is_dir() else 0
            checks.append(f"{slug}={cnt} dist files")
            if cnt > 0:
                artifacts.append(f"{slug} ({cnt} bundles)")
        outbox_dir = books_root / "harness/state/outbox/listings"
        pending_out = len(list(outbox_dir.glob("*.json"))) if outbox_dir.is_dir() else 0
        checks.append(f"outbox_staged={pending_out}")
        summary = " · ".join(checks)
        upd = record_agent_folder_update("proj-books-factory", f"Books Factory QA & Bundle Audit ({day} {now_hhmm})", "pi", summary)
        rec = append_project_receipt(
            data_dir,
            "proj-books-factory",
            f"Books Factory QA & Bundle Integrity Check ({day} {now_hhmm})",
            by="pi",
            summary=summary,
            files_changed=[upd] if upd else [],
            artifacts=artifacts,
        )
        return {"ok": ok_all, "mission": mission_name, "summary": summary, "receipt": rec}

    if mission_name == "promo-hunter":
        pdir = AGENT_PROJECTS_ROOT / "02-promo-bankroll-ladder"
        prompt = (
            f"STANDING MISSION: Agent 2 — Promo, Intro-Offer & Bankroll-Ladder Strategist (Dedicated Workspace: {pdir}).\n"
            f"Read {pdir}/mission.md and the last 40 lines of {pdir}/ledger.md.\n"
            f"Keep all offer research notes in {pdir}/notes/ and action drafts in {pdir}/work/.\n"
            "STRICT COMPLIANCE: Strictly legal, regulated, ToS-compliant offers only. NEVER bypass CAPTCHAs/anti-bot checks, NEVER spoof KYC/identity/location, "
            "and NEVER autonomously sign up or place wagers.\n"
            "EXECUTION:\n"
            "1. Research 2-3 high-EV offers for Erik's current bankroll tier (use public sources / Camoufox http://127.0.0.1:9377 for public T&C verification only).\n"
            "2. Calculate exact Expected Value (EV), playthrough/hold math, required deposit/bankroll, and which higher bankroll tier it unlocks.\n"
            f"3. Append a concise dated entry to {pdir}/ledger.md AND guide-ready takeaways to "
            "/home/t0psh31f/Projects/Autonomous_Income/Books/promo-chain-guide/research_feed.md.\n"
            "4. If an offer is verified +EV and ready for Erik's phone/KYC/click, emit one line starting with "
            "`HUMAN_HANDS_READY: <offer name — exact deposit/playthrough/EV & URL>` so it stacks in the Quick Action Box."
        )
        payload = json.dumps({
            "task": prompt,
            "session_id": f"hermes-promo-{day}",
            "cwd": str(pdir),
            "timeout": 220,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8089/v1/delegate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=240) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))
            output = str(res.get("output") or res.get("error") or "").strip()
            upd = record_agent_folder_update("proj-promo-ops", f"Promo & Bankroll-Ladder Cycle ({day} {now_hhmm})", "hermes", output or f"Status: {res.get('status')}")
            rec = append_project_receipt(
                data_dir,
                "proj-promo-ops",
                f"Promo & Bankroll-Ladder Research Cycle ({day} {now_hhmm})",
                by="hermes",
                summary=(output[-380:] if output else f"Promo cycle finished ({res.get('status')})."),
                files_changed=[f"{pdir}/ledger.md", "promo-chain-guide/research_feed.md"] + ([upd] if upd else []),
                artifacts=[f"pi-session:hermes-promo-{day}"],
            )
            m = re.search(r"HUMAN_HANDS_READY:\s*(.+)", output)
            if m:
                try:
                    esc = urllib.request.Request(
                        "http://127.0.0.1:3102/api/tasks/escalate",
                        data=json.dumps({
                            "title": f"[Promo Human Hands] {m.group(1).strip()[:110]}",
                            "question": m.group(1).strip(),
                            "owner": "hermes",
                            "cwd": str(pdir),
                            "risk": "medium",
                            "speak": True,
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    opener.open(esc, timeout=4).close()
                except Exception:
                    pass
            return {"ok": res.get("status") in ("completed", "accepted", "queued"), "mission": mission_name, "human_hands": bool(m), "receipt": rec, "status": res.get("status")}
        except Exception as exc:
            return {"ok": False, "mission": mission_name, "error": str(exc)}

    if mission_name == "crypto-cycle":
        pdir = AGENT_PROJECTS_ROOT / "01-crypto-compounding"
        prompt = (
            f"STANDING MISSION: Agent 1 — Zero-Capital Crypto & Compounding Strategist (Dedicated Workspace: {pdir}).\n"
            f"Run one bounded cycle of {pdir}/mission.md. Read {pdir}/intel.md and {pdir}/ledger.md.\n"
            f"Keep all research notes in {pdir}/notes/ and working drafts in {pdir}/work/.\n"
            "Vet ROI/safety cleanly with ZERO capital and NO CAPTCHA/anti-bot bypassing, strategize how earned crypto compounds into higher yield tiers, "
            f"append a concise timestamped entry to {pdir}/ledger.md AND guide-ready insights to "
            "/home/t0psh31f/Projects/Autonomous_Income/Books/crypto-zero-to-stack-guide/research_feed.md. "
            "If any verified opportunity requires Erik's wallet/phone/KYC/CAPTCHA, print `HUMAN_HANDS_READY: <concise action>`."
        )
        payload = json.dumps({
            "task": prompt,
            "session_id": f"pi-crypto-{day}",
            "cwd": str(pdir),
            "timeout": 220,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8089/v1/delegate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=240) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))
            output = str(res.get("output") or res.get("error") or "").strip()
            upd = record_agent_folder_update("proj-crypto-ops", f"Zero-Capital Crypto Compounding Cycle ({day} {now_hhmm})", "pi", output or f"Status: {res.get('status')}")
            rec = append_project_receipt(
                data_dir,
                "proj-crypto-ops",
                f"Zero-Capital Crypto Compounding Cycle ({day} {now_hhmm})",
                by="pi",
                summary=(output[-380:] if output else f"Cycle finished ({res.get('status')})."),
                files_changed=[f"{pdir}/ledger.md", "crypto-zero-to-stack-guide/research_feed.md"] + ([upd] if upd else []),
                artifacts=[f"pi-session:pi-crypto-{day}"],
            )
            m = re.search(r"HUMAN_HANDS_READY:\s*(.+)", output)
            if m:
                try:
                    esc = urllib.request.Request(
                        "http://127.0.0.1:3102/api/tasks/escalate",
                        data=json.dumps({
                            "title": f"[Crypto Human Hands] {m.group(1).strip()[:110]}",
                            "question": m.group(1).strip(),
                            "owner": "pi",
                            "cwd": str(pdir),
                            "risk": "medium",
                            "speak": True,
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    opener.open(esc, timeout=4).close()
                except Exception:
                    pass
            return {"ok": res.get("status") in ("completed", "accepted", "queued"), "mission": mission_name, "human_hands": bool(m), "receipt": rec, "status": res.get("status")}
        except Exception as exc:
            return {"ok": False, "mission": mission_name, "error": str(exc)}

    if mission_name == "freelance-hunter":
        pdir = AGENT_PROJECTS_ROOT / "03-freelance-automation"
        prompt = (
            f"STANDING MISSION: Agent 3 — Freelance Automation, Installs & Fast-Payout Lead Hunter (Dedicated Workspace: {pdir}).\n"
            f"Read {pdir}/mission.md and the last 40 lines of {pdir}/pipeline.md.\n"
            f"Save lead dossiers in {pdir}/notes/ and ready-to-send proposals in {pdir}/work/.\n"
            "STRICT COMPLIANCE: Public discovery only. NEVER bypass CAPTCHAs or auto-submit applications.\n"
            "EXECUTION:\n"
            "1. Research 2-4 fresh high-fit freelance gigs or paid bounties matching Erik's stack (n8n/Nod workflows, self-hosted AI/LLM routers, "
            "NixOS/Docker/VPS/Tailscale installs, Python data/scraping pipelines) prioritizing upfront deposits, escrow, or fast fixed-price payouts.\n"
            "2. Score each lead on Skill Fit (1-10), Payout Speed, and Est. Turnaround Hours, and write a concise, non-slop, ready-to-send proposal.\n"
            f"3. Append qualified leads & proposals to {pdir}/pipeline.md.\n"
            "4. For the highest-fit lead ready for Erik to review and send, emit one line starting with "
            f"`HUMAN_HANDS_READY: <lead title — fixed price/payout terms, URL, proposal saved in {pdir}/work/>`."
        )
        payload = json.dumps({
            "task": prompt,
            "session_id": f"hermes-freelance-{day}",
            "cwd": str(pdir),
            "timeout": 220,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8089/v1/delegate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=240) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))
            output = str(res.get("output") or res.get("error") or "").strip()
            upd = record_agent_folder_update("proj-freelance-ops", f"Freelance Lead & Proposal Sweep ({day} {now_hhmm})", "hermes", output or f"Status: {res.get('status')}")
            rec = append_project_receipt(
                data_dir,
                "proj-freelance-ops",
                f"Freelance Automation Lead & Proposal Sweep ({day} {now_hhmm})",
                by="hermes",
                summary=(output[-380:] if output else f"Freelance sweep finished ({res.get('status')})."),
                files_changed=[f"{pdir}/pipeline.md"] + ([upd] if upd else []),
                artifacts=[f"pi-session:hermes-freelance-{day}"],
            )
            m = re.search(r"HUMAN_HANDS_READY:\s*(.+)", output)
            if m:
                try:
                    esc = urllib.request.Request(
                        "http://127.0.0.1:3102/api/tasks/escalate",
                        data=json.dumps({
                            "title": f"[Freelance Ready to Send] {m.group(1).strip()[:105]}",
                            "question": m.group(1).strip(),
                            "owner": "hermes",
                            "cwd": str(pdir),
                            "risk": "medium",
                            "speak": True,
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    opener.open(esc, timeout=4).close()
                except Exception:
                    pass
            return {"ok": res.get("status") in ("completed", "accepted", "queued"), "mission": mission_name, "human_hands": bool(m), "receipt": rec, "status": res.get("status")}
        except Exception as exc:
            return {"ok": False, "mission": mission_name, "error": str(exc)}

    if mission_name == "web-builder":
        pdir = AGENT_PROJECTS_ROOT / "04-storefront-and-portfolio"
        prompt = (
            f"STANDING MISSION: Agent 4 — Digital Storefront (agentaflow.space) & Portfolio/Blog (lovelain.lol) Builder (Dedicated Notes/Work Folder: {pdir}).\n"
            f"Read {pdir}/mission.md and {pdir}/progress.md. Keep design specs in {pdir}/notes/ and blog/copy drafts in {pdir}/work/.\n"
            "Inspect current code in /home/t0psh31f/Projects/agentaflow-gateway/ and /home/t0psh31f/Clan/NFP/layers/20-services/21-networking/portal/.\n"
            "EXECUTION:\n"
            "1. Advance ONE concrete, bounded, verifiable deliverable toward either the agentaflow.space storefront catalog (3 compiled guides + 4 freelance packages) "
            "OR the lovelain.lol portfolio/services/blog section (clean semantic HTML/CSS/JS, zero neon slop, zero hardcoded secrets).\n"
            "2. Run local syntax/smoke validation on any edited files.\n"
            "3. Print a concise 3-line receipt of exact files modified and verification output.\n"
            "4. If live payment credentials (X402_PAY_TO_ADDRESS / Stripe / Gumroad URLs) or DNS cutover are needed, print "
            "`HUMAN_HANDS_READY: <exact credential or approval needed>` and move on."
        )
        payload = json.dumps({
            "task": prompt,
            "session_id": f"pi-web-builder-{day}",
            "cwd": "/home/t0psh31f/Projects/agentaflow-gateway",
            "timeout": 240,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8089/v1/delegate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=260) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))
            output = str(res.get("output") or res.get("error") or "").strip()
            upd = record_agent_folder_update("proj-web-storefront", f"Storefront & Portfolio/Blog Cycle ({day} {now_hhmm})", "pi", output or f"Status: {res.get('status')}")
            rec = append_project_receipt(
                data_dir,
                "proj-web-storefront",
                f"Storefront & Portfolio/Blog Build Cycle ({day} {now_hhmm})",
                by="pi",
                summary=(output[-380:] if output else f"Web builder cycle finished ({res.get('status')})."),
                files_changed=["agentaflow-gateway/", "layers/20-services/21-networking/portal/"] + ([upd] if upd else []),
                artifacts=[f"pi-session:pi-web-builder-{day}"],
            )
            m = re.search(r"HUMAN_HANDS_READY:\s*(.+)", output)
            if m:
                try:
                    esc = urllib.request.Request(
                        "http://127.0.0.1:3102/api/tasks/escalate",
                        data=json.dumps({
                            "title": f"[Web Storefront Approval] {m.group(1).strip()[:105]}",
                            "question": m.group(1).strip(),
                            "owner": "pi",
                            "cwd": str(pdir),
                            "risk": "medium",
                            "speak": True,
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    opener.open(esc, timeout=4).close()
                except Exception:
                    pass
            return {"ok": res.get("status") in ("completed", "accepted", "queued"), "mission": mission_name, "human_hands": bool(m), "receipt": rec, "status": res.get("status")}
        except Exception as exc:
            return {"ok": False, "mission": mission_name, "error": str(exc)}

    return {"ok": False, "error": f"Unknown standing mission '{mission_name}'"}


# ==============================================================================
# Grill-Me Preference Interviews & Human Decisions Inbox
# ==============================================================================
def _seed_decisions() -> list[dict[str, Any]]:
    now = utc_now_iso()
    return [
        {
            "id": "dec-books-launch",
            "kind": "interview",
            "project_id": "proj-books-factory",
            "from_agent": "hermes",
            "title": "Book Launch Channel Priority (Grill-Me)",
            "question": "Crypto Zero-to-Stack v1.0.0 and Promo Chain v1.0.0 are compiled and audited. Which launch order should Hermes prepare first?",
            "options": [
                "Gumroad + agentaflow.space first (fastest revenue & full margin)",
                "Amazon KDP (Kindle + 6x9 paperback) first",
                "Stage all 4 platforms simultaneously (Gumroad, agentaflow.space, KDP, Etsy)",
                "Hold publishing until personal referral links are swapped into assets/referral_links.yaml",
            ],
            "status": "pending",
            "chosen_option": None,
            "note": "",
            "created_at": now,
            "resolved_at": None,
        },
        {
            "id": "dec-budget-policy",
            "kind": "interview",
            "project_id": "proj-agent-fleet",
            "from_agent": "jev",
            "title": "Daily Token Cap Enforcement Policy (8.4M Cap)",
            "question": "When 24h token burn reaches 100% of your 8.4M daily cap, how should background workers behave?",
            "options": [
                "Auto-pause background ratchet & cron workers; keep interactive chat active",
                "Downgrade background workers to local Ollama / free-tier cascade only",
                "Advisory alert via Starvox-64 + ntfy only (never auto-pause)",
            ],
            "status": "pending",
            "chosen_option": None,
            "note": "",
            "created_at": now,
            "resolved_at": None,
        },
    ]


def load_decisions(data_dir: Path) -> list[dict[str, Any]]:
    p = data_dir / "decisions.json"
    if not p.exists():
        seeded = _seed_decisions()
        atomic_write_json(p, seeded)
        return seeded
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def save_decisions(data_dir: Path, decisions: list[dict[str, Any]]) -> None:
    atomic_write_json(data_dir / "decisions.json", decisions)


def create_decision(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    title = str(payload.get("title", "")).strip()
    question = str(payload.get("question", "")).strip()
    options = [str(o).strip() for o in (payload.get("options") or []) if str(o).strip()]
    if not title or not question:
        raise ValueError("Decision title and question are required.")
    now = utc_now_iso()
    dec = {
        "id": f"dec-{uuid.uuid4().hex[:8]}",
        "kind": str(payload.get("kind", "interview" if options else "approval")),
        "project_id": str(payload.get("project_id", "")),
        "from_agent": str(payload.get("from_agent", "hermes")).lower(),
        "title": title[:140],
        "question": question[:600],
        "options": options or ["Approve", "Reject"],
        "status": "pending",
        "chosen_option": None,
        "note": "",
        "created_at": now,
        "resolved_at": None,
    }
    decs = load_decisions(data_dir)
    decs.insert(0, dec)
    save_decisions(data_dir, decs)
    return dec


def answer_decision(data_dir: Path, decision_id: str, chosen: str, note: str = "") -> dict[str, Any]:
    decs = load_decisions(data_dir)
    target = next((d for d in decs if d["id"] == decision_id), None)
    if not target:
        return {"ok": False, "error": f"Decision '{decision_id}' not found."}
    now = utc_now_iso()
    target["status"] = "resolved"
    target["chosen_option"] = chosen
    target["note"] = note.strip()
    target["resolved_at"] = now
    save_decisions(data_dir, decs)

    # Persist decision record into ~/Notes/EverOS/decisions/ for Obsidian & agent memory
    try:
        DECISIONS_DIR.mkdir(parents=True, exist_ok=True)
        day = utc_now().strftime("%Y-%m-%d")
        slug = re.sub(r"[^a-z0-9]+", "-", target["title"].lower()).strip("-")[:40]
        md_path = DECISIONS_DIR / f"{day}_{slug}.md"
        md_path.write_text(
            f"---\ndate: {now}\ndecision_id: {decision_id}\nproject: {target.get('project_id', '')}\nagent: {target.get('from_agent', 'hermes')}\nstatus: resolved\n---\n\n"
            f"# Decision: {target['title']}\n\n"
            f"**Prompted by:** `{target.get('from_agent', 'hermes')}`\n\n"
            f"**Question:** {target['question']}\n\n"
            f"**Erik's Choice:** {chosen}\n\n"
            + (f"**Notes:** {note.strip()}\n" if note.strip() else ""),
            encoding="utf-8",
        )
    except OSError:
        pass
    return {"ok": True, "decision": target}


# ==============================================================================
# Routine 6-Hour Hermes Executive Summary Generator + Starvox-64 Alert
# ==============================================================================
def _is_zero_marginal(provider_raw: str, label: str, model_raw: str, cost: float) -> bool:
    p = (provider_raw or "").lower()
    m = (model_raw or "").lower()
    lbl = (label or "").lower()
    if cost <= 0.0:
        return True
    if any(k in lbl for k in ("nanogpt", "llamacpp", "magnitude")) or "ollama" in p:
        return True
    if ":free" in m or p in ("nvidia", "cloudflare-ai", "groq", "cerebras", "github", "mistral"):
        return True
    return False


def _query_6h_router(er_db: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost_usd": 0.0, "marginal_cost_usd": 0.0, "errors": 0, "ratio": 0.0, "providers": []}
    if not er_db.exists() or not os.access(er_db, os.R_OK):
        return out
    con = sqlite3.connect(f"file:{er_db}?mode=ro", uri=True, timeout=3.0)
    try:
        name_map = {}
        for nid, name, data_raw in con.execute("SELECT id, name, data FROM providerNodes").fetchall():
            d = json.loads(data_raw or "{}")
            name_map[nid] = name + (f" ({d.get('prefix')})" if d.get("prefix") and d.get("prefix").lower() != name.lower() else "")

        rows = con.execute(
            """
            SELECT provider, model, COALESCE(promptTokens,0), COALESCE(completionTokens,0),
                   COALESCE(cost,0.0),
                   CASE WHEN lower(COALESCE(status,'')) IN ('ok','200','success') THEN 0 ELSE 1 END
            FROM usageHistory
            WHERE timestamp >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-6 hours')
            """
        ).fetchall()
        by_prov: dict[str, dict[str, Any]] = {}
        for r in rows:
            prov_raw, mdl, pt, ct, usd, err = r[0] or "", r[1] or "", r[2] or 0, r[3] or 0, float(r[4] or 0.0), r[5] or 0
            lbl = name_map.get(prov_raw, prov_raw)
            marg = 0.0 if _is_zero_marginal(prov_raw, lbl, mdl, usd) else usd
            out["calls"] += 1
            out["prompt_tokens"] += pt
            out["completion_tokens"] += ct
            out["cost_usd"] += usd
            out["marginal_cost_usd"] += marg
            out["errors"] += err
            agg = by_prov.setdefault(lbl, {"provider": lbl, "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0, "marginal_cost_usd": 0.0, "errors": 0})
            agg["calls"] += 1
            agg["prompt_tokens"] += pt
            agg["completion_tokens"] += ct
            agg["cost_usd"] += usd
            agg["marginal_cost_usd"] += marg
            agg["errors"] += err
        for agg in sorted(by_prov.values(), key=lambda x: x["calls"], reverse=True):
            agg["cost_usd"] = round(agg["cost_usd"], 4)
            agg["marginal_cost_usd"] = round(agg["marginal_cost_usd"], 4)
            out["providers"].append(agg)
        out["total_tokens"] = out["prompt_tokens"] + out["completion_tokens"]
        out["cost_usd"] = round(out["cost_usd"], 4)
        out["marginal_cost_usd"] = round(out["marginal_cost_usd"], 4)
        out["ratio"] = round(out["prompt_tokens"] / max(1, out["completion_tokens"]), 1) if out["prompt_tokens"] else 0.0
    finally:
        con.close()
    return out


def list_summaries(limit: int = 16) -> list[dict[str, Any]]:
    if not SUMMARIES_DIR.is_dir():
        return []
    files = sorted(SUMMARIES_DIR.glob("*_hermes-6h-summary.md"), reverse=True)[:limit]
    out = []
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        out.append({
            "filename": f.name,
            "path": str(f),
            "size_bytes": f.stat().st_size,
            "modified": datetime.datetime.fromtimestamp(f.stat().st_mtime, tz=datetime.timezone.utc).isoformat(),
            "preview": text[:1800],
            "content": text[:20000],
        })
    return out


def generate_6h_summary(
    data_dir: Path,
    er_db: Path,
    overview: dict[str, Any],
    speak: bool = True,
) -> dict[str, Any]:
    """Compile a 6-hour quarterly Hermes executive summary, save under ~/Notes/EverOS/summaries/, and alert via Starvox-64."""
    now_local = datetime.datetime.now()
    now_iso = utc_now_iso()
    # Dynamic review window matching schedule: 00:00, 08:00, 12:00, 16:00, 20:00
    window_hours = 8 if 4 <= now_local.hour < 10 else 4
    cutoff_6h = (utc_now() - datetime.timedelta(hours=window_hours)).isoformat()

    r6 = _query_6h_router(er_db)
    w24 = overview.get("router", {}).get("windows", {}).get("24h", {})
    budget = overview.get("budget", {})
    projects = load_projects(data_dir)
    decisions = load_decisions(data_dir)
    queue = overview.get("tasks", {}).get("queue", [])
    audit = overview.get("audit", [])
    evals = overview.get("evals", {}).get("suite_latest") or {}

    # Gather ONLY receipts updated in the current review window (newest first)
    recent_receipts = []
    for proj in projects:
        for st in proj.get("subtasks", []):
            rec = st.get("receipt")
            if rec and rec.get("at", "") >= cutoff_6h:
                recent_receipts.append((proj["name"], st["title"], rec))
    recent_receipts.sort(key=lambda item: item[2].get("at", ""), reverse=True)

    cleared_events = [
        a for a in audit
        if a.get("event") in ("task_unblocked", "decision_resolved", "task_completed", "hermes_blocker_cleared")
        and a.get("ts", "") >= cutoff_6h
    ]
    pending_blocks = [t for t in queue if t.get("state") == "waiting_human"]
    pending_interviews = [d for d in decisions if d.get("status") == "pending"]

    # Automated areas for improvement
    improvements: list[str] = []
    for al in overview.get("alerts", []):
        improvements.append(f"**[{al['severity'].upper()}] {al['title']}** — {al['detail']}")
    if r6["ratio"] > 200:
        improvements.append(f"**Context Compression:** 6h prompt:completion ratio is `{r6['ratio']}:1`. Compact long agent sessions or enable stricter RTK/slice reads.")
    if overview.get("pi", {}).get("bloated_count", 0) > 0:
        improvements.append(f"**Session Bloat:** Archive `{overview['pi']['bloated_count']}` oversized Pi `.jsonl` session(s) in Agents & Hermes view to prevent token spikes.")
    if not improvements:
        improvements.append("Fleet is operating cleanly within token caps and zero-marginal-cost targets. No critical inefficiencies detected in this 6-hour window.")

    slot_label = now_local.strftime("%Y-%m-%d_%H%M")
    hour = now_local.hour
    if hour < 4:
        quarter_name = "Midnight"
    elif hour < 10:
        quarter_name = "8 AM"
    elif hour < 14:
        quarter_name = "Noon"
    elif hour < 18:
        quarter_name = "4 PM"
    elif hour < 22:
        quarter_name = "8 PM"
    else:
        quarter_name = "Late Night"
    SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SUMMARIES_DIR / f"{slot_label}_hermes-6h-summary.md"

    def _format_md_link(item: str) -> str:
        """Turn URLs, local paths, and pi-session ids into clickable Markdown links."""
        s = str(item or "").strip()
        if not s:
            return ""
        if s.startswith(("http://", "https://")):
            return f"[{s}]({s})"
        if s.startswith("pi-session:"):
            sid = s.split(":", 1)[1].strip()
            sess_dir = Path("/persist/var/lib/pi-agent/sessions")
            matches = sorted(sess_dir.glob(f"*{sid}*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if sess_dir.exists() else []
            if matches:
                return f"[`{s}`](file://{matches[0]})"
            return f"`{s}`"
        candidates = []
        if s.startswith("/"):
            candidates.append(Path(s))
        else:
            for base in (
                Path("/home/t0psh31f/Clan/NFP"),
                Path("/home/t0psh31f/Projects/Autonomous_Income/Books"),
                Path("/home/t0psh31f/Notes/EverOS"),
            ):
                candidates.append(base / s)
        for cand in candidates:
            if cand.exists():
                label = cand.name or s
                return f"[`{label}`](file://{cand})"
        return f"`{s}`"

    def _linkify_md_text(text: str) -> str:
        """Auto-link bare https:// URLs and /home/... absolute paths inside prose."""
        raw = str(text or "")
        def _repl_url(m: re.Match[str]) -> str:
            url = m.group(0).rstrip(".,;:)'\"]")
            trail = m.group(0)[len(url):]
            return f"[{url}]({url}){trail}"
        def _repl_path(m: re.Match[str]) -> str:
            p = m.group(0).rstrip(".,;:)'\"]`")
            trail = m.group(0)[len(p):]
            if Path(p).exists():
                return f"[`{Path(p).name or p}`](file://{p}){trail}"
            return m.group(0)
        out = re.sub(r"https?://[^\s<>)\"`]+", _repl_url, raw)
        out = re.sub(r"(?<!file://)(?:/home/t0psh31f|/persist)/[^\s<>)\"`]+", _repl_path, out)
        return out


    lines = [
        "---",
        f"date: {now_iso}",
        f"window: 6h ({quarter_name})",
        f"tokens_6h: {r6['total_tokens']}",
        f"cost_usd_6h: {r6['cost_usd']}",
        f"daily_token_cap: {budget.get('daily_token_cap', 8400000)}",
        f"eval_grade: {evals.get('grade', 'N/A')}",
        f"pending_blocks: {len(pending_blocks)}",
        f"pending_interviews: {len(pending_interviews)}",
        "tags: [hermes, oversight, 6h-summary, everos]",
        "---",
        "",
        f"# Hermes 6-Hour Agentic Review — {now_local.strftime('%Y-%m-%d %H:%M')} ({quarter_name})",
        "",
        f"> **Control Plane:** [http://agent-oversight.nfp.nix](http://agent-oversight.nfp.nix) · **Projects:** [EverOS/projects](file:///home/t0psh31f/Notes/EverOS/projects) · **Summaries:** [EverOS/summaries](file:///home/t0psh31f/Notes/EverOS/summaries) · **Eval Grade:** `{evals.get('grade', '—')} ({evals.get('overall_score', '—')}/100)`",
        "",
        "## 1. Token Spend & Efficiency Snapshot",
        "",
        "| Metric | Last 6 Hours | Last 24 Hours | Cap / Target |",
        "| :--- | ---: | ---: | ---: |",
        f"| **Router Calls** | {r6['calls']:,} | {w24.get('calls', 0):,} | — |",
        f"| **Total Tokens** | {r6['total_tokens']:,} | {w24.get('total_tokens', 0):,} | {budget.get('daily_token_cap', 8400000):,} / 24h |",
        f"| **Out-of-Pocket Marginal Spend** | ${r6['marginal_cost_usd']:.4f} | ${w24.get('marginal_cost_usd', 0):.4f} | ${budget.get('daily_usd_cap', 2.0):.2f} / 24h |",
        f"| **List-Price Value (NanoGPT/Free)** | ${r6['cost_usd']:.4f} | ${w24.get('cost_usd', 0):.4f} | Saved via sub/free |",
        f"| **Prompt:Completion Ratio** | {r6['ratio']}:1 | {w24.get('prompt_completion_ratio', 0)}:1 | <= {budget.get('max_prompt_completion_ratio', 500)}:1 |",
        f"| **Zero-Marginal-Cost Share** | — | {w24.get('zero_marginal_pct', 100)}% | >= 85% |",
        "",
    ]

    if r6["providers"]:
        lines.extend([
            "### 6-Hour Provider Breakdown",
            "| Provider | Calls | Prompt Tokens | Completion Tokens | Errors | Est. USD |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ])
        for p in r6["providers"][:10]:
            lines.append(f"| {p['provider']} | {p['calls']} | {p['prompt_tokens']:,} | {p['completion_tokens']:,} | {p['errors']} | ${p['cost_usd']:.4f} |")
        lines.append("")

    lines.extend(["## 2. Work Accomplished & Receipts", ""])
    if recent_receipts:
        for pname, stitle, rec in recent_receipts[:12]:
            files_s = ", ".join(_format_md_link(x) for x in (rec.get("files_changed") or [])[:4])
            arts_s = ", ".join(_format_md_link(x) for x in (rec.get("artifacts") or [])[:3])
            lines.append(f"- **[{pname}] {stitle}** — by `{rec.get('by', 'agent')}`")
            lines.append(f"  - *Receipt:* {_linkify_md_text(rec.get('summary', ''))}")
            if files_s:
                lines.append(f"  - *Files:* {files_s}")
            if arts_s:
                lines.append(f"  - *Artifacts:* {arts_s}")
    else:
        lines.append("- No new subtask receipts recorded in this 6-hour window.")
    lines.append("")

    lines.extend(["## 3. Hermes-Cleared Blocks & Decisions (Last 6h)", ""])
    if cleared_events:
        for ev in cleared_events[:10]:
            lines.append(f"- `{ev['ts'][:19]}Z` **{ev['event']}** ({ev['actor']}): {ev['summary']}")
    else:
        lines.append("- No human unblock or preference decisions were cleared in this window.")
    lines.append("")

    lines.extend(["## 4. Areas for Improvement", ""])
    for imp in improvements:
        lines.append(f"- {imp}")
    lines.append("")

    lines.extend(["## 5. Pending Blocks & Preference Interviews (Action Needed)", ""])
    if pending_blocks:
        lines.append("### Stacked Human Blockers (`waiting_human`)")
        for t in pending_blocks:
            cwd = str(t.get("cwd") or "").strip()
            cwd_link = f" · [workspace](file://{cwd})" if cwd and Path(cwd).exists() else ""
            lines.append(
                f"- **[{t.get('priority', 'P1')} @{t.get('owner', 'hermes')}] {_linkify_md_text(t['title'])}** — "
                f"{_linkify_md_text(t.get('blocker_question', ''))}{cwd_link}"
            )
        lines.append("")
    if pending_interviews:
        lines.append("### Quick Preference Interviews (`grill-me`)")
        for d in pending_interviews:
            lines.append(f"- **[{d.get('from_agent', 'hermes')}] {d['title']}** — {d['question']}")
        lines.append("")
    if not pending_blocks and not pending_interviews:
        lines.append("- Zero pending blocks or preference interviews. All agents are unblocked.")
        lines.append("")

    lines.append("---")
    lines.append("*Generated automatically by Hermes Quarterly Oversight Review (`agent-oversight.service`).*")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Starvox-64 voice alert + ntfy push
    voice_res = {"ok": False, "engine": "skipped"}
    if speak:
        voice_line = (
            f"Hermes quarterly summary saved. In the last six hours your fleet completed {len(recent_receipts)} work receipts "
            f"spending {r6['total_tokens']:,} tokens and {r6['cost_usd']:.2f} dollars. "
            f"There are {len(pending_blocks)} pending blocks and {len(pending_interviews)} preference questions waiting in Agent Oversight."
        )
        voice_res = speak_starvox(voice_line, blocking=False)

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            NTFY_URL,
            data=f"6h Tokens: {r6['total_tokens']:,} (${r6['cost_usd']:.4f})\nReceipts: {len(recent_receipts)}\nPending Blocks: {len(pending_blocks)} | Interviews: {len(pending_interviews)}\nSaved: {out_path}\nUI: http://agent-oversight.nfp.nix".encode("utf-8"),
            headers={"Title": f"[Hermes 6h Summary] {quarter_name}", "Tags": "clipboard,robot"},
            method="POST",
        )
        opener.open(req, timeout=3).close()
    except Exception:
        pass

    return {
        "ok": True,
        "path": str(out_path),
        "filename": out_path.name,
        "tokens_6h": r6["total_tokens"],
        "cost_usd_6h": r6["cost_usd"],
        "receipts_count": len(recent_receipts),
        "pending_blocks": len(pending_blocks),
        "pending_interviews": len(pending_interviews),
        "voice": voice_res,
    }
