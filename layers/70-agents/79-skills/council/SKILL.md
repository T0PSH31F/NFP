---
name: council
description: >
  Multi-perspective reasoning and debugging council. Evaluates complex architectural deadlocks, conflicting requirements, and recurring build failures. Upstream: affaan-m/ECC.
  Activate when the user types /council, "ask council", "evaluate deadlock", or when encountering >3 failed debugging cycles.
---

# Council of Perspectives (ECC)

Breaks circular trial-and-error loops to save wasted prompt tokens:
1. **Review Deadlock:** Contrast root cause vs symptoms.
2. **Three-Perspective Analysis:**
   - **Architect:** Minimal systemic impact, maintain invariants.
   - **Pragmatist:** Shortest working diff, leverage existing code.
   - **Skeptic:** What assumptions are wrong? Is the requirement unnecessary?
3. **Consensus:** Select one single actionable path and stop repeating failed commands.
