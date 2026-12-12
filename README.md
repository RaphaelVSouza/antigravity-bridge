# antigravity-bridge

A general-purpose [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin that bridges Hermes to the official Google Antigravity CLI (`agy` / `agy.exe`) as a role-guided, sandboxed sub-agent — without replacing `delegation.backend` (works alongside `advanced-delegation`).

## Why `antigravity-bridge`?

- **Coexists with `advanced-delegation`**: Keeps Hermes's native `delegate_task` backend intact while adding `agy_run` and `agy_status` as dedicated tools.
- **Official binary & ToS-compliant**: Executes the official `agy` CLI directly (`agy -p= --input-format stream-json --output-format stream-json --mode <plan|accept-edits> --sandbox`) using your existing Antigravity CLI login — no OAuth token extraction or unofficial endpoints.
- **One general-purpose tool, any role**: Pass `role` (`reviewer`, `planner`, `auditor`, `coder`, or custom single-line role) instead of proliferating separate plugins per workflow.
- **Windows & cross-platform safe**: Passes prompts over `stdin` (capped at `200,000` chars) to avoid `WinError 206`, requires absolute `.exe` paths on Windows (rejects `.cmd`/`.bat`/relative `PATH` entries), sets `CREATE_NO_WINDOW`, and kills process trees on timeout or async cancellation.

## Requirements

- Hermes Agent (plugin `manifest_version: 2`, `api_version: 1`)
- Official Google Antigravity CLI (`agy` / `agy.exe`) installed and authenticated

## Installation

Install directly from GitHub via Hermes CLI:

```bash
hermes plugins install https://github.com/RaphaelVSouza/antigravity-bridge
hermes plugins enable antigravity-bridge
```

Or clone locally on Windows and mirror runtime files cleanly (excluding `.git`, `tests/`, and `scripts/`):

```powershell
git clone https://github.com/RaphaelVSouza/antigravity-bridge.git
cd antigravity-bridge
.\scripts\sync-local.ps1
hermes plugins enable antigravity-bridge
```

Restart or open a new Hermes session for registered tools to become active.

## Tools

### `agy_run`

Run a bounded, sandboxed task via `agy -p= --input-format stream-json --output-format stream-json --mode <plan|accept-edits> --sandbox --print-timeout <N>s`.

| Parameter | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `prompt` | `string` | Yes | — | Task instructions, review target, or question (`<= 200,000` chars total with role prefix). |
| `workdir` | `string` | Yes | — | Absolute path to an existing directory (must fall inside `allowed_roots` if configured). |
| `mode` | `string` | No | `"plan"` | `"plan"` (read-only) or `"accept-edits"`. |
| `role` | `string` | No | `""` | Built-in presets (`reviewer`, `pr-reviewer`, `planner`, `auditor`) or custom single-line role (`[A-Za-z0-9 _-]`, max 64 chars). |
| `model` | `string` | No | `default_model` | Optional `--model` ID or display name. |
| `effort` | `string` | No | `default_effort` | Reasoning effort: `none`, `low`, `medium`, `high`, `xhigh`, or `max`. |
| `timeout_seconds` | `integer` | No | `300` | `--print-timeout` in seconds, clamped to `30..1800`. |
| `conversation_id` | `string` | No | `""` | Resume `--conversation <id>` (mutually exclusive with `continue_last`). |
| `continue_last` | `boolean` | No | `false` | Pass `--continue` to resume the most recent conversation. |

#### JSON Output

Success / process completion:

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

- Validation or pre-execution failures return `{"ok": false, "error": "..."}`.
- `stdout` and `stderr` are each truncated at `65,536` chars (`"truncated": true`).

### `agy_status`

Checks `agy` executable resolution, runs `--version` and `plugin list` concurrently, and returns:

```json
{
  "ok": true,
  "executable": "C:\\Users\\...\\agy.exe",
  "version": "1.5.29",
  "plugins_ok": true,
  "plugins": "..."
}
```

## Configuration (`plugin.yaml`)

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `executable` | `str` | `"agy"` | Path or binary name for official Antigravity CLI (`agy.exe` on Windows). |
| `default_timeout_seconds` | `int` | `300` | Default `--print-timeout` in seconds (clamped `30..1800`). |
| `default_model` | `str` | `""` | Optional default `--model` display string or ID. |
| `default_effort` | `str` | `""` | Optional default `--effort` (`none\|low\|medium\|high\|xhigh\|max`). |
| `allowed_roots` | `str` | `""` | Optional `;`/`,`-separated root directories allowed for `workdir` (empty = any existing absolute dir). |

Example Hermes `config.yaml` plugin section (`ctx.get_config` reads `settings`, with legacy `config` fallback):

```yaml
plugins:
  enabled:
    - antigravity-bridge
  entries:
    antigravity-bridge:
      settings:
        executable: "agy"
        default_timeout_seconds: 300
        default_model: "Gemini 3.1 Pro"
        default_effort: "high"
        allowed_roots: "E:\\Projects;D:\\Work"
```

## Security & Guardrails

- **Executable pinning on Windows**: Rejects `.cmd`, `.bat`, relative paths, and relative `PATH` entries; resolves `.exe` only.
- **Workdir canonicalization**: Resolves symlinks via `Path.resolve()` and optionally restricts `workdir` to `allowed_roots`.
- **CLI argument hygiene**: Rejects leading `-`, nulls, and newlines on `model`, `conversation_id`, and `role`.
- **Subprocess cleanup**: Uses `asyncio.create_subprocess_exec` (`shell=False`) and terminates the process tree on timeout or async task cancellation.

## Local Development & Testing

```powershell
python -m unittest discover -s tests -v
```

Sync runtime files to Hermes `shared\plugins\antigravity-bridge`, run `hermes plugins validate`, and propagate across profiles:

```powershell
.\scripts\sync-local.ps1
```

## License

[MIT](LICENSE)
