#!/usr/bin/env python3
"""Idempotent Homarr SQLite synchronizer for NFP fleet services and widgets."""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

ICON_BASE = "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg"
ICON_MAP = {
    "adguard": "adguard-home",
    "audiobookshelf": "audiobookshelf",
    "authentik": "authentik",
    "bazarr": "bazarr",
    "brain": "ollama",
    "caddy": "caddy",
    "calibre": "calibre-web",
    "calibre-web": "calibre-web",
    "crowdsec": "crowdsec",
    "duckdns": "duckdns",
    "extremerouter": "openrouter",
    "feishin": "feishin",
    "filebrowser": "filebrowser",
    "glances": "glances",
    "grafana": "grafana",
    "headplane": "headplane",
    "headscale": "headscale",
    "home-assistant": "home-assistant",
    "homeassistant": "home-assistant",
    "homarr": "homarr",
    "homepage": "homepage",
    "honcho": "postgresql",
    "immich": "immich",
    "jellyfin": "jellyfin",
    "jellyseerr": "jellyseerr",
    "karakeep": "karakeep",
    "komga": "komga",
    "langfuse": "langfuse",
    "lidarr": "lidarr",
    "matrix": "synapse",
    "n8n": "n8n",
    "navidrome": "navidrome",
    "netdata": "netdata",
    "nextcloud": "nextcloud",
    "ntfy": "ntfy",
    "ollama": "ollama",
    "omniroute": "litellm",
    "open-webui": "open-webui",
    "openwebui": "open-webui",
    "overseerr": "jellyseerr",
    "prometheus": "prometheus",
    "prowlarr": "prowlarr",
    "qbittorrent": "qbittorrent",
    "qdrant": "qdrant",
    "radarr": "radarr",
    "readarr": "readarr",
    "romm": "romm",
    "seanime": "seanime",
    "searxng": "searxng",
    "seerr": "jellyseerr",
    "shelfmark": "calibre",
    "sonarr": "sonarr",
    "synapse": "synapse",
    "syncthing": "syncthing",
    "tailscale": "tailscale",
    "vaultwarden": "vaultwarden",
    "webui": "open-webui",
}

AI_CATEGORIES = {"agents"}
AI_IDS = {
    "brain",
    "brain-service",
    "extremerouter",
    "hermes",
    "honcho",
    "jarvis-pwa",
    "karakeep",
    "langfuse",
    "n8n",
    "ollama",
    "omniroute",
    "open-webui",
    "openwebui",
    "polyfloor",
    "qdrant",
    "searxng",
}
MEDIA_CATEGORIES = {"brook", "vegapunk", "robin"}
MEDIA_IDS = {
    "audiobookshelf",
    "bazarr",
    "calibre-web",
    "feishin",
    "jellyfin",
    "komga",
    "lidarr",
    "navidrome",
    "overseerr",
    "prowlarr",
    "qbittorrent",
    "radarr",
    "readarr",
    "romm",
    "seanime",
    "seerr",
    "shelfmark",
    "sonarr",
}
OVERVIEW_HIGHLIGHT_IDS = [
    "jarvis-pwa",
    "hermes",
    "authentik",
    "grafana",
    "home-assistant",
    "jellyfin",
    "audiobookshelf",
    "calibre-web",
    "karakeep",
    "vaultwarden",
    "searxng",
    "adguard",
]


def det_id(key: str) -> str:
    """Return a stable 24-char lowercase alphanumeric ID from a logical key."""
    return "nfp" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:21]


def superjson(payload: dict) -> str:
    """Encode options dict in Homarr's SuperJSON envelope."""
    return json.dumps({"json": payload}, separators=(",", ":"))


def resolve_icon_url(icon_slug: str) -> str:
    """Resolve an NFP icon key to a dashboard-icons SVG URL."""
    cleaned = (icon_slug or "homarr").strip().lower()
    for prefix in ("/assets/icons/", "assets/icons/", "mdi:", "si:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    for suffix in (".svg", ".png"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
    mapped = ICON_MAP.get(cleaned, cleaned or "homarr")
    return f"{ICON_BASE}/{mapped}.svg"


def wait_for_ready(db_path: str, port: int, timeout_sec: int = 120) -> None:
    """Wait until Homarr HTTP endpoint responds and SQLite migrations finish."""
    deadline = time.monotonic() + timeout_sec
    required = {
        "app",
        "board",
        "boardGroupPermission",
        "group",
        "item",
        "item_layout",
        "layout",
        "search_engine",
        "section",
        "serverSetting",
    }
    url = f"http://127.0.0.1:{port}/"
    while time.monotonic() < deadline:
        http_ok = False
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                http_ok = resp.status < 500
        except urllib.error.HTTPError as exc:
            http_ok = exc.code < 500
        except Exception:
            http_ok = False

        if http_ok and os.path.exists(db_path):
            try:
                conn = sqlite3.connect(db_path, timeout=5.0)
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
                conn.close()
                if required.issubset({r[0] for r in rows}):
                    return
            except sqlite3.Error:
                pass
        time.sleep(2)
    raise TimeoutError(f"Timed out waiting for Homarr DB readiness at {db_path}")


class GridPlacer:
    """Pack widgets cleanly on a 12-col Base layout plus Tablet (6) and Mobile (4)."""

    def __init__(self, section_id: str, layout_ids: dict[str, str], start_y: int = 0):
        self.section_id = section_id
        self.layout_ids = layout_ids
        self.cursors = {
            "base": {"cols": 12, "x": 0, "y": start_y, "row_h": 0},
            "tablet": {"cols": 6, "x": 0, "y": start_y, "row_h": 0},
            "mobile": {"cols": 4, "x": 0, "y": start_y, "row_h": 0},
        }

    def advance_row(self) -> None:
        for st in self.cursors.values():
            if st["x"] > 0 or st["row_h"] > 0:
                st["y"] += st["row_h"]
                st["x"] = 0
                st["row_h"] = 0

    def next_coords(self, role: str, width: int, height: int) -> tuple[int, int, int, int]:
        st = self.cursors[role]
        w = min(width, st["cols"])
        if st["x"] + w > st["cols"]:
            st["y"] += st["row_h"]
            st["x"] = 0
            st["row_h"] = 0
        x, y = st["x"], st["y"]
        st["x"] += w
        st["row_h"] = max(st["row_h"], height)
        return x, y, w, height

    def place_item(
        self,
        conn: sqlite3.Connection,
        board_id: str,
        item_id: str,
        kind: str,
        options: dict,
        base_w: int,
        base_h: int,
        tablet_w: int | None = None,
        mobile_w: int | None = None,
        explicit_base: tuple[int, int] | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO item (id, board_id, kind, options, advanced_options)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              kind = excluded.kind,
              options = excluded.options
            """,
            (item_id, board_id, kind, superjson(options), '{"json": {}}'),
        )
        if explicit_base is not None:
            bx, by = explicit_base
            st = self.cursors["base"]
            st["y"] = max(st["y"], by)
            if bx + base_w >= st["cols"]:
                st["y"] = by + base_h
                st["x"] = 0
                st["row_h"] = 0
            else:
                st["x"] = bx + base_w
                st["row_h"] = max(st["row_h"], base_h)
            bw, bh = base_w, base_h
        else:
            bx, by, bw, bh = self.next_coords("base", base_w, base_h)

        tx, ty, tw, th = self.next_coords("tablet", tablet_w or min(6, base_w), base_h)
        mx, my, mw, mh = self.next_coords(
            "mobile", mobile_w or (2 if base_w <= 2 else 4), base_h
        )

        placements = [
            (item_id, self.section_id, self.layout_ids["base"], bx, by, bw, bh),
            (item_id, self.section_id, self.layout_ids["tablet"], tx, ty, tw, th),
            (item_id, self.section_id, self.layout_ids["mobile"], mx, my, mw, mh),
        ]
        for row in placements:
            conn.execute(
                """
                INSERT OR REPLACE INTO item_layout
                  (item_id, section_id, layout_id, x_offset, y_offset, width, height)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )


def upsert_apps(conn: sqlite3.Connection, services: list[dict]) -> dict[str, dict]:
    """Upsert all NFP fleet services into Homarr's app catalog."""
    catalog = {}
    for svc in services:
        app_id = det_id(f"app:{svc['id']}")
        icon_url = resolve_icon_url(svc.get("icon") or svc["id"])
        subtitle = svc.get("subtitle") or ""
        desc = f"[{svc['host']}] {subtitle}".strip()
        conn.execute(
            """
            INSERT INTO app (id, name, description, icon_url, href, ping_url)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              name = excluded.name,
              description = excluded.description,
              icon_url = excluded.icon_url,
              href = excluded.href,
              ping_url = excluded.ping_url
            """,
            (app_id, svc["name"], desc, icon_url, svc["url"], svc["pingUrl"]),
        )
        catalog[svc["id"]] = {**svc, "app_id": app_id}
    return catalog


def upsert_search_engines(conn: sqlite3.Connection, services_by_id: dict[str, dict]) -> None:
    """Add NFP SearXNG and NixOS search shortcuts."""
    searx_url = "https://search.lovelain.lol/search?q=%s"
    if "searxng" in services_by_id:
        searx_url = services_by_id["searxng"]["url"].rstrip("/") + "/search?q=%s"

    engines = [
        (
            det_id("search:searxng"),
            "SearXNG (NFP)",
            f"{ICON_BASE}/searxng.svg",
            "sx",
            "Private NFP Meta Search Engine",
            searx_url,
        ),
        (
            det_id("search:nixpkgs"),
            "NixOS Packages",
            f"{ICON_BASE}/nixos.svg",
            "nix",
            "Search NixOS Packages",
            "https://search.nixos.org/packages?query=%s",
        ),
        (
            det_id("search:nixopts"),
            "NixOS Options",
            f"{ICON_BASE}/nixos.svg",
            "nixopt",
            "Search NixOS Configuration Options",
            "https://search.nixos.org/options?query=%s",
        ),
    ]
    for eid, name, icon_url, short, desc, tmpl in engines:
        conn.execute(
            """
            INSERT INTO search_engine (id, name, icon_url, short, description, url_template, type, integration_id)
            VALUES (?, ?, ?, ?, ?, ?, 'generic', NULL)
            ON CONFLICT(id) DO UPDATE SET
              name = excluded.name,
              icon_url = excluded.icon_url,
              short = excluded.short,
              description = excluded.description,
              url_template = excluded.url_template
            """,
            (eid, name, icon_url, short, desc, tmpl),
        )


def ensure_board_and_defaults(
    conn: sqlite3.Connection, cfg: dict
) -> tuple[str, dict[str, str], bool]:
    """Ensure the NFP public board, layouts, permissions, and branding exist."""
    board_id = det_id(f"board:{cfg['boardName']}")
    existing = conn.execute("SELECT id FROM board WHERE id = ?", (board_id,)).fetchone()
    board_is_new = existing is None

    conn.execute(
        """
        INSERT INTO board (
          id, name, is_public, page_title, meta_title,
          primary_color, secondary_color, opacity, item_radius, disable_status
        )
        VALUES (?, ?, 1, ?, ?, '#fa5252', '#fd7e14', 92, 'md', 0)
        ON CONFLICT(id) DO UPDATE SET
          name = excluded.name,
          is_public = 1,
          page_title = excluded.page_title,
          meta_title = excluded.meta_title
        """,
        (board_id, cfg["boardName"], cfg["boardTitle"], cfg["boardTitle"]),
    )

    everyone = conn.execute('SELECT id FROM "group" WHERE name = \'everyone\'').fetchone()
    if everyone:
        gid = everyone[0]
        conn.execute(
            """
            INSERT OR IGNORE INTO boardGroupPermission (board_id, group_id, permission)
            VALUES (?, ?, 'view')
            """,
            (board_id, gid),
        )
        conn.execute(
            """
            UPDATE "group"
            SET home_board_id = ?, mobile_home_board_id = ?
            WHERE id = ?
            """,
            (board_id, board_id, gid),
        )

    conn.execute(
        """
        INSERT INTO serverSetting (setting_key, value)
        VALUES ('board', ?)
        ON CONFLICT(setting_key) DO UPDATE SET value = excluded.value
        """,
        (
            superjson(
                {
                    "homeBoardId": board_id,
                    "mobileHomeBoardId": board_id,
                    "enableStatusByDefault": True,
                    "forceDisableStatus": False,
                }
            ),
        ),
    )

    branding_row = conn.execute(
        "SELECT value FROM serverSetting WHERE setting_key = 'branding'"
    ).fetchone()
    branding_json = {}
    if branding_row:
        try:
            branding_json = json.loads(branding_row[0]).get("json", {})
        except Exception:
            branding_json = {}
    branding_json["appName"] = cfg["boardTitle"]
    conn.execute(
        """
        INSERT INTO serverSetting (setting_key, value)
        VALUES ('branding', ?)
        ON CONFLICT(setting_key) DO UPDATE SET value = excluded.value
        """,
        (superjson(branding_json),),
    )

    layout_ids = {
        "base": det_id(f"layout:{board_id}:base"),
        "tablet": det_id(f"layout:{board_id}:tablet"),
        "mobile": det_id(f"layout:{board_id}:mobile"),
    }
    layout_defs = [
        (layout_ids["base"], "Base", board_id, 12, 1200, "base"),
        (layout_ids["tablet"], "Tablet", board_id, 6, 600, "custom"),
        (layout_ids["mobile"], "Mobile", board_id, 4, 0, "mobile"),
    ]
    for lid, lname, bid, cols, bp, role in layout_defs:
        conn.execute(
            """
            INSERT OR IGNORE INTO layout (id, name, board_id, column_count, breakpoint, role)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (lid, lname, bid, cols, bp, role),
        )

    return board_id, layout_ids, board_is_new


def is_ai_service(svc: dict) -> bool:
    sid = svc["id"].split("@")[0].lower()
    return svc["category"] in AI_CATEGORIES or sid in AI_IDS


def is_media_service(svc: dict) -> bool:
    sid = svc["id"].split("@")[0].lower()
    return svc["category"] in MEDIA_CATEGORIES or sid in MEDIA_IDS


def ensure_tab_section(conn: sqlite3.Connection, board_id: str, name: str, pos: int) -> str:
    section_id = det_id(f"section:{board_id}:{name}")
    conn.execute(
        """
        INSERT INTO section (id, board_id, kind, x_offset, y_offset, name)
        VALUES (?, ?, 'empty', 0, ?, ?)
        ON CONFLICT(id) DO UPDATE SET name = excluded.name, y_offset = excluded.y_offset
        """,
        (section_id, board_id, pos, name),
    )
    return section_id


def append_missing_apps(
    conn: sqlite3.Connection,
    board_id: str,
    section_id: str,
    layout_ids: dict[str, str],
    tab_key: str,
    apps: list[dict],
    start_y: int = 0,
) -> None:
    """Place app cards onto a section without clobbering user edits."""
    rows = conn.execute(
        """
        SELECT i.options, il.layout_id, il.y_offset, il.height
        FROM item_layout il
        JOIN item i ON i.id = il.item_id
        WHERE il.section_id = ?
        """,
        (section_id,),
    ).fetchall()

    present_app_ids = set()
    next_base_y = start_y
    next_tablet_y = start_y
    next_mobile_y = start_y
    for opts_raw, lid, y_off, h in rows:
        bottom = (y_off or 0) + (h or 1)
        if lid == layout_ids["base"]:
            next_base_y = max(next_base_y, bottom)
        elif lid == layout_ids["tablet"]:
            next_tablet_y = max(next_tablet_y, bottom)
        elif lid == layout_ids["mobile"]:
            next_mobile_y = max(next_mobile_y, bottom)
        try:
            opts = json.loads(opts_raw).get("json", {})
            if "appId" in opts:
                present_app_ids.add(opts["appId"])
        except Exception:
            pass

    missing = [s for s in apps if s["app_id"] not in present_app_ids]
    if not missing:
        return

    placer = GridPlacer(section_id, layout_ids, start_y=next_base_y)
    placer.cursors["tablet"]["y"] = next_tablet_y
    placer.cursors["mobile"]["y"] = next_mobile_y

    for svc in missing:
        item_id = det_id(f"item:{board_id}:{tab_key}:app:{svc['id']}")
        placer.place_item(
            conn,
            board_id,
            item_id,
            "app",
            {
                "appId": svc["app_id"],
                "openIn": "newTab",
                "showTitle": True,
                "pingEnabled": True,
                "descriptionDisplayMode": "tooltip",
            },
            base_w=2,
            base_h=1,
            tablet_w=2,
            mobile_w=2,
        )


def build_initial_layout(
    conn: sqlite3.Connection,
    cfg: dict,
    board_id: str,
    layout_ids: dict[str, str],
    catalog: dict[str, dict],
    services: list[dict],
) -> None:
    """Populate tabs, widgets, and app tiles on initial creation or --rebuild."""
    overview_sec = ensure_tab_section(conn, board_id, "Overview", 0)
    ai_sec = ensure_tab_section(conn, board_id, "AI & Agents", 1)
    media_sec = ensure_tab_section(conn, board_id, "Media & Library", 2)
    infra_sec = ensure_tab_section(conn, board_id, "Infrastructure", 3)
    all_sec = ensure_tab_section(conn, board_id, "All Services", 4)

    # --- TAB 0: OVERVIEW ---
    ov = GridPlacer(overview_sec, layout_ids)
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:banner"),
        "notebook",
        {
            "showToolbar": False,
            "allowReadOnlyCheck": True,
            "content": (
                "<h3><strong>NFP Fleet Command Deck</strong></h3>"
                '<p>Navigate tabs: '
                '<a href="?tab=AI+%26+Agents" target="_self">AI &amp; Agents</a> · '
                '<a href="?tab=Media+%26+Library" target="_self">Media &amp; Library</a> · '
                '<a href="?tab=Infrastructure" target="_self">Infrastructure</a> · '
                '<a href="?tab=All+Services" target="_self">All Services</a></p>'
            ),
        },
        base_w=12,
        base_h=1,
        explicit_base=(0, 0),
    )
    ov.advance_row()
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:clock"),
        "clock",
        {"customTitleToggle": False, "showDate": True, "customTimeFormat": "HH:mm"},
        base_w=2,
        base_h=2,
        tablet_w=2,
        mobile_w=2,
        explicit_base=(0, 1),
    )
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:weather"),
        "weather",
        {
            "location": cfg["weatherLocation"],
            "hasForecast": True,
            "showHumidity": True,
            "showCurrentWindSpeed": True,
            "showCity": True,
            "animateIcons": True,
        },
        base_w=3,
        base_h=2,
        tablet_w=2,
        mobile_w=2,
        explicit_base=(2, 1),
    )
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:timer"),
        "timer",
        {
            "mode": "pomodoro",
            "focusMinutes": 25,
            "shortBreakMinutes": 5,
            "longBreakMinutes": 15,
            "sessionsBeforeLongBreak": 4,
            "autoStartBreaks": False,
            "autoStartFocus": False,
        },
        base_w=2,
        base_h=2,
        tablet_w=2,
        mobile_w=2,
        explicit_base=(5, 1),
    )
    highlight_app_ids = [
        catalog[sid]["app_id"] for sid in OVERVIEW_HIGHLIGHT_IDS if sid in catalog
    ]
    if not highlight_app_ids:
        highlight_app_ids = [s["app_id"] for s in services[:10]]
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:bookmarks"),
        "bookmarks",
        {
            "title": "Quick Launchpad",
            "layout": "grid",
            "items": highlight_app_ids,
            "openNewTab": True,
        },
        base_w=5,
        base_h=2,
        tablet_w=6,
        mobile_w=4,
        explicit_base=(7, 1),
    )
    ov.advance_row()
    if cfg.get("mountDockerSocket", True):
        ov.place_item(
            conn,
            board_id,
            det_id("widget:overview:docker"),
            "dockerContainers",
            {"columns": ["name", "state", "cpuUsage", "memoryUsage"]},
            base_w=7,
            base_h=3,
            tablet_w=6,
            mobile_w=4,
            explicit_base=(0, 3),
        )
    ov.place_item(
        conn,
        board_id,
        det_id("widget:overview:rss"),
        "rssFeed",
        {
            "feedUrls": [
                "https://nixos.org/blog/announcements-rss.xml",
                "https://selfh.st/rss/",
                "https://github.com/homarr-labs/homarr/releases.atom",
            ],
            "maximumAmountPosts": 10,
            "textLinesClamp": 2,
            "hideDescription": True,
        },
        base_w=5 if cfg.get("mountDockerSocket", True) else 12,
        base_h=3,
        tablet_w=6,
        mobile_w=4,
        explicit_base=(7, 3) if cfg.get("mountDockerSocket", True) else (0, 3),
    )
    ov.advance_row()
    featured = [catalog[sid] for sid in OVERVIEW_HIGHLIGHT_IDS if sid in catalog]
    if not featured:
        featured = services[:12]
    append_missing_apps(
        conn,
        board_id,
        overview_sec,
        layout_ids,
        "overview",
        featured,
        start_y=6,
    )

    # --- TAB 1: AI & AGENTS ---
    ai_p = GridPlacer(ai_sec, layout_ids)
    ai_p.place_item(
        conn,
        board_id,
        det_id("widget:ai:notes"),
        "notebook",
        {
            "showToolbar": False,
            "allowReadOnlyCheck": True,
            "content": (
                "<h4><strong>NFP AI &amp; Memory Backbone</strong></h4>"
                "<p>RAG Brain: <code>luffy.nfp.nix:8010</code> · "
                "Honcho Memory: <code>luffy.nfp.nix:8000</code> · "
                "Ollama Embeddings: <code>sanji.nfp.nix:11434</code></p>"
            ),
        },
        base_w=12,
        base_h=1,
        explicit_base=(0, 0),
    )
    ai_services = [s for s in services if is_ai_service(s)]
    append_missing_apps(conn, board_id, ai_sec, layout_ids, "ai", ai_services, start_y=1)

    # --- TAB 2: MEDIA & LIBRARY ---
    med_p = GridPlacer(media_sec, layout_ids)
    med_p.place_item(
        conn,
        board_id,
        det_id("widget:media:server"),
        "mediaServer",
        {"showBitrate": False, "showLocation": False},
        base_w=4,
        base_h=2,
        tablet_w=3,
        mobile_w=4,
        explicit_base=(0, 0),
    )
    med_p.place_item(
        conn,
        board_id,
        det_id("widget:media:downloads"),
        "downloads",
        {},
        base_w=4,
        base_h=2,
        tablet_w=3,
        mobile_w=4,
        explicit_base=(4, 0),
    )
    med_p.place_item(
        conn,
        board_id,
        det_id("widget:media:calendar"),
        "calendar",
        {},
        base_w=4,
        base_h=2,
        tablet_w=6,
        mobile_w=4,
        explicit_base=(8, 0),
    )
    media_services = [s for s in services if is_media_service(s)]
    append_missing_apps(conn, board_id, media_sec, layout_ids, "media", media_services, start_y=2)

    # --- TAB 3: INFRASTRUCTURE ---
    inf_p = GridPlacer(infra_sec, layout_ids)
    if cfg.get("mountDockerSocket", True):
        inf_p.place_item(
            conn,
            board_id,
            det_id("widget:infra:docker"),
            "dockerContainers",
            {"columns": ["name", "state", "cpuUsage", "memoryUsage"]},
            base_w=6,
            base_h=3,
            tablet_w=6,
            mobile_w=4,
            explicit_base=(0, 0),
        )
    inf_p.place_item(
        conn,
        board_id,
        det_id("widget:infra:dns"),
        "dnsHoleSummary",
        {"layout": "grid", "usePiHoleColors": False},
        base_w=3,
        base_h=3,
        tablet_w=3,
        mobile_w=4,
        explicit_base=(6, 0) if cfg.get("mountDockerSocket", True) else (0, 0),
    )
    inf_p.place_item(
        conn,
        board_id,
        det_id("widget:infra:smarthome"),
        "smartHome-controls",
        {},
        base_w=3,
        base_h=3,
        tablet_w=3,
        mobile_w=4,
        explicit_base=(9, 0) if cfg.get("mountDockerSocket", True) else (3, 0),
    )
    infra_services = [
        s for s in services if not is_ai_service(s) and not is_media_service(s)
    ]
    append_missing_apps(conn, board_id, infra_sec, layout_ids, "infra", infra_services, start_y=3)

    # --- TAB 4: ALL SERVICES ---
    append_missing_apps(conn, board_id, all_sec, layout_ids, "all", services, start_y=0)


def sync(rebuild: bool = False) -> None:
    with open("/etc/homarr/sync-config.json", "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(cfg["servicesFile"], "r", encoding="utf-8") as fh:
        services = json.load(fh)

    wait_for_ready(cfg["dbPath"], int(cfg["port"]))
    conn = sqlite3.connect(cfg["dbPath"], timeout=30.0)
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        with conn:
            catalog = upsert_apps(conn, services)
            services_by_id = {s["id"]: s for s in catalog.values()}
            upsert_search_engines(conn, services_by_id)
            board_id, layout_ids, board_is_new = ensure_board_and_defaults(conn, cfg)

            if rebuild:
                conn.execute("DELETE FROM item WHERE board_id = ?", (board_id,))
                conn.execute("DELETE FROM section WHERE board_id = ?", (board_id,))
                board_is_new = True

            if board_is_new:
                build_initial_layout(
                    conn, cfg, board_id, layout_ids, catalog, list(catalog.values())
                )
            else:
                all_services = list(catalog.values())
                ai_sec = ensure_tab_section(conn, board_id, "AI & Agents", 1)
                media_sec = ensure_tab_section(conn, board_id, "Media & Library", 2)
                infra_sec = ensure_tab_section(conn, board_id, "Infrastructure", 3)
                all_sec = ensure_tab_section(conn, board_id, "All Services", 4)

                append_missing_apps(
                    conn,
                    board_id,
                    ai_sec,
                    layout_ids,
                    "ai",
                    [s for s in all_services if is_ai_service(s)],
                )
                append_missing_apps(
                    conn,
                    board_id,
                    media_sec,
                    layout_ids,
                    "media",
                    [s for s in all_services if is_media_service(s)],
                )
                append_missing_apps(
                    conn,
                    board_id,
                    infra_sec,
                    layout_ids,
                    "infra",
                    [s for s in all_services if not is_ai_service(s) and not is_media_service(s)],
                )
                append_missing_apps(
                    conn,
                    board_id,
                    all_sec,
                    layout_ids,
                    "all",
                    all_services,
                )
    finally:
        conn.close()
    print(f"homarr-sync: synchronized {len(services)} NFP fleet services (rebuild={rebuild})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync NFP services and widgets into Homarr.")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Reset and regenerate all tabs, widgets, and NFP service tiles cleanly.",
    )
    args = parser.parse_args()
    sync(rebuild=args.rebuild)
    return 0


if __name__ == "__main__":
    sys.exit(main())
