import fs from "node:fs";
import path from "node:path";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import { openaiProvider } from "@earendil-works/pi-ai/providers/openai";
import { createRegistry, Harness } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import {
  createApprovalExtension,
  createObservationMaskingExtension,
  createSessionControlState,
} from "./hooks.js";
import { startPiDurableServer } from "./server.js";
import { startTodoWatcher } from "./todo-watcher.js";
import { createNfpTools } from "./tools.js";

async function main(): Promise<void> {
  const host = process.env.PI_DURABLE_HOST ?? "127.0.0.1";
  const port = Number(process.env.PI_DURABLE_PORT ?? "8089");
  const stateDir = process.env.PI_DURABLE_STATE_DIR ?? "/var/lib/pi-durable";
  const dbPath = process.env.PI_DURABLE_DB_PATH ?? path.join(stateDir, "pi-durable.sqlite");
  // Strictly wired to Phase 1 inline circuit-breaker /v1 endpoint
  const gatewayUrl = process.env.PI_GATEWAY_URL ?? "http://127.0.0.1:4005/v1";
  const gbrainUrl = process.env.GBRAIN_URL ?? "http://127.0.0.1:8012";
  const commandCenterUrl = process.env.COMMAND_CENTER_URL ?? "http://127.0.0.1:3102";
  const otelEndpoint = process.env.OTEL_EXPORTER_OTLP_ENDPOINT ?? "http://127.0.0.1:4318";
  const todoFilePath = process.env.NFP_TODO_FILE ?? "/home/t0psh31f/Notes/EverOS/todo.md";
  const workspaceRoot = process.env.PI_WORKSPACE_ROOT ?? "/home/t0psh31f/Clan/NFP";
  const agyAdapterPath = process.env.AGY_WORKTREE_ADAPTER;
  const defaultModelId = process.env.PI_DEFAULT_MODEL ?? "tier-ops";

  await fs.promises.mkdir(path.dirname(dbPath), { recursive: true });

  // Point model client exclusively at the Phase 1 inline circuit-breaker /v1 endpoint
  process.env.OPENAI_BASE_URL = gatewayUrl;
  if (!process.env.OPENAI_API_KEY) {
    process.env.OPENAI_API_KEY = process.env.EXTREMEROUTER_API_KEY ?? "nfp-local-gateway";
  }

  const context = BACKGROUND_CONTEXT;
  const models = createModels();
  models.setProvider(openaiProvider());

  const controlState = createSessionControlState();
  const registry = createRegistry();
  const { extension: toolsExt } = createNfpTools({
    gbrainUrl,
    todoFilePath,
    workspaceRoot,
    agyAdapterPath,
  });
  registry.install(toolsExt);
  registry.install(createApprovalExtension({ commandCenterUrl, controlState }));
  registry.install(
    createObservationMaskingExtension({
      olderThanTurns: Number(process.env.PI_MASK_OLDER_THAN_TURNS ?? "10"),
      excludeTools: (process.env.PI_MASK_EXCLUDE_TOOLS ?? "todo_list,list_tasks,gbrain_search")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      clearAtLeastChars: Number(process.env.PI_MASK_CLEAR_AT_LEAST ?? "1200"),
    }),
  );

  const storage = await openNodeSqliteStorage(dbPath);
  const harness = await Harness.open(
    storage,
    {
      models,
      registry,
      settings: {
        retry: { maxRetries: 3 },
        compaction: {
          enabled: true,
          reserveTokens: 16384,
          keepRecentTokens: 20000,
          backgroundTokens: 32768,
        },
      },
    },
    context,
  );

  const root = await harness.root(context, {
    agent: {
      model: { provider: "openai", modelId: defaultModelId },
      cwd: workspaceRoot,
      maxTurns: 50,
    },
  });

  harness.resume();

  const watcher = startTodoWatcher({
    filePath: todoFilePath,
    onTasks: async (tasks) => {
      for (const task of tasks) {
        await root.submit(
          {
            type: "input",
            content: `[todo:${task.section}] ${task.line}`,
            requestId: `todo:${task.id}`,
          },
          context,
        );
      }
    },
  });

  const running = await startPiDurableServer({
    host,
    port,
    harness,
    root,
    context,
    gatewayUrl,
    otelEndpoint,
    controlState,
    getWatcherStatus: () => watcher.getStatus(),
  });

  console.log(
    JSON.stringify({
      event: "pi_durable_started",
      host,
      port: running.port,
      dbPath,
      gatewayUrl,
      gbrainUrl,
      otelEndpoint,
      runtime: "@earendil-works/pi-durable@1.12.0",
    }),
  );

  const shutdown = async () => {
    watcher.stop();
    await running.close();
    await harness.close(context);
    process.exit(0);
  };
  process.on("SIGINT", () => void shutdown());
  process.on("SIGTERM", () => void shutdown());
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
