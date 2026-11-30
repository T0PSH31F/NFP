#!/usr/bin/env python3
"""NFP Approval Gate Center: Web Dashboard (:8108) + GTK4 Pop-up Watcher."""

import argparse
import html
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", Path.home() / ".local/share/nfp-alerts"))
PENDING_DIR = ALERT_DIR / "pending_approvals"
RESOLVED_DIR = ALERT_DIR / "resolved"
ZENITY_BIN = os.environ.get("ZENITY_BIN", "zenity")
HOST = os.environ.get("NFP_APPROVAL_HOST", "0.0.0.0")
PORT = int(os.environ.get("NFP_APPROVAL_PORT", "8108"))
DASHBOARD_URL = os.environ.get("NFP_APPROVAL_DASHBOARD_URL", "http://127.0.0.1:8096")

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Aperture Approval Gate Center</title>
<style>
  :root { color-scheme: dark; --bg:#0d1117; --card:#161b22; --border:#30363d; --fg:#e6edf3; --muted:#8b949e; --acc:#58a6ff; --ok:#2ea043; --bad:#f85149; --warn:#d29922; }
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); display:flex; flex-direction:column; height:100vh; }
  header { padding:12px 18px; border-bottom:1px solid var(--border); display:flex; gap:12px; align-items:center; background:#090c10; flex-wrap:wrap; }
  header h1 { margin:0; font-size:16px; letter-spacing:.4px; }
  .pill { padding:3px 9px; border-radius:999px; font-size:12px; font-weight:600; background:#21262d; }
  .tabs button, .toolbar button, .actions button { border:1px solid var(--border); background:#21262d; color:var(--fg); padding:6px 12px; border-radius:6px; cursor:pointer; font-size:13px; }
  .tabs button.active { background:var(--acc); color:#090c10; border-color:var(--acc); font-weight:600; }
  input, select { background:#0d1117; color:var(--fg); border:1px solid var(--border); padding:6px 10px; border-radius:6px; font-size:13px; }
  main { display:grid; grid-template-columns: 380px 1fr; flex:1; min-height:0; }
  #list { border-right:1px solid var(--border); overflow-y:auto; }
  .item { padding:12px 14px; border-bottom:1px solid var(--border); cursor:pointer; }
  .item:hover { background:#1c2128; }
  .item.selected { background:#1f2937; border-left:3px solid var(--acc); }
  .item .top { display:flex; justify-content:space-between; font-size:11px; color:var(--muted); margin-bottom:4px; }
  .item .title { font-weight:600; font-size:13px; margin-bottom:4px; }
  .item .sum { font-size:12px; color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .risk-critical, .risk-high { color:var(--bad); font-weight:700; }
  .risk-medium { color:var(--warn); font-weight:700; }
  .risk-low { color:var(--ok); font-weight:700; }
  #detail { padding:22px; overflow-y:auto; }
  .meta { display:flex; gap:10px; flex-wrap:wrap; margin:10px 0 16px; font-size:12px; color:var(--muted); }
  .box { background:var(--card); border:1px solid var(--border); border-radius:8px; padding:14px; margin-bottom:14px; white-space:pre-wrap; line-height:1.5; font-size:14px; }
  pre { margin:0; font-family: ui-monospace, monospace; font-size:12px; overflow-x:auto; }
  .actions { display:flex; gap:10px; margin-top:16px; flex-wrap:wrap; }
  .btn-approve { background:var(--ok) !important; border-color:var(--ok) !important; color:#fff !important; font-weight:600; }
  .btn-reject { background:var(--bad) !important; border-color:var(--bad) !important; color:#fff !important; font-weight:600; }
  .btn-approve:focus, .btn-reject:focus, .actions button:focus { outline:2px solid var(--acc); outline-offset:2px; }
  .hint { font-size:12px; color:var(--muted); margin-left:auto; }
</style>
</head>
<body>
<header>
  <h1>Aperture Approval Gate Center</h1>
  <div class="tabs">
    <button id="tab-pending" class="active" onclick="setTab('pending')">Pending (<span id="cnt-p">0</span>)</button>
    <button id="tab-resolved" onclick="setTab('resolved')">Resolved (<span id="cnt-r">0</span>)</button>
  </div>
  <input id="q" placeholder="Filter by text, agent, risk..." oninput="renderList()" style="min-width:220px;">
  <select id="riskFilter" onchange="renderList()">
    <option value="">All Risks</option>
    <option value="critical">Critical</option>
    <option value="high">High</option>
    <option value="medium">Medium</option>
    <option value="low">Low</option>
  </select>
  <button class="toolbar" onclick="bulkDismissLow()">Dismiss Low/Med</button>
  <span class="hint">Keys: [A] Approve · [D] Deny · [J/K] Next/Prev</span>
</header>
<main>
  <div id="list"></div>
  <div id="detail"><p style="color:var(--muted)">Select a card to inspect full details.</p></div>
</main>
<script>
let state = { pending: [], resolved: [] };
let tab = 'pending', selectedId = null;

async function refresh() {
  const res = await fetch('/api/cards');
  state = await res.json();
  document.getElementById('cnt-p').textContent = state.pending.length;
  document.getElementById('cnt-r').textContent = state.resolved.length;
  renderList();
}
function setTab(t) {
  tab = t; selectedId = null;
  document.getElementById('tab-pending').classList.toggle('active', t === 'pending');
  document.getElementById('tab-resolved').classList.toggle('active', t === 'resolved');
  renderList();
}
function filtered() {
  const q = document.getElementById('q').value.toLowerCase();
  const rf = document.getElementById('riskFilter').value;
  return (state[tab] || []).filter(c => {
    if (rf && (c.risk_level || '').toLowerCase() !== rf) return false;
    if (!q) return true;
    return JSON.stringify(c).toLowerCase().includes(q);
  });
}
function esc(s) { return String(s ?? '').replace(/[&<>]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[ch])); }
function renderList() {
  const items = filtered();
  if (!selectedId && items.length) selectedId = items[0].card_id;
  const el = document.getElementById('list');
  el.innerHTML = items.map(c => `
    <div class="item ${c.card_id===selectedId?'selected':''}" onclick="selectCard('${esc(c.card_id)}')">
      <div class="top"><span class="risk-${esc((c.risk_level||'medium').toLowerCase())}">${esc((c.risk_level||'medium').toUpperCase())} · ${esc(c.source_agent)}</span><span>${esc((c.timestamp||'').slice(0,19).replace('T',' '))}</span></div>
      <div class="title">${esc(c.title)}</div>
      <div class="sum">${esc(c.summary)}</div>
    </div>`).join('') || '<div style="padding:18px;color:var(--muted)">Queue empty.</div>';
  renderDetail(items.find(c => c.card_id === selectedId));
}
function selectCard(id) { selectedId = id; renderList(); }
function renderDetail(c) {
  const d = document.getElementById('detail');
  if (!c) { d.innerHTML = '<p style="color:var(--muted)">No card selected.</p>'; return; }
  const cmd = c.command || (c.actions||[]).find(a => a.action_type==='approve' || a.action_type==='execute_command')?.payload?.command || '';
  const url = c.url || (c.actions||[]).find(a => a.action_type==='open_url')?.payload?.url || '';
  const urlHtml = url ? `<div class="box"><strong>Reference / Action Link:</strong> ${new RegExp('^https?://', 'i').test(url) ? `<a href="${esc(url)}" target="_blank" rel="noopener" style="color:var(--acc)">${esc(url)}</a>` : `<code>${esc(url)}</code>`}</div>` : '';
  const detailsHtml = c.details ? `<div class="box"><strong>Details:</strong><pre>${esc(JSON.stringify(c.details, null, 2))}</pre></div>` : '';
  const diff = c.diff_preview;
  const diffHtml = diff ? `<div class="box"><strong>Diff Preview (${esc(diff.file_path||'file')}):</strong><pre>${esc(diff.unified_diff || ((diff.old_content||'') + '\\n---\\n' + (diff.new_content||'')))}</pre></div>` : '';
  const ttlHtml = c.ttl_rule ? `<span class="pill">TTL: ${esc(c.ttl_rule.timeout_seconds)}s (${esc(c.ttl_rule.on_expire||'auto_dismiss')})</span>` : '';
  const actionButtons = (c.actions && c.actions.length) ? c.actions.map(a => {
    if (a.action_type === 'open_url' && a.payload && a.payload.url) {
      return `<a href="${esc(a.payload.url)}" target="_blank" rel="noopener"><button type="button">${esc(a.label||'Open')}</button></a>`;
    }
    const cls = a.action_type === 'approve' || a.style === 'success' || a.style === 'primary' ? 'btn-approve' : (a.action_type === 'reject' || a.style === 'danger' ? 'btn-reject' : '');
    const dec = a.action_type === 'execute_command' ? 'approve' : (a.action_type || 'dismiss');
    return `<button class="${cls}" onclick="decide('${esc(c.card_id)}','${esc(dec)}')">${esc(a.label||dec)}</button>`;
  }).join('') : `<button class="btn-approve" onclick="decide('${esc(c.card_id)}','approve')">Approve [A]</button><button class="btn-reject" onclick="decide('${esc(c.card_id)}','reject')">Deny [D]</button>`;
  d.innerHTML = `
    <h2 style="margin:0 0 6px">${esc(c.title)}</h2>
    <div class="meta">
      <span class="pill risk-${esc((c.risk_level||'medium').toLowerCase())}">Risk: ${esc((c.risk_level||'medium').toUpperCase())}</span>
      <span class="pill">Source: ${esc(c.source_agent)}</span>
      ${c.category ? `<span class="pill">Category: ${esc(c.category)}</span>` : ''}
      <span class="pill">Verdict: ${esc(c.verdict)}</span>
      <span class="pill">Status: ${esc(c.status)}</span>
      ${ttlHtml}
      <span class="pill">ID: ${esc(c.card_id)}</span>
    </div>
    <div class="box">${esc(c.summary)}</div>
    ${urlHtml}
    ${diffHtml}
    ${detailsHtml}
    ${cmd ? `<div class="box"><strong>Execution Command:</strong><pre>${esc(cmd)}</pre></div>` : ''}
    ${tab==='pending' ? `<div class="actions">${actionButtons}</div>` : ''}
    <details style="margin-top:18px"><summary style="cursor:pointer;color:var(--muted)">Raw Card JSON</summary>
      <div class="box" style="margin-top:8px"><pre>${esc(JSON.stringify(c, null, 2))}</pre></div>
    </details>`;
}
async function decide(id, decision) {
  await fetch('/api/decide', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({card_id:id, decision}) });
  selectedId = null;
  await refresh();
}
async function bulkDismissLow() {
  await fetch('/api/dismiss-low', { method:'POST' });
  selectedId = null;
  await refresh();
}
document.addEventListener('keydown', e => {
  if (['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)) return;
  const items = filtered();
  const idx = items.findIndex(c => c.card_id === selectedId);
  if (e.key === 'j' && idx >= 0 && idx + 1 < items.length) selectCard(items[idx + 1].card_id);
  else if (e.key === 'k' && idx > 0) selectCard(items[idx - 1].card_id);
  else if (e.key === 'a' && tab === 'pending' && selectedId) decide(selectedId, 'approve');
  else if (e.key === 'd' && tab === 'pending' && selectedId) decide(selectedId, 'reject');
});
refresh();
setInterval(refresh, 4000);
</script>
</body>
</html>
"""


def load_cards(directory: Path, limit: int = 200) -> list[dict]:
    if not directory.exists():
        return []
    files = sorted(directory.glob("card-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files[:limit]:
        if p.stat().st_size == 0:
            continue
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return out


def resolve_card_by_id(card_id: str, decision: str) -> bool:
    card_path = PENDING_DIR / f"{card_id}.json"
    if not card_path.exists():
        return False
    RESOLVED_DIR.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        data = {"card_id": card_id}
    data["status"] = "approved" if decision == "approve" else "rejected"
    (RESOLVED_DIR / card_path.name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    card_path.unlink(missing_ok=True)

    if decision == "approve":
        for act in data.get("actions", []):
            if act.get("action_type") == "approve":
                cmd = ((act.get("payload") or {}).get("command") or "").strip()
                if cmd:
                    subprocess.Popen(["bash", "-lc", cmd], start_new_session=True)
                    break
    return True


class ApprovalHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/cards":
            self._send_json(200, {"pending": load_cards(PENDING_DIR), "resolved": load_cards(RESOLVED_DIR, 100)})
            return
        body = HTML_PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {}

        if path == "/api/decide":
            ok = resolve_card_by_id(str(payload.get("card_id", "")), str(payload.get("decision", "reject")))
            self._send_json(200 if ok else 404, {"ok": ok})
            return
        if path == "/api/dismiss-low":
            count = 0
            for c in load_cards(PENDING_DIR):
                if str(c.get("risk_level", "")).lower() in ("low", "medium"):
                    if resolve_card_by_id(str(c.get("card_id", "")), "reject"):
                        count += 1
            self._send_json(200, {"dismissed": count})
            return
        self._send_json(404, {"error": "not found"})


def show_card_dialog(card_path: Path) -> str:
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        return "defer"
    title = data.get("title", "Aperture Science Approval Gate")
    source = data.get("source_agent", "agent")
    risk = str(data.get("risk_level", "medium")).upper()
    summary = data.get("summary", "(no description)")
    cmd = ""
    for act in data.get("actions", []):
        if act.get("action_type") == "approve":
            cmd = (act.get("payload") or {}).get("command", "") or ""
    body = f"Source: {source}  |  Risk: {risk}\n\n{summary}"
    if cmd:
        body += f"\n\nCommand:\n{cmd}"

    proc = subprocess.run(
        [
            ZENITY_BIN, "--question",
            f"--title=GLaDOS Approval Gate — {title}",
            f"--text={body}",
            "--ok-label=Approve", "--cancel-label=Deny",
            "--extra-button=Defer", "--extra-button=Open Dashboard",
            "--width=560",
        ],
        capture_output=True, text=True, check=False,
    )
    out = (proc.stdout or "").strip()
    if out == "Open Dashboard":
        subprocess.Popen(["xdg-open", DASHBOARD_URL], start_new_session=True)
        return "defer"
    if out == "Defer":
        return "defer"
    return "approve" if proc.returncode == 0 else "reject"


def watch_loop() -> None:
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    seen: set[str] = {p.name for p in PENDING_DIR.glob("card-*.json")}
    while True:
        try:
            for p in sorted(PENDING_DIR.glob("card-*.json")):
                if p.name in seen:
                    continue
                seen.add(p.name)
                if p.stat().st_size == 0:
                    continue
                dec = show_card_dialog(p)
                if dec != "defer":
                    resolve_card_by_id(p.stem, dec)
        except Exception as exc:
            print(f"[nfp-approval-ui] watcher error: {exc}", file=sys.stderr, flush=True)
        time.sleep(3)


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Approval Gate Center")
    parser.add_argument("--serve", action="store_true", help="Run web dashboard (:8108) + pop-up watcher")
    parser.add_argument("--review", action="store_true", help="Review existing pending cards via pop-up dialogs")
    args = parser.parse_args()

    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    if args.serve:
        t = threading.Thread(target=watch_loop, daemon=True)
        t.start()
        ThreadingHTTPServer((HOST, PORT), ApprovalHandler).serve_forever()
        return 0
    if args.review:
        for p in sorted(PENDING_DIR.glob("card-*.json")):
            if p.stat().st_size == 0:
                p.unlink(missing_ok=True)
                continue
            dec = show_card_dialog(p)
            if dec != "defer":
                resolve_card_by_id(p.stem, dec)
        return 0

    subprocess.Popen(["xdg-open", f"http://127.0.0.1:{PORT}"], start_new_session=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
