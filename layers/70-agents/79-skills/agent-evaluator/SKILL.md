---
name: agent-evaluator
description: >
  Automated evaluator to verify agent progress, test pass rates, and anti-loop invariants. Upstream: affaan-m/ECC.
  Activate when the user types /agent-evaluator, "evaluate agent", or "audit debug loop".
---

# Agent Evaluator (ECC)

Evaluates whether the current agent execution is making forward progress or spinning in token-wasteful retry loops:
- Stop repeated commands that produce the same error code.
- Check compliance with project rules and pre-flight validation gates.
- Enforce the 3-step limit on consecutive tool failures.
