#!/usr/bin/env python3
"""Scoped Vaultwarden MCP stdio server & CLI (wraps bitwarden-cli `bw`).

Designed to give NFP agents controlled access to shared Vaultwarden collections
(service credentials + handoff secure notes) without exposing a personal master vault.

Configuration (environment variables, zero hardcoded secrets):
  VW_SERVER_URL            Vaultwarden base URL (default: https://vault.lovelain.lol)
  VW_ALLOWED_COLLECTIONS   Comma-separated allowlist of collection names the agent may
                           read/write (default: agents-shared,service-credentials).
                           Use "*" only if the dedicated agent account has no personal items.
  VW_APPDATA_DIR           Isolated bw appdata dir (default: ~/.local/share/vaultwarden-mcp)
  VW_SECRET_DIR            Directory searched for sops secrets if *_FILE unset
                           (default: ~/.config/sops-nix/secrets)
  BW_CLIENTID / BW_CLIENTID_FILE
  BW_CLIENTSECRET / BW_CLIENTSECRET_FILE
  BW_PASSWORD / BW_PASSWORD_FILE
  BW_BIN                   Path to bitwarden-cli binary (default: bw on PATH)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "vaultwarden-mcp", "version": "1.0.0"}

DEFAULT_SERVER_URL = os.environ.get("VW_SERVER_URL", "https://vault.lovelain.lol").rstrip("/")
DEFAULT_ALLOWED = os.environ.get("VW_ALLOWED_COLLECTIONS", "agents-shared,service-credentials")
DEFAULT_APPDATA = os.environ.get(
    "VW_APPDATA_DIR",
    str(Path.home() / ".local" / "share" / "vaultwarden-mcp"),
)
DEFAULT_SECRET_DIR = Path(
    os.environ.get("VW_SECRET_DIR", str(Path.home() / ".config" / "sops-nix" / "secrets"))
)
BW_BIN = os.environ.get("BW_BIN", "bw")

# In-memory session cache (never written to disk or logged).
_SESSION: str | None = None
_SESSION_TS: float = 0.0
_SESSION_TTL = 600.0


def _read_secret(env_name: str, file_env_name: str, fallback_names: tuple[str, ...]) -> str:
    val = os.environ.get(env_name, "").strip()
    if val:
        return val
    file_path = os.environ.get(file_env_name, "").strip()
    candidates: list[Path] = []
    if file_path:
        candidates.append(Path(file_path))
    for name in fallback_names:
        candidates.append(DEFAULT_SECRET_DIR / name)
        candidates.append(Path("/run/secrets") / name)
    for path in candidates:
        try:
            if path.is_file():
                content = path.read_text(encoding="utf-8").strip()
                if content:
                    return content
        except OSError:
            continue
    return ""


def _allowed_collections() -> set[str]:
    raw = os.environ.get("VW_ALLOWED_COLLECTIONS", DEFAULT_ALLOWED)
    return {item.strip() for item in raw.split(",") if item.strip()}


def _base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    appdata = Path(DEFAULT_APPDATA)
    appdata.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(appdata, 0o700)
    except OSError:
        pass
    env["BITWARDENCLI_APPDATA_DIR"] = str(appdata)
    env["BW_NOINTERACTION"] = "true"
    if extra:
        env.update(extra)
    return env


def _run_bw(
    args: list[str],
    *,
    session: str | None = None,
    stdin_text: str | None = None,
    extra_env: dict[str, str] | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[str]:
    if shutil.which(BW_BIN) is None:
        raise RuntimeError(f"bitwarden-cli (`{BW_BIN}`) not found on PATH")
    env_add: dict[str, str] = {}
    if extra_env:
        env_add.update(extra_env)
    if session:
        env_add["BW_SESSION"] = session
    return subprocess.run(
        [BW_BIN, *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=_base_env(env_add),
        timeout=timeout,
        check=False,
    )


def _bw_status() -> dict[str, Any]:
    proc = _run_bw(["status"])
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"status": "error", "error": (proc.stderr or proc.stdout).strip()}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"status": "error", "error": proc.stdout.strip()}


def _ensure_server() -> None:
    st = _bw_status()
    current = (st.get("serverUrl") or "").rstrip("/")
    if current != DEFAULT_SERVER_URL:
        proc = _run_bw(["config", "server", DEFAULT_SERVER_URL])
        if proc.returncode != 0:
            raise RuntimeError(f"bw config server failed: {(proc.stderr or proc.stdout).strip()}")


def _get_session(*, force_refresh: bool = False) -> str:
    global _SESSION, _SESSION_TS
    if (
        not force_refresh
        and _SESSION
        and (time.monotonic() - _SESSION_TS) < _SESSION_TTL
    ):
        return _SESSION

    _ensure_server()
    st = _bw_status()
    state = st.get("status", "unauthenticated")

    client_id = _read_secret(
        "BW_CLIENTID", "BW_CLIENTID_FILE", ("vaultwarden_agent_client_id", "bw_clientid")
    )
    client_secret = _read_secret(
        "BW_CLIENTSECRET",
        "BW_CLIENTSECRET_FILE",
        ("vaultwarden_agent_client_secret", "bw_clientsecret"),
    )
    password = _read_secret(
        "BW_PASSWORD", "BW_PASSWORD_FILE", ("vaultwarden_agent_password", "bw_password")
    )

    if state == "unauthenticated":
        if not client_id or not client_secret:
            raise RuntimeError(
                "Vaultwarden agent credentials missing. Configure sops keys "
                "`vaultwarden_agent_client_id`, `vaultwarden_agent_client_secret`, and "
                "`vaultwarden_agent_password` (or BW_CLIENTID / BW_CLIENTSECRET / BW_PASSWORD)."
            )
        proc = _run_bw(
            ["login", "--apikey"],
            extra_env={"BW_CLIENTID": client_id, "BW_CLIENTSECRET": client_secret},
        )
        if proc.returncode != 0:
            raise RuntimeError(f"bw login --apikey failed: {(proc.stderr or proc.stdout).strip()}")

    if not password:
        raise RuntimeError(
            "Vaultwarden master password missing. Set `vaultwarden_agent_password` in sops "
            "or BW_PASSWORD / BW_PASSWORD_FILE."
        )

    proc = _run_bw(
        ["unlock", "--raw", "--passwordenv", "BW_PASSWORD"],
        extra_env={"BW_PASSWORD": password},
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"bw unlock failed: {(proc.stderr or proc.stdout).strip()}")

    _SESSION = proc.stdout.strip()
    _SESSION_TS = time.monotonic()
    return _SESSION


def _bw_json(args: list[str], *, session: str) -> Any:
    proc = _run_bw(args, session=session)
    if proc.returncode != 0:
        raise RuntimeError(f"bw {' '.join(args[:2])} failed: {(proc.stderr or proc.stdout).strip()}")
    if not proc.stdout.strip():
        return None
    return json.loads(proc.stdout)


def _collection_map(session: str) -> tuple[dict[str, str], dict[str, str]]:
    """Returns (id_to_name, name_to_id) for collections allowed by policy."""
    allowed = _allowed_collections()
    cols = _bw_json(["list", "collections"], session=session) or []
    id_to_name: dict[str, str] = {}
    name_to_id: dict[str, str] = {}
    for col in cols:
        cid = col.get("id", "")
        cname = col.get("name", "")
        if not cid or not cname:
            continue
        if "*" in allowed or cname in allowed:
            id_to_name[cid] = cname
            name_to_id[cname] = cid
    return id_to_name, name_to_id


def _filter_items(items: list[dict[str, Any]], id_to_name: dict[str, str]) -> list[dict[str, Any]]:
    allowed = _allowed_collections()
    if "*" in allowed:
        return items
    allowed_ids = set(id_to_name.keys())
    return [
        it for it in items if allowed_ids.intersection(it.get("collectionIds") or [])
    ]


def _encode_bw(obj: dict[str, Any]) -> str:
    raw = json.dumps(obj).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def _resolve_target_collection(requested: str | None, name_to_id: dict[str, str]) -> tuple[str | None, str | None, str | None]:
    """Return (collection_id, organization_id, collection_name) for writes."""
    if not name_to_id:
        return None, None, None
    if requested:
        if requested not in name_to_id:
            raise ValueError(
                f"Collection {requested!r} not accessible or not in VW_ALLOWED_COLLECTIONS "
                f"({sorted(name_to_id.keys())})"
            )
        target_name = requested
    else:
        for preferred in ("agents-shared", "service-credentials"):
            if preferred in name_to_id:
                target_name = preferred
                break
        else:
            target_name = sorted(name_to_id.keys())[0]
    target_id = name_to_id[target_name]
    session = _get_session()
    cols = _bw_json(["list", "collections"], session=session) or []
    org_id = next((c.get("organizationId") for c in cols if c.get("id") == target_id), None)
    return target_id, org_id, target_name


def _tool_status(_args: dict[str, Any]) -> dict[str, Any]:
    st = _bw_status()
    out: dict[str, Any] = {
        "server_url": st.get("serverUrl") or DEFAULT_SERVER_URL,
        "status": st.get("status"),
        "user_email": st.get("userEmail"),
        "allowed_collections_policy": sorted(_allowed_collections()),
        "appdata_dir": DEFAULT_APPDATA,
        "credentials_present": {
            "client_id": bool(_read_secret("BW_CLIENTID", "BW_CLIENTID_FILE", ("vaultwarden_agent_client_id", "bw_clientid"))),
            "client_secret": bool(_read_secret("BW_CLIENTSECRET", "BW_CLIENTSECRET_FILE", ("vaultwarden_agent_client_secret", "bw_clientsecret"))),
            "password": bool(_read_secret("BW_PASSWORD", "BW_PASSWORD_FILE", ("vaultwarden_agent_password", "bw_password"))),
        },
    }
    try:
        session = _get_session()
        _, name_to_id = _collection_map(session)
        out["accessible_collections"] = sorted(name_to_id.keys())
    except Exception as exc:
        out["session_error"] = str(exc)
    return out


def _tool_sync(_args: dict[str, Any]) -> dict[str, Any]:
    session = _get_session()
    proc = _run_bw(["sync"], session=session)
    if proc.returncode != 0:
        raise RuntimeError(f"bw sync failed: {(proc.stderr or proc.stdout).strip()}")
    return {"status": "synced"}


def _tool_list(args: dict[str, Any]) -> dict[str, Any]:
    session = _get_session()
    id_to_name, _ = _collection_map(session)
    query = (args.get("search") or "").strip()
    cmd = ["list", "items"]
    if query:
        cmd.extend(["--search", query])
    items = _filter_items(_bw_json(cmd, session=session) or [], id_to_name)
    summaries = []
    for it in items:
        login = it.get("login") or {}
        uris = [u.get("uri") for u in (login.get("uris") or []) if u.get("uri")]
        summaries.append(
            {
                "id": it.get("id"),
                "name": it.get("name"),
                "type": "login" if it.get("type") == 1 else "secure_note" if it.get("type") == 2 else str(it.get("type")),
                "username": login.get("username"),
                "uris": uris,
                "collections": [id_to_name[cid] for cid in (it.get("collectionIds") or []) if cid in id_to_name],
                "revision_date": it.get("revisionDate"),
            }
        )
    return {"count": len(summaries), "items": summaries}


def _tool_get(args: dict[str, Any]) -> dict[str, Any]:
    item_id = (args.get("id") or "").strip()
    name = (args.get("name") or "").strip()
    if not item_id and not name:
        raise ValueError("Provide either `id` or `name`")

    session = _get_session()
    id_to_name, _ = _collection_map(session)
    items = _filter_items(_bw_json(["list", "items"], session=session) or [], id_to_name)
    match = None
    if item_id:
        match = next((it for it in items if it.get("id") == item_id), None)
    else:
        exact = [it for it in items if (it.get("name") or "").lower() == name.lower()]
        if exact:
            match = exact[0]
    if not match:
        raise ValueError("Item not found in allowed collections")

    login = match.get("login") or {}
    return {
        "id": match.get("id"),
        "name": match.get("name"),
        "type": "login" if match.get("type") == 1 else "secure_note" if match.get("type") == 2 else str(match.get("type")),
        "collections": [id_to_name[cid] for cid in (match.get("collectionIds") or []) if cid in id_to_name],
        "username": login.get("username"),
        "password": login.get("password"),
        "totp": login.get("totp"),
        "uris": [u.get("uri") for u in (login.get("uris") or []) if u.get("uri")],
        "notes": match.get("notes"),
        "fields": match.get("fields") or [],
        "revision_date": match.get("revisionDate"),
    }


def _upsert_item(
    *,
    item_type: int,
    name: str,
    notes: str | None,
    collection: str | None,
    username: str | None = None,
    password: str | None = None,
    uri: str | None = None,
) -> dict[str, Any]:
    if not name.strip():
        raise ValueError("`name` is required")
    session = _get_session()
    id_to_name, name_to_id = _collection_map(session)
    col_id, org_id, col_name = _resolve_target_collection(collection, name_to_id)
    if not col_id and "*" not in _allowed_collections():
        raise RuntimeError(
            "No allowed Vaultwarden collections found. Create an Organization collection "
            "(e.g. `agents-shared`) and grant this agent account Read/Write access."
        )

    existing_items = _filter_items(_bw_json(["list", "items"], session=session) or [], id_to_name)
    match = next(
        (
            it
            for it in existing_items
            if (it.get("name") or "").lower() == name.lower()
            and it.get("type") == item_type
            and (col_id is None or col_id in (it.get("collectionIds") or []))
        ),
        None,
    )

    if match:
        payload = match
        if notes is not None:
            payload["notes"] = notes
        if item_type == 1:
            login = payload.setdefault("login", {})
            if username is not None:
                login["username"] = username
            if password is not None:
                login["password"] = password
            if uri is not None:
                login["uris"] = [{"uri": uri, "match": None}] if uri else []
        proc = _run_bw(
            ["edit", "item", match["id"], _encode_bw(payload)],
            session=session,
        )
        action = "updated"
    else:
        payload = {
            "type": item_type,
            "name": name,
            "notes": notes or "",
            "organizationId": org_id,
            "collectionIds": [col_id] if col_id else [],
        }
        if item_type == 1:
            payload["login"] = {
                "username": username or "",
                "password": password or "",
                "uris": [{"uri": uri, "match": None}] if uri else [],
            }
        elif item_type == 2:
            payload["secureNote"] = {"type": 0}
        proc = _run_bw(
            ["create", "item", _encode_bw(payload)],
            session=session,
        )
        action = "created"

    if proc.returncode != 0:
        raise RuntimeError(f"bw {action} item failed: {(proc.stderr or proc.stdout).strip()}")
    result = json.loads(proc.stdout)
    return {
        "status": action,
        "id": result.get("id"),
        "name": result.get("name"),
        "collection": col_name,
        "type": "login" if item_type == 1 else "secure_note",
    }


def _tool_upsert_login(args: dict[str, Any]) -> dict[str, Any]:
    return _upsert_item(
        item_type=1,
        name=args.get("name", ""),
        username=args.get("username"),
        password=args.get("password"),
        uri=args.get("uri"),
        notes=args.get("notes"),
        collection=args.get("collection"),
    )


def _tool_upsert_note(args: dict[str, Any]) -> dict[str, Any]:
    return _upsert_item(
        item_type=2,
        name=args.get("name", ""),
        notes=args.get("notes", ""),
        collection=args.get("collection"),
    )


TOOLS: list[dict[str, Any]] = [
    {
        "name": "vw_status",
        "description": "Check Vaultwarden agent login status, server URL, and accessible shared collections.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "vw_sync",
        "description": "Sync the local encrypted cache with Vaultwarden so newly shared items/notes appear.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "vw_list",
        "description": "List login and secure-note metadata (no passwords) inside allowed Vaultwarden collections.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Optional search substring."},
            },
        },
    },
    {
        "name": "vw_get",
        "description": "Retrieve a single login or secure note (including password/notes/fields) by `id` or exact `name`.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "name": {"type": "string"},
            },
        },
    },
    {
        "name": "vw_upsert_login",
        "description": "Create or update a service login credential inside an allowed shared Vaultwarden collection.",
        "inputSchema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string"},
                "username": {"type": "string"},
                "password": {"type": "string"},
                "uri": {"type": "string"},
                "notes": {"type": "string"},
                "collection": {"type": "string"},
            },
        },
    },
    {
        "name": "vw_upsert_note",
        "description": "Create or update a Secure Note in an allowed shared collection (for operator handoff / notes).",
        "inputSchema": {
            "type": "object",
            "required": ["name", "notes"],
            "properties": {
                "name": {"type": "string"},
                "notes": {"type": "string"},
                "collection": {"type": "string"},
            },
        },
    },
]

TOOL_HANDLERS = {
    "vw_status": _tool_status,
    "vw_sync": _tool_sync,
    "vw_list": _tool_list,
    "vw_get": _tool_get,
    "vw_upsert_login": _tool_upsert_login,
    "vw_upsert_note": _tool_upsert_note,
}


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def run_mcp() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = req.get("method")
        req_id = req.get("id")
        if method == "notifications/initialized":
            continue
        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {}},
                        "serverInfo": SERVER_INFO,
                    },
                }
            )
            continue
        if method == "tools/list":
            _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
            continue
        if method == "tools/call":
            params = req.get("params") or {}
            tname = params.get("name", "")
            targs = params.get("arguments") or {}
            handler = TOOL_HANDLERS.get(tname)
            if not handler:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown tool: {tname}"},
                    }
                )
                continue
            try:
                result = handler(targs)
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                            "isError": False,
                        },
                    }
                )
            except Exception as exc:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                            "isError": True,
                        },
                    }
                )
            continue
        if req_id is not None:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unsupported method: {method}"},
                }
            )
    return 0


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--mcp":
        return run_mcp()
    if len(sys.argv) >= 2 and sys.argv[1] == "status":
        print(json.dumps(_tool_status({}), indent=2))
        return 0
    if len(sys.argv) >= 2 and sys.argv[1] == "sync":
        print(json.dumps(_tool_sync({}), indent=2))
        return 0
    if len(sys.argv) >= 2 and sys.argv[1] == "list":
        q = sys.argv[2] if len(sys.argv) >= 3 else ""
        print(json.dumps(_tool_list({"search": q}), indent=2))
        return 0
    print(
        "Usage: vaultwarden-mcp [--mcp | status | sync | list [query]]\n"
        "Set sops keys vaultwarden_agent_client_id, vaultwarden_agent_client_secret, "
        "and vaultwarden_agent_password (or BW_* env vars).",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
