import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import WebSocket from "ws";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import {
  fauxAssistantMessage,
  fauxProvider,
  fauxToolCall,
} from "@earendil-works/pi-ai/providers/faux";
import type { Message } from "@earendil-works/pi-ai";
import { createRegistry, defineTool, Harness, MemoryStorage } from "@earendil-works/pi-durable";
import { obj } from "@earendil-works/pi-schema";
import {
  applyObservationMasking,
  ApprovalDecision,
  createApprovalExtension,
} from "../src/hooks.js";
import { startPiDurableServer } from "../src/server.js";
import { ConflictError, putSharedStateOptimistic, readSharedState } from "../src/state.js";
import { startTodoWatcher } from "../src/todo-watcher.js";
import { assertAllToolsAudited, createNfpTools, TOOL_REPLAY_AUDIT } from "../src/tools.js";

const ctx = BACKGROUND_CONTEXT;

function makeFauxHarness() {
  const faux = fauxProvider({
    provider: "faux",
    models: [{ id: "tier-ops", name: "Faux Tier Ops" }],
  });
  const models = createModels();
  models.setProvider(faux.provider);
  return { faux, models };
}

describe("NFP Pi Durable TS Kernel", () => {
  it("audits every registered tool explicitly for replay safety", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pi-audit-"));
    try {
      const { tools } = createNfpTools({
        gbrainUrl: "http://127.0.0.1:8012",
        todoFilePath: path.join(tmp, "todo.md"),
        workspaceRoot: tmp,
      });
      assertAllToolsAudited(tools);

      const safe = tools.filter((t) => t.replay === "safe").map((t) => t.name);
      const unsafe = tools.filter((t) => t.replay !== "safe").map((t) => t.name);
      assert.ok(safe.includes("read_file_safe"));
      assert.ok(safe.includes("gbrain_search"));
      assert.ok(unsafe.includes("shell_exec"));
      assert.ok(unsafe.includes("side_effect_action"));
      assert.ok(unsafe.includes("write_file_checked"));
      assert.equal(Object.keys(TOOL_REPLAY_AUDIT).length, tools.length);

      const bogus = defineTool({
        name: "unaudited_mystery_tool",
        description: "Missing audit entry",
        parameters: obj({}),
        execute: async () => ({}),
      });
      assert.throws(() => assertAllToolsAudited([bogus]), /missing from TOOL_REPLAY_AUDIT/);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("applies Layer 2 Observation Masking honoring excludeTools & clearAtLeastChars", () => {
    const messages: Message[] = [];
    const now = Date.now();
    for (let i = 0; i < 14; i++) {
      messages.push({ role: "user", content: `turn ${i}`, timestamp: now });
      messages.push({
        role: "assistant",
        content: [{ type: "toolCall", id: `c-${i}`, name: i === 0 ? "todo_list" : "read_file_safe", arguments: {} }],
        api: "openai-completions",
        provider: "faux",
        model: "tier-ops",
        usage: {
          input: 0,
          output: 0,
          cacheRead: 0,
          cacheWrite: 0,
          totalTokens: 0,
          cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
        },
        stopReason: "toolUse",
        timestamp: now,
      });
      messages.push({
        role: "toolResult",
        toolCallId: `c-${i}`,
        toolName: i === 0 ? "todo_list" : "read_file_safe",
        content: [{ type: "text", text: "X".repeat(600) }],
        isError: false,
        timestamp: now,
      });
    }

    // Too high clearAtLeastChars -> leaves messages untouched for prompt-cache stability
    const untouched = applyObservationMasking(messages, {
      olderThanTurns: 10,
      excludeTools: ["todo_list"],
      clearAtLeastChars: 100_000,
    });
    assert.equal(untouched.maskedCount, 0);
    assert.equal(untouched.messages, messages);

    // Normal threshold -> masks old non-excluded tool results, preserves excluded todo_list & recent turns
    const masked = applyObservationMasking(messages, {
      olderThanTurns: 10,
      excludeTools: ["todo_list"],
      clearAtLeastChars: 1000,
    });
    assert.ok(masked.maskedCount >= 2);
    assert.ok(masked.savedChars >= 1000);
    const todoMsg = masked.messages.find((m) => m.role === "toolResult" && m.toolCallId === "c-0");
    assert.ok(todoMsg && todoMsg.role === "toolResult" && todoMsg.content[0].type === "text");
    assert.equal(todoMsg.content[0].text.length, 600);
    const oldRead = masked.messages.find((m) => m.role === "toolResult" && m.toolCallId === "c-1");
    assert.ok(oldRead && oldRead.role === "toolResult" && oldRead.content[0].type === "text");
    assert.match(oldRead.content[0].text, /^\[masked tool=read_file_safe bytes=600 ref=c-1\]$/);
  });

  it("enforces optimistic 409 Conflict versioning on shared JSON state", async () => {
    const models = createModels();
    const harness = await Harness.open(new MemoryStorage(), { models, registry: createRegistry() }, ctx);
    try {
      const v1 = await putSharedStateOptimistic(harness, "plan", { step: 1 }, 0, "hermes", ctx);
      assert.equal(v1.version, 1);

      await assert.rejects(
        () => putSharedStateOptimistic(harness, "plan", { step: 2 }, 0, "pi", ctx),
        ConflictError,
      );

      const v2 = await putSharedStateOptimistic(harness, "plan", { step: 2 }, 1, "pi", ctx);
      assert.equal(v2.version, 2);
      const read = await readSharedState(harness, "plan", ctx);
      assert.deepEqual(read?.value, { step: 2 });
    } finally {
      await harness.close(ctx);
    }
  });

  it("parks high-impact tool call on Memo Approval Hook and resumes on signal", async () => {
    const faux = fauxProvider({
      provider: "faux",
      models: [{ id: "tier-ops", name: "Faux Tier Ops" }],
    });
    const models = createModels();
    models.setProvider(faux.provider);

    const cards: Array<{ taskId: number; key: string; toolName: string }> = [];
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pi-memo-"));
    try {
      const { extension: toolsExt } = createNfpTools({
        gbrainUrl: "http://127.0.0.1:8012",
        todoFilePath: path.join(tmp, "todo.md"),
        workspaceRoot: tmp,
      });
      const registry = createRegistry();
      registry.install(toolsExt);
      registry.install(
        createApprovalExtension({
          ttlMs: 60_000,
          onCard: (c) => {
            cards.push({ taskId: c.taskId, key: c.key, toolName: c.toolName });
          },
          predicate: (name) => name === "shell_exec",
        }),
      );

      faux.setResponses([
        fauxAssistantMessage(fauxToolCall("shell_exec", { command: "echo APPROVED_OK" }), {
          stopReason: "toolUse",
        }),
        fauxAssistantMessage("done after approval"),
      ]);

      const harness = await Harness.open(new MemoryStorage(), { models, registry }, ctx);
      try {
        const root = await harness.root(ctx, {
          agent: { model: { provider: "faux", modelId: "tier-ops" }, cwd: tmp },
        });
        const sub = await root.submit({ type: "input", content: "run approved echo" }, ctx);

        // Wait until approval card is emitted
        const deadline = Date.now() + 5000;
        while (cards.length === 0 && Date.now() < deadline) {
          await new Promise((r) => setTimeout(r, 25));
        }
        assert.equal(cards.length, 1);
        assert.equal(cards[0].toolName, "shell_exec");

        // Deliver approval signal -> resumes & completes
        const delivered = await harness.signal(
          cards[0].taskId as Parameters<Harness["signal"]>[0],
          ApprovalDecision,
          cards[0].key,
          { allow: true, decidedBy: "test-operator" },
          ctx,
        );
        assert.equal(delivered, "delivered");

        const settled = await sub.wait(ctx);
        assert.equal(settled.status, "done");
      } finally {
        await harness.close(ctx);
      }
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("serves hello -> snapshot -> deltas WS, requestId idempotency, 409 PUT, and /mcp", async () => {
    const { faux, models } = makeFauxHarness();
    faux.setResponses([fauxAssistantMessage("acknowledged")]);
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pi-ws-"));
    try {
      const { extension: toolsExt } = createNfpTools({
        gbrainUrl: "http://127.0.0.1:8012",
        todoFilePath: path.join(tmp, "todo.md"),
        workspaceRoot: tmp,
      });
      const registry = createRegistry();
      registry.install(toolsExt);
      const harness = await Harness.open(new MemoryStorage(), { models, registry }, ctx);
      const root = await harness.root(ctx, {
        agent: { model: { provider: "faux", modelId: "tier-ops" }, cwd: tmp },
      });
      const srv = await startPiDurableServer({
        host: "127.0.0.1",
        port: 0,
        harness,
        root,
        context: ctx,
        gatewayUrl: "http://127.0.0.1:4005/v1",
      });

      try {
        const received: Array<{ type: string }> = [];
        const ws = new WebSocket(`ws://127.0.0.1:${srv.port}/ws`);
        await new Promise<void>((resolve, reject) => {
          ws.on("message", (raw) => {
            received.push(JSON.parse(raw.toString("utf8")) as { type: string });
            if (received.length >= 2) resolve();
          });
          ws.on("error", reject);
        });
        assert.equal(received[0].type, "hello");
        assert.equal(received[1].type, "snapshot");

        // Idempotent submit via HTTP
        const r1 = await fetch(`http://127.0.0.1:${srv.port}/v1/submit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task: "hello world", requestId: "req-dup-1" }),
        }).then((r) => r.json() as Promise<{ submissionId: string }>);
        const r2 = await fetch(`http://127.0.0.1:${srv.port}/v1/submit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task: "hello world", requestId: "req-dup-1" }),
        }).then((r) => r.json() as Promise<{ submissionId: string }>);
        assert.equal(r1.submissionId, r2.submissionId);

        // Wait for deltas frame
        const waitEnd = Date.now() + 3000;
        while (!received.some((m) => m.type === "deltas") && Date.now() < waitEnd) {
          await new Promise((r) => setTimeout(r, 25));
        }
        assert.ok(received.some((m) => m.type === "deltas"));

        // 409 Conflict over HTTP
        const put1 = await fetch(`http://127.0.0.1:${srv.port}/v1/state/cfg`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value: { a: 1 }, expectedVersion: 0 }),
        });
        assert.equal(put1.status, 200);
        const putConflict = await fetch(`http://127.0.0.1:${srv.port}/v1/state/cfg`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value: { a: 2 }, expectedVersion: 0 }),
        });
        assert.equal(putConflict.status, 409);

        // MCP tools/list
        const mcpRes = await fetch(`http://127.0.0.1:${srv.port}/mcp`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
        }).then((r) => r.json() as Promise<{ result: { tools: Array<{ name: string }> } }>);
        assert.ok(mcpRes.result.tools.some((t) => t.name === "pi_submit_work_order"));
        assert.ok(mcpRes.result.tools.some((t) => t.name === "pi_decide_memo"));

        ws.close();
      } finally {
        await srv.close();
        await harness.close(ctx);
      }
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("watches ~/Notes/EverOS/todo.md as sole dispatcher without duplicate claims", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pi-todo-"));
    const todoFile = path.join(tmp, "todo.md");
    fs.writeFileSync(todoFile, "## Pi\n- [ ] build widget\n\n## Hermes\n- [ ] review spec\n", "utf8");
    const dispatched: string[] = [];
    const watcher = startTodoWatcher({
      filePath: todoFile,
      debounceMs: 50,
      onTasks: (tasks) => {
        for (const t of tasks) dispatched.push(`${t.section}:${t.line}`);
      },
    });
    try {
      const end = Date.now() + 2000;
      while (dispatched.length < 2 && Date.now() < end) {
        await new Promise((r) => setTimeout(r, 25));
      }
      assert.deepEqual(dispatched.sort(), ["Hermes:review spec", "Pi:build widget"]);
      assert.equal(watcher.getStatus().dispatchedCount, 2);
    } finally {
      watcher.stop();
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});
