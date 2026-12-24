---
name: strategic-compact
description: >
  Strategically compact the current conversation context to prune tool logs, compress conversational history, and keep focus on active deliverables. Upstream: affaan-m/ECC.
  Activate when the user types /strategic-compact, "compact context", "summarize context", or when tool call threshold (50+) is reached.
---

# Strategic Context Compaction (ECC)

Reduce conversational token bloat while strictly preserving unresolved goals and architectural invariants:
1. **Identify Completed Milestones:** Summarize finished tasks into concise one-line records.
2. **Prune Intermediate Logs:** Discard raw command outputs and temporary execution traces.
3. **Persist State Checkpoint:** Write milestone state to `.agents/ck/context.json` or `.agents/ck/CONTEXT.md`.
4. **State Next Action:** Conclude with the immediate next step in 1-2 bullet points.
