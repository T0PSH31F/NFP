import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export interface TodoWatcherTask {
  readonly section: "Pi" | "Hermes";
  readonly line: string;
  readonly id: string;
}

export interface TodoWatcherHandle {
  stop(): void;
  getStatus(): {
    watching: boolean;
    filePath: string;
    lastSha256: string | null;
    dispatchedCount: number;
  };
}

/**
 * Sole background watcher for ~/Notes/EverOS/todo.md.
 * Replaces both the legacy Python pi-durable-daemon poller and hermes-ratchet.service
 * so there is strictly ONE owner/dispatcher with SHA-256 change-guard & debounce.
 */
export function startTodoWatcher(opts: {
  filePath: string;
  debounceMs?: number;
  onTasks: (tasks: readonly TodoWatcherTask[]) => void | Promise<void>;
}): TodoWatcherHandle {
  const debounceMs = opts.debounceMs ?? 1500;
  let lastSha256: string | null = null;
  let dispatchedCount = 0;
  let timer: NodeJS.Timeout | null = null;
  let watcher: fs.FSWatcher | null = null;
  const seenIds = new Set<string>();

  const parseOpenTasks = (content: string): TodoWatcherTask[] => {
    const out: TodoWatcherTask[] = [];
    let currentSection: "Pi" | "Hermes" | null = null;
    for (const rawLine of content.split(/\r?\n/)) {
      if (rawLine.startsWith("## ")) {
        const heading = rawLine.slice(3).trim();
        currentSection = heading === "Pi" ? "Pi" : heading === "Hermes" ? "Hermes" : null;
        continue;
      }
      if (!currentSection) continue;
      if (/^- \[ \] /.test(rawLine) && !rawLine.includes("<!-- pi-dispatched -->")) {
        const id = crypto
          .createHash("sha256")
          .update(`${currentSection}:${rawLine.trim()}`)
          .digest("hex")
          .slice(0, 12);
        if (!seenIds.has(id)) {
          out.push({ section: currentSection, line: rawLine.slice(6).trim(), id });
        }
      }
    }
    return out;
  };

  const scan = async (): Promise<void> => {
    if (!fs.existsSync(opts.filePath)) return;
    const raw = await fs.promises.readFile(opts.filePath);
    const sha = crypto.createHash("sha256").update(raw).digest("hex");
    if (sha === lastSha256) return;
    lastSha256 = sha;

    const tasks = parseOpenTasks(raw.toString("utf8"));
    if (tasks.length > 0) {
      for (const t of tasks) seenIds.add(t.id);
      dispatchedCount += tasks.length;
      await opts.onTasks(tasks);
    }
  };

  const schedule = (): void => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      void scan().catch(() => {});
    }, debounceMs);
  };

  const dir = path.dirname(opts.filePath);
  const base = path.basename(opts.filePath);
  if (fs.existsSync(dir)) {
    watcher = fs.watch(dir, (_event, filename) => {
      if (!filename || filename === base) {
        schedule();
      }
    });
    watcher.on("error", () => {});
  }
  void scan().catch(() => {});

  return {
    stop() {
      if (timer) clearTimeout(timer);
      watcher?.close();
      watcher = null;
    },
    getStatus() {
      return {
        watching: watcher !== null,
        filePath: opts.filePath,
        lastSha256,
        dispatchedCount,
      };
    },
  };
}
