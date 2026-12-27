"use strict";

(() => {
  const csrfToken = document.querySelector('meta[name="nfp-gate-csrf"]')?.getAttribute("content") || "";
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));
  const announcer = document.getElementById("live-announcer");
  const wsStatusEl = document.getElementById("ws-status");
  const piStatusEl = document.getElementById("pi-status");
  const loadingEl = document.getElementById("global-loading");
  const errorEl = document.getElementById("global-error");
  const errorTextEl = document.getElementById("global-error-text");

  const previewDialog = document.getElementById("preview-dialog");
  const previewTitle = document.getElementById("preview-dialog-title");
  const previewMeta = document.getElementById("preview-dialog-meta");
  const previewBody = document.getElementById("preview-dialog-body");

  const pauseDialog = document.getElementById("pause-dialog");
  const pauseDesc = document.getElementById("pause-dialog-desc");
  const pauseReasonInput = document.getElementById("pause-reason-input");
  const pauseConfirmBtn = document.getElementById("pause-confirm-btn");

  const kycDialog = document.getElementById("kyc-dialog");
  const kycForm = document.getElementById("kyc-form");
  const kycTitle = document.getElementById("kyc-dialog-title");
  const kycWhy = document.getElementById("kyc-dialog-why");
  const kycSteps = document.getElementById("kyc-steps-container");
  const kycFields = document.getElementById("kyc-fields-container");
  const kycNote = document.getElementById("kyc-note");

  let snapshot = null;
  let ws = null;
  let reconnectTimer = null;
  let activeKycAction = null;

  function makeRequestId(prefix) {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return `${prefix}-${window.crypto.randomUUID()}`;
    }
    return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
  }

  function announce(msg) {
    announcer.textContent = msg;
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtBytes(n) {
    const num = Number(n || 0);
    if (num < 1024) return `${num} B`;
    if (num < 1048576) return `${(num / 1024).toFixed(1)} KiB`;
    return `${(num / 1048576).toFixed(2)} MiB`;
  }

  // ── Theme toggle: Eva telemetry default + Standard light (both verified >= 6.49:1 WCAG AA) ──
  const themeBtn = document.getElementById("theme-toggle");
  function applyTheme(theme) {
    const mode = theme === "light" ? "light" : "eva";
    document.documentElement.setAttribute("data-theme", mode);
    themeBtn.setAttribute("aria-pressed", String(mode === "eva"));
    themeBtn.textContent = mode === "eva" ? "Standard light" : "Eva telemetry";
    try {
      localStorage.setItem("nfp-cc-theme", mode);
    } catch (_) {}
  }
  try {
    applyTheme(localStorage.getItem("nfp-cc-theme") || "eva");
  } catch (_) {
    applyTheme("eva");
  }
  themeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "eva" ? "light" : "eva");
  });

  // ── Accessible Tabs (Modern Web Guidance: aria-selected + hidden="until-found") ──
  function selectTab(targetPanelId, moveFocus = false) {
    for (const tab of tabs) {
      const selected = tab.dataset.panel === targetPanelId;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      tab.toggleAttribute("focusgroupstart", selected);
      if (selected) {
        const label = tab.textContent.replace(/\d+$/, "").trim();
        document.title = `${label} | NFP Unified Command Center`;
        tab.scrollIntoView({ block: "nearest", inline: "nearest" });
        if (moveFocus) tab.focus();
      }
    }
    for (const panel of panels) {
      const active = panel.id === targetPanelId;
      if (active) {
        panel.removeAttribute("hidden");
        panel.tabIndex = 0;
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.removeAttribute("tabindex");
      }
    }
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => selectTab(tab.dataset.panel));
    tab.addEventListener("keydown", (e) => {
      const idx = tabs.indexOf(tab);
      if (e.key === "ArrowRight") {
        e.preventDefault();
        selectTab(tabs[(idx + 1) % tabs.length].dataset.panel, true);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        selectTab(tabs[(idx - 1 + tabs.length) % tabs.length].dataset.panel, true);
      } else if (e.key === "Home") {
        e.preventDefault();
        selectTab(tabs[0].dataset.panel, true);
      } else if (e.key === "End") {
        e.preventDefault();
        selectTab(tabs[tabs.length - 1].dataset.panel, true);
      }
    });
  }

  for (const panel of panels) {
    panel.addEventListener("beforematch", () => selectTab(panel.id));
  }

  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => selectTab(btn.dataset.jump, true));
  });

  // Support deep link ?view=approvals|orchestration|governance|memory|inbox
  const urlView = new URLSearchParams(window.location.search).get("view");
  if (urlView && document.getElementById(`panel-${urlView}`)) {
    selectTab(`panel-${urlView}`);
  }

  // ── API helper with CSRF + idempotent X-Request-Id ────────────────────────
  async function apiPost(path, body, prefix = "req") {
    const requestId = body.requestId || makeRequestId(prefix);
    const resp = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Gate-CSRF": csrfToken,
        "X-Request-Id": requestId,
      },
      body: JSON.stringify({ ...body, requestId }),
    });
    const data = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (HTTP ${resp.status})`);
    }
    return data;
  }

  async function openFilePreview(filePath) {
    previewTitle.textContent = "File Preview";
    previewMeta.textContent = filePath;
    previewBody.textContent = "Loading file...";
    previewDialog.showModal();
    try {
      const r = await fetch(`/api/file-preview?path=${encodeURIComponent(filePath)}`);
      const d = await r.json();
      previewBody.textContent = d.ok ? d.content : `Error: ${d.error || "Unable to preview file"}`;
    } catch (err) {
      previewBody.textContent = `Error: ${err.message}`;
    }
  }

  async function openWorktreeDiff(wtPath) {
    previewTitle.textContent = "Git Worktree Diff Preview";
    previewMeta.textContent = wtPath;
    previewBody.textContent = "Loading git diff...";
    previewDialog.showModal();
    try {
      const r = await fetch(`/api/worktree-diff?path=${encodeURIComponent(wtPath)}`);
      const d = await r.json();
      previewBody.textContent = d.ok
        ? `${d.status_short ? d.status_short + "\n\n" : ""}${d.diff}`
        : `Error: ${d.error || "Unable to load worktree diff"}`;
    } catch (err) {
      previewBody.textContent = `Error: ${err.message}`;
    }
  }

  previewDialog.addEventListener("close", () => {
    previewDialog.returnValue = "";
  });

  // ── Rendering: 5 Consolidated Views ───────────────────────────────────────
  function renderHerdr(sessions) {
    const el = document.getElementById("herdr-list");
    if (!sessions || !sessions.length) {
      el.innerHTML = `<p class="muted">No active herdr or tmux sessions detected on this host. Start one with <code class="mono">herdr-setup-workspaces</code>.</p>`;
      return;
    }
    el.innerHTML = sessions
      .map(
        (s) => `
      <div class="item-card">
        <div class="item-head">
          <span class="item-title mono">${esc(s.id)}</span>
          <span class="status-tag status-neutral">${esc(s.source)}</span>
        </div>
        <p class="muted">${esc(s.label)}</p>
        <button type="button" class="btn btn-secondary copy-cmd-btn" data-cmd="${esc(s.attachCommand)}">
          Copy: ${esc(s.attachCommand)}
        </button>
      </div>`
      )
      .join("");
    el.querySelectorAll(".copy-cmd-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const cmd = btn.dataset.cmd;
        try {
          await navigator.clipboard.writeText(cmd);
          announce(`Copied terminal command: ${cmd}`);
        } catch (_) {
          announce(`Run in terminal: ${cmd}`);
        }
      });
    });
  }

  function renderInbox(data) {
    const inbox = data.inbox || {};
    const needs = inbox.needs_approval || [];
    const halted = inbox.halted || [];
    const active = inbox.active || [];
    const digest = inbox.completed_digest || [];

    document.getElementById("count-inbox").textContent = String(needs.length + halted.length);

    const needsEl = document.getElementById("inbox-needs-list");
    if (!needs.length) {
      needsEl.innerHTML = `<div class="state-box">No pending approvals. High-impact tool calls and KYC gates appear here automatically.</div>`;
    } else {
      needsEl.innerHTML = needs
        .map(
          (item) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title">${esc(item.title)}</h3>
            <span class="status-tag status-warn">NEEDS APPROVAL (${esc(item.kind)})</span>
          </div>
          <p class="muted mono">${esc(item.summary)}</p>
          <div class="action-row">
            <button type="button" class="btn btn-primary jump-approvals-btn">Review in Approval Queue</button>
          </div>
        </article>`
        )
        .join("");
      needsEl.querySelectorAll(".jump-approvals-btn").forEach((b) =>
        b.addEventListener("click", () => selectTab("panel-approvals", true))
      );
    }

    const haltedEl = document.getElementById("inbox-halted-list");
    if (!halted.length) {
      haltedEl.innerHTML = `<div class="state-box">No halted sessions or tripped circuit breakers.</div>`;
    } else {
      haltedEl.innerHTML = halted
        .map(
          (h) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title mono">${esc(h.session_id)}</h3>
            <span class="status-tag status-danger">HALTED</span>
          </div>
          <p class="muted">${esc(h.reason)}</p>
        </article>`
        )
        .join("");
    }

    const activeEl = document.getElementById("inbox-active-list");
    if (!active.length) {
      activeEl.innerHTML = `<div class="state-box">No active sessions recorded yet. Submit a task via Hermes or Pi Durable to begin.</div>`;
    } else {
      activeEl.innerHTML = active
        .map(
          (a) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title mono">${esc(a.session_id)}</h3>
            <span class="status-tag ${a.read_only ? "status-warn" : "status-ok"}">${a.read_only ? "READ-ONLY" : "ACTIVE"}</span>
          </div>
          <p class="muted">${a.kind === "session" ? `Tier: ${esc(a.tier)}, Spend: $${Number(a.spend_usd || 0).toFixed(4)} / $${Number(a.cap_usd || 3).toFixed(2)}, Steps: ${esc(a.steps)}` : `Branch: ${esc(a.branch)}`}</p>
        </article>`
        )
        .join("");
    }

    const digestEl = document.getElementById("inbox-digest-list");
    if (!digest.length) {
      digestEl.innerHTML = `<div class="state-box">Completed routine tasks are summarized quietly here to prevent alert fatigue.</div>`;
    } else {
      digestEl.innerHTML = digest
        .slice(0, 12)
        .map(
          (d) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title">${esc(d.title)}</h3>
            <span class="status-tag status-neutral">${esc(d.agent)}</span>
          </div>
          <p class="muted">${esc(d.summary)}</p>
        </article>`
        )
        .join("");
    }
  }

  function openKycModal(action) {
    activeKycAction = action;
    kycTitle.textContent = `Complete: ${action.title || action.id}`;
    kycWhy.textContent = action.why || action.instructions || action.description || "";
    kycNote.value = "";
    const steps = Array.isArray(action.steps) ? action.steps : [];
    kycSteps.innerHTML = steps.length
      ? steps
          .map(
            (st, idx) => `
          <label><input type="checkbox" name="kyc_step" value="${idx}"> ${esc(st)}</label>`
          )
          .join("")
      : "";
    const fields = Array.isArray(action.fields) ? action.fields : [];
    kycFields.innerHTML = fields
      .map(
        (f) => `
        <div class="field-group">
          <label for="kyc-f-${esc(f.name)}">${esc(f.label || f.name)}${f.secret ? " (one-time ephemeral secret)" : ""}</label>
          <input id="kyc-f-${esc(f.name)}" data-field-name="${esc(f.name)}" data-secret="${f.secret ? "1" : "0"}"
                 type="${f.secret ? "password" : "text"}" autocomplete="off" ${f.required ? "required" : ""}
                 placeholder="${esc(f.placeholder || "")}">
        </div>`
      )
      .join("");
    kycDialog.showModal();
  }

  document.getElementById("kyc-cancel-btn").addEventListener("click", () => kycDialog.close());
  kycForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!activeKycAction) return;
    const checked_steps = Array.from(kycSteps.querySelectorAll('input[type="checkbox"]:checked')).map((c) => Number(c.value));
    const responses = {};
    const secret_responses = {};
    kycFields.querySelectorAll("input[data-field-name]").forEach((inp) => {
      if (!inp.value) return;
      if (inp.dataset.secret === "1") secret_responses[inp.dataset.fieldName] = inp.value;
      else responses[inp.dataset.fieldName] = inp.value;
    });
    try {
      await apiPost(
        `/api/actions/${encodeURIComponent(activeKycAction.id)}/complete`,
        { note: kycNote.value, checked_steps, responses, secret_responses },
        "kyc"
      );
      kycDialog.close();
      announce(`Completed gate ${activeKycAction.id}. Ephemeral secrets staged for single pickup.`);
      await loadSnapshot();
    } catch (err) {
      announce(`Error completing gate: ${err.message}`);
    }
  });

  function renderApprovals(data) {
    const approvals = data.approvals || {};
    const memos = approvals.pi_memos || [];
    const actions = approvals.gate_actions || [];
    const outbox = approvals.books_outbox || [];
    const cards = approvals.pending_cards || [];

    const pendingCount =
      memos.filter((m) => m.status === "pending").length +
      actions.filter((a) => ["pending", "in_progress", "deferred"].includes(a.status)).length +
      outbox.filter((o) => o.status === "pending_approval").length +
      cards.length;
    document.getElementById("count-approvals").textContent = String(pendingCount);

    const memoEl = document.getElementById("memo-list");
    if (!memos.length) {
      memoEl.innerHTML = `<div class="state-box">No Pi Durable Memo approvals queued. High-impact tool calls park here until decided.</div>`;
    } else {
      memoEl.innerHTML = memos
        .map(
          (m) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title mono">${esc(m.toolName)} (task ${esc(m.taskId)})</h3>
            <span class="status-tag ${m.status === "pending" ? "status-warn" : m.status === "denied" ? "status-danger" : "status-ok"}">${esc(String(m.status || "pending").toUpperCase())}</span>
          </div>
          <pre class="code-box">${esc(m.argsPreview || "{}")}</pre>
          ${m.feedback ? `<p class="muted">Feedback: ${esc(m.feedback)}</p>` : ""}
          ${
            m.status === "pending"
              ? `
            <div class="field-group">
              <label for="memo-fb-${esc(m.taskId)}-${esc(m.key)}">Optional rejection or audit feedback</label>
              <input id="memo-fb-${esc(m.taskId)}-${esc(m.key)}" type="text" placeholder="Reason or guidance for agent">
            </div>
            <div class="action-row">
              <button type="button" class="btn btn-ok memo-decide-btn" data-task="${esc(m.taskId)}" data-key="${esc(m.key)}" data-dec="allow">Approve</button>
              <button type="button" class="btn btn-secondary memo-decide-btn" data-task="${esc(m.taskId)}" data-key="${esc(m.key)}" data-dec="approve_read_only">Approve Read-Only</button>
              <button type="button" class="btn btn-danger memo-decide-btn" data-task="${esc(m.taskId)}" data-key="${esc(m.key)}" data-dec="deny">Reject with Feedback</button>
            </div>`
              : ""
          }
        </article>`
        )
        .join("");

      memoEl.querySelectorAll(".memo-decide-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const fbEl = document.getElementById(`memo-fb-${btn.dataset.task}-${btn.dataset.key}`);
          try {
            const res = await apiPost(
              `/api/memos/${encodeURIComponent(btn.dataset.task)}/decide`,
              { key: btn.dataset.key, decision: btn.dataset.dec, feedback: fbEl ? fbEl.value : "" },
              "memo"
            );
            announce(`Memo decision persisted: ${btn.dataset.dec} (replay=${res.idempotentReplay})`);
            await loadSnapshot();
          } catch (err) {
            announce(`Memo decision failed: ${err.message}`);
          }
        });
      });
    }

    const gateEl = document.getElementById("gate-action-list");
    if (!actions.length) {
      gateEl.innerHTML = `<div class="state-box">No NFP Gate KYC or manual actions staged. Agents create these via nfp-gate CLI or MCP.</div>`;
    } else {
      gateEl.innerHTML = actions
        .map(
          (a) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title">${esc(a.title || a.id)}</h3>
            <span class="status-tag ${a.status === "pending" ? "status-warn" : a.status === "rejected" ? "status-danger" : "status-ok"}">${esc(String(a.status).toUpperCase())} (${esc(a.type)})</span>
          </div>
          ${a.why ? `<p class="muted">Why: ${esc(a.why)}</p>` : ""}
          ${a.command ? `<pre class="code-box">${esc(a.command)}</pre>` : ""}
          <div class="action-row">
            ${a.url ? `<a class="btn btn-secondary" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Open Portal Link</a>` : ""}
            ${
              ["pending", "in_progress", "deferred"].includes(a.status)
                ? `
              <button type="button" class="btn btn-primary gate-kyc-btn" data-id="${esc(a.id)}">Complete / Enter Secret</button>
              <button type="button" class="btn btn-ok gate-act-btn" data-id="${esc(a.id)}" data-act="approve">Approve</button>
              <button type="button" class="btn btn-danger gate-act-btn" data-id="${esc(a.id)}" data-act="reject">Reject</button>`
                : `<span class="muted">${a.has_secret_response ? (a.secret_consumed ? "Ephemeral secret picked up and purged" : "Ephemeral secret ready for one-time pickup") : "Resolved"}</span>`
            }
          </div>
        </article>`
        )
        .join("");
      gateEl.querySelectorAll(".gate-kyc-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = actions.find((x) => x.id === btn.dataset.id);
          if (found) openKycModal(found);
        });
      });
      gateEl.querySelectorAll(".gate-act-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiPost(`/api/actions/${encodeURIComponent(btn.dataset.id)}/${btn.dataset.act}`, {}, "gate");
            announce(`Gate ${btn.dataset.id}: ${btn.dataset.act}`);
            await loadSnapshot();
          } catch (err) {
            announce(`Gate update failed: ${err.message}`);
          }
        });
      });
    }

    const outEl = document.getElementById("outbox-list");
    if (!outbox.length && !cards.length) {
      outEl.innerHTML = `<div class="state-box">No pending Books Factory outbox items or legacy alert cards.</div>`;
    } else {
      const obHtml = outbox
        .map(
          (o) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title">${esc(o.book_slug || o.item_id)} (${esc(o.channel || "outbox")})</h3>
            <span class="status-tag status-neutral">${esc(o.status)}</span>
          </div>
          ${
            o.status === "pending_approval"
              ? `<div class="action-row">
                  <button type="button" class="btn btn-ok outbox-btn" data-id="${esc(o.item_id)}" data-act="approve">Approve Release</button>
                  <button type="button" class="btn btn-danger outbox-btn" data-id="${esc(o.item_id)}" data-act="reject">Reject Release</button>
                </div>`
              : ""
          }
        </article>`
        )
        .join("");
      outEl.innerHTML = obHtml || `<div class="state-box">No pending outbox items.</div>`;
      outEl.querySelectorAll(".outbox-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiPost(`/api/outbox/${encodeURIComponent(btn.dataset.id)}/${btn.dataset.act}`, {}, "outbox");
            announce(`Outbox ${btn.dataset.id}: ${btn.dataset.act}`);
            await loadSnapshot();
          } catch (err) {
            announce(`Outbox action failed: ${err.message}`);
          }
        });
      });
    }
  }

  function renderOrchestration(data) {
    const orch = data.orchestration || {};
    const pi = orch.pi_durable || {};
    const gov = data.governance || {};
    const roSet = new Set(pi.readOnlySessions || []);
    const allSessions = new Map();
    if (pi.conversationId) {
      allSessions.set(pi.conversationId, {
        session_id: pi.conversationId,
        source: "pi-durable",
        read_only: roSet.has(pi.conversationId),
        spend_usd: 0,
        steps: 0,
      });
    }
    for (const sid of roSet) {
      if (!allSessions.has(sid)) {
        allSessions.set(sid, { session_id: sid, source: "pi-durable", read_only: true, spend_usd: 0, steps: 0 });
      }
    }
    for (const s of gov.sessions || []) {
      allSessions.set(s.session_id, {
        ...s,
        source: "guardrails",
        read_only: Boolean(s.read_only || roSet.has(s.session_id)),
      });
    }

    const wrap = document.getElementById("session-control-table-wrap");
    const rows = Array.from(allSessions.values());
    if (!rows.length) {
      wrap.innerHTML = `<div class="state-box">No active sessions registered yet. Use the form above to arm Read-Only mode on any session ID.</div>`;
    } else {
      wrap.innerHTML = `
        <table>
          <caption>Live session Read-Only Tool Kill Switch controls</caption>
          <thead>
            <tr>
              <th scope="col">Session ID</th>
              <th scope="col">Source</th>
              <th scope="col">Tool Mode</th>
              <th scope="col">Kill Switch Action</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (r) => `
              <tr>
                <td class="mono">${esc(r.session_id)}</td>
                <td>${esc(r.source)}</td>
                <td><span class="status-tag ${r.read_only ? "status-danger" : "status-ok"}">${r.read_only ? "READ-ONLY LOCKED" : "WRITE ENABLED"}</span></td>
                <td>
                  <button type="button" class="btn ${r.read_only ? "btn-ok" : "btn-danger"} ro-toggle-btn"
                          aria-pressed="${r.read_only ? "true" : "false"}"
                          data-sid="${esc(r.session_id)}" data-next="${r.read_only ? "0" : "1"}">
                    ${r.read_only ? "Disarm Read-Only" : "Arm Read-Only Kill Switch"}
                  </button>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
      wrap.querySelectorAll(".ro-toggle-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const enabled = btn.dataset.next === "1";
          try {
            await apiPost(`/api/sessions/${encodeURIComponent(btn.dataset.sid)}/read-only`, { enabled }, "ro");
            announce(`Session ${btn.dataset.sid} Read-Only Kill Switch: ${enabled ? "ARMED" : "DISARMED"}`);
            await loadSnapshot();
          } catch (err) {
            announce(`Kill switch toggle failed: ${err.message}`);
          }
        });
      });
    }

    const wtEl = document.getElementById("worktree-list");
    const wts = orch.agy_worktrees || [];
    if (!wts.length) {
      wtEl.innerHTML = `<div class="state-box">No isolated AGY git worktrees detected.</div>`;
    } else {
      wtEl.innerHTML = wts
        .map(
          (w) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title mono">${esc(w.branch || w.task_id)}</h3>
            <span class="status-tag status-neutral">${esc(w.status || "present")}</span>
          </div>
          <p class="muted mono">${esc(w.worktree || "")}</p>
          <div class="action-row">
            ${w.worktree ? `<button type="button" class="btn btn-secondary wt-diff-btn" data-path="${esc(w.worktree)}">Diff Preview</button>` : ""}
            ${w.worktree ? `<button type="button" class="btn btn-secondary file-prev-btn" data-path="${esc(w.worktree)}">Browse Files</button>` : ""}
          </div>
        </article>`
        )
        .join("");
      wtEl.querySelectorAll(".wt-diff-btn").forEach((b) =>
        b.addEventListener("click", () => openWorktreeDiff(b.dataset.path))
      );
      wtEl.querySelectorAll(".file-prev-btn").forEach((b) =>
        b.addEventListener("click", () => openFilePreview(b.dataset.path))
      );
    }

    const hermesEl = document.getElementById("hermes-list");
    const threads = orch.hermes_threads || [];
    const deltas = pi.recentDeltas || [];
    if (!threads.length && !deltas.length) {
      hermesEl.innerHTML = `<div class="state-box">No recent Hermes session logs or Pi Durable WS deltas recorded yet.</div>`;
    } else {
      const thHtml = threads
        .map(
          (t) => `
        <article class="item-card">
          <div class="item-head">
            <h3 class="item-title mono">${esc(t.session_id)}</h3>
            <span class="status-tag status-neutral">${fmtBytes(t.size_bytes)}</span>
          </div>
          <p class="muted">${esc(t.updated_at)}</p>
        </article>`
        )
        .join("");
      const dHtml = deltas
        .slice(-5)
        .reverse()
        .map(
          (d) => `
        <article class="item-card">
          <p class="mono">seq ${esc(d.seq)}: ${esc(JSON.stringify(d.op).slice(0, 180))}</p>
        </article>`
        )
        .join("");
      hermesEl.innerHTML = thHtml + dHtml;
    }

    const kanbanEl = document.getElementById("kanban-grid");
    const todo = orch.todo_kanban || {};
    const sections = todo.sections || {};
    const secNames = Object.keys(sections);
    if (!secNames.length) {
      kanbanEl.innerHTML = `<div class="state-box">No sections parsed from ${esc(todo.path || "todo.md")}.</div>`;
    } else {
      kanbanEl.innerHTML = secNames
        .map((name) => {
          const items = sections[name] || [];
          const openItems = items.filter((i) => !i.done);
          return `
          <div class="kanban-col">
            <h3>${esc(name)} (${openItems.length} open / ${items.length})</h3>
            ${
              openItems.length
                ? `<ul>${openItems.slice(0, 8).map((i) => `<li>${esc(i.text)}</li>`).join("")}</ul>`
                : `<p class="muted">All items complete.</p>`
            }
          </div>`;
        })
        .join("");
    }
    const previewTodoBtn = document.getElementById("preview-todo-btn");
    previewTodoBtn.onclick = () => openFilePreview(todo.path || "/home/t0psh31f/Notes/EverOS/todo.md");
  }

  function renderGovernance(data) {
    const gov = data.governance || {};
    const vel = gov.velocity || {};
    const pol = gov.policy || {};
    const paused = Boolean(gov.global_paused);

    document.getElementById("link-langfuse").href = data.links?.langfuse || "https://langfuse.nfp.nix";
    document.getElementById("link-grafana").href = data.links?.grafana || "https://grafana.nfp.nix";

    const pauseSummary = document.getElementById("gov-pause-summary");
    pauseSummary.textContent = paused
      ? `FLEET PAUSED: ${gov.global_pause_reason || "Operator global pause active"}`
      : gov.reachable
        ? `Online (:4005). Routine cap $${Number(pol.routine_session_cap_usd || 3).toFixed(2)}, Deep cap $${Number(pol.deep_session_cap_usd || 15).toFixed(2)}.`
        : `Guardrails (:4005) currently unreachable: ${gov.error || "connection refused"}`;

    const pauseBtn = document.getElementById("global-pause-btn");
    pauseBtn.textContent = paused ? "Resume All Agents" : "Pause All Agents";
    pauseBtn.className = paused ? "btn btn-ok" : "btn btn-danger";

    const ratio = Number(vel.ratio || 0);
    const warnMult = Number(pol.velocity_warn_multiplier || 2.5);
    const haltMult = Number(pol.velocity_halt_multiplier || 5.0);
    const velClass = ratio >= haltMult ? "status-danger" : ratio >= warnMult ? "status-warn" : "status-ok";

    document.getElementById("velocity-panel").innerHTML = `
      <div class="metric-cell">
        <p class="metric-label">Rolling 24h Spend</p>
        <p class="metric-val">$${Number(vel.rolling_24h_usd || 0).toFixed(4)}</p>
        <p class="muted">Baseline: $${Number(vel.baseline_usd || 5).toFixed(2)} / day</p>
      </div>
      <div class="metric-cell">
        <p class="metric-label">Velocity Ratio (Warn ${warnMult}x / Halt ${haltMult}x)</p>
        <p class="metric-val">${ratio.toFixed(2)}x</p>
        <span class="status-tag ${velClass}">${esc(vel.status || "OK")}</span>
        <progress max="${haltMult}" value="${Math.min(haltMult, ratio)}" aria-label="Spend velocity ratio"></progress>
      </div>
      <div class="metric-cell">
        <p class="metric-label">Active vs. Halted Sessions</p>
        <p class="metric-val">${esc(gov.active_sessions ?? 0)} active / ${esc((gov.halted_sessions || []).length)} halted</p>
      </div>`;

    const sessions = gov.sessions || [];
    const wrap = document.getElementById("gov-sessions-wrap");
    if (!sessions.length) {
      wrap.innerHTML = `<div class="state-box">No sessions recorded by :4005 inline circuit breakers yet.</div>`;
    } else {
      wrap.innerHTML = `
        <table>
          <caption>Per-session USD spend against runtime circuit-breaker caps</caption>
          <thead>
            <tr>
              <th scope="col">Session ID</th>
              <th scope="col">Tier</th>
              <th scope="col">Spend / Cap</th>
              <th scope="col">Steps</th>
              <th scope="col">State</th>
            </tr>
          </thead>
          <tbody>
            ${sessions
              .map(
                (s) => `
              <tr>
                <td class="mono">${esc(s.session_id)}</td>
                <td>${esc(s.tier)}</td>
                <td>$${Number(s.spend_usd || 0).toFixed(4)} / $${Number(s.cap_usd || 3).toFixed(2)}</td>
                <td>${esc(s.steps)} / ${esc(s.max_steps)}</td>
                <td><span class="status-tag ${s.halted ? "status-danger" : s.read_only ? "status-warn" : "status-ok"}">${s.halted ? "HALTED" : s.read_only ? "READ-ONLY" : "OK"}</span></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
    }
  }

  function renderMemory(data) {
    const mem = data.memory || {};
    const l1 = mem.layer1 || {};
    const l2 = mem.layer2_honcho || {};
    const l3 = mem.layer3_gbrain || {};

    const stagedTotal = (l2.staged_writes || []).length + (l3.staged_writes || []).length;
    document.getElementById("count-memory").textContent = String(stagedTotal);

    document.getElementById("honcho-status").innerHTML = `
      <div class="item-card">
        <div class="item-head">
          <span class="item-title mono">${esc(l2.url || "http://127.0.0.1:8000")}</span>
          <span class="status-tag ${l2.reachable ? "status-ok" : "status-warn"}">${l2.reachable ? "ONLINE" : "UNREACHABLE"}</span>
        </div>
        <p class="muted">Model leg: <strong class="mono">${esc(l2.model_tier || "tier-fast")}</strong> via ${esc(l2.gateway || ":4005")}</p>
        <p class="muted">Workspaces: ${esc(l2.workspaces_count ?? 0)}, Peers: ${esc(l2.peers_count ?? 0)}, Sessions: ${esc(l2.sessions_count ?? 0)}</p>
      </div>`;

    const hStagedEl = document.getElementById("honcho-staged-list");
    const hStaged = l2.staged_writes || [];
    if (!hStaged.length) {
      hStagedEl.innerHTML = `<div class="state-box">No firewall-blocked Honcho writes awaiting approval.</div>`;
    } else {
      hStagedEl.innerHTML = hStaged
        .map(
          (w) => `
        <article class="item-card">
          <div class="item-head">
            <h4 class="item-title mono">${esc(w.staged_id)}</h4>
            <span class="status-tag status-warn">BLOCKED BY FIREWALL</span>
          </div>
          <p class="muted">${esc(w.reason)}</p>
          <pre class="code-box">${esc(w.content)}</pre>
          <div class="action-row">
            <button type="button" class="btn btn-ok mem-decide-btn" data-layer="L2-honcho" data-id="${esc(w.staged_id)}" data-dec="approve">Approve Write</button>
            <button type="button" class="btn btn-danger mem-decide-btn" data-layer="L2-honcho" data-id="${esc(w.staged_id)}" data-dec="reject">Reject</button>
          </div>
        </article>`
        )
        .join("");
    }

    document.getElementById("gbrain-footprint").innerHTML = `
      <div class="metrics-strip">
        <div class="metric-cell">
          <p class="metric-label">Project / World Memories</p>
          <p class="metric-val">${esc(l3.project_memories ?? 0)}</p>
          <span class="status-tag ${l3.reachable ? "status-ok" : "status-warn"}">${l3.reachable ? "GBRAIN ONLINE" : "UNREACHABLE"}</span>
        </div>
        <div class="metric-cell">
          <p class="metric-label">calibre_catalog (Metadata Only)</p>
          <p class="metric-val">${esc(l3.calibre_catalog_count ?? 0)} books</p>
          <p class="muted">Excluded from default search &amp; sleep consolidation</p>
        </div>
        <div class="metric-cell">
          <p class="metric-label">calibre_deep (On-Demand LRU)</p>
          <p class="metric-val">${esc(l3.calibre_deep_books ?? 0)} / ${esc(l3.calibre_deep_lru_cap ?? 200)}</p>
          <p class="muted">${esc(l3.calibre_deep_chunks ?? 0)} chunks, DB ${fmtBytes(l3.sqlite_bytes)}</p>
        </div>
      </div>`;

    const gStagedEl = document.getElementById("gbrain-staged-list");
    const gStaged = l3.staged_writes || [];
    if (!gStaged.length) {
      gStagedEl.innerHTML = `<div class="state-box">No Layer 4 firewall-blocked GBrain writes awaiting approval.</div>`;
    } else {
      gStagedEl.innerHTML = gStaged
        .map(
          (w) => `
        <article class="item-card">
          <div class="item-head">
            <h4 class="item-title mono">${esc(w.staged_id)} (${esc(w.collection)})</h4>
            <span class="status-tag status-warn">FIREWALL STAGED</span>
          </div>
          <p class="muted">${esc((w.reasons || []).join("; "))}</p>
          <pre class="code-box">${esc(w.content)}</pre>
          <div class="action-row">
            <button type="button" class="btn btn-ok mem-decide-btn" data-layer="L3-gbrain" data-id="${esc(w.staged_id)}" data-dec="approve">Approve Write</button>
            <button type="button" class="btn btn-danger mem-decide-btn" data-layer="L3-gbrain" data-id="${esc(w.staged_id)}" data-dec="reject">Reject</button>
          </div>
        </article>`
        )
        .join("");
    }

    document.querySelectorAll(".mem-decide-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiPost(
            "/api/memory/staged/decide",
            { layer: btn.dataset.layer, staged_id: btn.dataset.id, decision: btn.dataset.dec },
            "mem"
          );
          announce(`Memory write ${btn.dataset.id}: ${btn.dataset.dec}`);
          await loadSnapshot();
        } catch (err) {
          announce(`Memory decision failed: ${err.message}`);
        }
      });
    });

    document.getElementById("layer1-budget").innerHTML = `
      <div class="metrics-strip">
        <div class="metric-cell">
          <p class="metric-label">MEMORY.md Prefix Budget</p>
          <p class="metric-val">${esc(l1.memory_md_chars ?? 0)} / ${esc(l1.memory_md_cap ?? 2200)} chars</p>
          <progress max="${l1.memory_md_cap || 2200}" value="${l1.memory_md_chars || 0}" aria-label="MEMORY.md character usage"></progress>
        </div>
        <div class="metric-cell">
          <p class="metric-label">USER.md Prefix Budget</p>
          <p class="metric-val">${esc(l1.user_md_chars ?? 0)} / ${esc(l1.user_md_cap ?? 1375)} chars</p>
          <progress max="${l1.user_md_cap || 1375}" value="${l1.user_md_chars || 0}" aria-label="USER.md character usage"></progress>
        </div>
      </div>`;

    document.getElementById("l1-core-diff").textContent = l1.core_git_diff || "No uncommitted or recent MEMORY.md / USER.md diffs.";
    document.getElementById("l1-skill-diff").textContent = l1.skills_git_diff || "No recent SKILL.md diffs.";

    const reportEl = document.getElementById("sleep-report-box");
    if (!l3.last_consolidation) {
      reportEl.innerHTML = `<div class="state-box">No overnight sleep-time consolidation report recorded yet. Click "Run Sleep Consolidation" to generate one.</div>`;
    } else {
      reportEl.innerHTML = `<pre class="code-box">${esc(JSON.stringify(l3.last_consolidation, null, 2))}</pre>`;
    }
  }

  function renderAll(data) {
    snapshot = data;
    loadingEl.hidden = true;
    errorEl.hidden = true;

    const piOk = Boolean(data.orchestration?.pi_durable?.wsConnected || data.orchestration?.pi_durable?.reachable);
    piStatusEl.textContent = data.orchestration?.pi_durable?.wsConnected
      ? "Pi Durable: WS Live"
      : piOk
        ? "Pi Durable: HTTP Ready"
        : "Pi Durable: Offline";
    piStatusEl.className = `status-tag ${piOk ? "status-ok" : "status-warn"}`;

    renderHerdr(data.herdr_sessions || []);
    renderInbox(data);
    renderApprovals(data);
    renderOrchestration(data);
    renderGovernance(data);
    renderMemory(data);
  }

  async function loadSnapshot() {
    try {
      const resp = await fetch("/api/snapshot", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      renderAll(data);
    } catch (err) {
      loadingEl.hidden = true;
      errorEl.hidden = false;
      errorTextEl.textContent = `Snapshot load failed: ${err.message}`;
    }
  }

  // ── Forms & Controls ──────────────────────────────────────────────────────
  document.getElementById("refresh-btn").addEventListener("click", () => {
    announce("Refreshing fleet snapshot...");
    loadSnapshot();
  });
  document.getElementById("retry-load-btn").addEventListener("click", loadSnapshot);

  document.getElementById("steer-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sessionId = document.getElementById("steer-session").value.trim();
    const instruction = document.getElementById("steer-input").value.trim();
    if (!instruction) return;
    try {
      await apiPost("/api/steer", { sessionId, instruction }, "steer");
      document.getElementById("steer-input").value = "";
      announce("Mid-flight /steer instruction injected cleanly.");
      await loadSnapshot();
    } catch (err) {
      announce(`Steer failed: ${err.message}`);
    }
  });

  document.getElementById("ro-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sid = document.getElementById("ro-session-input").value.trim();
    if (!sid) return;
    try {
      await apiPost(`/api/sessions/${encodeURIComponent(sid)}/read-only`, { enabled: true }, "ro");
      document.getElementById("ro-session-input").value = "";
      announce(`Read-Only Tool Kill Switch armed for session ${sid}.`);
      await loadSnapshot();
    } catch (err) {
      announce(`Failed to arm Read-Only Kill Switch: ${err.message}`);
    }
  });

  document.getElementById("global-pause-btn").addEventListener("click", () => {
    const currentlyPaused = Boolean(snapshot?.governance?.global_paused);
    pauseDesc.textContent = currentlyPaused
      ? "Resume LLM calls and mutating tools across all agents via :4005?"
      : "Pause all new LLM calls and mutating tools across all agents immediately via :4005?";
    pauseConfirmBtn.textContent = currentlyPaused ? "Resume Fleet" : "Pause Fleet";
    pauseReasonInput.value = "";
    pauseDialog.showModal();
  });

  pauseDialog.addEventListener("close", async () => {
    const val = pauseDialog.returnValue;
    pauseDialog.returnValue = "";
    if (val !== "confirm") return;
    const currentlyPaused = Boolean(snapshot?.governance?.global_paused);
    try {
      await apiPost(
        "/api/governance/pause",
        { paused: !currentlyPaused, reason: pauseReasonInput.value.trim() || "Operator toggle" },
        "pause"
      );
      announce(!currentlyPaused ? "Fleet globally paused." : "Fleet resumed.");
      await loadSnapshot();
    } catch (err) {
      announce(`Global pause toggle failed: ${err.message}`);
    }
  });

  document.getElementById("run-consolidate-btn").addEventListener("click", async () => {
    try {
      await apiPost("/api/memory/consolidate", {}, "consolidate");
      announce("Sleep-time consolidation completed (calibre_* namespaces excluded).");
      await loadSnapshot();
    } catch (err) {
      announce(`Consolidation failed: ${err.message}`);
    }
  });

  // ── Live hello -> snapshot -> deltas WebSocket ────────────────────────────
  function connectWs() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws`;
    wsStatusEl.textContent = "WS: Connecting";
    wsStatusEl.className = "status-tag status-neutral";
    try {
      ws = new WebSocket(url);
    } catch (_) {
      loadSnapshot();
      return;
    }

    ws.addEventListener("open", () => {
      wsStatusEl.textContent = "WS: Connected";
      wsStatusEl.className = "status-tag status-ok";
    });

    ws.addEventListener("message", (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch (_) {
        return;
      }
      if (msg.type === "hello") {
        wsStatusEl.textContent = `WS: Live (seq ${msg.seq})`;
      } else if (msg.type === "snapshot" && msg.data) {
        renderAll(msg.data);
      } else if (msg.type === "deltas") {
        wsStatusEl.textContent = `WS: Live (seq ${msg.seq})`;
        loadSnapshot();
      }
    });

    ws.addEventListener("close", () => {
      wsStatusEl.textContent = "WS: Reconnecting";
      wsStatusEl.className = "status-tag status-warn";
      clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connectWs, 3000);
    });

    ws.addEventListener("error", () => {
      wsStatusEl.textContent = "WS: Fallback HTTP";
      wsStatusEl.className = "status-tag status-warn";
    });
  }

  loadSnapshot();
  connectWs();
})();
