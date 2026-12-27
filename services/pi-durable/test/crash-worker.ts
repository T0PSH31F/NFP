/**
 * Standalone SQLite WAL crash-and-resume worker used by live SIGKILL test.
 *
 * Modes:
 *   run:    Starts a durable turn calling unmarked side-effecting tool `side_effect_action`.
 *           Appends a marker line to `ledgerPath`, prints `TOOL_STARTED`, then sleeps 30s
 *           so the parent harness sends real SIGKILL mid-execution.
 *   resume: Reopens the SAME SQLite WAL database, calls `harness.resume()`, waits for the
 *           turn to settle, and prints JSON summary including tool result diagnostics.
 */
import fs from "node:fs";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import {
  fauxAssistantMessage,
  fauxProvider,
  fauxToolCall,
} from "@earendil-works/pi-ai/providers/faux";
import { createRegistry, Harness, ToolResultEntry } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { createNfpTools } from "../src/tools.js";

const mode = process.argv[2];
const dbPath = process.argv[3];
const ledgerPath = process.argv[4];
const workspaceRoot = process.argv[5];

const ctx = BACKGROUND_CONTEXT;

async function main(): Promise<void> {
  if (!mode || !dbPath || !ledgerPath || !workspaceRoot) {
    throw new Error("Usage: crash-worker.js <run|resume> <dbPath> <ledgerPath> <workspaceRoot>");
  }

  const faux = fauxProvider({
    provider: "faux",
    models: [{ id: "tier-ops", name: "Faux Crash Model" }],
  });
  const models = createModels();
  models.setProvider(faux.provider);

  const registry = createRegistry();
  const { extension } = createNfpTools({
    gbrainUrl: "http://127.0.0.1:8012",
    todoFilePath: `${workspaceRoot}/todo.md`,
    workspaceRoot,
    onSideEffect: async (label) => {
      // Durable external side effect recorded BEFORE sleep -> SIGKILL hits mid-tool
      fs.appendFileSync(ledgerPath, `EXECUTED:${label}:${process.pid}\n`, "utf8");
      if (mode === "run") {
        fs.writeSync(1, "TOOL_STARTED\n");
        await new Promise((r) => setTimeout(r, 30_000));
      }
    },
  });
  registry.install(extension);

  if (mode === "run") {
    faux.setResponses([
      fauxAssistantMessage(fauxToolCall("side_effect_action", { label: "charge-card-001" }), {
        stopReason: "toolUse",
      }),
      fauxAssistantMessage("should not finish before kill"),
    ]);
  } else {
    faux.setResponses([
      fauxAssistantMessage("resumed cleanly without re-running side_effect_action"),
    ]);
  }

  const storage = await openNodeSqliteStorage(dbPath);
  const harness = await Harness.open(storage, { models, registry }, ctx);
  const root = await harness.root(ctx, {
    agent: { model: { provider: "faux", modelId: "tier-ops" }, cwd: workspaceRoot },
  });

  if (mode === "run") {
    await root.submit({ type: "input", content: "execute side effect", requestId: "crash-1" }, ctx);
    await new Promise((r) => setTimeout(r, 30_000));
  } else {
    harness.resume();
    await root.waitForIdle(ctx);
    const { items } = await root.entries({ order: "ascending" }, 50, undefined, ctx);
    const toolResults = items
      .filter((e) => e.kind === ToolResultEntry.kind)
      .map((e) => e.model?.[0]);
    const ledger = fs.existsSync(ledgerPath)
      ? fs.readFileSync(ledgerPath, "utf8").trim().split("\n").filter(Boolean)
      : [];
    process.stdout.write(
      JSON.stringify({
        mode: "resume",
        executionCount: ledger.length,
        ledger,
        toolResults,
      }) + "\n",
    );
    await harness.close(ctx);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
