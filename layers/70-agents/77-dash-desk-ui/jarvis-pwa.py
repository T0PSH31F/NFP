#!/usr/bin/env python3
"""Jarvis / NFP Web PWA Shell & Split-Workspace Command Center (:8096)."""

import argparse
import json
import os
import subprocess
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST = os.environ.get("JARVIS_PWA_HOST", "0.0.0.0")
PORT = int(os.environ.get("JARVIS_PWA_PORT", "8096"))
PRODUCT_NAME = os.environ.get("JARVIS_PRODUCT_NAME", "Jarvis Enterprise")
PRIMARY_COLOR = os.environ.get("JARVIS_PRIMARY_COLOR", "#58a6ff")
SUPPORT_CONTACT = os.environ.get("JARVIS_SUPPORT_CONTACT", "ops@nfp.internal")
APPROVAL_API = os.environ.get("NFP_APPROVAL_API", "http://127.0.0.1:8108")
PI_API = os.environ.get("NFP_PI_API", "http://127.0.0.1:8089")
JEV_API = os.environ.get("NFP_JEV_API", "http://127.0.0.1:20130")
ROUTER_API = os.environ.get("NFP_ROUTER_API", "http://100.64.0.1:20128")
NOTES_DIR = Path(os.environ.get("NFP_NOTES_DIR", Path.home() / "Notes/EverOS"))


def _probe_json(url: str, timeout: float = 1.5) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return {"ok": resp.status < 500, "data": json.loads(resp.read().decode("utf-8"))}
    except urllib.error.HTTPError as exc:
        return {"ok": exc.code < 500, "http_status": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def build_overview() -> dict:
    cards = _probe_json(f"{APPROVAL_API}/api/cards")
    pi_health = _probe_json(f"{PI_API}/health")
    jev_health = _probe_json(f"{JEV_API}/health")
    router_health = _probe_json(f"{ROUTER_API}/v1/models")
    reports = sorted((NOTES_DIR / "reports").glob("*.md"), reverse=True)[:10] if (NOTES_DIR / "reports").exists() else []
    todo_lines = []
    todo_file = NOTES_DIR / "todo.md"
    if todo_file.exists():
        todo_lines = [ln for ln in todo_file.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip().startswith("- [")][:25]
    return {
        "branding": {"productName": PRODUCT_NAME, "primaryColor": PRIMARY_COLOR, "supportContact": SUPPORT_CONTACT},
        "cards": cards.get("data", {"pending": [], "resolved": []}),
        "services": {
            "pi_durable": pi_health,
            "jev_engine": jev_health,
            "extreme_router": router_health,
        },
        "reports": [r.name for r in reports],
        "todos": todo_lines,
    }


HTML_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="manifest" href="/manifest.webmanifest">
<title>{PRODUCT_NAME} — Command Center</title>
<style>
  :root {{ color-scheme: dark; --bg:#0b0f14; --panel:#121821; --border:#253041; --fg:#e6edf3; --muted:#8b949e; --acc:{PRIMARY_COLOR}; --ok:#2ea043; --bad:#f85149; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); height:100vh; display:flex; flex-direction:column; }}
  header {{ padding:10px 18px; border-bottom:1px solid var(--border); display:flex; align-items:center; gap:14px; background:#090c10; }}
  header h1 {{ margin:0; font-size:16px; color:var(--acc); }}
  .split {{ display:grid; grid-template-columns: 420px 1fr; flex:1; min-height:0; }}
  .left, .right {{ display:flex; flex-direction:column; min-height:0; }}
  .left {{ border-right:1px solid var(--border); padding:14px; overflow-y:auto; gap:10px; }}
  .tabs {{ display:flex; gap:6px; padding:10px 14px; border-bottom:1px solid var(--border); background:var(--panel); flex-wrap:wrap; }}
  .tabs button {{ background:#1c2430; color:var(--fg); border:1px solid var(--border); padding:6px 12px; border-radius:6px; cursor:pointer; font-size:13px; }}
  .tabs button.active {{ background:var(--acc); color:#090c10; border-color:var(--acc); font-weight:600; }}
  .content {{ padding:16px; overflow-y:auto; flex:1; }}
  .card {{ background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:12px; margin-bottom:10px; }}
  .btn {{ border:1px solid var(--border); background:#1c2430; color:var(--fg); padding:5px 10px; border-radius:6px; cursor:pointer; font-size:12px; margin-right:6px; }}
  .btn-ok {{ background:var(--ok); border-color:var(--ok); color:#fff; }}
  .btn-bad {{ background:var(--bad); border-color:var(--bad); color:#fff; }}
  pre {{ background:#090c10; border:1px solid var(--border); padding:10px; border-radius:6px; overflow-x:auto; font-size:12px; }}
  footer {{ padding:6px 16px; border-top:1px solid var(--border); font-size:12px; color:var(--muted); display:flex; justify-content:space-between; }}
</style>
</head>
<body>
<header>
  <h1>{PRODUCT_NAME}</h1>
  <span id="statusLine" style="font-size:12px;color:var(--muted)">Loading telemetry...</span>
  <a href="http://127.0.0.1:8108" target="_blank" style="margin-left:auto;color:var(--acc);font-size:13px">Full Approval Center (:8108)</a>
</header>
<div class="split">
  <section class="left">
    <h3 style="margin:0 0 6px;font-size:14px">A2UI Interactive Action Cards (<span id="pendingCnt">0</span>)</h3>
    <div id="cardsBox"></div>
  </section>
  <section class="right">
    <nav class="tabs">
      <button class="active" onclick="setTab('telemetry', this)">Token Telemetry</button>
      <button onclick="setTab('voice', this)">Call &amp; Voice</button>
      <button onclick="setTab('roi', this)">CRM &amp; ROI</button>
      <button onclick="setTab('cms', this)">CMS &amp; Reports</button>
      <button onclick="setTab('observer', this)">System Observer</button>
    </nav>
    <div id="tabBody" class="content"></div>
  </section>
</div>
<footer><span>Support: {SUPPORT_CONTACT}</span><span>PWA Ready</span></footer>
<script>
let data = null, currentTab = 'telemetry';
function esc(s) {{ return String(s||'').replace(/[&<>]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c])); }}
function setTab(t, btn) {{
  currentTab = t;
  document.querySelectorAll('.tabs button').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  renderTab();
}}
async function decide(id, decision) {{
  await fetch('/api/decide', {{ method:'POST', headers:{{'Content-Type':'application/json'}}, body: JSON.stringify({{card_id:id, decision}}) }});
  await refresh();
}}
function renderCards() {{
  const pending = (data?.cards?.pending) || [];
  document.getElementById('pendingCnt').textContent = pending.length;
  document.getElementById('cardsBox').innerHTML = pending.length ? pending.map(c => `
    <div class="card">
      <div style="font-size:11px;color:var(--muted)">${{esc(c.source_agent)}} · ${{esc((c.risk_level||'medium').toUpperCase())}}</div>
      <div style="font-weight:600;margin:4px 0">${{esc(c.title)}}</div>
      <div style="font-size:13px;color:var(--muted);margin-bottom:8px">${{esc(c.summary)}}</div>
      <button class="btn btn-ok" onclick="decide('${{esc(c.card_id)}}','approve')">Approve</button>
      <button class="btn btn-bad" onclick="decide('${{esc(c.card_id)}}','reject')">Deny</button>
      <button class="btn" onclick="decide('${{esc(c.card_id)}}','dismiss')">Defer</button>
    </div>`).join('') : '<div class="card" style="color:var(--muted)">No pending A2UI approval cards.</div>';
}}
function renderTab() {{
  if (!data) return;
  const el = document.getElementById('tabBody');
  if (currentTab === 'telemetry') {{
    el.innerHTML = `<div class="card"><h3>Gateway &amp; Router Health</h3><pre>${{esc(JSON.stringify(data.services, null, 2))}}</pre></div>`;
  }} else if (currentTab === 'voice') {{
    el.innerHTML = `<div class="card"><h3>Voice &amp; Call Pipeline</h3><p>GLaDOS / Piper TTS &amp; Wyoming Faster-Whisper local audio pipeline.</p></div>`;
  }} else if (currentTab === 'roi') {{
    el.innerHTML = `<div class="card"><h3>ROI &amp; Lead Pipeline</h3><pre>${{esc(JSON.stringify(data.roi || {{}}, null, 2))}}</pre></div>`;
  }} else if (currentTab === 'cms') {{
    el.innerHTML = `<div class="card"><h3>Agent Reports &amp; Todo Queue</h3><pre>${{esc((data.reports||[]).join('\\n') || 'No reports yet.')}}</pre><pre>${{esc((data.todos||[]).join('\\n') || 'No open tasks.')}}</pre></div>`;
  }} else {{
    el.innerHTML = `<div class="card"><h3>System &amp; Trajectory Observer</h3><pre>${{esc(JSON.stringify(data.services, null, 2))}}</pre></div>`;
  }}
}}
async function refresh() {{
  const res = await fetch('/api/overview');
  data = await res.json();
  document.getElementById('statusLine').textContent = `Pi: ${{data.services.pi_durable.ok ? 'UP' : 'DOWN'}} · Jev: ${{data.services.jev_engine.ok ? 'UP' : 'DOWN'}} · Router: ${{data.services.extreme_router.ok ? 'UP' : 'DOWN'}}`;
  renderCards();
  renderTab();
}}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""


class PwaHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def _send(self, code: int, ctype: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self._send(200, "text/html; charset=utf-8", HTML_PAGE.encode("utf-8"))
        elif path == "/manifest.webmanifest":
            manifest = {"name": PRODUCT_NAME, "short_name": PRODUCT_NAME[:16], "start_url": "/", "display": "standalone", "background_color": "#0b0f14", "theme_color": PRIMARY_COLOR}
            self._send(200, "application/manifest+json", json.dumps(manifest).encode("utf-8"))
        elif path == "/api/overview":
            ov = build_overview()
            try:
                roi_script = Path(__file__).resolve().parents[3] / "scripts/roi_parser.py"
                if roi_script.exists():
                    out = subprocess.check_output(["python3", str(roi_script), "--json"], text=True, timeout=3)
                    ov["roi"] = json.loads(out)
            except Exception:
                pass
            self._send(200, "application/json", json.dumps(ov).encode("utf-8"))
        else:
            self._send(404, "text/plain", b"Not found")

    def do_POST(self) -> None:
        if urlparse(self.path).path == "/api/decide":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            try:
                req = urllib.request.Request(f"{APPROVAL_API}/api/decide", data=body, headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    self._send(resp.status, "application/json", resp.read())
            except Exception as exc:
                self._send(502, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))
        else:
            self._send(404, "text/plain", b"Not found")


def main() -> int:
    parser = argparse.ArgumentParser(description="Jarvis Web PWA Command Center")
    parser.parse_args()
    ThreadingHTTPServer((HOST, PORT), PwaHandler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
