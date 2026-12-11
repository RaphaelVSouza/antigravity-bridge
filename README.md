# antigravity-bridge

A general-purpose Hermes Agent plugin that bridges Hermes to the official Google Antigravity CLI (`agy.exe`) as a role-guided, sandboxed sub-agent — without replacing `delegation.backend` (works alongside `advanced-delegation`).

## Features

- **`agy_run`**: Invokes `agy -p --mode <plan|accept-edits> --sandbox --print-timeout <N>s` via `asyncio.create_subprocess_exec`, passing prompts via `stdin` (capped at `200,000` chars) to avoid Windows command-line length limits (`WinError 206`). Kills process trees on timeout or async cancellation.
- **`role` guidance**: Pass `role` (`reviewer`, `planner`, `auditor`, `coder`, or custom single-line role) so Hermes's parent orchestrator can use one clean tool for reviews, planning, audits, or bounded edits.
- **`agy_status`**: Checks `agy.exe` path resolution, CLI version, and installed Antigravity plugins concurrently.
- **Windows-safe**: Requires absolute `.exe` paths on Windows (rejects `.cmd`/`.bat`/relative `PATH` entries), sets `CREATE_NO_WINDOW`, canonicalizes `workdir` with optional `allowed_roots`, and rejects leading `-` CLI flag injection on `model`/`conversation_id`.

## Tools & Parameters

| Tool | Purpose |
| --- | --- |
| `agy_run` | Run a bounded, sandboxed task (`plan` or `accept-edits`) with optional `role`, `model`, `effort` (`none\|low\|medium\|high\|xhigh\|max`), `timeout_seconds` (`30..1800`, default `300`), `conversation_id`, or `continue_last` (boolean). |
| `agy_status` | Verify `agy.exe` resolution, version, and Antigravity plugins. |

### `agy_run` JSON Output

```json
{
  "ok": true,
  "exit_code": 0,
  "stdout": "...",
  "stderr": "",
  "duration_ms": 1234,
  "timed_out": false,
  "truncated": false,
  "mode": "plan",
  "workdir": "E:\\Repo",
  "role": "reviewer"
}
```

Errors before execution return `{"ok": false, "error": "..."}`. Output `stdout`/`stderr` are truncated at `65,536` chars (`"truncated": true`).

## Configuration (`plugin.yaml`)

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `executable` | `str` | `"agy"` | Path or binary name for official Antigravity CLI (`agy.exe` on Windows). |
| `default_timeout_seconds` | `int` | `300` | Default `--print-timeout` in seconds (clamped `30..1800`). |
| `default_model` | `str` | `""` | Optional default `--model` display string or ID. |
| `default_effort` | `str` | `""` | Optional default `--effort` (`none\|low\|medium\|high\|xhigh\|max`). |
| `allowed_roots` | `str` | `""` | Optional `;`/`,`-separated root directories allowed for `workdir` (empty = any existing absolute dir). |

## Local Development & Sync (Windows)

Run unit tests:

```powershell
python -m unittest discover -s tests -v
```

Sync clean runtime files to Hermes `shared\plugins\antigravity-bridge`, validate, and propagate to profiles:

```powershell
.\scripts\sync-local.ps1
```

## License

MIT
