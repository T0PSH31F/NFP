#!/usr/bin/env python3
"""Verify NFP documentation links, SVG integrity, Mermaid parity, README branding assets, and docs/ gitignore hygiene."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCS_ROOT = ROOT / "layers" / "00-cyberia" / "01-docs"

DOC_TARGETS = [
    ROOT / "README.md",
    ROOT / "AGENTS.md",
    ROOT / "layers" / "NUMBERING.md",
    DOCS_ROOT / "ports.md",
    DOCS_ROOT / "services.md",
    DOCS_ROOT / "agent-layers.md",
    DOCS_ROOT / "observability-coverage-matrix.md",
    DOCS_ROOT / "INDEX.md",
    DOCS_ROOT / "harness.md",
    DOCS_ROOT / "OPERATING_PLAYBOOK.md",
    DOCS_ROOT / "agy-acp.md",
    ROOT / "layers" / "70-agents" / "73-memory" / "README.md",
    ROOT / "layers" / "70-agents" / "74-ai-infra" / "README.md",
    ROOT / "layers" / "70-agents" / "76-orchestrators" / "README.md",
    ROOT / "layers" / "70-agents" / "77-dash-desk-ui" / "README.md",
    ROOT / "layers" / "70-agents" / "78-llm-routers" / "README.md",
]

SECRET_PATTERNS = [
    ("OpenAI/Anthropic key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("GitHub PAT", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b")),
    ("Google API Key", re.compile(r"\bAIzaSy[A-Za-z0-9_-]{25,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |AGE )?PRIVATE KEY-----")),
]

STALE_PATTERNS = [
    ("Retired nami host in service table", re.compile(r"\|\s*\*\*(?:Prometheus|Grafana|Loki)\*\*\s*\|\s*nami\s*\|", re.I)),
    ("Retired z0r0 host in active table", re.compile(r"\|\s*z0r0\s*\|", re.I)),
    ("Stale Grafana port :3000", re.compile(r"\*\*Grafana\*\*.*?:3000\b", re.I)),
    ("Stale ntfy port :8080", re.compile(r"\*\*ntfy(?:-sh)?\*\*.*?:8080\b", re.I)),
    ("Stale SearXNG port :8080", re.compile(r"\*\*SearXNG\*\*.*?:8080\b", re.I)),
    ("Stale Kong Gateway active claim", re.compile(r"Caddy,\s*Kong Gateway", re.I)),
]

LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTML_SRC_HREF_RE = re.compile(r"""(?:src|href)=["']([^"']+)["']""", re.I)


def strip_fenced_code(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


def parse_number(raw: str | None) -> float:
    if not raw:
        return 0.0
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", raw)
    return float(m.group(1)) if m else 0.0


def main() -> int:
    errors: list[str] = []
    arch_mds = list((DOCS_ROOT / "architecture").rglob("*.md")) if (DOCS_ROOT / "architecture").exists() else []
    md_files = sorted(set(DOC_TARGETS + arch_mds))
    checked_links = 0
    readme_images_verified = 0
    embedded_svgs: dict[Path, list[Path]] = {}

    for md in md_files:
        if not md.exists():
            errors.append(f"Missing expected doc: {md.relative_to(ROOT)}")
            continue
        raw = md.read_text(encoding="utf-8")
        prose = strip_fenced_code(raw)
        has_mermaid = "```mermaid" in raw

        # (a) Verify Markdown relative links & images
        for match in LINK_RE.finditer(prose):
            target = match.group(1).strip()
            if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://")):
                continue
            target_path_str = target.split("#", 1)[0].split("?", 1)[0].strip()
            if not target_path_str:
                continue
            resolved = (md.parent / target_path_str).resolve()
            checked_links += 1
            if not resolved.exists():
                errors.append(f"Broken relative link in {md.relative_to(ROOT)}: {target}")
            elif resolved.suffix.lower() == ".svg":
                embedded_svgs.setdefault(resolved, []).append(md)
                if not has_mermaid:
                    errors.append(
                        f"Doc embeds SVG {resolved.name} without a matching ```mermaid source block: {md.relative_to(ROOT)}"
                    )

        # (a2) Verify HTML <img src> and <a href> in README.md (Option A artwork & links)
        if md == ROOT / "README.md":
            for match in HTML_SRC_HREF_RE.finditer(prose):
                target = match.group(1).strip()
                if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://")):
                    continue
                target_path_str = target.split("#", 1)[0].split("?", 1)[0].strip()
                if not target_path_str:
                    continue
                resolved = (md.parent / target_path_str).resolve()
                checked_links += 1
                if not resolved.exists():
                    errors.append(f"Broken HTML link/image in README.md: {target}")
                elif resolved.is_file() and resolved.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp"):
                    if resolved.stat().st_size == 0:
                        errors.append(f"Empty image referenced in README.md: {target}")
                    else:
                        readme_images_verified += 1

        # (c) Check secrets and stale host/port claims
        for label, pat in SECRET_PATTERNS:
            if pat.search(raw):
                errors.append(f"Potential hardcoded secret ({label}) in {md.relative_to(ROOT)}")
        for label, pat in STALE_PATTERNS:
            if pat.search(prose):
                errors.append(f"Stale documentation mismatch ({label}) in {md.relative_to(ROOT)}")

    # (b) Verify every rendered SVG under layers/00-cyberia/01-docs/architecture/diagrams/
    svg_dir = DOCS_ROOT / "architecture" / "diagrams"
    svg_files = sorted(svg_dir.glob("*.svg")) if svg_dir.exists() else []
    if not svg_files:
        errors.append("No rendered SVG diagrams found in layers/00-cyberia/01-docs/architecture/diagrams/")

    svg_report: list[dict[str, object]] = []
    for svg in svg_files:
        try:
            tree = ET.parse(svg)
            root = tree.getroot()
        except ET.ParseError as exc:
            errors.append(f"Invalid XML in {svg.relative_to(ROOT)}: {exc}")
            continue

        tag_local = root.tag.split("}")[-1]
        if tag_local != "svg":
            errors.append(f"Root tag is <{tag_local}>, expected <svg> in {svg.relative_to(ROOT)}")
            continue

        w = parse_number(root.attrib.get("width"))
        h = parse_number(root.attrib.get("height"))
        vb = root.attrib.get("viewBox", "").split()
        vb_ok = len(vb) == 4 and parse_number(vb[2]) > 0 and parse_number(vb[3]) > 0
        if w <= 0 or h <= 0 or not vb_ok:
            errors.append(
                f"Invalid SVG dimensions in {svg.relative_to(ROOT)}: width={root.attrib.get('width')}, height={root.attrib.get('height')}, viewBox={root.attrib.get('viewBox')}"
            )

        elements = list(root.iter())
        if len(elements) < 10:
            errors.append(f"Suspiciously empty SVG ({len(elements)} elements): {svg.relative_to(ROOT)}")

        resolved_svg = svg.resolve()
        if resolved_svg not in embedded_svgs:
            errors.append(f"Orphan SVG not embedded in any Markdown doc: {svg.relative_to(ROOT)}")

        svg_report.append(
            {
                "file": str(svg.relative_to(ROOT)),
                "width": int(w),
                "height": int(h),
                "elements": len(elements),
                "embedded_in": [str(m.relative_to(ROOT)) for m in embedded_svgs.get(resolved_svg, [])],
            }
        )

    # (d) Confirm root docs/ and .agent-overhaul/ have ZERO tracked files in Git
    tracked_root_docs = subprocess.run(
        ["git", "ls-files", "docs/"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip().splitlines()
    if tracked_root_docs:
        errors.append(f"Root docs/ must remain gitignored with 0 tracked files, found: {tracked_root_docs}")

    tracked_overhaul = subprocess.run(
        ["git", "ls-files", ".agent-overhaul/"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip().splitlines()
    if tracked_overhaul:
        errors.append(f".agent-overhaul/ must remain gitignored with 0 tracked files, found: {tracked_overhaul}")

    if not (DOCS_ROOT / "adr" / "0002-agentic-layer-overhaul-audit-and-adrs.md").is_file():
        errors.append("Missing archived ADR: layers/00-cyberia/01-docs/adr/0002-agentic-layer-overhaul-audit-and-adrs.md")

    # Confirm 01-docs bloat purged while 06-scripts remain intact
    clan_docs_dir = DOCS_ROOT / "Clan-Docs"
    if clan_docs_dir.exists():
        errors.append("Bloat purge incomplete: layers/00-cyberia/01-docs/Clan-Docs still exists!")
    for purged in (
        ROOT / "build.log",
        ROOT / "clean-state-checklist.md",
        ROOT / "tasklist.md",
    ):
        if purged.exists():
            errors.append(f"Stale root artifact still exists: {purged.relative_to(ROOT)}")

    scripts_count = len(list((ROOT / "layers" / "00-cyberia" / "06-scripts").glob("*")))
    if scripts_count == 0:
        errors.append("Personal scripts invariant violated: layers/00-cyberia/06-scripts/ is empty!")

    summary = {
        "ok": len(errors) == 0,
        "docs_checked": len(md_files),
        "relative_links_verified": checked_links,
        "readme_images_verified": readme_images_verified,
        "svgs_verified": svg_report,
        "root_docs_tracked_count": len(tracked_root_docs),
        "overhaul_tracked_count": len(tracked_overhaul),
        "clan_docs_purged": not clan_docs_dir.exists(),
        "scripts_preserved": scripts_count,
        "errors": errors,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
