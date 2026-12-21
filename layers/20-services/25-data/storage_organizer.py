#!/usr/bin/env python3
"""
Periodic Fleet Storage Organizer for NFP (/Vegapunk_Records on luffy).
Organizes staged directories from local & remote machines into /Vegapunk_Records without
breaking multi-file game/movie directories, active downloads, or git repos.
"""

import argparse
import grp
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

DEFAULT_STORAGE_ROOT = "/Vegapunk_Records"
DEFAULT_MIN_AGE_SEC = 300

SKIP_NAMES = {
    ".directory",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    ".syncing",
    ".git",
    ".stfolder",
    ".Private.enc",
    "Private",
    "Syncthing",
}

SKIP_SUFFIXES = (".part", ".crdownload", ".aria2", ".!qB", ".tmp", ".rsync-tmp")

ROM_EXTENSIONS = {
    ".gba": "gba",
    ".gbc": "gbc",
    ".gb": "gb",
    ".nds": "nds",
    ".3ds": "3ds",
    ".cia": "3ds",
    ".nes": "nes",
    ".snes": "snes",
    ".smc": "snes",
    ".sfc": "snes",
    ".z64": "n64",
    ".n64": "n64",
    ".v64": "n64",
    ".xci": "switch",
    ".nsp": "switch",
    ".nsz": "switch",
    ".xcz": "switch",
    ".cso": "psp",
    ".wbfs": "wii",
    ".rvz": "gc",
    ".gdi": "dreamcast",
    ".cdi": "dreamcast",
    ".chd": "psx",
}

EBOOK_EXTENSIONS = {".epub", ".mobi", ".azw", ".azw3", ".fb2", ".djvu"}
COMIC_EXTENSIONS = {".cbz", ".cbr"}
DOC_EXTENSIONS = {".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".csv", ".ods"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".avif", ".bmp", ".tiff", ".svg"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".flac", ".wav", ".aac", ".ogg", ".m4a", ".opus"}
ARCHIVE_EXTENSIONS = {".zip", ".rar", ".7z", ".tgz", ".xz", ".bz2"}
DB_EXTENSIONS = {".sql", ".db", ".sqlite", ".sqlite3", ".kdbx", ".wallet"}
INSTALLER_EXTENSIONS = {".appimage", ".deb", ".rpm"}

CODE_SUBDIRS = {
    ".nix": "Nix_Expressions",
    ".py": "Python_Scripts",
    ".sh": "Shell_Scripts",
    ".patch": "Git_Patches",
    ".diff": "Git_Patches",
}

TOPIC_KEYWORDS = {
    "Cybersecurity_and_PenTesting": [
        "hack", "exploit", "cyber", "security", "pentest", "metasploit", "kali",
        "forensic", "revers", "malware", "osint", "wifi", "burp", "injection",
        "phish", "threat", "vulnerab", "penetration", "privilege escalation",
    ],
    "Programming_and_NixOS": [
        "python", "nix", "nixos", "rust", "linux", "bash", "javascript", "golang",
        "c++", "c#", "java", "devops", "docker", "kubernetes", "git", "api",
        "compiler", "algo", "agentic", "llm", "machine learning", "neural",
    ],
    "SEO_Marketing_and_Business": [
        "seo", "marketing", "business", "sales", "ecommerce", "brand", "copywriting",
        "funnel", "monetiz", "entrepreneur", "advertising",
    ],
    "Hardware_and_Phone_Repair": [
        "phone", "repair", "hardware", "schematic", "circuit", "android", "iphone",
        "emmc", "edl", "jtag", "solder", "motherboard", "firmware", "pinout",
    ],
    "Crypto_Finance_and_Security": [
        "crypto", "bitcoin", "ethereum", "finance", "tax", "credit", "grant",
        "banking", "invest", "trading", "wallet", "ledger", "stock", "forex", "offshore",
    ],
}

MOVIE_MARKERS = ("1080p", "2160p", "720p", "4k", "bluray", "web-dl", "webrip", "yts", "x264", "x265", "hevc", "remux")
SHOW_RE = re.compile(r"\bs\d{1,2}e\d{1,2}\b|\bseason[\s._-]?\d+\b", re.IGNORECASE)


def should_skip_name(name):
    if name in SKIP_NAMES or name.startswith(".") or name.endswith(SKIP_SUFFIXES):
        return True
    return False


def is_recent(path, now_ts, min_age_sec):
    try:
        st = os.stat(path)
        if (now_ts - st.st_mtime) < min_age_sec:
            return True
        if os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for f in files:
                    fp = os.path.join(root, f)
                    if (now_ts - os.stat(fp).st_mtime) < min_age_sec:
                        return True
        return False
    except OSError:
        return True


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def resolve_ids(user_name, group_name):
    try:
        uid = pwd.getpwnam(user_name).pw_uid
    except KeyError:
        uid = -1
    try:
        gid = grp.getgrnam(group_name).gr_gid
    except KeyError:
        gid = -1
    return uid, gid


def apply_ownership(path, storage_root, uid, users_gid, media_gid):
    rel = os.path.relpath(path, storage_root)
    top = rel.split(os.sep, 1)[0]
    gid = media_gid if top in ("Media", "ROMs", "Calibre") and media_gid != -1 else users_gid
    if os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            if uid != -1 or gid != -1:
                try:
                    os.chown(root, uid, gid)
                except OSError:
                    pass
            for name in dirs + files:
                try:
                    os.chown(os.path.join(root, name), uid, gid)
                except OSError:
                    pass
    else:
        if uid != -1 or gid != -1:
            try:
                os.chown(path, uid, gid)
            except OSError:
                pass


def unique_dest_path(dst_path):
    if not os.path.exists(dst_path):
        return dst_path
    parent = os.path.dirname(dst_path)
    base, ext = os.path.splitext(os.path.basename(dst_path))
    return os.path.join(parent, f"{base}_{int(time.time())}{ext}")


def safe_move_file(src, dst, storage_root, uid, users_gid, media_gid, dry_run):
    os.makedirs(os.path.dirname(dst), exist_ok=True) if not dry_run else None
    if os.path.exists(dst) and os.path.isfile(dst):
        try:
            if os.path.getsize(src) == os.path.getsize(dst) and sha256_file(src) == sha256_file(dst):
                print(f"[DEDUP] {src} == {dst}")
                if not dry_run:
                    os.unlink(src)
                return "dedup"
        except OSError:
            pass
        dst = unique_dest_path(dst)

    print(f"[MOVE] {src} -> {dst}")
    if dry_run:
        return "dry-run"

    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp_dst = f"{dst}.partial.{os.getpid()}"
    try:
        shutil.copy2(src, tmp_dst)
        os.replace(tmp_dst, dst)
        apply_ownership(dst, storage_root, uid, users_gid, media_gid)
        os.unlink(src)
        return "moved"
    except Exception as exc:
        if os.path.exists(tmp_dst):
            try:
                os.unlink(tmp_dst)
            except OSError:
                pass
        print(f"[ERROR] Failed moving {src} -> {dst}: {exc}", file=sys.stderr)
        return "error"


def safe_move_dir(src_dir, dst_dir, storage_root, uid, users_gid, media_gid, dry_run):
    if os.path.exists(dst_dir):
        dst_dir = unique_dest_path(dst_dir)
    print(f"[MOVE-DIR] {src_dir} -> {dst_dir}")
    if dry_run:
        return "dry-run"
    os.makedirs(os.path.dirname(dst_dir), exist_ok=True)
    try:
        shutil.move(src_dir, dst_dir)
        apply_ownership(dst_dir, storage_root, uid, users_gid, media_gid)
        return "moved-dir"
    except Exception as exc:
        print(f"[ERROR] Failed moving directory {src_dir} -> {dst_dir}: {exc}", file=sys.stderr)
        return "error"


def get_doc_topic(filename):
    lower = filename.lower()
    for topic, keywords in TOPIC_KEYWORDS.items():
        if any(kw in lower for kw in keywords):
            return topic
    return "General_Reference"


def console_platform_from_name(lower):
    if "ps2" in lower:
        return "ps2"
    if "psx" in lower or "ps1" in lower:
        return "psx"
    if "psp" in lower:
        return "psp"
    if "gamecube" in lower or re.search(r"\bgc\b", lower):
        return "gc"
    if "wii" in lower:
        return "wii"
    if "xbox" in lower:
        return "xbox"
    if "switch" in lower or "nsp" in lower or "xci" in lower:
        return "switch"
    return None


def load_learned_rules(storage_root):
    rules_path = os.path.join(storage_root, "Database", "storage_organizer_rules.json")
    if not os.path.exists(rules_path):
        return []
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def is_gibberish_name(stem):
    s = re.sub(r"^f\d{5,}_?", "", stem)
    if not s or re.fullmatch(r"[\d_.-]+", s) or re.fullmatch(r"[0-9a-fA-F]{8,}", s):
        return True
    if re.fullmatch(r"(recup_dir|file|doc|img|archive|download|untitled|copy)[_.\d-]*", s, re.I):
        return True
    digits = sum(c.isdigit() for c in s)
    return len(s) >= 8 and digits > len(s) * 0.55 and "_" not in s and "-" not in s and " " not in s


def rename_gibberish_from_contents(src_path):
    fname = os.path.basename(src_path)
    stem, ext = os.path.splitext(fname)
    if stem.lower().endswith(".tar"):
        stem, tar_ext = os.path.splitext(stem)
        ext = tar_ext + ext
    if not is_gibberish_name(stem):
        return fname
    try:
        entries = []
        if ext.lower() == ".zip":
            with zipfile.ZipFile(src_path, "r") as zf:
                entries = zf.namelist()[:30]
        elif ext.lower() in (".tar", ".gz", ".tgz", ".xz", ".bz2") and tarfile.is_tarfile(src_path):
            with tarfile.open(src_path, "r:*") as tf:
                entries = tf.getnames()[:30]
        if entries:
            top_dirs = {e.split("/")[0] for e in entries if "/" in e and e.split("/")[0] not in {".", "__MACOSX"}}
            if len(top_dirs) == 1:
                cand = next(iter(top_dirs))
                if not is_gibberish_name(cand):
                    return re.sub(r"[^a-zA-Z0-9._-]+", "_", cand).strip("._-")[:60] + ext.lower()
            for e in entries:
                base = os.path.splitext(os.path.basename(e.rstrip("/")))[0]
                if base and not is_gibberish_name(base) and base.lower() not in {"readme", "license", "index"}:
                    return re.sub(r"[^a-zA-Z0-9._-]+", "_", base).strip("._-")[:60] + f"_archive{ext.lower()}"
        with open(src_path, "rb") as f:
            raw = f.read(1024)
        if b"\x00" not in raw:
            txt = raw.decode("utf-8", errors="replace")
            words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", txt)][:5]
            if words:
                return "_".join(words)[:60] + ext.lower()
    except Exception:
        pass
    return fname


def probe_dimensions(src_path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", src_path],
            stderr=subprocess.DEVNULL, text=True, timeout=6,
        ).strip()
        if "x" in out:
            w, h = out.splitlines()[0].split("x")[:2]
            return int(w), int(h)
    except Exception:
        pass
    return None, None


def aspect_res_bucket(w, h):
    if not w or not h:
        return "Unknown_Res"
    exact = {
        (3840, 2160): "4K_3840x2160",
        (3440, 1440): "3440x1440",
        (2560, 1440): "2K_2560x1440",
        (1920, 1080): "1920x1080",
        (1280, 720): "1280x720",
        (1024, 768): "1024x768",
    }
    if (w, h) in exact:
        return exact[(w, h)]
    r = w / h
    if r >= 2.2:
        return "Ultrawide"
    if 1.70 <= r <= 1.85:
        return "16x9"
    if 1.55 <= r < 1.70:
        return "16x10"
    if 1.28 <= r <= 1.40:
        return "4x3"
    if 0.95 <= r <= 1.05:
        return "1x1"
    if 0.50 <= r <= 0.62:
        return "9x16"
    return "Portrait" if r < 0.95 else "Other_Aspect"


def wallpaper_colorscheme(src_path):
    try:
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", src_path, "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stderr=subprocess.DEVNULL, timeout=6,
        )
        if len(raw) >= 3:
            r, g, b = raw[0], raw[1], raw[2]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            sat = max(r, g, b) - min(r, g, b)
            if sat < 22:
                return "Dark" if lum < 95 else ("Light" if lum > 180 else "Monochrome")
            if lum < 65:
                return "Dark"
            if r > g + 35 and r > b + 35:
                return "Warm_Red_Orange"
            if b > r + 30 or g > r + 30:
                return "Cool_Blue_Green"
            if sat > 140:
                return "Neon_Vibrant"
            return "Balanced"
    except Exception:
        pass
    return "Unsorted_Color"


def visual_subcat(full_low):
    if any(k in full_low for k in ("selfie", "dcim", "pxl_", "img_20", "vid_20", "camera", "personal", "family", "vacation", "chopper")):
        return "Personal"
    if any(k in full_low for k in ("meme", "reddit", "discord", "twitter", "tiktok", "instagram", "shitpost", "reaction")):
        return "Memes"
    return "General"


VIP_KEYWORDS = (
    "cybersecurity", "cyber_security", "pentest", "penetration", "hacking", "hacker",
    "osint", "exploit", "redteam", "red_team", "blueteam", "infosec", "malware",
    "reverse_engineering", "lockpick", "opsec", "fraud", "carding", "scam", "phishing",
    "social_engineering", "anonymity", "darkweb", "tor_", "tails",
)
NSFW_KEYWORDS = ("hentai", "18+", "nsfw", "doujin", "erotica", "adult_only", "xxx", "rule34")
ADMIN_DOC_KEYWORDS = ("receipt", "invoice", "contract", "agreement", "form", "tax", "bank", "statement", "lease", "warranty", "bill")
BOOK_PDF_KEYWORDS = ("isbn", "edition", "chapter", "oreilly", "packt", "manning", "nostarch", "apress", "wiley", "springer", "textbook", "handbook", "manual", "guide")


def route_file(src_path, category, rel_path, storage_root):
    fname = rename_gibberish_from_contents(src_path)
    lower = fname.lower()
    ext = os.path.splitext(lower)[1]
    if lower.endswith(".tar.gz"):
        ext = ".tar.gz"

    # 0. Human-taught rules from storage_organizer_tui
    full_low = src_path.lower()
    for rule in reversed(load_learned_rules(storage_root)):
        pat = (rule.get("pattern") or "").lower()
        dst_dir = rule.get("destination") or ""
        if pat and dst_dir and (pat in full_low or (pat.startswith(".") and ext == pat)):
            rel_dst = dst_dir[len("/storage/"):] if dst_dir.startswith("/storage/") else dst_dir.lstrip("/")
            return os.path.join(storage_root, rel_dst, fname)

    # 1. Calibre eBooks, VIP (Cybersecurity/Fraud/18+), & Komga comics
    is_vip = any(k in full_low for k in VIP_KEYWORDS) or any(k in full_low for k in NSFW_KEYWORDS)
    if ext in EBOOK_EXTENSIONS or ext in COMIC_EXTENSIONS:
        if is_vip:
            return os.path.join(storage_root, "Calibre", "vip-ingest", fname)
        return os.path.join(storage_root, "Calibre", "cwa-ingest", fname)

    # 2. ROMs & Emulator firmware
    if ext in ROM_EXTENSIONS:
        return os.path.join(storage_root, "ROMs", "roms", ROM_EXTENSIONS[ext], fname)
    if any(k in lower for k in ("prodkeys", "titlekeys")) or (
        "firmware" in lower and ext in (".zip", ".7z", ".rar")
    ):
        return os.path.join(storage_root, "Games", "Emulators", fname)
    if ext == ".iso" or lower.endswith(".nkit.iso"):
        if any(
            k in lower
            for k in (
                "windows", "ubuntu", "nixos", "debian", "catalina", "fedora",
                "archlinux", "ventoy", "livecd", "gparted", "rescue", "kali",
                "mint", "tails", "linux",
            )
        ):
            return os.path.join(storage_root, "Backups", "OS_Images", fname)
        plat = console_platform_from_name(lower)
        if plat:
            return os.path.join(storage_root, "ROMs", "roms", plat, fname)
        if any(m in lower for m in MOVIE_MARKERS) or "movie" in lower:
            return os.path.join(storage_root, "Media", "library", "movies", fname)
        return os.path.join(storage_root, "Games", "PC", fname)

    # 3. GIFs -> Videos/GIFs/<subcat>/<aspect_res>
    if ext == ".gif":
        w, h = probe_dimensions(src_path)
        return os.path.join(storage_root, "Videos", "GIFs", visual_subcat(full_low), aspect_res_bucket(w, h), fname)

    # 3b. Images / Photos (Wallpapers by colorscheme -> aspect_res; Personal/Memes/General -> aspect_res)
    if ext in IMAGE_EXTENSIONS:
        w, h = probe_dimensions(src_path)
        ar = aspect_res_bucket(w, h)
        if any(k in full_low for k in ("wallpaper", "background", ".backgrounds", "desktop", "ultrawide")):
            return os.path.join(storage_root, "Pictures", "Wallpapers", wallpaper_colorscheme(src_path), ar, fname)
        return os.path.join(storage_root, "Pictures", visual_subcat(full_low), ar, fname)

    # 4. Videos (Media/ ONLY for IMDB/TMDB/AniList *arr TV & Movies; everything else -> Videos/)
    if ext in VIDEO_EXTENSIONS:
        is_tutorial = any(k in full_low for k in ("tutorial", "course", "lecture", "lesson", "bootcamp", "udemy", "howto", "obs_", "screen_recording"))
        if not is_tutorial and SHOW_RE.search(fname):
            return os.path.join(storage_root, "Media", "library", "shows", fname)
        if not is_tutorial and (any(m in lower for m in MOVIE_MARKERS) or re.search(r"\b(19|20)\d{2}\b.*(1080p|2160p|720p|bluray|webrip|web-dl|hevc|x265)", lower)):
            return os.path.join(storage_root, "Media", "library", "movies", fname)
        w, h = probe_dimensions(src_path)
        ar = aspect_res_bucket(w, h)
        if is_tutorial:
            return os.path.join(storage_root, "Videos", "Tutorials", ar, fname)
        sub = visual_subcat(full_low)
        return os.path.join(storage_root, "Videos", sub if sub != "General" else "Clips", ar, fname)

    # 5. Audio
    if ext in AUDIO_EXTENSIONS:
        return os.path.join(storage_root, "Media", "library", "music", fname)

    # 6. Games context
    if category == "Games":
        return os.path.join(storage_root, "Games", "PC", fname)

    # 7. Documents: VIP Guides/18+ -> Calibre VIP; Qualified Books -> Calibre CWA; General/Personal -> /storage/Documents
    if ext in DOC_EXTENSIONS or ext in (".opdf",):
        if is_vip:
            return os.path.join(storage_root, "Calibre", "vip-ingest", fname)
        if any(k in full_low for k in ADMIN_DOC_KEYWORDS):
            return os.path.join(storage_root, "Documents", "Personal_Admin", fname)
        if ext == ".pdf":
            try:
                fsize = os.path.getsize(src_path)
            except OSError:
                fsize = 0
            if any(k in full_low for k in BOOK_PDF_KEYWORDS) or fsize >= 2 * 1024 * 1024:
                return os.path.join(storage_root, "Calibre", "cwa-ingest", fname)
        return os.path.join(storage_root, "Documents", "General", fname)
    if ext in SPREADSHEET_EXTENSIONS:
        return os.path.join(storage_root, "Documents", "Spreadsheets", fname)
    if ext in CODE_SUBDIRS:
        return os.path.join(storage_root, "Documents", "Development", CODE_SUBDIRS[ext], fname)
    if ext in DB_EXTENSIONS:
        return os.path.join(storage_root, "Documents", "Databases_and_Wallets", fname)
    if ext in INSTALLER_EXTENSIONS:
        return os.path.join(storage_root, "Documents", "Software", fname)

    # 8. Archives
    if ext in ARCHIVE_EXTENSIONS or ext == ".tar.gz":
        if any(k in lower for k in ("fitgirl", "repack", "crack", "game", "portable")):
            return os.path.join(storage_root, "Games", "PC", fname)
        if any(k in lower for k in ("rom", "pokemon", "mario", "zelda", "sonic")):
            return os.path.join(storage_root, "ROMs", "roms", "arcade", fname)
        if any(k in lower for k in ("backup", "bak", "dump")):
            return os.path.join(storage_root, "Backups", "archives", fname)
        return os.path.join(storage_root, "_Review", fname)

    return os.path.join(storage_root, "Misc", fname)


def is_release_media_dir(dir_path):
    name = os.path.basename(dir_path).lower()
    if any(m in name for m in MOVIE_MARKERS) or SHOW_RE.search(name):
        return "shows" if SHOW_RE.search(name) else "movies"
    return None


def prune_empty_dirs(root_dir, keep_root=True):
    for current, dirs, files in os.walk(root_dir, topdown=False):
        if keep_root and os.path.abspath(current) == os.path.abspath(root_dir):
            continue
        try:
            if not os.listdir(current):
                os.rmdir(current)
        except OSError:
            pass


def process_category_dir(cat_dir, category, storage_root, min_age_sec, uid, users_gid, media_gid, dry_run, stats):
    if not os.path.isdir(cat_dir):
        return
    try:
        top_entries = sorted(os.listdir(cat_dir))
    except OSError as exc:
        print(f"[WARN] Cannot read {cat_dir}: {exc}", file=sys.stderr)
        return

    for entry in top_entries:
        if should_skip_name(entry):
            continue
        full_path = os.path.join(cat_dir, entry)
        if os.path.islink(full_path):
            continue
        if is_recent(full_path, time.time(), min_age_sec):
            stats["skipped_recent"] += 1
            continue

        # Keep intact top-level PC Game directories & Movie/TV release folders
        if os.path.isdir(full_path):
            if os.path.exists(os.path.join(full_path, ".git")) or os.path.exists(os.path.join(full_path, ".stfolder")):
                continue
            if category == "Games":
                dst_dir = os.path.join(storage_root, "Games", "PC", entry)
                res = safe_move_dir(full_path, dst_dir, storage_root, uid, users_gid, media_gid, dry_run)
                stats[res] = stats.get(res, 0) + 1
                continue
            if category == "Videos":
                media_kind = is_release_media_dir(full_path)
                if media_kind:
                    dst_dir = os.path.join(storage_root, "Media", "library", media_kind, entry)
                    res = safe_move_dir(full_path, dst_dir, storage_root, uid, users_gid, media_gid, dry_run)
                    stats[res] = stats.get(res, 0) + 1
                    continue
            if category == "Downloads":
                media_kind = is_release_media_dir(full_path)
                if media_kind:
                    dst_dir = os.path.join(storage_root, "Media", "library", media_kind, entry)
                elif any(k in entry.lower() for k in ("fitgirl", "repack", "codex", "dodi", "gog", "game")):
                    dst_dir = os.path.join(storage_root, "Games", "PC", entry)
                else:
                    dst_dir = os.path.join(storage_root, "Documents", "Software", entry)
                res = safe_move_dir(full_path, dst_dir, storage_root, uid, users_gid, media_gid, dry_run)
                stats[res] = stats.get(res, 0) + 1
                continue

            # Recurse normal subdirectories file-by-file
            for root, dirs, files in os.walk(full_path):
                dirs[:] = [
                    d
                    for d in dirs
                    if not should_skip_name(d)
                    and not os.path.exists(os.path.join(root, d, ".git"))
                    and not os.path.exists(os.path.join(root, d, ".stfolder"))
                ]
                for f in files:
                    if should_skip_name(f):
                        continue
                    fp = os.path.join(root, f)
                    if os.path.islink(fp) or not os.path.isfile(fp):
                        continue
                    if is_recent(fp, time.time(), min_age_sec):
                        stats["skipped_recent"] += 1
                        continue
                    rel = os.path.relpath(fp, cat_dir)
                    dst = route_file(fp, category, rel, storage_root)
                    res = safe_move_file(fp, dst, storage_root, uid, users_gid, media_gid, dry_run)
                    stats[res] = stats.get(res, 0) + 1
        elif os.path.isfile(full_path):
            dst = route_file(full_path, category, entry, storage_root)
            res = safe_move_file(full_path, dst, storage_root, uid, users_gid, media_gid, dry_run)
            stats[res] = stats.get(res, 0) + 1

    if not dry_run:
        prune_empty_dirs(cat_dir, keep_root=True)


def infer_category(dir_path):
    base = os.path.basename(os.path.normpath(dir_path))
    if base in ("Downloads", "Documents", "Videos", "Pictures", "Photos", "Games"):
        return base
    return "Downloads"


def main():
    parser = argparse.ArgumentParser(description="NFP Fleet /Vegapunk_Records Organizer")
    parser.add_argument("--storage-root", default=DEFAULT_STORAGE_ROOT)
    parser.add_argument("--watch-dirs", nargs="*", default=[])
    parser.add_argument("--incoming-root", default="/Vegapunk_Records/Shared/incoming")
    parser.add_argument("--min-age-seconds", type=int, default=DEFAULT_MIN_AGE_SEC)
    parser.add_argument("--owner-user", default="t0psh31f")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not os.path.ismount(args.storage_root) and not os.path.isdir(args.storage_root):
        print(f"[ERROR] Storage root {args.storage_root} is not mounted/available.", file=sys.stderr)
        sys.exit(1)

    uid, users_gid = resolve_ids(args.owner_user, "users")
    _, media_gid = resolve_ids(args.owner_user, "media")
    stats = {"moved": 0, "moved-dir": 0, "dedup": 0, "skipped_recent": 0, "error": 0, "dry-run": 0}

    for wdir in args.watch_dirs:
        if os.path.isdir(wdir):
            process_category_dir(
                wdir, infer_category(wdir), args.storage_root, args.min_age_seconds,
                uid, users_gid, media_gid, args.dry_run, stats,
            )

    inbox_dir = os.path.join(args.storage_root, "_Inbox")
    if os.path.isdir(inbox_dir):
        process_category_dir(
            inbox_dir, "Downloads", args.storage_root, args.min_age_seconds,
            uid, users_gid, media_gid, args.dry_run, stats,
        )

    if args.incoming_root and os.path.isdir(args.incoming_root):
        for host_name in sorted(os.listdir(args.incoming_root)):
            if should_skip_name(host_name):
                continue
            host_dir = os.path.join(args.incoming_root, host_name)
            if not os.path.isdir(host_dir):
                continue
            if os.path.exists(os.path.join(host_dir, ".syncing")):
                print(f"[SKIP] {host_dir} is currently syncing.")
                continue
            for cat_name in sorted(os.listdir(host_dir)):
                if should_skip_name(cat_name):
                    continue
                cat_dir = os.path.join(host_dir, cat_name)
                if os.path.isdir(cat_dir):
                    process_category_dir(
                        cat_dir, cat_name, args.storage_root, args.min_age_seconds,
                        uid, users_gid, media_gid, args.dry_run, stats,
                    )

    print(json.dumps({"storage_root": args.storage_root, "dry_run": args.dry_run, "stats": stats}))


if __name__ == "__main__":
    main()
