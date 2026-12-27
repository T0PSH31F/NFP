import http from "node:http";
import { WebSocketServer, type WebSocket } from "ws";
import type { Context } from "@earendil-works/chord/context";
import type { Conversation, Harness } from "@earendil-works/pi-durable";
import {
  ApprovalCard,
  ApprovalDecision,
  ApprovalQueueDoc,
  createSessionControlState,
  type SessionControlState,
} from "./hooks.js";
import { TOOL_REPLAY_AUDIT } from "./tools.js";
import { ConflictError, putSharedStateOptimistic, readSharedState } from "./state.js";

export interface PiDurableServerOptions {
  readonly host: string;
  readonly port: number;
  readonly harness: Harness;
  readonly root: Conversation;
  readonly context: Context;
  readonly gatewayUrl: string;
  readonly otelEndpoint?: string;
  readonly controlState?: SessionControlState;
  readonly getWatcherStatus?: () => Record<string, unknown>;
}

export interface RunningPiDurableServer {
  readonly server: http.Server;
  readonly wss: WebSocketServer;
  readonly port: number;
  close(): Promise<void>;
}

const MCP_TOOLS = [
  {
    name: "pi_submit_work_order",
    description: "Submit an idempotent work order to the @earendil-works/pi-durable kernel (requestId dedup).",
    inputSchema: {
      type: "object",
      properties: {
        task: { type: "string" },
        requestId: { type: "string" },
        whenBusy: { type: "string", enum: ["followUp", "steer", "reject"] },
      },
      required: ["task"],
    },
  },
  {
    name: "pi_worker_delegate",
    description: "Compatibility alias for submitting a durable task from Hermes to Pi Durable.",
    inputSchema: {
      type: "object",
      properties: {
        task: { type: "string" },
        requestId: { type: "string" },
        session_id: { type: "string" },
      },
      required: ["task"],
    },
  },
  {
    name: "pi_status_digest",
    description: "Return concise kernel health, replay audit summary, and active pending approvals.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "pi_list_pending_memos",
    description: "List pending Memo approval cards awaiting human decision.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "pi_decide_memo",
    description: "Deliver an allow/deny decision to a parked Pi Durable Memo approval task.",
    inputSchema: {
      type: "object",
      properties: {
        taskId: { type: "string" },
        key: { type: "string" },
        allow: { type: "boolean" },
        feedback: { type: "string" },
      },
      required: ["taskId", "key", "allow"],
    },
  },
];

async function readJsonBody(req: http.IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  const raw = Buffer.concat(chunks).toString("utf8").trim();
  return raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
}

function sendJson(res: http.ServerResponse, code: number, payload: unknown): void {
  const raw = Buffer.from(JSON.stringify(payload));
  res.writeHead(code, {
    "Content-Type": "application/json",
    "Content-Length": raw.length,
  });
  res.end(raw);
}

export async function emitOtelSpan(
  endpoint: string | undefined,
  spanName: string,
  spanKind: "AGENT" | "TOOL" | "LLM",
  attrs: Record<string, string | number | boolean>,
): Promise<void> {
  if (!endpoint) return;
  const nowNs = String(BigInt(Date.now()) * 1_000_000n);
  const payload = {
    resourceSpans: [
      {
        resource: { attributes: [{ key: "service.name", value: { stringValue: "pi-durable-ts" } }] },
        scopeSpans: [
          {
            scope: { name: "nfp.pi-durable", version: "2.0.0" },
            spans: [
              {
                traceId: Math.random().toString(16).slice(2).padEnd(32, "0").slice(0, 32),
                spanId: Math.random().toString(16).slice(2).padEnd(16, "0").slice(0, 16),
                name: spanName,
                kind: 1,
                startTimeUnixNano: nowNs,
                endTimeUnixNano: nowNs,
                attributes: [
                  { key: "openinference.span.kind", value: { stringValue: spanKind } },
                  ...Object.entries(attrs).map(([key, v]) => ({
                    key,
                    value:
                      typeof v === "boolean"
                        ? { boolValue: v }
                        : typeof v === "number"
                          ? { intValue: String(Math.trunc(v)) }
                          : { stringValue: String(v) },
                  })),
                ],
              },
            ],
          },
        ],
      },
    ],
  };
  fetch(`${endpoint.replace(/\/$/, "")}/v1/traces`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {});
}

export async function startPiDurableServer(
  opts: PiDurableServerOptions,
): Promise<RunningPiDurableServer> {
  const { harness, root, context } = opts;
  const controlState = opts.controlState ?? createSessionControlState();
  const idempotencyCache = new Map<string, Record<string, unknown>>();
  const clients = new Set<WebSocket>();
  let seq = 0;

  const watch = await root.watch(context);
  const broadcast = (msg: unknown): void => {
    const raw = JSON.stringify(msg);
    for (const ws of clients) {
      if (ws.readyState === ws.OPEN) {
        ws.send(raw);
      }
    }
  };

  controlState.onDelta = (op) => {
    seq += 1;
    broadcast({
      type: "deltas",
      seq,
      ops: [op],
      retired: false,
    });
  };

  watch.start(async (call) => {
    if (call.kind !== "value") return;
    seq += 1;
    broadcast({
      type: "deltas",
      seq,
      ops: call.ops,
      retired: call.retired ?? false,
    });
  });

  const handleSubmit = async (body: Record<string, unknown>) => {
    const content = String(body.task ?? body.content ?? body.instruction ?? "");
    if (!content) throw new Error("Missing task/content");
    const requestId = body.requestId ? String(body.requestId) : undefined;
    if (requestId && idempotencyCache.has(`submit:${requestId}`)) {
      return { ...idempotencyCache.get(`submit:${requestId}`)!, idempotentReplay: true };
    }
    const whenBusy = (body.whenBusy as "followUp" | "steer" | "reject" | undefined) ?? "followUp";
    const submission = await root.submit({ type: "input", content, requestId, whenBusy }, context);
    void emitOtelSpan(opts.otelEndpoint, whenBusy === "steer" ? "pi.durable.steer" : "pi.durable.submit", "AGENT", {
      "submission.id": submission.id,
      "request.id": requestId ?? "",
      "when.busy": whenBusy,
      "gen_ai.provider.name": "nfp-circuit-breaker",
    });
    const out = {
      status: "accepted",
      submissionId: submission.id,
      requestId: requestId ?? null,
      whenBusy,
      conversationId: root.id,
      idempotentReplay: false,
    };
    if (requestId) idempotencyCache.set(`submit:${requestId}`, out);
    if (whenBusy === "steer") {
      controlState.onDelta?.({
        op: "steer_injected",
        submissionId: submission.id,
        conversationId: root.id,
        content: content.slice(0, 240),
        requestId: requestId ?? null,
      });
    }
    return out;
  };

  const handleDecideMemo = async (taskId: number | string, body: Record<string, unknown>) => {
    const requestId = body.requestId ? String(body.requestId) : undefined;
    if (requestId && idempotencyCache.has(`memo:${requestId}`)) {
      return { ...idempotencyCache.get(`memo:${requestId}`)!, idempotentReplay: true };
    }
    const numericTaskId = Number(taskId);
    const key = String(body.key ?? "");
    const mode = body.mode ? String(body.mode) : undefined;
    const allow = mode === "approve_read_only" ? true : Boolean(body.allow);
    const feedback = body.feedback ? String(body.feedback) : undefined;
    const decidedBy = body.decidedBy ? String(body.decidedBy) : "operator";
    if (mode === "approve_read_only") {
      controlState.setReadOnly(String(body.sessionId ?? root.id), true);
    }
    const signalPayload: { allow: boolean; mode?: string; feedback?: string; decidedBy?: string } = {
      allow,
      decidedBy,
    };
    if (mode !== undefined) signalPayload.mode = mode;
    if (feedback !== undefined) signalPayload.feedback = feedback;
    const delivery = await harness.signal(
      numericTaskId as Parameters<Harness["signal"]>[0],
      ApprovalDecision,
      key,
      signalPayload,
      context,
    );
    const existing = controlState.cards.get(`${numericTaskId}:${key}`);
    if (existing) {
      controlState.recordCard({
        ...existing,
        status: !allow ? "denied" : mode === "approve_read_only" ? "approved_read_only" : "approved",
        feedback: feedback ?? existing.feedback,
      });
    }
    const out = {
      taskId: numericTaskId,
      key,
      delivery,
      allow,
      mode: mode ?? (allow ? "allow" : "deny"),
      requestId: requestId ?? null,
      idempotentReplay: false,
    };
    if (requestId) idempotencyCache.set(`memo:${requestId}`, out);
    return out;
  };

  const handleSetReadOnly = (body: Record<string, unknown>) => {
    const requestId = body.requestId ? String(body.requestId) : undefined;
    if (requestId && idempotencyCache.has(`ro:${requestId}`)) {
      return { ...idempotencyCache.get(`ro:${requestId}`)!, idempotentReplay: true };
    }
    const sessionId = String(body.sessionId ?? root.id);
    const enabled = Boolean(body.enabled);
    controlState.setReadOnly(sessionId, enabled);
    const out = {
      sessionId,
      readOnly: enabled,
      readOnlySessions: Array.from(controlState.readOnlySessions),
      requestId: requestId ?? null,
      idempotentReplay: false,
    };
    if (requestId) idempotencyCache.set(`ro:${requestId}`, out);
    return out;
  };

  const listMemos = async (): Promise<ApprovalCard[]> => {
    const doc = await harness.snapshot(ApprovalQueueDoc, context);
    const merged = new Map<string, ApprovalCard>();
    for (const card of Object.values(doc?.cards ?? {})) {
      merged.set(`${card.taskId}:${card.key}`, card);
    }
    for (const [k, card] of controlState.cards.entries()) {
      merged.set(k, card);
    }
    return Array.from(merged.values());
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url ?? "/", `http://${req.headers.host ?? "127.0.0.1"}`);
    const method = req.method ?? "GET";

    try {
      if (method === "GET" && (url.pathname === "/health" || url.pathname === "/healthz")) {
        const audit = Object.values(TOOL_REPLAY_AUDIT);
        sendJson(res, 200, {
          status: "ok",
          service: "pi-durable-ts",
          runtime: "@earendil-works/pi-durable@1.12.0",
          gatewayUrl: opts.gatewayUrl,
          conversationId: root.id,
          replayAudit: {
            total: audit.length,
            safe: audit.filter((t) => t.replay === "safe").length,
            unsafe: audit.filter((t) => t.replay === "unsafe").length,
          },
          watcher: opts.getWatcherStatus ? opts.getWatcherStatus() : null,
        });
        return;
      }

      if (method === "GET" && url.pathname === "/v1/audit") {
        sendJson(res, 200, { tools: TOOL_REPLAY_AUDIT });
        return;
      }

      if (method === "GET" && url.pathname === "/v1/memos") {
        sendJson(res, 200, { memos: await listMemos() });
        return;
      }

      if (method === "GET" && url.pathname === "/v1/read-only") {
        sendJson(res, 200, {
          conversationId: root.id,
          readOnlySessions: Array.from(controlState.readOnlySessions),
        });
        return;
      }

      if (method === "POST" && url.pathname === "/v1/read-only") {
        const body = await readJsonBody(req);
        sendJson(res, 200, handleSetReadOnly(body));
        return;
      }

      if (method === "POST" && url.pathname === "/v1/steer") {
        const body = await readJsonBody(req);
        const result = await handleSubmit({ ...body, whenBusy: "steer" });
        sendJson(res, 200, result);
        return;
      }

      if (method === "POST" && (url.pathname === "/v1/submit" || url.pathname === "/v1/delegate")) {
        const body = await readJsonBody(req);
        const result = await handleSubmit(body);
        sendJson(res, 200, result);
        return;
      }

      const memoMatch = /^\/v1\/memos\/([^/]+)\/decide$/.exec(url.pathname);
      if (method === "POST" && memoMatch) {
        const body = await readJsonBody(req);
        const result = await handleDecideMemo(decodeURIComponent(memoMatch[1]), body);
        sendJson(res, 200, result);
        return;
      }

      const stateMatch = /^\/v1\/state\/([^/]+)$/.exec(url.pathname);
      if (stateMatch) {
        const key = decodeURIComponent(stateMatch[1]);
        if (method === "GET") {
          const entry = await readSharedState(harness, key, context);
          sendJson(res, entry ? 200 : 404, entry ?? { error: "not_found", key });
          return;
        }
        if (method === "PUT") {
          const body = await readJsonBody(req);
          const expectedVersion = Number(body.expectedVersion ?? 0);
          try {
            const updated = await putSharedStateOptimistic(
              harness,
              key,
              (body.value ?? null) as Parameters<typeof putSharedStateOptimistic>[2],
              expectedVersion,
              String(body.updatedBy ?? "api"),
              context,
            );
            sendJson(res, 200, { key, ...updated });
          } catch (err) {
            if (err instanceof ConflictError) {
              sendJson(res, 409, {
                error: "conflict",
                message: err.message,
                expectedVersion: err.expectedVersion,
                currentVersion: err.currentVersion,
              });
              return;
            }
            throw err;
          }
          return;
        }
      }

      if (method === "POST" && url.pathname === "/mcp") {
        const rpc = await readJsonBody(req);
        const id = rpc.id ?? null;
        const rpcMethod = String(rpc.method ?? "");
        const params = (rpc.params ?? {}) as Record<string, unknown>;

        if (rpcMethod === "initialize") {
          sendJson(res, 200, {
            jsonrpc: "2.0",
            id,
            result: {
              protocolVersion: "2024-11-05",
              capabilities: { tools: {} },
              serverInfo: { name: "pi-durable-ts", version: "2.0.0" },
            },
          });
          return;
        }
        if (rpcMethod === "tools/list") {
          sendJson(res, 200, { jsonrpc: "2.0", id, result: { tools: MCP_TOOLS } });
          return;
        }
        if (rpcMethod === "tools/call") {
          const name = String(params.name ?? "");
          const args = (params.arguments ?? {}) as Record<string, unknown>;
          let out: unknown;
          if (name === "pi_submit_work_order" || name === "pi_worker_delegate") {
            out = await handleSubmit(args);
          } else if (name === "pi_status_digest") {
            out = {
              status: "ok",
              conversationId: root.id,
              gatewayUrl: opts.gatewayUrl,
              pendingMemos: (await listMemos()).filter((m) => m.status === "pending").length,
              watcher: opts.getWatcherStatus ? opts.getWatcherStatus() : null,
            };
          } else if (name === "pi_list_pending_memos") {
            out = { memos: (await listMemos()).filter((m) => m.status === "pending") };
          } else if (name === "pi_decide_memo") {
            out = await handleDecideMemo(Number(args.taskId ?? 0), args);
          } else {
            sendJson(res, 200, {
              jsonrpc: "2.0",
              id,
              error: { code: -32601, message: `Unknown tool: ${name}` },
            });
            return;
          }
          sendJson(res, 200, {
            jsonrpc: "2.0",
            id,
            result: { content: [{ type: "text", text: JSON.stringify(out, null, 2) }] },
          });
          return;
        }
        sendJson(res, 200, { jsonrpc: "2.0", id, result: {} });
        return;
      }

      sendJson(res, 404, { error: "not_found", path: url.pathname });
    } catch (err) {
      sendJson(res, 500, { error: err instanceof Error ? err.message : String(err) });
    }
  });

  const wss = new WebSocketServer({ server, path: "/ws" });
  wss.on("connection", async (ws) => {
    clients.add(ws);
    ws.on("close", () => clients.delete(ws));

    // Mandatory protocol handshake: hello -> snapshot -> deltas
    ws.send(
      JSON.stringify({
        type: "hello",
        protocol: "pi-durable-ws/1",
        runtime: "@earendil-works/pi-durable@1.12.0",
        conversationId: root.id,
        seq,
      }),
    );
    ws.send(
      JSON.stringify({
        type: "snapshot",
        seq,
        conversationId: root.id,
        view: watch.value,
        memos: await listMemos(),
        readOnlySessions: Array.from(controlState.readOnlySessions),
        replayAudit: TOOL_REPLAY_AUDIT,
      }),
    );

    ws.on("message", async (raw) => {
      try {
        const msg = JSON.parse(raw.toString("utf8")) as Record<string, unknown>;
        const requestId = msg.requestId ? String(msg.requestId) : undefined;
        const op = String(msg.type ?? "");
        if (op === "submit") {
          const res = await handleSubmit({ ...msg, requestId });
          ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: res }));
        } else if (op === "steer") {
          const res = await handleSubmit({ ...msg, whenBusy: "steer", requestId });
          ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: res }));
        } else if (op === "set_read_only") {
          const res = handleSetReadOnly({ ...msg, requestId });
          ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: res }));
        } else if (op === "decide_memo") {
          const res = await handleDecideMemo(Number(msg.taskId ?? 0), { ...msg, requestId });
          ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: res }));
        } else if (op === "state_put") {
          try {
            const updated = await putSharedStateOptimistic(
              harness,
              String(msg.key ?? ""),
              (msg.value ?? null) as Parameters<typeof putSharedStateOptimistic>[2],
              Number(msg.expectedVersion ?? 0),
              String(msg.updatedBy ?? "ws"),
              context,
            );
            ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: updated }));
          } catch (err) {
            if (err instanceof ConflictError) {
              ws.send(
                JSON.stringify({
                  type: "ack",
                  requestId,
                  ok: false,
                  status: 409,
                  error: err.message,
                  currentVersion: err.currentVersion,
                }),
              );
              return;
            }
            throw err;
          }
        } else if (op === "abort") {
          const withdrawn = await root.abort(context);
          ws.send(JSON.stringify({ type: "ack", requestId, ok: true, result: { withdrawn: withdrawn.withdrawn.length } }));
        } else {
          ws.send(JSON.stringify({ type: "ack", requestId, ok: false, error: `Unknown op: ${op}` }));
        }
      } catch (err) {
        ws.send(
          JSON.stringify({
            type: "ack",
            ok: false,
            error: err instanceof Error ? err.message : String(err),
          }),
        );
      }
    });
  });

  await new Promise<void>((resolve) => server.listen(opts.port, opts.host, resolve));
  const addr = server.address();
  const actualPort = typeof addr === "object" && addr ? addr.port : opts.port;

  return {
    server,
    wss,
    port: actualPort,
    async close() {
      await watch.stop();
      await new Promise<void>((resolve) => wss.close(() => resolve()));
      await new Promise<void>((resolve) => server.close(() => resolve()));
    },
  };
}
