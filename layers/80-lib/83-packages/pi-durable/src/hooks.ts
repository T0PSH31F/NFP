import crypto from "node:crypto";
import { bool, obj, opt, str } from "@earendil-works/pi-schema";
import {
  defineDoc,
  defineExtension,
  defineSignal,
  GenerationTask,
  hook,
  ToolTask,
  type Extension,
  type JsonObject,
} from "@earendil-works/pi-durable";
import type { Message } from "@earendil-works/pi-ai";
import { isHighImpactToolCall, TOOL_REPLAY_AUDIT } from "./tools.js";

export const APPROVAL_TTL_MS = 24 * 60 * 60 * 1000;

const SECRET_ARG_KEY_RE = /(secret|token|password|api.?key|private.?key|mnemonic|seed|authorization|cookie)/i;

export function sanitizeArgsPreview(args: Record<string, unknown>, maxLen = 320): string {
  const clean: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(args)) {
    if (SECRET_ARG_KEY_RE.test(k)) {
      clean[k] = "[REDACTED]";
    } else if (typeof v === "string" && /(sk-[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{12,}|Bearer\s+\S+)/i.test(v)) {
      clean[k] = "[REDACTED_SECRET]";
    } else {
      clean[k] = v;
    }
  }
  return JSON.stringify(clean).slice(0, maxLen);
}

export interface SessionControlState {
  readonly readOnlySessions: Set<string>;
  readonly cards: Map<string, ApprovalCard>;
  onDelta?: (op: Record<string, unknown>) => void;
  isReadOnly(sessionId: string): boolean;
  setReadOnly(sessionId: string, enabled: boolean): boolean;
  recordCard(card: ApprovalCard): void;
}

export function createSessionControlState(): SessionControlState {
  const readOnlySessions = new Set<string>();
  const cards = new Map<string, ApprovalCard>();
  const state: SessionControlState = {
    readOnlySessions,
    cards,
    isReadOnly(sessionId: string): boolean {
      return (
        readOnlySessions.has(sessionId) ||
        readOnlySessions.has("default") ||
        readOnlySessions.has("*")
      );
    },
    setReadOnly(sessionId: string, enabled: boolean): boolean {
      const sid = String(sessionId || "default");
      if (enabled) {
        readOnlySessions.add(sid);
      } else {
        readOnlySessions.delete(sid);
      }
      state.onDelta?.({ op: "read_only_toggled", sessionId: sid, enabled });
      return enabled;
    },
    recordCard(card: ApprovalCard): void {
      cards.set(`${card.taskId}:${card.key}`, card);
      state.onDelta?.({ op: "memo_card", card });
    },
  };
  return state;
}

export const ApprovalDecision = defineSignal({
  name: "nfp.approval.decision",
  version: 1,
  schema: obj({
    allow: bool(),
    mode: opt(str()),
    feedback: opt(str()),
    decidedBy: opt(str()),
  }),
});

export interface ApprovalCard extends JsonObject {
  taskId: number;
  key: string;
  toolName: string;
  argsPreview: string;
  status: "pending" | "approved" | "approved_read_only" | "denied" | "expired";
  createdAt: number;
  until: number;
  feedback: string;
}

export interface ApprovalQueueState extends JsonObject {
  cards: Record<string, ApprovalCard>;
}

export const ApprovalQueueDoc = defineDoc<ApprovalQueueState>({
  kind: "nfp.approvals",
  version: 1,
  scope: "session",
  initial: () => ({ cards: {} }),
  checkpointWhen: () => true,
});

function canonicalDigest(toolName: string, args: Record<string, unknown>): string {
  const sorted = Object.keys(args)
    .sort()
    .reduce<Record<string, unknown>>((acc, k) => {
      acc[k] = args[k];
      return acc;
    }, {});
  return crypto
    .createHash("sha256")
    .update(`${toolName}:${JSON.stringify(sorted)}`)
    .digest("hex")
    .slice(0, 16);
}

export interface ApprovalExtensionOptions {
  readonly commandCenterUrl?: string;
  readonly ttlMs?: number;
  readonly controlState?: SessionControlState;
  readonly onCard?: (card: ApprovalCard) => void | Promise<void>;
  readonly predicate?: (toolName: string, args: Record<string, unknown>) => boolean;
}

/**
 * Memo Approval Hook + Per-Session Read-Only Tool Kill Switch:
 * - Immediately blocks mutating/unsafe tools when Read-Only Kill Switch is active (no daemon restart).
 * - Intercepts high-impact tools in `beforeTool`.
 * - Computes a deterministic digest key over (toolName, canonical args).
 * - Uses `api.memo(...)` so the first-committed deadline & card emission win across restarts/wakes.
 * - Parks the tool task on `ApprovalDecision.key(key)` until Command Center / Hermes delivers a decision.
 */
export function createApprovalExtension(opts: ApprovalExtensionOptions = {}): Extension {
  const ttlMs = opts.ttlMs ?? APPROVAL_TTL_MS;
  const shouldGate = opts.predicate ?? isHighImpactToolCall;
  const controlState = opts.controlState;

  return defineExtension({
    name: "nfp-memo-approval-gate",
    hooks: [
      hook(ToolTask, {
        beforeTool: async (call, api, context) => {
          const args = (call.arguments ?? {}) as Record<string, unknown>;
          const audit = TOOL_REPLAY_AUDIT[call.name];
          const isSafeReadOnly = audit?.replay === "safe";
          const sessionKey = String(api.conversationId ?? "default");

          if (controlState && controlState.isReadOnly(sessionKey) && !isSafeReadOnly) {
            return {
              block: `Mutating tool '${call.name}' blocked by active per-session Read-Only Tool Kill Switch (${sessionKey})`,
            };
          }

          if (!shouldGate(call.name, args)) return undefined;

          const key = canonicalDigest(call.name, args);
          const state = await api.readSignal(ApprovalDecision, key, context);
          const until = await api.memo(`approvals.until.${key}`, api.now() + ttlMs, context);

          const decisionMode = state?.kind === "value" ? state.value.mode : undefined;
          const card: ApprovalCard = {
            taskId: api.taskId,
            key,
            toolName: call.name,
            argsPreview: sanitizeArgsPreview(args),
            status:
              state === undefined
                ? "pending"
                : state.kind === "expired"
                  ? "expired"
                  : !state.value.allow
                    ? "denied"
                    : decisionMode === "approve_read_only"
                      ? "approved_read_only"
                      : "approved",
            createdAt: await api.memo(`approvals.created.${key}`, api.now(), context),
            until,
            feedback:
              state?.kind === "value" && state.value.feedback ? state.value.feedback : "",
          };

          controlState?.recordCard(card);

          const notified = await api.memo(`approvals.notified.${key}`, false, context);
          if (state === undefined && !notified) {
            if (opts.onCard) {
              await opts.onCard(card);
            }
            if (opts.commandCenterUrl) {
              fetch(`${opts.commandCenterUrl.replace(/\/$/, "")}/api/memos`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(card),
              }).catch(() => {});
            }
            // Note: memo keeps first committed value; onCard/HTTP POST are idempotent by (taskId, key)
          }

          if (state === undefined) {
            return { sleep: { signals: [ApprovalDecision.key(key)], until } };
          }
          if (state.kind === "expired") {
            return { block: `Approval expired for ${call.name} (${key})` };
          }
          if (!state.value.allow) {
            return {
              block: state.value.feedback
                ? `Approval denied for ${call.name}: ${state.value.feedback}`
                : `Approval denied for ${call.name} (${key})`,
            };
          }
          if (decisionMode === "approve_read_only") {
            controlState?.setReadOnly(sessionKey, true);
            if (!isSafeReadOnly) {
              return {
                block: `Approved Read-Only for session ${sessionKey}: mutating tool '${call.name}' skipped while Read-Only Tool Kill Switch is armed`,
              };
            }
          }
          return undefined;
        },
      }),
    ],
  });
}

// ── Layer 2 Observation Masking pre-model hook ──────────────────────────────

export interface ObservationMaskingConfig {
  /** Mask tool outputs older than this many turns (default: 10, target 8-12). */
  readonly olderThanTurns: number;
  /** Tool names whose outputs are NEVER masked (state/plan/memory tools). */
  readonly excludeTools: readonly string[];
  /** Only rewrite when at least this many characters would be reclaimed (protects prompt cache prefix). */
  readonly clearAtLeastChars: number;
}

export const DEFAULT_MASKING_CONFIG: ObservationMaskingConfig = {
  olderThanTurns: 10,
  excludeTools: ["todo_list", "list_tasks", "gbrain_search"],
  clearAtLeastChars: 1200,
};

function messageTextLength(msg: Message): number {
  if (msg.role !== "toolResult") return 0;
  return msg.content.reduce((sum, part) => {
    return sum + (part.type === "text" ? part.text.length : 64);
  }, 0);
}

/**
 * Pure deterministic Observation Masking transform (Layer 2 Tier 1, $0 compute).
 * Never mutates the original transcript in storage; returns a masked request array
 * ONLY when eligible savings reach `clearAtLeastChars`.
 */
export function applyObservationMasking(
  messages: readonly Message[],
  cfg: ObservationMaskingConfig = DEFAULT_MASKING_CONFIG,
): { messages: readonly Message[]; maskedCount: number; savedChars: number } {
  const excluded = new Set(cfg.excludeTools);

  // Count assistant turns from the end to find the cutoff index
  const assistantIndices: number[] = [];
  for (let i = 0; i < messages.length; i++) {
    if (messages[i].role === "assistant") {
      assistantIndices.push(i);
    }
  }
  if (assistantIndices.length <= cfg.olderThanTurns) {
    return { messages, maskedCount: 0, savedChars: 0 };
  }
  const cutoffIdx = assistantIndices[assistantIndices.length - cfg.olderThanTurns];

  let reclaimable = 0;
  const candidateIndices = new Set<number>();
  for (let i = 0; i < cutoffIdx; i++) {
    const m = messages[i];
    if (m.role !== "toolResult") continue;
    if (excluded.has(m.toolName)) continue;
    const firstText = m.content.find((p) => p.type === "text");
    if (firstText && firstText.type === "text" && firstText.text.startsWith("[masked tool=")) {
      continue;
    }
    const len = messageTextLength(m);
    const placeholder = `[masked tool=${m.toolName} bytes=${len} ref=${m.toolCallId}]`;
    const saving = len - placeholder.length;
    if (saving > 0) {
      reclaimable += saving;
      candidateIndices.add(i);
    }
  }

  if (reclaimable < cfg.clearAtLeastChars || candidateIndices.size === 0) {
    return { messages, maskedCount: 0, savedChars: 0 };
  }

  const next: Message[] = messages.map((m, idx) => {
    if (!candidateIndices.has(idx) || m.role !== "toolResult") return m;
    const len = messageTextLength(m);
    return {
      ...m,
      content: [
        {
          type: "text",
          text: `[masked tool=${m.toolName} bytes=${len} ref=${m.toolCallId}]`,
        },
      ],
    };
  });

  return { messages: next, maskedCount: candidateIndices.size, savedChars: reclaimable };
}

export function createObservationMaskingExtension(
  cfg: ObservationMaskingConfig = DEFAULT_MASKING_CONFIG,
): Extension {
  return defineExtension({
    name: "nfp-layer2-observation-masking",
    hooks: [
      hook(GenerationTask, {
        beforeRequest: (request) => {
          const res = applyObservationMasking(request.messages, cfg);
          if (res.maskedCount === 0) return undefined;
          return { messages: res.messages };
        },
      }),
    ],
  });
}
