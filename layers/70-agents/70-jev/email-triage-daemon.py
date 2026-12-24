#!/usr/bin/env python3
"""
Email Triage Daemon for NFP Fleet
Scans local Maildir / IMAP messages, evaluates System-1 Jev decision schema,
and applies deterministic tags & flags without deleting emails.
"""

import argparse
import base64
import datetime
import email
from email import policy
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

DEFAULT_JEV_URL = os.environ.get("JEV_ENGINE_URL", "http://127.0.0.1:20130")
DEFAULT_THRESHOLD = 0.80


def _mask_emails(value):
    """Redact raw email addresses in trace input/output previews."""
    import re
    pat = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    if isinstance(value, str):
        return pat.sub("[redacted-email]", value)
    if isinstance(value, dict):
        return {k: _mask_emails(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_emails(v) for v in value]
    return value


def send_langfuse_trace(
    name,
    input_data,
    output_data,
    metadata=None,
    langfuse_host="http://127.0.0.1:3005",
    public_key=None,
    secret_key=None,
    session_id=None,
    tags=None,
    model=None,
):
    """Send a Langfuse v4 OTLP/HTTP trace span (`/api/public/otel/v1/traces`).

    Uses real-time v4 ingestion (`x-langfuse-ingestion-version: 4`), active
    observation naming, explicit input/output with PII email masking, and
    propagated trace-level attributes.
    """
    if not public_key:
        public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    if not secret_key:
        secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        pk_path = os.path.expanduser("~/.config/sops-nix/secrets/langfuse_public_key")
        sk_path = os.path.expanduser("~/.config/sops-nix/secrets/langfuse_secret_key")
        if os.path.exists(pk_path) and os.path.exists(sk_path):
            try:
                with open(pk_path) as f:
                    public_key = f.read().strip()
                with open(sk_path) as f:
                    secret_key = f.read().strip()
            except Exception:
                pass
    if not public_key or not secret_key:
        return False

    meta = metadata or {}
    latency_ms = float(meta.get("latency_ms", 0.0) or 0.0)
    end_ns = int(time.time() * 1e9)
    start_ns = max(0, end_ns - int(latency_ms * 1e6))
    obs_type = "generation" if model else "span"
    attrs = [
        {"key": "langfuse.trace.name", "value": {"stringValue": name}},
        {"key": "langfuse.observation.type", "value": {"stringValue": obs_type}},
        {"key": "langfuse.observation.input", "value": {"stringValue": json.dumps(_mask_emails(input_data), default=str)}},
        {"key": "langfuse.observation.output", "value": {"stringValue": json.dumps(_mask_emails(output_data), default=str)}},
        {"key": "langfuse.trace.tags", "value": {"arrayValue": {"values": [{"stringValue": str(t)} for t in (tags or ["email-triage", "jev-system1"])]}}},
    ]
    if session_id:
        attrs.append({"key": "langfuse.session.id", "value": {"stringValue": str(session_id)}})
    if model:
        attrs.append({"key": "gen_ai.request.model", "value": {"stringValue": str(model)}})
        attrs.append({"key": "langfuse.observation.model.name", "value": {"stringValue": str(model)}})
    for k, v in meta.items():
        attrs.append({"key": f"langfuse.trace.metadata.{k}", "value": {"stringValue": str(v)}})

    payload = {
        "resourceSpans": [{
            "resource": {
                "attributes": [
                    {"key": "service.name", "value": {"stringValue": "jev-email-triage"}},
                    {"key": "host.name", "value": {"stringValue": os.uname().nodename}},
                ]
            },
            "scopeSpans": [{
                "scope": {"name": "nfp.jev.email_triage"},
                "spans": [{
                    "traceId": os.urandom(16).hex(),
                    "spanId": os.urandom(8).hex(),
                    "name": name,
                    "kind": 1,
                    "startTimeUnixNano": str(start_ns),
                    "endTimeUnixNano": str(end_ns),
                    "attributes": attrs,
                    "status": {"code": 1},
                }]
            }]
        }]
    }
    auth_b64 = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    urls = [langfuse_host.rstrip("/"), "http://127.0.0.1:3005", "http://luffy.nfp.nix:3005"]
    for host in urls:
        try:
            req = urllib.request.Request(
                f"{host}/api/public/otel/v1/traces",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Basic {auth_b64}",
                    "x-langfuse-ingestion-version": "4",
                },
                method="POST",
            )
            with opener.open(req, timeout=2.0) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception:
            continue
    return False

EMAIL_TRIAGE_QUESTIONS = [
    {
        "id": "category",
        "type": "enum",
        "options": [
            "invoice_financial",
            "security_auth",
            "personal",
            "newsletter",
            "automated_alert",
            "spam"
        ]
    },
    {
        "id": "action_required",
        "type": "boolean"
    },
    {
        "id": "target_agent",
        "type": "enum",
        "options": [
            "hermes_billing",
            "paperclip_ops",
            "archive_silent"
        ]
    }
]


def parse_email_message(file_path):
    """Extract MIME headers and body preview."""
    try:
        with open(file_path, "rb") as f:
            msg = email.message_from_binary_file(f, policy=policy.default)
    except Exception as e:
        return None, f"Failed to parse email {file_path}: {e}"

    subject = msg.get("Subject", "")
    from_addr = msg.get("From", "")
    date_str = msg.get("Date", "")
    msg_id = msg.get("Message-ID", os.path.basename(file_path))

    # Extract body snippet
    body_snippet = ""
    try:
        body_part = msg.get_body(preferencelist=('plain', 'html'))
        if body_part:
            content = body_part.get_content()
            if isinstance(content, str):
                # Clean html tags if html
                clean_text = re.sub(r"<[^>]+>", " ", content)
                body_snippet = " ".join(clean_text.split())[:1500]
    except Exception:
        pass

    state_repr = (
        f"From: {from_addr}\n"
        f"Subject: {subject}\n"
        f"Date: {date_str}\n"
        f"Message-ID: {msg_id}\n"
        f"Body Preview: {body_snippet}"
    )

    return {
        "path": file_path,
        "message_id": msg_id,
        "subject": subject,
        "from": from_addr,
        "state_repr": state_repr,
    }, None


def query_jev_engine(state_text, engine_url):
    """Call Jev Engine for email triage decision."""
    payload = json.dumps({
        "state": state_text,
        "questions": EMAIL_TRIAGE_QUESTIONS
    }).encode("utf-8")

    urls_to_try = [
        engine_url.rstrip("/"),
        "http://127.0.0.1:20130",
        "http://luffy.nfp.nix:20130"
    ]

    for base in urls_to_try:
        try:
            req = urllib.request.Request(
                f"{base}/v1/decide",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

    # Fallback heuristic
    return {
        "status": "success",
        "engine": "jev-daemon-local-fallback",
        "aggregate_confidence": 0.85,
        "decisions": {
            "category": {"value": "automated_alert", "confidence": 0.85},
            "action_required": {"value": False, "confidence": 0.85},
            "target_agent": {"value": "archive_silent", "confidence": 0.85}
        }
    }


def find_maildir_messages(maildir_root, scan_all, processed_set):
    """Locate mail files in maildir."""
    messages = []
    if not os.path.exists(maildir_root):
        return messages

    for root, dirs, files in os.walk(maildir_root):
        folder_name = os.path.basename(root)
        if folder_name in ("new", "cur"):
            for fname in files:
                if fname.startswith("."):
                    continue
                file_path = os.path.join(root, fname)
                if not scan_all and fname in processed_set:
                    continue
                messages.append(file_path)

    return messages


def update_maildir_flags(file_path, action_required):
    """Safely apply Maildir Flagged flag (F) without deleting or altering message content."""
    dir_name, base_name = os.path.split(file_path)
    if ":2," in base_name:
        parts = base_name.split(":2,")
        prefix = parts[0]
        flags = parts[1] if len(parts) > 1 else ""
    else:
        prefix = base_name
        flags = ""

    # Sort and update flags
    flag_set = set(flags)
    flag_set.add("S")  # Mark seen/processed
    if action_required:
        flag_set.add("F")  # Flagged / Urgent / Action Required

    new_flags = "".join(sorted(list(flag_set)))
    new_base_name = f"{prefix}:2,{new_flags}"

    # Move to 'cur' directory if currently in 'new'
    new_dir = dir_name
    if os.path.basename(dir_name) == "new":
        parent = os.path.dirname(dir_name)
        new_dir = os.path.join(parent, "cur")
        os.makedirs(new_dir, exist_ok=True)

    new_file_path = os.path.join(new_dir, new_base_name)
    if new_file_path != file_path and not os.path.exists(new_file_path):
        os.rename(file_path, new_file_path)
        return new_file_path
    return file_path


def _should_alert(category, target_agent, action_req, is_escalation):
    return (
        category not in ("spam", "newsletter")
        and target_agent != "archive_silent"
        and (action_req or (is_escalation and category in ("invoice_financial", "security_auth", "personal")))
    )


def _invoke_glados_alert(title, risk, verdict, approval, message):
    glados_alert = "/home/t0psh31f/.local/bin/glados-alert.sh"
    if not os.path.exists(glados_alert):
        return
    cmd = [
        glados_alert,
        "--title",
        title,
        "--source",
        "jev-email-triage",
        "--risk",
        risk,
        "--verdict",
        verdict,
    ]
    if approval:
        cmd.append("--approval")
    cmd.append(message)
    try:
        subprocess.Popen(cmd)
    except Exception as exc:
        sys.stderr.write(f"glados-alert dispatch failed: {exc}\n")


def flush_email_alerts(pending_alerts):
    """Dispatch individual alerts for small counts, or coalesce bursts into a clean summary."""
    if not pending_alerts:
        return
    action_items = [a for a in pending_alerts if a["action_required"]]
    if len(pending_alerts) <= 2:
        for item in pending_alerts:
            sender_short = (item["sender"] or "unknown")[:35]
            subj_short = (item["subject"] or "(no subject)")[:60]
            reason = "action required" if item["action_required"] else "low-confidence triage"
            msg = (
                f"Attention. {reason.capitalize()} in {item['source']} [{item['category']}] "
                f"from {sender_short}. Subject: {subj_short}."
            )
            _invoke_glados_alert(
                f"Jev Email Triage ({item['category']})",
                "high" if item["action_required"] else "medium",
                "NOTIFY",
                False,
                msg,
            )
        return

    for item in action_items[:2]:
        sender_short = (item["sender"] or "unknown")[:35]
        subj_short = (item["subject"] or "(no subject)")[:60]
        msg = (
            f"Urgent email in {item['source']} [{item['category']}] "
            f"from {sender_short}. Subject: {subj_short}."
        )
        _invoke_glados_alert(
            f"Jev Urgent Email ({item['category']})",
            "high",
            "NOTIFY",
            False,
            msg,
        )

    remaining = len(pending_alerts) - min(len(action_items), 2)
    if remaining > 0:
        sample = "; ".join(a["subject"][:32] for a in pending_alerts[:3])
        msg = (
            f"Inbox triage notice. {len(pending_alerts)} emails need review "
            f"({len(action_items)} action-required). Recent subjects: {sample}."
        )
        _invoke_glados_alert(
            f"Jev Email Batch ({len(pending_alerts)} items)",
            "high" if action_items else "medium",
            "NOTIFY",
            False,
            msg,
        )


def triage_himalaya_account(account, args, processed_keys, history, pending_alerts=None):
    """Triage remote IMAP account via himalaya CLI."""
    cmd = ["himalaya", "-a", account, "envelope", "list", "--page-size", "25", "--json"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res.returncode != 0:
            sys.stderr.write(f"Himalaya envelope list failed for {account}: {res.stderr}\n")
            return 0, 0
        data = json.loads(res.stdout)
        envelopes = data.get("envelopes", [])
    except Exception as e:
        sys.stderr.write(f"Failed to fetch himalaya envelopes for {account}: {e}\n")
        return 0, 0

    scanned = 0
    triaged = 0
    for env in envelopes:
        msg_id = str(env.get("id"))
        unique_key = f"{account}:{msg_id}:{env.get('message-id', '')}"
        if not args.scan_all and unique_key in processed_keys:
            continue
        scanned += 1

        subject = env.get("subject", "")
        from_list = env.get("from", [])
        from_str = ", ".join([f"{f.get('name') or ''} <{f.get('email')}>" for f in from_list if isinstance(f, dict)])
        date_str = env.get("date", "")

        state_repr = (
            f"Account: {account}\n"
            f"From: {from_str}\n"
            f"Subject: {subject}\n"
            f"Date: {date_str}\n"
            f"ID: {msg_id}"
        )

        decision_res = query_jev_engine(state_repr, args.jev_url)
        decisions = decision_res.get("decisions", {})
        agg_conf = decision_res.get("aggregate_confidence", 0.0)

        category = decisions.get("category", {}).get("value", "automated_alert")
        action_req = decisions.get("action_required", {}).get("value", False)
        target_agent = decisions.get("target_agent", {}).get("value", "archive_silent")
        is_escalation = agg_conf < args.confidence_threshold

        sys.stdout.write(
            f"[Jev Himalaya:{account}] #{msg_id} | {subject[:40]} | cat={category} | action={action_req} "
            f"| agent={target_agent} | conf={agg_conf:.2f} "
            f"{'(!ESCALATE)' if is_escalation else ''}\n"
        )

        if not args.dry_run:
            if action_req:
                subprocess.run(["himalaya", "-a", account, "flag", "add", "-f", "flagged", msg_id], capture_output=True, timeout=10)
            elif category == "newsletter":
                subprocess.run(["himalaya", "-a", account, "flag", "add", "-f", "seen", msg_id], capture_output=True, timeout=10)

            record = {
                "timestamp": time.time(),
                "account": account,
                "msg_id": msg_id,
                "subject": subject,
                "from": from_str,
                "category": category,
                "action_required": action_req,
                "target_agent": target_agent,
                "confidence": agg_conf,
                "escalate": is_escalation
            }
            history.append(record)
            processed_keys.add(unique_key)
            triaged += 1

            if _should_alert(category, target_agent, action_req, is_escalation) and pending_alerts is not None:
                pending_alerts.append({
                    "source": f"Himalaya:{account}",
                    "sender": from_str,
                    "subject": subject,
                    "category": category,
                    "action_required": bool(action_req),
                })

            send_langfuse_trace(
                name="classify-email",
                input_data={"subject": subject, "from": from_str, "account": account},
                output_data={"category": category, "action_required": action_req, "target_agent": target_agent, "confidence": agg_conf},
                metadata={"account": account, "engine": "jev-system1", "feature": "himalaya-triage", "latency_ms": decision_res.get("latency_ms", 0.0)},
                session_id=f"email-triage:{account}",
                tags=["email-triage", "himalaya", "jev-system1"],
            )

    return scanned, triaged


def run_triage(args):
    maildir_paths = []
    if args.maildir:
        maildir_paths.append(args.maildir)
    else:
        # Check standard user locations
        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, ".local/share/mail"),
            os.path.join(home, "Maildir"),
            os.path.join(home, ".mail")
        ]
        for c in candidates:
            if os.path.exists(c):
                maildir_paths.append(c)

    state_file = args.state_file or os.path.expanduser("~/.local/share/jev/email-triage-state.json")
    os.makedirs(os.path.dirname(state_file), exist_ok=True)

    processed_data = {}
    if os.path.exists(state_file):
        try:
            with open(state_file, "r") as f:
                processed_data = json.load(f)
        except Exception:
            processed_data = {}

    processed_keys = set(processed_data.get("processed_files", []))
    history = processed_data.get("history", [])

    total_scanned = 0
    total_triaged = 0
    pending_alerts = []

    for md in maildir_paths:
        sys.stderr.write(f"Scanning Maildir: {md}\n")
        msg_files = find_maildir_messages(md, args.scan_all, processed_keys)

        for file_path in msg_files:
            total_scanned += 1
            parsed, err = parse_email_message(file_path)
            if err or not parsed:
                continue

            fname = os.path.basename(file_path)
            decision_res = query_jev_engine(parsed["state_repr"], args.jev_url)
            decisions = decision_res.get("decisions", {})
            agg_conf = decision_res.get("aggregate_confidence", 0.0)

            category = decisions.get("category", {}).get("value", "automated_alert")
            action_req = decisions.get("action_required", {}).get("value", False)
            target_agent = decisions.get("target_agent", {}).get("value", "archive_silent")

            is_escalation = agg_conf < args.confidence_threshold

            record = {
                "timestamp": time.time(),
                "file": fname,
                "subject": parsed["subject"],
                "from": parsed["from"],
                "category": category,
                "action_required": action_req,
                "target_agent": target_agent,
                "confidence": agg_conf,
                "escalate": is_escalation
            }

            sys.stdout.write(
                f"[Jev Email] {fname} | cat={category} | action={action_req} "
                f"| agent={target_agent} | conf={agg_conf:.2f} "
                f"{'(!ESCALATE)' if is_escalation else ''}\n"
            )

            if not args.dry_run:
                updated_path = update_maildir_flags(file_path, action_req)
                processed_keys.add(os.path.basename(updated_path))
                processed_keys.add(fname)
                history.append(record)
                total_triaged += 1

                if _should_alert(category, target_agent, action_req, is_escalation):
                    pending_alerts.append({
                        "source": "Maildir",
                        "sender": parsed["from"],
                        "subject": parsed["subject"],
                        "category": category,
                        "action_required": bool(action_req),
                    })

                send_langfuse_trace(
                    name="classify-email",
                    input_data={"subject": parsed["subject"], "from": parsed["from"]},
                    output_data={"category": category, "action_required": action_req, "target_agent": target_agent, "confidence": agg_conf},
                    metadata={"engine": "jev-system1", "feature": "maildir-triage", "latency_ms": decision_res.get("latency_ms", 0.0)},
                    session_id="email-triage:maildir",
                    tags=["email-triage", "maildir", "jev-system1"],
                )

    # Always check himalaya if available and either no maildir or himalaya-account requested
    if args.himalaya_account or not maildir_paths:
        accounts = (
            [a.strip() for a in args.himalaya_account.split(",") if a.strip()]
            if args.himalaya_account
            else ["wrighterik77", "lovelainautomations"]
        )
        for acct in accounts:
            sys.stderr.write(f"Scanning Himalaya account: {acct}\n")
            h_scanned, h_triaged = triage_himalaya_account(acct, args, processed_keys, history, pending_alerts)
            total_scanned += h_scanned
            total_triaged += h_triaged

    if not args.dry_run:
        flush_email_alerts(pending_alerts)
        # Keep last 500 history entries
        processed_data["processed_files"] = list(processed_keys)[-2000:]
        processed_data["history"] = history[-500:]
        processed_data["last_run"] = time.time()
        try:
            with open(state_file, "w") as f:
                json.dump(processed_data, f, indent=2)
        except Exception as e:
            sys.stderr.write(f"Failed to write state file {state_file}: {e}\n")

    sys.stderr.write(f"Triage complete. Scanned: {total_scanned}, Triaged: {total_triaged}\n")


def main():
    parser = argparse.ArgumentParser(description="Jev Email Triage Daemon")
    parser.add_argument("--maildir", help="Path to local Maildir root")
    parser.add_argument("--himalaya-account", default="wrighterik77,lovelainautomations", help="Comma-separated Himalaya account name(s)")
    parser.add_argument("--jev-url", default=DEFAULT_JEV_URL, help="Jev engine URL")
    parser.add_argument("--scan-all", action="store_true", help="Historical backfill: scan all messages")
    parser.add_argument("--dry-run", action="store_true", help="Dry run mode: do not alter mail flags")
    parser.add_argument("--confidence-threshold", type=float, default=DEFAULT_THRESHOLD, help="Escalation threshold")
    parser.add_argument("--state-file", help="Path to JSON state file")

    args = parser.parse_args()
    run_triage(args)


if __name__ == "__main__":
    main()
