#!/usr/bin/env python3
"""
AGY Isolated Git-Worktree Coding Adapter + Independent Evaluator Gate
====================================================================
Invokes the **unmodified** `agy` binary strictly inside a freshly created
isolated git worktree:

  agy -p "<spec>" --sandbox --mode accept-edits --effort high --output-format stream-json

Security invariants:
  - Zero binary modification / patching
  - Zero OAuth token extraction or proxying
  - Zero raw model proxying
  - Diffs are accepted ONLY after an independent Evaluator verification gate
    (tests, typechecks, linters, or custom check commands) exits 0 inside the worktree.
  - Parses `stream-json` NDJSON events to emit OpenTelemetry GenAI/OpenInference
    AGENT & TOOL spans to OTel Collector (:4318) and live Command Center deltas.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

OTEL_DEFAULT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318").rstrip("/")
COMMAND_CENTER_DEFAULT = os.environ.get("COMMAND_CENTER_URL", "http://127.0.0.1:3102").rstrip("/")

# Forbidden env vars we never inject into unmodified agy (no OAuth/model proxying or raw host secrets)
_STRIP_PROXY_KEYS = ("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "AGY_OAUTH_OVERRIDE", "DATABASE_URL")
_STRIP_SECRET_SUFFIXES = ("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_PRIVATE_KEY")
_STRIP_SECRET_PREFIXES = ("AWS_", "AZURE_", "GCP_", "SOPS_")


def build_worktree_env(base_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    src = os.environ if base_env is None else base_env
    clean: Dict[str, str] = {}
    for k, v in src.items():
        if k in _STRIP_PROXY_KEYS:
            continue
        ku = k.upper()
        if ku.endswith(_STRIP_SECRET_SUFFIXES) or ku.startswith(_STRIP_SECRET_PREFIXES):
            continue
        clean[k] = v
    return clean


def _safe_branch_slug(task_id: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", task_id).strip("-").lower()
    return slug[:48] or uuid.uuid4().hex[:8]


def build_agy_command(
    spec: str,
    *,
    agy_bin: str = "agy",
    effort: str = "high",
    mode: str = "accept-edits",
) -> List[str]:
    """Construct the exact mandated invocation for the unmodified agy binary."""
    return [
        agy_bin,
        "-p",
        spec,
        "--sandbox",
        "--mode",
        mode,
        "--effort",
        effort,
        "--output-format",
        "stream-json",
    ]


def _post_json_best_effort(url: str, payload: Dict[str, Any], timeout: float = 2.5) -> bool:
    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _emit_otel_span(
    otel_endpoint: Optional[str],
    trace_id: str,
    span_name: str,
    span_kind: str,
    attrs: Dict[str, Any],
) -> None:
    if not otel_endpoint:
        return
    now_ns = str(time.time_ns())
    otlp_attrs = []
    for k, v in {"openinference.span.kind": span_kind, **attrs}.items():
        if isinstance(v, bool):
            val = {"boolValue": v}
        elif isinstance(v, int):
            val = {"intValue": str(v)}
        else:
            val = {"stringValue": str(v)[:512]}
        otlp_attrs.append({"key": k, "value": val})
    payload = {
        "resourceSpans": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "agy-worktree-adapter"}}]},
                "scopeSpans": [
                    {
                        "scope": {"name": "nfp.agy-adapter", "version": "1.0.0"},
                        "spans": [
                            {
                                "traceId": trace_id,
                                "spanId": uuid.uuid4().hex[:16],
                                "name": span_name,
                                "kind": 1,
                                "startTimeUnixNano": now_ns,
                                "endTimeUnixNano": now_ns,
                                "attributes": otlp_attrs,
                            }
                        ],
                    }
                ],
            }
        ]
    }
    _post_json_best_effort(f"{otel_endpoint.rstrip('/')}/v1/traces", payload)


@dataclass
class EvaluatorCheckResult:
    command: str
    returncode: int
    passed: bool
    output_tail: str


@dataclass
class WorktreeRunReceipt:
    status: str  # "accepted" | "rejected_by_evaluator" | "agy_failed"
    task_id: str
    branch: str
    worktree: str
    trace_id: str
    agy_returncode: int
    agy_command: List[str]
    events_parsed: int
    tool_events: int
    diff_stat: str
    evaluator_checks: List[EvaluatorCheckResult] = field(default_factory=list)
    final_message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "task_id": self.task_id,
            "branch": self.branch,
            "worktree": self.worktree,
            "trace_id": self.trace_id,
            "agy_returncode": self.agy_returncode,
            "agy_command": self.agy_command,
            "events_parsed": self.events_parsed,
            "tool_events": self.tool_events,
            "diff_stat": self.diff_stat,
            "evaluator_checks": [
                {
                    "command": c.command,
                    "returncode": c.returncode,
                    "passed": c.passed,
                    "output_tail": c.output_tail,
                }
                for c in self.evaluator_checks
            ],
            "final_message": self.final_message,
        }


def parse_stream_json_line(line: str) -> Optional[Dict[str, Any]]:
    text = line.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _is_tool_event(evt: Dict[str, Any]) -> bool:
    etype = str(evt.get("type", "")).lower()
    return "tool" in etype or "tool_name" in evt or "tool" in evt


def run_evaluator_gate(
    worktree: Path,
    verify_commands: Sequence[str],
    *,
    timeout: int = 180,
) -> List[EvaluatorCheckResult]:
    """Run independent verification commands inside the isolated worktree."""
    results: List[EvaluatorCheckResult] = []
    for cmd in verify_commands:
        proc = subprocess.run(
            ["bash", "-lc", cmd],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        results.append(
            EvaluatorCheckResult(
                command=cmd,
                returncode=proc.returncode,
                passed=proc.returncode == 0,
                output_tail=combined[-800:],
            )
        )
    return results


def create_isolated_worktree(
    repo: Path,
    task_id: str,
    *,
    worktrees_root: Optional[Path] = None,
    base_ref: str = "HEAD",
) -> tuple[Path, str]:
    slug = _safe_branch_slug(task_id)
    branch = f"agy/{slug}-{int(time.time())}"
    root = worktrees_root or (repo.parent / f".{repo.name}-agy-worktrees")
    root.mkdir(parents=True, exist_ok=True)
    wt_path = root / slug
    if wt_path.exists():
        wt_path = root / f"{slug}-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        ["git", "worktree", "add", "-b", branch, str(wt_path), base_ref],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )
    return wt_path, branch


def remove_worktree(repo: Path, wt_path: Path, branch: Optional[str] = None) -> None:
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(wt_path)],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    if branch:
        subprocess.run(
            ["git", "branch", "-D", branch],
            cwd=str(repo),
            capture_output=True,
            text=True,
        )


def run_agy_in_worktree(
    repo: Path,
    task_id: str,
    spec: str,
    *,
    verify_commands: Sequence[str] = (),
    agy_bin: str = "agy",
    effort: str = "high",
    mode: str = "accept-edits",
    worktrees_root: Optional[Path] = None,
    otel_endpoint: Optional[str] = OTEL_DEFAULT,
    command_center_url: Optional[str] = COMMAND_CENTER_DEFAULT,
    cleanup_on_reject: bool = False,
    cleanup_on_accept: bool = False,
    on_delta: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> WorktreeRunReceipt:
    trace_id = uuid.uuid4().hex
    wt_path, branch = create_isolated_worktree(repo, task_id, worktrees_root=worktrees_root)
    cmd = build_agy_command(spec, agy_bin=agy_bin, effort=effort, mode=mode)

    # Preserve clean environment: strip LLM proxy overrides & raw host secrets
    env = build_worktree_env()

    _emit_otel_span(
        otel_endpoint,
        trace_id,
        "agy.worktree.start",
        "AGENT",
        {"task.id": task_id, "git.branch": branch, "agy.effort": effort, "agy.sandbox": True},
    )

    events_parsed = 0
    tool_events = 0
    final_message = ""

    proc = subprocess.Popen(
        cmd,
        cwd=str(wt_path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        evt = parse_stream_json_line(line)
        if evt is None:
            continue
        events_parsed += 1
        if _is_tool_event(evt):
            tool_events += 1
            tool_name = str(evt.get("tool_name") or evt.get("name") or evt.get("tool") or "unknown")
            _emit_otel_span(
                otel_endpoint,
                trace_id,
                f"agy.tool.{tool_name}",
                "TOOL",
                {"task.id": task_id, "tool.name": tool_name, "event.type": str(evt.get("type", ""))},
            )
        if evt.get("type") in ("result", "final", "assistant"):
            msg = evt.get("result") or evt.get("text") or evt.get("message") or ""
            if isinstance(msg, str) and msg:
                final_message = msg[:1200]
        delta = {
            "type": "agy_delta",
            "task_id": task_id,
            "trace_id": trace_id,
            "branch": branch,
            "event": evt,
        }
        if on_delta:
            on_delta(delta)
        elif command_center_url:
            _post_json_best_effort(f"{command_center_url}/api/agy/deltas", delta, timeout=1.0)

    stderr_text = proc.stderr.read() if proc.stderr else ""
    agy_rc = proc.wait()

    diff_stat_proc = subprocess.run(
        ["git", "diff", "--stat"],
        cwd=str(wt_path),
        capture_output=True,
        text=True,
    )
    diff_stat = diff_stat_proc.stdout.strip()

    if agy_rc != 0:
        _emit_otel_span(
            otel_endpoint,
            trace_id,
            "agy.worktree.failed",
            "AGENT",
            {"task.id": task_id, "returncode": agy_rc, "stderr": stderr_text[-300:]},
        )
        return WorktreeRunReceipt(
            status="agy_failed",
            task_id=task_id,
            branch=branch,
            worktree=str(wt_path),
            trace_id=trace_id,
            agy_returncode=agy_rc,
            agy_command=cmd,
            events_parsed=events_parsed,
            tool_events=tool_events,
            diff_stat=diff_stat,
            final_message=final_message or stderr_text[-400:],
        )

    eval_results = run_evaluator_gate(wt_path, verify_commands)
    all_passed = all(r.passed for r in eval_results)
    status = "accepted" if all_passed else "rejected_by_evaluator"

    _emit_otel_span(
        otel_endpoint,
        trace_id,
        "agy.worktree.complete",
        "AGENT",
        {
            "task.id": task_id,
            "status": status,
            "events_parsed": events_parsed,
            "tool_events": tool_events,
            "evaluator.passed": all_passed,
            "evaluator.count": len(eval_results),
        },
    )

    if status == "rejected_by_evaluator" and cleanup_on_reject:
        remove_worktree(repo, wt_path, branch)
    elif status == "accepted" and cleanup_on_accept:
        remove_worktree(repo, wt_path, branch)

    return WorktreeRunReceipt(
        status=status,
        task_id=task_id,
        branch=branch,
        worktree=str(wt_path),
        trace_id=trace_id,
        agy_returncode=agy_rc,
        agy_command=cmd,
        events_parsed=events_parsed,
        tool_events=tool_events,
        diff_stat=diff_stat,
        evaluator_checks=eval_results,
        final_message=final_message,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="AGY isolated git-worktree coding adapter with Evaluator gate")
    parser.add_argument("--repo", required=True, help="Path to source git repository")
    parser.add_argument("--task-id", required=True, help="Short task identifier")
    parser.add_argument("--spec", required=True, help="Prompt specification for agy")
    parser.add_argument("--verify-cmd", action="append", default=[], help="Evaluator verification command (repeatable)")
    parser.add_argument("--agy-bin", default="agy", help="Path to unmodified agy binary")
    parser.add_argument("--effort", default="high", help="Reasoning effort (default: high)")
    parser.add_argument("--otel-endpoint", default=OTEL_DEFAULT, help="OTel Collector HTTP base URL")
    parser.add_argument("--command-center-url", default=COMMAND_CENTER_DEFAULT, help="Unified Command Center URL")
    parser.add_argument("--cleanup-on-reject", action="store_true")
    args = parser.parse_args()

    receipt = run_agy_in_worktree(
        Path(args.repo).resolve(),
        args.task_id,
        args.spec,
        verify_commands=args.verify_cmd,
        agy_bin=args.agy_bin,
        effort=args.effort,
        otel_endpoint=args.otel_endpoint or None,
        command_center_url=args.command_center_url or None,
        cleanup_on_reject=args.cleanup_on_reject,
    )
    print(json.dumps(receipt.to_dict(), indent=2))
    return 0 if receipt.status == "accepted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
