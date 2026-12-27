# AGY ACP Integration (`agy acp`) — JetBrains & Zed

NFP uses the **unmodified** `agy` binary (`1.5.29`) strictly for surgical coding work:
- **Headless / automated runs**: invoked via `agy-worktree` (`layers/70-agents/71-harness/agy_worktree_adapter.py`) inside isolated git worktrees:
  ```bash
  agy -p "<spec>" --sandbox --mode accept-edits --effort high --output-format stream-json
  ```
- **Interactive IDE sessions**: via `agy acp` (Agent Client Protocol stdio JSON-RPC server).

> **Hard Policy**: Never patch `agy`, never extract/proxy OAuth tokens, and never route `agy` through an unofficial model proxy.

---

## 1. JetBrains IDEs (IntelliJ, RustRover, PyCharm, WebStorm, GoLand)

1. Ensure `agy` is on `PATH` (installed declaratively via `layers/70-agents/71-harness/antigravity.nix`).
2. Authenticate once interactively if needed:
   ```bash
   agy acp --login
   ```
3. Open **Settings → AI Assistant / Agent Client Protocol (ACP) → Add Custom Agent**:
   - **Name**: `AGY (Sandboxed)`
   - **Command**: `agy`
   - **Arguments**: `["acp", "--stdio", "--sandbox", "--process-per-session"]`
   - **Working directory**: `$PROJECT_DIR`
4. Start a chat session from the ACP tool window. Each session runs in an isolated worker process (`--process-per-session`).

---

## 2. Zed Editor

Add the agent entry to `~/.config/zed/settings.json`:

```json
{
  "agent_servers": {
    "AGY": {
      "command": "agy",
      "args": ["acp", "--stdio", "--sandbox", "--process-per-session"],
      "env": {}
    }
  }
}
```

### Workaround for Zed `SIGKILL` Disconnects (`agy server`)

On abrupt tab close or reconnect in Zed, Zed may send `SIGKILL` to the stdio `agy acp` child process, dropping in-flight session state.

To decouple session lifetime from Zed's stdio child process, opt in to the shared server mode with `AGY_ENABLE_SHARED_SERVER=1`:

1. Start the shared `agy server` outside Zed (e.g. a dedicated terminal or user systemd unit):
   ```bash
   AGY_ENABLE_SHARED_SERVER=1 agy server
   ```
   *(Without `AGY_ENABLE_SHARED_SERVER=1`, `agy 1.5.29` exits with `Error: the server subcommand is not enabled in this build (set AGY_ENABLE_SHARED_SERVER=1 to opt in)`.)*
2. Configure Zed to connect with `--process-per-session` or point it at the persistent session via `AGY_ENABLE_SHARED_SERVER=1` in the `env` block:
   ```json
   {
     "agent_servers": {
       "AGY": {
         "command": "agy",
         "args": ["acp", "--stdio", "--sandbox", "--process-per-session"],
         "env": {
           "AGY_ENABLE_SHARED_SERVER": "1"
         }
       }
     }
   }
   ```
3. If a session still disconnects mid-turn, reattach using `agy conversations list` and `agy --conversation <id>` (or delegate long-running multi-step work to **Pi Durable** `:8089` / `agy-worktree`, which survives disconnects and restarts cleanly).
