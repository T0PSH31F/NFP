#!/usr/bin/env python3
"""Interactive Textual TUI for Storage Organizer: deep inspection, dual dest+name reasoning, batch LLM, TLD picker, and LoRA/rule training."""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, DataTable, Footer, Header, Input, Label, OptionList, Static
from textual.widgets.option_list import Option

DEFAULT_STORAGE_ROOT = "/storage"
DEFAULT_DB_PATH = "/storage/Database/storage_organizer.sqlite"
DEFAULT_MD5_INDEX = "/storage/Database/manifests/storage_md5_index.sqlite"
DEFAULT_LORA_JSONL = "/storage/Database/storage_organizer_lora_train.jsonl"
DEFAULT_RULES_JSON = "/storage/Database/storage_organizer_rules.json"

ARCHIVE_EXTS = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".bz2", ".zst"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"}
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".wav"}

TLD_PRESETS = [
    "/storage/Calibre/cwa-ingest",
    "/storage/Calibre/vip-ingest",
    "/storage/Documents/Personal_Admin",
    "/storage/Documents/General",
    "/storage/Games/PC",
    "/storage/Games/Switch",
    "/storage/Games/Switch/Homebrew",
    "/storage/Games/ROMs",
    "/storage/Programs/Python",
    "/storage/Programs/Scripts",
    "/storage/Programs/Windows",
    "/storage/Programs/Nix",
    "/storage/Documents",
    "/storage/Documents/Courses",
    "/storage/Documents/Library/Non-Fiction/Technology/AI",
    "/storage/Agents/Models",
    "/storage/Agents/Repos",
    "/storage/Notes",
    "/storage/Projects",
    "/storage/Music",
    "/storage/Videos",
    "/storage/Pictures",
    "/storage/Assets",
    "/storage/Assets/Fonts",
    "/storage/Database",
    "/storage/OS/iso",
    "/storage/Appimg_Flatpak",
    "/storage/Mobile/chopper",
    "/storage/.backgrounds",
    "/storage/.icons",
    "/storage/.personal",
    "/storage/_Review",
]


def normalize_storage_path(path: str) -> str:
    """Canonicalize /Vegapunk_Records and /storage aliases to /storage."""
    if path == "/Vegapunk_Records":
        return "/storage"
    if path.startswith("/Vegapunk_Records/"):
        return "/storage/" + path[len("/Vegapunk_Records/"):]
    return path


def same_mount_dest(src: str, dst: str) -> str:
    """Keep dst on the same bind-mount prefix as src so Btrfs rename(2) is atomic (no EXDEV)."""
    if src.startswith("/storage/") and dst.startswith("/Vegapunk_Records/"):
        return "/storage/" + dst[len("/Vegapunk_Records/"):]
    if src.startswith("/Vegapunk_Records/") and dst.startswith("/storage/"):
        return "/Vegapunk_Records/" + dst[len("/storage/"):]
    return dst


def format_size(size: int, is_dir: bool) -> str:
    if is_dir:
        return "DIR"
    val = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024
    return f"{size} B"


def ensure_db(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, phase TEXT NOT NULL, action TEXT NOT NULL,
            md5 TEXT, sha256 TEXT, src TEXT NOT NULL, dst TEXT NOT NULL,
            model TEXT, confidence REAL, reason TEXT, user_corrected_dst TEXT
        )"""
    )
    conn.commit()
    return conn


def load_rules(rules_path: str) -> list[dict]:
    if not os.path.exists(rules_path):
        return []
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_rules(rules_path: str, rules: list[dict]) -> None:
    os.makedirs(os.path.dirname(rules_path), exist_ok=True)
    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(rules, f, indent=2)


def load_recent_examples(lora_path: str, limit: int = 8) -> list[dict]:
    if not os.path.exists(lora_path):
        return []
    out = []
    try:
        with open(lora_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out[-limit:]
    except Exception:
        return []


def append_lora_example(lora_path: str, record: dict) -> None:
    os.makedirs(os.path.dirname(lora_path), exist_ok=True)
    with open(lora_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _run_cmd(cmd: list[str], timeout: int = 8) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.stdout.strip()
    except Exception:
        return ""


def _archive_entries(path: str) -> list[str]:
    ext = os.path.splitext(path)[1].lower()
    names = []
    try:
        if ext == ".zip":
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()[:40]
        elif ext in {".tar", ".gz", ".tgz", ".xz", ".bz2"} and tarfile.is_tarfile(path):
            with tarfile.open(path, "r|*") as tf:
                for member in tf:
                    names.append(member.name)
                    if len(names) >= 40:
                        break
        else:
            out = _run_cmd(["7z", "l", "-slt", path], timeout=10)
            for line in out.splitlines():
                if line.startswith("Path = ") and not line.endswith(os.path.basename(path)):
                    names.append(line[7:])
                    if len(names) >= 40:
                        break
    except Exception:
        return []
    return names


def inspect_archive(path: str) -> str:
    names = _archive_entries(path)
    if not names:
        return "[Archive: empty or unsupported listing tool]"
    return f"[Archive contents ({len(names)}+ entries)]: " + ", ".join(names[:25])


def inspect_document(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        txt = _run_cmd(["pdftotext", "-l", "2", path, "-"], timeout=8)
        if txt:
            return "[PDF text]: " + " ".join(txt.split())[:900]
        return "[PDF: pdftotext unavailable or image-only PDF]"
    if ext in {".docx", ".odt"}:
        xml_name = "word/document.xml" if ext == ".docx" else "content.xml"
        try:
            with zipfile.ZipFile(path, "r") as zf:
                raw = zf.read(xml_name).decode("utf-8", errors="replace")
            clean = re.sub(r"<[^>]+>", " ", raw)
            return f"[{ext.upper()} text]: " + " ".join(clean.split())[:900]
        except Exception as e:
            return f"[{ext.upper()} read error: {e}]"
    try:
        with open(path, "rb") as f:
            raw = f.read(1500)
        if b"\x00" in raw:
            return f"[Binary file, {os.path.getsize(path)} bytes]"
        return " ".join(raw.decode("utf-8", errors="replace").split())[:900]
    except OSError as e:
        return f"[Unreadable: {e}]"


def inspect_media(path: str, ext: str, extract_images: bool = False) -> tuple[str, list[str]]:
    info = _run_cmd(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,format_name:format_tags", "-of", "default=noprint_wrappers=1", path],
        timeout=6,
    )
    summary = f"[{ext.upper()} metadata]: " + (" | ".join(info.splitlines()[:8]) if info else f"{os.path.getsize(path)} bytes")
    b64_images: list[str] = []
    if extract_images:
        if ext in IMAGE_EXTS:
            try:
                if os.path.getsize(path) <= 4 * 1024 * 1024:
                    with open(path, "rb") as f:
                        b64_images.append(base64.b64encode(f.read()).decode("ascii"))
            except OSError:
                pass
        elif ext in VIDEO_EXTS:
            with tempfile.TemporaryDirectory() as tmpd:
                pattern = os.path.join(tmpd, "kf_%02d.jpg")
                _run_cmd(["ffmpeg", "-y", "-i", path, "-vf", "fps=1/15,scale=512:-1", "-frames:v", "3", pattern], timeout=10)
                for fn in sorted(os.listdir(tmpd)):
                    try:
                        with open(os.path.join(tmpd, fn), "rb") as f:
                            b64_images.append(base64.b64encode(f.read()).decode("ascii"))
                    except OSError:
                        pass
    return summary, b64_images


def inspect_item(path: str, with_images: bool = False) -> tuple[str, list[str]]:
    if os.path.isdir(path):
        ext_counts: dict[str, int] = {}
        samples: list[str] = []
        total = 0
        for root, _, files in os.walk(path, followlinks=False):
            for fn in files:
                total += 1
                if len(samples) < 12:
                    samples.append(os.path.relpath(os.path.join(root, fn), path))
                ex = os.path.splitext(fn)[1].lower() or "<none>"
                ext_counts[ex] = ext_counts.get(ex, 0) + 1
            if total >= 500:
                break
        top_exts = ", ".join(f"{k}:{v}" for k, v in sorted(ext_counts.items(), key=lambda x: -x[1])[:8])
        return f"[COHESIVE FOLDER BUNDLE: {total}+ files | exts: {top_exts}] Samples: {', '.join(samples)}", []
    ext = os.path.splitext(path)[1].lower()
    if ext in ARCHIVE_EXTS:
        return inspect_archive(path), []
    if ext in (IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS):
        return inspect_media(path, ext, extract_images=with_images)
    return inspect_document(path), []


def is_gibberish_name(stem: str) -> bool:
    s = re.sub(r"^f\d{5,}_?", "", stem)
    if not s or re.fullmatch(r"[\d_.-]+", s) or re.fullmatch(r"[0-9a-fA-F]{8,}", s):
        return True
    if re.fullmatch(r"(recup_dir|file|doc|img|archive|download|untitled|copy)[_.\d-]*", s, re.I):
        return True
    digits = sum(c.isdigit() for c in s)
    return len(s) >= 8 and digits > len(s) * 0.55 and "_" not in s and "-" not in s and " " not in s


def slugify_clean(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", text.strip())
    s = re.sub(r"_+", "_", s).strip("._-")
    return s[:max_len] or "unnamed_content"


def suggest_name_from_contents(src: str, preview: str) -> tuple[str, str]:
    name = os.path.basename(src)
    if os.path.isdir(src):
        if not is_gibberish_name(name):
            return name, "kept_clean_folder_name"
        m = re.search(r"Samples:\s*(.+)$", preview)
        if m:
            first = os.path.splitext(os.path.basename(m.group(1).split(",")[0].strip()))[0]
            if not is_gibberish_name(first):
                return slugify_clean(first) + "_bundle", f"bundle_sample_file:{first}"
        return slugify_clean(name), "sanitized_folder_name"

    stem, ext = os.path.splitext(name)
    if stem.lower().endswith(".tar"):
        stem, tar_ext = os.path.splitext(stem)
        ext = tar_ext + ext

    if not is_gibberish_name(stem):
        return name, "kept_clean_filename"

    if preview and (ext.lower() in ARCHIVE_EXTS or ext.lower().endswith((".tar.gz", ".tar.xz", ".tar.bz2"))):
        entries = _archive_entries(src)
        top_dirs = {e.split("/")[0] for e in entries if "/" in e and e.split("/")[0] not in {".", "__MACOSX"}}
        if len(top_dirs) == 1:
            cand = next(iter(top_dirs))
            if not is_gibberish_name(cand):
                return slugify_clean(cand) + ext.lower(), f"archive_top_dir:{cand}"
        for e in entries:
            base = os.path.splitext(os.path.basename(e.rstrip("/")))[0]
            if base and not is_gibberish_name(base) and base.lower() not in {"readme", "license", "index", "main"}:
                return slugify_clean(base) + f"_archive{ext.lower()}", f"archive_entry:{base}"

    clean_prev = re.sub(r"^\[[^\]]+\]:?\s*", "", preview)
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", clean_prev) if w.lower() not in {"entries", "bytes", "metadata", "samples"}][:5]
    if words:
        return slugify_clean("_".join(words)) + ext.lower(), f"content_words:{'_'.join(words[:3])}"
    return name, "no_parseable_content_fallback"


def md5_quick(path: str) -> str | None:
    if os.path.isdir(path):
        return None
    try:
        h = hashlib.md5()
        with open(path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def unique_dest(dst: str) -> str:
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    i = 1
    while os.path.exists(f"{base}_{i}{ext}"):
        i += 1
    return f"{base}_{i}{ext}"


def heuristic_guess(src: str, preview: str, rules: list[dict], storage_root: str) -> dict:
    low = (src + " " + preview).lower()
    name = os.path.basename(src)
    ext = os.path.splitext(name)[1].lower()
    suggested_name, name_reason = suggest_name_from_contents(src, preview)

    for r in reversed(rules):
        pat = (r.get("pattern") or "").lower()
        if pat and (pat in low or (pat.startswith(".") and ext == pat)):
            return {
                "destination": r["destination"],
                "new_name": suggested_name,
                "name_reason": name_reason,
                "is_bundle": os.path.isdir(src),
                "confidence": 0.99,
                "dest_reason": f"learned_rule:{pat}",
                "model": "human_rule",
            }

    if os.path.isdir(src):
        if any(k in low for k in (".nsp", ".xci", "switch", "fitgirl", "repack", "setup.exe")):
            dst = f"{storage_root}/Games/Switch" if "switch" in low or ".nsp" in low else f"{storage_root}/Games/PC"
            return {"destination": dst, "new_name": suggested_name, "name_reason": name_reason, "is_bundle": True, "confidence": 0.88, "dest_reason": "bundle_kept_intact:game", "model": "heuristic"}
        if any(k in low for k in (".git", "package.json", "pyproject.toml", "flake.nix", "cargo.toml")):
            return {"destination": f"{storage_root}/Projects", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": True, "confidence": 0.88, "dest_reason": "bundle_kept_intact:repo", "model": "heuristic"}
        return {"destination": f"{storage_root}/_Review", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": True, "confidence": 0.55, "dest_reason": "bundle_kept_intact:needs_review", "model": "heuristic"}

    if ext in ARCHIVE_EXTS:
        if any(k in low for k in (".nsp", ".xci", ".3ds", ".cia", ".rvz", ".sfc", ".gba", ".nes", "fitgirl", "repack")):
            dst = f"{storage_root}/Games/Switch" if ".nsp" in low or ".xci" in low else f"{storage_root}/Games/ROMs"
            return {"destination": dst, "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.86, "dest_reason": "archive_game_contents", "model": "heuristic"}
        if any(k in low for k in (".py", ".sh", ".nix", ".go", ".rs", ".js", "package.json", "pyproject.toml")):
            return {"destination": f"{storage_root}/Projects", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.82, "dest_reason": "archive_code_contents", "model": "heuristic"}
        if any(k in low for k in (".ttf", ".otf", ".woff")):
            return {"destination": f"{storage_root}/Assets/Fonts", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.88, "dest_reason": "archive_font_contents", "model": "heuristic"}
        if any(k in low for k in (".ico", ".svg", "icon")):
            return {"destination": f"{storage_root}/.icons", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.80, "dest_reason": "archive_icon_contents", "model": "heuristic"}
        if any(k in low for k in (".epub", ".mobi", ".azw3", ".pdf")):
            return {"destination": f"{storage_root}/Documents", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.78, "dest_reason": "archive_doc_contents", "model": "heuristic"}
        return {"destination": f"{storage_root}/_Review", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.50, "dest_reason": "archive_inspected_needs_review", "model": "heuristic"}

    ext_map = [
        ({".nsp", ".xci"}, f"{storage_root}/Games/Switch", 0.92, "switch_rom_ext"),
        ({".3ds", ".cia", ".chd", ".rvz", ".nes", ".sfc", ".gba", ".nds"}, f"{storage_root}/Games/ROMs", 0.92, "retro_rom_ext"),
        (AUDIO_EXTS, f"{storage_root}/Music", 0.90, "audio_ext"),
        (VIDEO_EXTS, f"{storage_root}/Videos", 0.85, "video_ext"),
        (IMAGE_EXTS, f"{storage_root}/Pictures", 0.82, "image_ext"),
        ({".py", ".sh", ".nix", ".go", ".rs", ".js", ".ts"}, f"{storage_root}/Programs", 0.80, "code_ext"),
        ({".pdf", ".odt", ".docx", ".md", ".txt"}, f"{storage_root}/Documents", 0.72, "doc_ext"),
        ({".iso", ".img", ".qcow2"}, f"{storage_root}/OS/iso", 0.85, "os_image_ext"),
    ]
    for exts, dst, conf, reason in ext_map:
        if ext in exts:
            return {"destination": dst, "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": conf, "dest_reason": reason, "model": "heuristic"}
    return {"destination": f"{storage_root}/_Review", "new_name": suggested_name, "name_reason": name_reason, "is_bundle": False, "confidence": 0.40, "dest_reason": "ambiguous_needs_human_or_llm", "model": "heuristic"}


def query_llm(
    src: str,
    preview: str,
    images_b64: list[str],
    llm_url: str,
    model: str,
    examples: list[dict],
    user_guidance: str = "",
) -> dict | None:
    few_shot = ""
    if examples:
        lines = [f"- {os.path.basename(ex.get('src',''))} -> {ex.get('corrected_dst')}/{ex.get('new_name','')} ({ex.get('feedback','')})" for ex in examples[-5:]]
        few_shot = "\nRecent human corrections:\n" + "\n".join(lines)

    sys_prompt = (
        "You are a file & folder taxonomy organizer for /storage. "
        "Inspect the file/archive/media contents and propose a clean destination and descriptive filename/foldername. "
        "CRITICAL: Never deconstruct cohesive folders; keep folders intact and rename/move the whole folder. "
        "NAMING RULE: A string of numbers, hashes, UUIDs, or random letters/numbers is NEVER acceptable as new_name; synthesize a concise, human-parseable name from the inspected contents while keeping the extension. "
        "MEDIA VS VIDEOS RULE: /storage/Media/ is STRICTLY for IMDB/TMDB/AniList TV, Movies, and Anime (*arr stack). Tutorials, home videos, clips, memes, and GIFs go under /storage/Videos/ (GIFs under /storage/Videos/GIFs/<subcat>/<aspect_res>/). "
        "VISUAL RULE: Separate Personal/Selfies, Memes, and HD Wallpapers (Wallpapers by Colorscheme then Aspect/Resolution; Photos/Videos/GIFs by Aspect/Resolution like 4K_3840x2160, 3440x1440, 2K_2560x1440, 1920x1080, 1280x720, 1024x768, 16x9, 9x16, 4x3). "
        "Return ONLY valid JSON: {\"destination\": \"/storage/...\", \"new_name\": \"clean_name.ext\", \"is_bundle\": true/false, \"confidence\": 0.0-1.0, \"dest_reason\": \"why dest\", \"name_reason\": \"why name\"}. "
        f"Allowed top-level dirs: {', '.join(TLD_PRESETS)}." + few_shot
    )
    user_prompt = f"Path: {src}\nCurrent Name: {os.path.basename(src)}\nContent Inspection: {preview[:800]}" + (f"\nUser guidance: {user_guidance}" if user_guidance else "")

    is_ollama = ":11434" in llm_url
    endpoint = llm_url.rstrip("/") + ("/api/chat" if is_ollama else "/v1/chat/completions")
    if is_ollama:
        msg = {"role": "user", "content": user_prompt}
        if images_b64:
            msg["images"] = images_b64
        payload = {"model": model, "stream": False, "format": "json", "messages": [{"role": "system", "content": sys_prompt}, msg]}
    else:
        payload = {"model": model, "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}], "temperature": 0.1}

    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body["message"]["content"] if is_ollama else body["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        dst = parsed.get("destination", "/storage/_Review")
        if not dst.startswith("/storage/"):
            dst = "/storage/_Review"
        return {
            "destination": dst,
            "new_name": os.path.basename(parsed.get("new_name") or os.path.basename(src)),
            "is_bundle": bool(parsed.get("is_bundle", os.path.isdir(src))),
            "confidence": float(parsed.get("confidence", 0.5)),
            "dest_reason": str(parsed.get("dest_reason") or parsed.get("reason") or "llm")[:120],
            "name_reason": str(parsed.get("name_reason") or "llm_content_naming")[:120],
            "model": model,
        }
    except Exception:
        return None


def find_md5_duplicate(md5_conn: sqlite3.Connection | None, src: str, size: int | None = None) -> str | None:
    if not md5_conn or os.path.isdir(src):
        return None
    try:
        if size is None:
            size = os.path.getsize(src)
        if size <= 0:
            return None
        # Check indexed size first to avoid hashing multi-GB unique files
        has_size = md5_conn.execute(
            "SELECT 1 FROM files WHERE size=? AND is_legacy=0 AND path!=? LIMIT 1",
            (size, src),
        ).fetchone()
        if not has_size:
            return None
    except Exception:
        return None
    digest = md5_quick(src)
    if not digest:
        return None
    try:
        row = md5_conn.execute(
            "SELECT path FROM files WHERE md5=? AND is_legacy=0 AND path!=? LIMIT 1",
            (digest, src),
        ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def scan_items(scan_dirs: list[str], limit: int, rules: list[dict], storage_root: str) -> list[dict]:
    """Fast metadata-only scan so the TUI renders immediately; deep inspection & MD5 run in background."""
    items = []
    for sdir in scan_dirs:
        if not os.path.isdir(sdir):
            continue
        for entry in sorted(os.scandir(sdir), key=lambda e: e.name.lower()):
            if entry.name.startswith("._") or entry.name in {".DS_Store", "Thumbs.db", ".directory"}:
                continue
            is_dir = entry.is_dir(follow_symlinks=False)
            try:
                size = 0 if is_dir else entry.stat(follow_symlinks=False).st_size
            except OSError:
                size = 0
            guess = heuristic_guess(entry.path, "", rules, storage_root)
            items.append({
                "src": entry.path,
                "name": entry.name,
                "new_name": guess["new_name"],
                "name_reason": guess["name_reason"],
                "is_dir": is_dir,
                "size": size,
                "preview": "[Inspecting in background...]",
                "dst_dir": guess["destination"],
                "confidence": guess["confidence"],
                "dest_reason": guess["dest_reason"],
                "model": guess["model"],
                "dup_of": None,
                "inspected": False,
                "status": "pending",
            })
            if limit and len(items) >= limit:
                return items
    return items


class EditModal(ModalScreen[dict | None]):
    """Searchable TLD picker + rename + optional rule creation."""
    CSS = """
    EditModal { align: center middle; }
    #dialog { width: 82; height: 34; border: thick $accent; background: $surface; padding: 1 2; }
    OptionList { height: 12; margin: 1 0; }
    #btns { height: 3; align: right middle; }
    """

    def __init__(self, item: dict) -> None:
        super().__init__()
        self.item = item

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    def compose(self) -> ComposeResult:
        ext = os.path.splitext(self.item["name"])[1].lower()
        default_pat = ext or self.item["name"].lower()[:18]
        with Vertical(id="dialog"):
            yield Label(f"[b]Edit & Train:[/b] {escape(self.item['name'])}")
            yield Input(value=normalize_storage_path(self.item["dst_dir"]), placeholder="Filter or type /storage/... destination", id="dst_input")
            yield OptionList(*[Option(p, id=p) for p in TLD_PRESETS], id="tld_list")
            yield Label("New Filename / Foldername:")
            yield Input(value=self.item["new_name"], id="name_input")
            yield Checkbox(f"Save as permanent rule (pattern: {default_pat})", value=False, id="rule_cb")
            yield Input(value=default_pat, placeholder="Rule pattern (e.g. .nsp or fitgirl)", id="pat_input")
            with Horizontal(id="btns"):
                yield Button("Cancel (Esc)", variant="default", id="cancel")
                yield Button("Apply & Log", variant="success", id="apply")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "dst_input":
            q = event.value.lower().strip()
            ol = self.query_one("#tld_list", OptionList)
            ol.clear_options()
            for p in TLD_PRESETS:
                if not q or q in p.lower():
                    ol.add_option(Option(p, id=p))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.query_one("#dst_input", Input).value = str(event.option.id)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        else:
            self.dismiss({
                "dst": self.query_one("#dst_input", Input).value.strip(),
                "new_name": self.query_one("#name_input", Input).value.strip(),
                "make_rule": self.query_one("#rule_cb", Checkbox).value,
                "pattern": self.query_one("#pat_input", Input).value.strip(),
            })


class SteerModal(ModalScreen[str | None]):
    """Prompt to steer/chat with the LLM about the current item."""
    CSS = """
    SteerModal { align: center middle; }
    #steer_box { width: 76; height: 11; border: thick $accent; background: $surface; padding: 1 2; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    def compose(self) -> ComposeResult:
        with Vertical(id="steer_box"):
            yield Label("Steer LLM (leave blank to inspect archive/media & auto-classify):")
            yield Input(placeholder="e.g. Switch homebrew -> /storage/Games/Switch/Homebrew", id="steer_input")
            with Horizontal():
                yield Button("Cancel (Esc)", id="cancel")
                yield Button("Ask Model", variant="primary", id="ask")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        else:
            self.dismiss(self.query_one("#steer_input", Input).value.strip())

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


class HelpModal(ModalScreen[None]):
    """Quick workflow guide."""
    CSS = """
    HelpModal { align: center middle; }
    #help_box { width: 76; height: 22; border: thick $accent; background: $surface; padding: 1 2; }
    """
    BINDINGS = [Binding("escape", "close", "Close"), Binding("enter", "close", "Close")]

    def action_close(self) -> None:
        self.dismiss(None)

    def compose(self) -> ComposeResult:
        with Vertical(id="help_box"):
            yield Static(
                "[bold cyan]Storage Organizer TUI — Quick Workflow[/bold cyan]\n\n"
                "[b]1. Check LLM & Mode Bar:[/b] Starts in [yellow]DRY-RUN[/yellow] (safe preview). Press [b]d[/b] to switch to [green]LIVE-MOVE[/green].\n"
                "[b]2. Classify with AI:[/b] Press [b]b[/b] to run the LLM on 20 pending items, or [b]c[/b] to inspect & steer the current item.\n"
                "[b]3. Review & Approve:[/b]\n"
                "   • [b]a[/b] = Approve & move (rename + move atomically on Btrfs)\n"
                "   • [b]A[/b] = Bulk-approve all visible pending items with conf ≥ 0.90\n"
                "   • [b]e[/b] = Edit dest/name, log LoRA example, & optionally save a permanent rule\n"
                "   • [b]s[/b] = Skip   • [b]u[/b] = Undo last move   • [b]f[/b] = Cycle filter\n"
                "[b]Status codes:[/b] [green]OK[/green]=moved  [cyan]DR[/cyan]=dry-run  [magenta]DP[/magenta]=exact dup  [red]ER[/red]=error  [dim]SK[/dim]=skipped  ..=pending\n"
            )
            yield Button("Close (Esc)", variant="primary", id="close")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)


class StorageOrganizerApp(App):
    CSS = """
    #stats { height: 1; background: $boost; padding: 0 1; }
    #main { height: 1fr; }
    #queue { width: 55%; border: solid $primary; }
    #detail { width: 45%; border: solid $secondary; padding: 1; overflow-y: auto; }
    #status { height: 1; background: $panel; padding: 0 1; color: $text; }
    """
    BINDINGS = [
        Binding("a", "approve", "Approve"),
        Binding("e", "edit", "Edit+Train"),
        Binding("c", "steer", "Ask LLM"),
        Binding("b", "batch_llm", "Batch LLM"),
        Binding("A", "bulk_approve", "Bulk >=0.90"),
        Binding("f", "cycle_filter", "Filter"),
        Binding("s", "skip", "Skip"),
        Binding("u", "undo", "Undo"),
        Binding("d", "toggle_dry", "Dry/Live"),
        Binding("?", "help", "Help"),
        Binding("q", "quit", "Quit"),
    ]

    FILTERS = ["all", "low_conf", "archives", "bundles", "duplicates", "pending"]

    def __init__(self, args) -> None:
        super().__init__()
        self.args = args
        self.args.storage_root = normalize_storage_path(args.storage_root)
        self.conn = ensure_db(args.db)
        self.rules = load_rules(args.rules)
        self.examples = load_recent_examples(args.lora)
        self.items = scan_items(args.scan_dirs, args.limit, self.rules, self.args.storage_root)
        self.visible_indices: list[int] = list(range(len(self.items)))
        self.filter_idx = 0
        self.dry_run = not args.execute
        self.approved_cnt = 0
        self.corrected_cnt = 0
        self.error_cnt = 0
        self.llm_status = "checking..."

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("", id="stats")
        with Horizontal(id="main"):
            yield DataTable(id="queue", cursor_type="row")
            yield Static("", id="detail")
        yield Static("Starting... press ? for workflow guide.", id="status")
        yield Footer()

    def on_mount(self) -> None:
        dt = self.query_one("#queue", DataTable)
        dt.add_columns("Conf", "St", "Name", "Destination")
        self.refresh_table()
        self._check_llm_health()
        if self.items:
            self._enrich_items()

    @work(thread=True)
    def _check_llm_health(self) -> None:
        url = self.args.llm_url.rstrip("/")
        probe = url + ("/api/tags" if ":11434" in url else "/v1/models")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(probe, timeout=4) as resp:
                ok = 200 <= resp.status < 300
                status = f"[green]ONLINE[/green]" if ok else f"[red]HTTP {resp.status}[/red]"
        except Exception:
            status = "[red]OFFLINE[/red]"
        self.llm_status = status
        self.call_from_thread(self.update_stats)

    def action_help(self) -> None:
        self.push_screen(HelpModal())

    @work(thread=True)
    def _enrich_items(self) -> None:
        md5_conn = (
            sqlite3.connect(f"file:{self.args.md5_index}?mode=ro", uri=True)
            if os.path.exists(self.args.md5_index)
            else None
        )
        total = len(self.items)
        try:
            for i, it in enumerate(self.items):
                if it["status"] != "pending" or it.get("inspected"):
                    continue
                if i % 5 == 0 or it["size"] > 20 * 1024 * 1024:
                    self.call_from_thread(self.set_status, f"Inspecting [{i + 1}/{total}]: {it['name']}...")
                preview, _ = inspect_item(it["src"], with_images=False)
                guess = heuristic_guess(it["src"], preview, self.rules, self.args.storage_root)
                dup_of = find_md5_duplicate(md5_conn, it["src"], it["size"]) if it["size"] <= 250 * 1024 * 1024 else None
                it["preview"] = preview
                it["dup_of"] = dup_of
                it["inspected"] = True
                if it["model"] == "heuristic":
                    it["dst_dir"] = guess["destination"]
                    it["new_name"] = guess["new_name"]
                    it["name_reason"] = guess["name_reason"]
                    it["confidence"] = guess["confidence"]
                    it["dest_reason"] = guess["dest_reason"]
                    it["model"] = guess["model"]
                if (i + 1) % 15 == 0 or i + 1 == total:
                    def _ui_sync(pos: int = i + 1) -> None:
                        dt = self.query_one("#queue", DataTable)
                        cur = dt.cursor_row or 0
                        self.refresh_table(keep_row=cur)
                        self.set_status(f"Inspected {pos}/{total} items." if pos < total else f"Ready — {total} items inspected.")
                    self.call_from_thread(_ui_sync)
        finally:
            if md5_conn:
                md5_conn.close()

    def update_stats(self) -> None:
        mode = "[bold yellow]DRY-RUN[/bold yellow]" if self.dry_run else "[bold green]LIVE-MOVE[/bold green]"
        flt = self.FILTERS[self.filter_idx]
        err_part = f" | [red]Err:{self.error_cnt}[/red]" if self.error_cnt else ""
        self.query_one("#stats", Static).update(
            f"{mode} | LLM: {self.llm_status} | Filter: [cyan]{flt}[/cyan] ({len(self.visible_indices)}/{len(self.items)}) | "
            f"OK:{self.approved_cnt} Corr:{self.corrected_cnt} Rules:{len(self.rules)} LoRA:{len(self.examples)}{err_part}"
        )

    def refresh_table(self, keep_row: int = 0) -> None:
        flt = self.FILTERS[self.filter_idx]
        self.visible_indices = []
        for i, it in enumerate(self.items):
            if flt == "low_conf" and it["confidence"] >= 0.85:
                continue
            if flt == "archives" and os.path.splitext(it["name"])[1].lower() not in ARCHIVE_EXTS:
                continue
            if flt == "bundles" and not it["is_dir"]:
                continue
            if flt == "duplicates" and not it.get("dup_of"):
                continue
            if flt == "pending" and it["status"] != "pending":
                continue
            self.visible_indices.append(i)

        dt = self.query_one("#queue", DataTable)
        dt.clear()
        for idx in self.visible_indices:
            it = self.items[idx]
            conf_val = it["confidence"]
            conf_color = "green" if conf_val >= 0.85 else ("yellow" if conf_val >= 0.60 else "red")
            conf_cell = f"[{conf_color}]{conf_val:.2f}[/{conf_color}]"
            st_map = {
                "moved": "[green]OK[/green]",
                "skipped": "[dim]SK[/dim]",
                "moved(dry)": "[cyan]DR[/cyan]",
                "error": "[bold red]ER[/bold red]",
            }
            st = st_map.get(it["status"], "[magenta]DP[/magenta]" if it.get("dup_of") else "..")
            prefix = "[DIR] " if it["is_dir"] else ("[R] " if it["name"] != it["new_name"] else "")
            dt.add_row(conf_cell, st, f"{prefix}{escape(it['name'])}", escape(f"{it['dst_dir']}/{it['new_name']}"), key=str(idx))
        if self.visible_indices:
            row = max(0, min(keep_row, len(self.visible_indices) - 1))
            dt.move_cursor(row=row)
            self.show_detail(self.visible_indices[row])
        else:
            self.query_one("#detail", Static).update("No items match current filter.")
        self.update_stats()

    def current_item_index(self) -> int | None:
        dt = self.query_one("#queue", DataTable)
        if not self.visible_indices or dt.cursor_row is None or dt.cursor_row >= len(self.visible_indices):
            return None
        return self.visible_indices[dt.cursor_row]

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key and event.row_key.value is not None:
            self.show_detail(int(event.row_key.value))

    def show_detail(self, idx: int) -> None:
        it = self.items[idx]
        renamed = it["name"] != it["new_name"]
        diff_line = f"[red]{escape(it['name'])}[/red] -> [green]{escape(it['new_name'])}[/green]" if renamed else f"[green]{escape(it['new_name'])}[/green] (unchanged)"
        kind = "COHESIVE BUNDLE (DIR)" if it["is_dir"] else f"FILE ({format_size(it['size'], False)})"
        dup_line = f"[bold magenta]EXACT_DUPLICATE OF:[/bold magenta] {escape(it['dup_of'])}\n" if it.get("dup_of") else ""
        err_line = f"[bold red]ERROR:[/bold red] {escape(it['error'])}\n" if it.get("error") else ""
        mode_hint = "[yellow]DRY-RUN — press d for LIVE-MOVE[/yellow]" if self.dry_run else "[green]LIVE-MOVE ACTIVE[/green]"
        txt = (
            f"{mode_hint}  |  [dim]? for guide[/dim]\n"
            f"[b]Rename Diff:[/b] {diff_line}\n"
            f"{err_line}{dup_line}"
            f"[b]Type:[/b] {kind}\n"
            f"[b]Source:[/b] {escape(it['src'])}\n"
            f"[b]Destination:[/b] [cyan]{escape(it['dst_dir'])}[/cyan]\n"
            f"[b]Dest Reason:[/b] {escape(it['dest_reason'])}\n"
            f"[b]Name Reason:[/b] {escape(it['name_reason'])}\n"
            f"[b]Model:[/b] {escape(it['model'])} (conf={it['confidence']:.2f}) | [b]Status:[/b] {it['status']}\n"
            f"{'-' * 44}\n[b]Content Inspection:[/b]\n{escape(it['preview'])}"
        )
        self.query_one("#detail", Static).update(txt)

    def set_status(self, msg: str) -> None:
        self.query_one("#status", Static).update(msg)

    def _execute_move(self, idx: int, corrected: bool = False) -> None:
        it = self.items[idx]
        dst_dir = same_mount_dest(it["src"], normalize_storage_path(it["dst_dir"]))
        target_path = unique_dest(os.path.join(dst_dir, it["new_name"]))
        if self.dry_run:
            it["status"] = "moved(dry)"
            it.pop("error", None)
            self.set_status(f"[DRY-RUN] Would move -> {target_path}")
            self.notify(f"DRY-RUN: {it['name']} -> {dst_dir}", title="Preview Only")
            return
        try:
            os.makedirs(dst_dir, exist_ok=True)
            digest = md5_quick(it["src"]) if (not it["is_dir"] and it["size"] <= 512 * 1024 * 1024) else None
            shutil.move(it["src"], target_path)
            ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self.conn.execute(
                "INSERT INTO moves(timestamp,phase,action,md5,sha256,src,dst,model,confidence,reason,user_corrected_dst) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (ts, "phase4_tui", "move_tui", digest, None, it["src"], target_path, it["model"], it["confidence"], f"{it['dest_reason']}|{it['name_reason']}", dst_dir if corrected else None),
            )
            self.conn.commit()
            it["status"] = "moved"
            it.pop("error", None)
            self.approved_cnt += 1
            self.set_status(f"Moved -> {target_path}")
            self.notify(f"Moved to {dst_dir}/{os.path.basename(target_path)}", title="Done")
        except Exception as e:
            it["status"] = "error"
            it["error"] = str(e)
            self.error_cnt += 1
            self.set_status(f"MOVE ERROR: {e}")
            self.notify(str(e), title="Move Failed", severity="error", timeout=8)

    def action_approve(self) -> None:
        idx = self.current_item_index()
        if idx is None:
            return
        row = self.query_one("#queue", DataTable).cursor_row
        self._execute_move(idx, corrected=False)
        self.refresh_table(keep_row=row + 1)

    def action_bulk_approve(self) -> None:
        moved = 0
        errs = 0
        for idx in list(self.visible_indices):
            it = self.items[idx]
            if it["status"] == "pending" and it["confidence"] >= 0.90:
                self._execute_move(idx, corrected=False)
                if it["status"] == "error":
                    errs += 1
                else:
                    moved += 1
        self.refresh_table()
        msg = f"Bulk-approved {moved} items (conf >= 0.90)" + (f", {errs} errors." if errs else ".")
        self.set_status(msg)
        self.notify(msg, severity="warning" if errs else "information")

    def action_skip(self) -> None:
        idx = self.current_item_index()
        if idx is None:
            return
        row = self.query_one("#queue", DataTable).cursor_row
        self.items[idx]["status"] = "skipped"
        self.refresh_table(keep_row=row + 1)
        self.set_status("Skipped item.")

    def action_toggle_dry(self) -> None:
        self.dry_run = not self.dry_run
        self.update_stats()
        mode = "DRY-RUN (safe preview)" if self.dry_run else "LIVE-MOVE (real moves!)"
        self.set_status(f"Switched to {mode}.")
        self.notify(f"Mode: {mode}", severity="information" if self.dry_run else "warning")

    def action_cycle_filter(self) -> None:
        self.filter_idx = (self.filter_idx + 1) % len(self.FILTERS)
        self.refresh_table()

    def action_edit(self) -> None:
        idx = self.current_item_index()
        if idx is None:
            return
        it = self.items[idx]
        row = self.query_one("#queue", DataTable).cursor_row

        def on_done(res: dict | None) -> None:
            if not res:
                return
            norm_dst = normalize_storage_path(res["dst"])
            if not norm_dst.startswith("/storage/"):
                self.set_status("Aborted: destination must start with /storage/")
                self.notify("Destination must start with /storage/", severity="error")
                return
            orig_dst = it["dst_dir"]
            it["dst_dir"] = norm_dst
            it["new_name"] = os.path.basename(res["new_name"]) or it["name"]
            it["dest_reason"] = "human_corrected"
            it["name_reason"] = "human_renamed"
            self.corrected_cnt += 1
            append_lora_example(self.args.lora, {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "src": it["src"],
                "model_guess": orig_dst,
                "corrected_dst": it["dst_dir"],
                "new_name": it["new_name"],
                "feedback": "tui_edit_modal",
            })
            self.examples = load_recent_examples(self.args.lora)
            if res["make_rule"] and res["pattern"]:
                self.rules.append({"pattern": res["pattern"], "destination": it["dst_dir"], "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                save_rules(self.args.rules, self.rules)
                self.notify(f"Rule saved: '{res['pattern']}' -> {it['dst_dir']}", title="Training Updated")
            self._execute_move(idx, corrected=True)
            self.refresh_table(keep_row=row + 1)

        self.push_screen(EditModal(it), on_done)

    def action_steer(self) -> None:
        idx = self.current_item_index()
        if idx is None:
            return

        def on_steer(guidance: str | None) -> None:
            if guidance is None:
                return
            self._run_llm_one(idx, guidance)

        self.push_screen(SteerModal(), on_steer)

    @work(thread=True)
    def _run_llm_one(self, idx: int, guidance: str) -> None:
        it = self.items[idx]
        self.call_from_thread(self.set_status, f"Inspecting & querying {self.args.model} for {it['name']}...")
        preview, imgs = inspect_item(it["src"], with_images=True)
        res = query_llm(it["src"], preview, imgs, self.args.llm_url, self.args.model, self.examples, guidance)
        def apply() -> None:
            it["preview"] = preview
            if res:
                it["dst_dir"] = res["destination"]
                it["new_name"] = res["new_name"]
                it["confidence"] = res["confidence"]
                it["dest_reason"] = res["dest_reason"]
                it["name_reason"] = res["name_reason"]
                it["model"] = res["model"]
                if guidance:
                    append_lora_example(self.args.lora, {
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "src": it["src"],
                        "corrected_dst": res["destination"],
                        "new_name": res["new_name"],
                        "feedback": guidance,
                    })
                    self.examples = load_recent_examples(self.args.lora)
                self.set_status(f"LLM -> {res['destination']}/{res['new_name']} (conf={res['confidence']:.2f})")
            else:
                self.set_status("LLM unreachable/failed JSON; use [e] to edit manually.")
            self.refresh_table(keep_row=self.query_one("#queue", DataTable).cursor_row)
        self.call_from_thread(apply)

    @work(thread=True)
    def action_batch_llm(self) -> None:
        targets = [i for i in self.visible_indices if self.items[i]["status"] == "pending"][:20]
        if not targets:
            self.call_from_thread(self.set_status, "No pending items in current view.")
            return
        updated = 0
        for pos, idx in enumerate(targets, 1):
            it = self.items[idx]
            self.call_from_thread(self.set_status, f"Batch LLM [{pos}/{len(targets)}]: {it['name']}...")
            preview, imgs = inspect_item(it["src"], with_images=True)
            res = query_llm(it["src"], preview, imgs, self.args.llm_url, self.args.model, self.examples)
            if res:
                it["preview"] = preview
                it["dst_dir"] = res["destination"]
                it["new_name"] = res["new_name"]
                it["confidence"] = res["confidence"]
                it["dest_reason"] = res["dest_reason"]
                it["name_reason"] = res["name_reason"]
                it["model"] = res["model"]
                updated += 1
        self.call_from_thread(self.refresh_table)
        self.call_from_thread(self.set_status, f"Batch LLM complete: {updated}/{len(targets)} updated.")

    def action_undo(self) -> None:
        row = self.conn.execute("SELECT id, src, dst FROM moves WHERE phase='phase4_tui' ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            self.set_status("Nothing to undo from TUI session.")
            self.notify("Nothing to undo yet.")
            return
        if self.dry_run:
            self.set_status(f"[DRY-RUN] Would undo id={row[0]}: {row[2]} -> {row[1]}")
            return
        mid, orig_src, cur_dst = row
        try:
            if os.path.exists(cur_dst):
                rest_dst = unique_dest(same_mount_dest(cur_dst, orig_src))
                os.makedirs(os.path.dirname(rest_dst), exist_ok=True)
                shutil.move(cur_dst, rest_dst)
                self.conn.execute("DELETE FROM moves WHERE id=?", (mid,))
                self.conn.commit()
                self.set_status(f"Undid move -> restored {rest_dst}")
                self.notify(f"Restored {os.path.basename(rest_dst)}", title="Undo Complete")
            else:
                self.set_status(f"Cannot undo: {cur_dst} missing.")
                self.notify(f"Missing: {cur_dst}", severity="error")
        except Exception as e:
            self.set_status(f"UNDO ERROR: {e}")
            self.notify(str(e), title="Undo Failed", severity="error")


def reconcile_manual_moves(db_path: str, md5_index_path: str, lora_path: str) -> int:
    if not os.path.exists(db_path) or not os.path.exists(md5_index_path):
        print("Missing storage_organizer.sqlite or storage_md5_index.sqlite")
        return 1
    conn = ensure_db(db_path)
    md5_conn = sqlite3.connect(f"file:{md5_index_path}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, dst, md5 FROM moves WHERE user_corrected_dst IS NULL AND md5 IS NOT NULL"
    ).fetchall()
    reconciled = 0
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for mid, logged_dst, digest in rows:
        if os.path.exists(logged_dst):
            continue
        match = md5_conn.execute(
            "SELECT path FROM files WHERE md5=? AND path!=? LIMIT 1",
            (digest, logged_dst),
        ).fetchone()
        if match:
            new_path = match[0]
            conn.execute("UPDATE moves SET user_corrected_dst=? WHERE id=?", (new_path, mid))
            append_lora_example(lora_path, {
                "timestamp": ts,
                "src": logged_dst,
                "corrected_dst": os.path.dirname(new_path),
                "new_name": os.path.basename(new_path),
                "feedback": "manual_file_manager_move",
            })
            reconciled += 1
    conn.commit()
    md5_conn.close()
    conn.close()
    print(f"RECONCILED_MANUAL_MOVES: {reconciled}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Interactive Storage Organizer Textual TUI")
    ap.add_argument("--scan-dirs", nargs="+", default=["/storage/_Review", "/storage/_Inbox"])
    ap.add_argument("--storage-root", default=DEFAULT_STORAGE_ROOT)
    ap.add_argument("--db", default=DEFAULT_DB_PATH)
    ap.add_argument("--md5-index", default=DEFAULT_MD5_INDEX)
    ap.add_argument("--lora", default=DEFAULT_LORA_JSONL)
    ap.add_argument("--rules", default=DEFAULT_RULES_JSON)
    ap.add_argument("--llm-url", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="huihui_ai/gemma-4-abliterated:E4B-qat")
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--execute", action="store_true", help="Start in LIVE-MOVE mode instead of DRY-RUN")
    ap.add_argument("--reconcile-manual", action="store_true", help="Detect manual file manager moves via MD5 and log as training data")
    args = ap.parse_args()
    if args.reconcile_manual:
        return reconcile_manual_moves(args.db, args.md5_index, args.lora)
    return StorageOrganizerApp(args).run() or 0


if __name__ == "__main__":
    sys.exit(main())
