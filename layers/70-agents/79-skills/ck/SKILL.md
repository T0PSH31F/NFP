---
name: ck
description: >
  Context Keeper snapshot and memory persistence tool. Saves or restores critical session context checkpoints across prompts. Upstream: affaan-m/ECC.
  Activate when the user types /ck:save, /ck:restore, "context keeper", or "save context snapshot".
---

# Context Keeper (ck) - Session Memory Persistence

Maintains persistent context across compaction events and conversation resets:
- **Save Checkpoint:** Execute `saveSessionCheckpoint()` or write active state, leftOff, and nextSteps to `.agents/ck/context.json` and `.agents/ck/CONTEXT.md`.
- **Restore Checkpoint:** Read `.agents/ck/context.json` to immediately recover project goals without re-reading previous chats.
