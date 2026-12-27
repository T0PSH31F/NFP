import fs from "node:fs";
import path from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { obj, opt, str, num } from "@earendil-works/pi-schema";
import {
  defineExtension,
  defineTool,
  type Extension,
  type ToolRegistration,
} from "@earendil-works/pi-durable";

const execFileAsync = promisify(execFile);

export type ReplayClassification = "safe" | "unsafe";

export interface ToolAuditRecord {
  readonly name: string;
  readonly replay: ReplayClassification;
  readonly requiresApproval: boolean;
  readonly rationale: string;
}

/**
 * Explicit replay audit table for EVERY registered tool in NFP's Pi Durable kernel.
 *
 * - "safe": pure/idempotent read or read-only query; safe to rerun after SIGKILL.
 * - "unsafe": side-effecting action; intentionally NOT marked `replay: "safe"` so
 *   @earendil-works/pi-durable returns an `interrupted` error result on crash instead
 *   of double-executing the side effect.
 */
export const TOOL_REPLAY_AUDIT: Record<string, ToolAuditRecord> = {
  read_file_safe: {
    name: "read_file_safe",
    replay: "safe",
    requiresApproval: false,
    rationale: "Read-only bounded file inspection inside allowed workspace.",
  },
  todo_list: {
    name: "todo_list",
    replay: "safe",
    requiresApproval: false,
    rationale: "Read-only read of ~/Notes/EverOS/todo.md blackboard.",
  },
  gbrain_search: {
    name: "gbrain_search",
    replay: "safe",
    requiresApproval: false,
    rationale: "Idempotent read-only search against GBrain MIT (:8012).",
  },
  http_get_readonly: {
    name: "http_get_readonly",
    replay: "safe",
    requiresApproval: false,
    rationale: "Idempotent HTTP GET restricted to tailnet/loopback health/read routes.",
  },
  list_tasks: {
    name: "list_tasks",
    replay: "safe",
    requiresApproval: false,
    rationale: "Read-only snapshot of durable task queue.",
  },
  write_file_checked: {
    name: "write_file_checked",
    replay: "unsafe",
    requiresApproval: false,
    rationale: "Mutates filesystem; must not double-execute across crash recovery.",
  },
  shell_exec: {
    name: "shell_exec",
    replay: "unsafe",
    requiresApproval: true,
    rationale: "Arbitrary command execution; side-effecting & Memo-approval gated.",
  },
  todo_complete: {
    name: "todo_complete",
    replay: "unsafe",
    requiresApproval: false,
    rationale: "Mutates ~/Notes/EverOS/todo.md; guarded against duplicate completion.",
  },
  delegate_agy_worktree: {
    name: "delegate_agy_worktree",
    replay: "unsafe",
    requiresApproval: true,
    rationale: "Spawns isolated git-worktree AGY coding worker with Evaluator gate.",
  },
  side_effect_action: {
    name: "side_effect_action",
    replay: "unsafe",
    requiresApproval: false,
    rationale: "Unmarked side-effecting action (crash-resume safety proof tool).",
  },
};

export interface NfpToolsOptions {
  readonly gbrainUrl: string;
  readonly todoFilePath: string;
  readonly workspaceRoot: string;
  readonly agyAdapterPath?: string;
  readonly onSideEffect?: (label: string, payload: string) => Promise<void>;
}

const DESTRUCTIVE_CMD_RE =
  /\b(rm\s+-rf|mkfs|dd\s+if=|shutdown|reboot|nix-store\s+--gc|git\s+push\s+--force|DROP\s+TABLE)\b/i;

export function isHighImpactToolCall(name: string, args: Record<string, unknown>): boolean {
  if (name === "delegate_agy_worktree") return true;
  if (name === "shell_exec") {
    const cmd = String(args.command ?? "");
    return DESTRUCTIVE_CMD_RE.test(cmd) || Boolean(args.high_impact);
  }
  if (name === "write_file_checked") {
    const target = String(args.path ?? "");
    return target.startsWith("/etc/") || target.startsWith("/nix/") || target.includes("secrets");
  }
  return false;
}

export function assertAllToolsAudited(tools: readonly ToolRegistration[]): void {
  for (const tool of tools) {
    const audit = TOOL_REPLAY_AUDIT[tool.name];
    if (!audit) {
      throw new Error(`Startup audit failed: tool "${tool.name}" is missing from TOOL_REPLAY_AUDIT`);
    }
    const declaredSafe = tool.replay === "safe";
    if (audit.replay === "safe" && !declaredSafe) {
      throw new Error(`Startup audit mismatch: "${tool.name}" audited safe but missing replay: "safe"`);
    }
    if (audit.replay === "unsafe" && declaredSafe) {
      throw new Error(`Startup audit violation: "${tool.name}" audited unsafe but declared replay: "safe"`);
    }
  }
}

export function createNfpTools(opts: NfpToolsOptions): {
  extension: Extension;
  tools: ToolRegistration[];
} {
  const resolveSafe = (p: string): string => {
    const resolved = path.resolve(opts.workspaceRoot, p);
    const root = path.resolve(opts.workspaceRoot);
    if (!resolved.startsWith(root + path.sep) && resolved !== root) {
      throw new Error(`Path escapes workspace root: ${p}`);
    }
    return resolved;
  };

  const readFileSafe = defineTool({
    name: "read_file_safe",
    description: "Read a UTF-8 file inside the allowed workspace (replay-safe).",
    parameters: obj({ path: str() }),
    replay: "safe",
    execute: async (args) => {
      const full = resolveSafe(args.path);
      const data = await fs.promises.readFile(full, "utf8");
      const bounded = data.length > 32768 ? data.slice(0, 32768) + "\n...[truncated]" : data;
      return { output: [{ type: "text", text: bounded }] };
    },
  });

  const todoList = defineTool({
    name: "todo_list",
    description: "Read the canonical ~/Notes/EverOS/todo.md blackboard (replay-safe).",
    parameters: obj({ section: opt(str()) }),
    replay: "safe",
    execute: async (args) => {
      const content = fs.existsSync(opts.todoFilePath)
        ? await fs.promises.readFile(opts.todoFilePath, "utf8")
        : "";
      if (!args.section) {
        return { output: [{ type: "text", text: content.slice(0, 16384) }] };
      }
      const marker = `## ${args.section}`;
      const idx = content.indexOf(marker);
      if (idx === -1) {
        return { output: [{ type: "text", text: `Section "${args.section}" not found.` }] };
      }
      const rest = content.slice(idx + marker.length);
      const nextIdx = rest.search(/\n## /);
      const slice = nextIdx === -1 ? rest : rest.slice(0, nextIdx);
      return { output: [{ type: "text", text: `${marker}${slice}`.trim() }] };
    },
  });

  const gbrainSearch = defineTool({
    name: "gbrain_search",
    description: "Search GBrain MIT semantic memory (:8012) (replay-safe).",
    parameters: obj({
      query: str(),
      collection: opt(str()),
      limit: opt(num()),
    }),
    replay: "safe",
    execute: async (args) => {
      const resp = await fetch(`${opts.gbrainUrl.replace(/\/$/, "")}/v1/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Agent-Id": "pi-durable" },
        body: JSON.stringify({
          query: args.query,
          agent_id: "pi-durable",
          collection: args.collection ?? undefined,
          limit: args.limit ?? 5,
        }),
      });
      const text = await resp.text();
      return { output: [{ type: "text", text }] };
    },
  });

  const httpGetReadonly = defineTool({
    name: "http_get_readonly",
    description: "Perform an idempotent GET against loopback/tailnet health endpoints (replay-safe).",
    parameters: obj({ url: str() }),
    replay: "safe",
    execute: async (args) => {
      const parsed = new URL(args.url);
      const allowedHost =
        parsed.hostname === "127.0.0.1" ||
        parsed.hostname === "localhost" ||
        parsed.hostname.endsWith(".nfp.nix");
      if (!allowedHost) {
        throw new Error(`Blocked non-tailnet GET host: ${parsed.hostname}`);
      }
      const resp = await fetch(args.url, { method: "GET" });
      const text = await resp.text();
      return { output: [{ type: "text", text: text.slice(0, 16384) }] };
    },
  });

  const listTasks = defineTool({
    name: "list_tasks",
    description: "Inspect live conversation metadata (replay-safe).",
    parameters: obj({}),
    replay: "safe",
    execute: async (_args, api) => {
      return {
        output: [
          {
            type: "text",
            text: JSON.stringify({ taskId: api.taskId, conversationId: api.conversationId }),
          },
        ],
      };
    },
  });

  // ── Unmarked / side-effecting tools (NEVER replay: "safe") ──────────────

  const writeFileChecked = defineTool({
    name: "write_file_checked",
    description: "Write UTF-8 content inside the workspace (side-effecting, not replay-safe).",
    parameters: obj({ path: str(), content: str() }),
    execute: async (args) => {
      const full = resolveSafe(args.path);
      await fs.promises.mkdir(path.dirname(full), { recursive: true });
      await fs.promises.writeFile(full, args.content, "utf8");
      return { output: [{ type: "text", text: `Wrote ${args.content.length} bytes to ${full}` }] };
    },
  });

  const shellExec = defineTool({
    name: "shell_exec",
    description: "Run a shell command with timeout (side-effecting, Memo-gated on high impact).",
    parameters: obj({ command: str(), cwd: opt(str()), timeoutMs: opt(num()) }),
    execute: async (args) => {
      const cwd = args.cwd ? resolveSafe(args.cwd) : opts.workspaceRoot;
      const { stdout, stderr } = await execFileAsync("bash", ["-lc", args.command], {
        cwd,
        timeout: args.timeoutMs ?? 30_000,
        maxBuffer: 1024 * 1024,
      });
      return {
        output: [{ type: "text", text: `${stdout}${stderr ? `\n[stderr]\n${stderr}` : ""}`.slice(0, 16384) }],
      };
    },
  });

  const todoComplete = defineTool({
    name: "todo_complete",
    description: "Append completion note for a todo item (side-effecting, not replay-safe).",
    parameters: obj({ item: str(), note: opt(str()) }),
    execute: async (args) => {
      const line = `\n<!-- pi-durable-done: ${new Date().toISOString()} --> ${args.item}${args.note ? ` — ${args.note}` : ""}\n`;
      await fs.promises.appendFile(opts.todoFilePath, line, "utf8");
      return { output: [{ type: "text", text: `Marked done: ${args.item}` }] };
    },
  });

  const delegateAgyWorktree = defineTool({
    name: "delegate_agy_worktree",
    description: "Invoke unmodified AGY binary inside an isolated git worktree with Evaluator gate (Memo-gated).",
    parameters: obj({ repo: str(), taskId: str(), spec: str(), verifyCmd: opt(str()) }),
    execute: async (args) => {
      if (!opts.agyAdapterPath) {
        return { output: [{ type: "text", text: "AGY worktree adapter not configured." }] };
      }
      const cliArgs = [
        opts.agyAdapterPath,
        "--repo",
        args.repo,
        "--task-id",
        args.taskId,
        "--spec",
        args.spec,
      ];
      if (args.verifyCmd) {
        cliArgs.push("--verify-cmd", args.verifyCmd);
      }
      const { stdout } = await execFileAsync("python3", cliArgs, { timeout: 300_000 });
      return { output: [{ type: "text", text: stdout.slice(0, 16384) }] };
    },
  });

  const sideEffectAction = defineTool({
    name: "side_effect_action",
    description: "Execute a tracked side-effecting action (intentionally unmarked; returns interrupted on crash).",
    parameters: obj({ label: str(), payload: opt(str()) }),
    execute: async (args) => {
      if (opts.onSideEffect) {
        await opts.onSideEffect(args.label, args.payload ?? "");
      }
      return { output: [{ type: "text", text: `side_effect_ok:${args.label}` }] };
    },
  });

  const tools: ToolRegistration[] = [
    readFileSafe,
    todoList,
    gbrainSearch,
    httpGetReadonly,
    listTasks,
    writeFileChecked,
    shellExec,
    todoComplete,
    delegateAgyWorktree,
    sideEffectAction,
  ];

  // Enforce strict replay classification audit before exposing any tool
  assertAllToolsAudited(tools);

  const extension = defineExtension({
    name: "nfp-core-tools",
    tools,
  });

  return { extension, tools };
}
