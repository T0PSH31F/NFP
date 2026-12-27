import { defineDoc, type Harness, type JsonObject } from "@earendil-works/pi-durable";
import type { Context } from "@earendil-works/chord/context";
import type { JsonValue } from "@earendil-works/chord/json";

export interface VersionedEntry extends JsonObject {
  version: number;
  updatedAt: string;
  updatedBy: string;
  value: JsonValue;
}

export interface SharedStateSnapshot extends JsonObject {
  entries: Record<string, VersionedEntry>;
}

export const SharedStateDoc = defineDoc<SharedStateSnapshot>({
  kind: "nfp.shared-state",
  version: 1,
  scope: "session",
  initial: () => ({ entries: {} }),
  checkpointWhen: () => true,
});

export class ConflictError extends Error {
  readonly currentVersion: number;
  readonly expectedVersion: number;

  constructor(key: string, expectedVersion: number, currentVersion: number) {
    super(`409 Conflict on state key "${key}": expected version ${expectedVersion}, current is ${currentVersion}`);
    this.name = "ConflictError";
    this.expectedVersion = expectedVersion;
    this.currentVersion = currentVersion;
  }
}

export async function readSharedState(
  harness: Harness,
  key: string,
  context: Context,
): Promise<VersionedEntry | null> {
  const doc = await harness.snapshot(SharedStateDoc, context);
  return doc?.entries[key] ?? null;
}

export async function putSharedStateOptimistic(
  harness: Harness,
  key: string,
  value: JsonValue,
  expectedVersion: number,
  updatedBy: string,
  context: Context,
): Promise<VersionedEntry> {
  return harness.commit(async (tx) => {
    const doc = await tx.doc(SharedStateDoc);
    const current = doc.entries[key];
    const currentVersion = current?.version ?? 0;
    if (currentVersion !== expectedVersion) {
      throw new ConflictError(key, expectedVersion, currentVersion);
    }
    const next: VersionedEntry = {
      version: currentVersion + 1,
      updatedAt: new Date().toISOString(),
      updatedBy,
      value,
    };
    doc.entries[key] = next;
    return next;
  }, context);
}
