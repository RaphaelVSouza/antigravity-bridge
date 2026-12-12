---
name: antigravity-bridge
description: Run the official Antigravity CLI (agy.exe) via agy_run and agy_status as a role-guided, sandboxed sub-agent alongside advanced-delegation.
---

# Antigravity Bridge (`agy.exe`)

Use `agy_run` and `agy_status` when you want to delegate a specialized or bounded task to the official Google Antigravity CLI (`agy.exe`) without replacing `advanced-delegation`.

## Orchestration Boundary

- **Standard Hermes subagents**: Use `delegate_task` (`advanced-delegation`) for normal Hermes-native parallel research and subagent delegation.
- **Official Antigravity CLI (`agy.exe`)**: Use `agy_run` when you want execution through Antigravity's official CLI harness and catalog (Gemini 4 + Claude 5.5 on Antigravity quota, ToS-compliant, sandboxed).

## Model & Effort Selection

Pick effort via the model's tier suffix (`-low`, `-medium`, `-high`, `-xhigh`) and omit `effort`; the bridge auto-suppresses `--effort` on tier-suffixed IDs. Only pass `effort` for unsuffixed IDs (e.g., `gemini-pro-orchestrator-*`).

| Task / Role | Recommended `model` | Notes |
| :--- | :--- | :--- |
| Routine scans, summaries, small edits (`role="coder"`) | `gemini-4-hydrogen-low` or `gemini-4-hydrogen-medium` | Fast everyday workhorse; lowest quota |
| Standard coding, bounded refactors (`role="coder"`) | `gemini-4-neon-medium` | Best speed/quality knee; avoids `low` accuracy drop |
| PR / code review, complex diffs (`role="reviewer"`) | `gemini-4-neon-high` | Strongest balanced default for code review |
| Deep architecture, security audit, hard refactors (`role="planner"`, `role="auditor"`) | `gemini-4-carbon-high` | Strongest long-horizon reasoning & secure patching |
| Escalation only (when `carbon-high` / `neon-high` stalls) | `gemini-4-neon-xhigh` | Max ceiling, but slow and heavy on quota |
| Antigravity Claude pool (optional) | `claude-sonnet-5-5-medium` or `claude-opus-5-5-low` | Separate quota pool inside Antigravity |

- Avoid `gemini-4-neon-low` (`gemini-4-hydrogen-high` is stronger and cheaper) and avoid `claude-opus-5-5-high` (heavy quota drain).
- Never guess retired names (`gemini-3.1-pro`, `flash-lite`); call `agy_status` to inspect live `models` from `agy models`.

## Role Patterns with `agy_run`

Pass `workdir` (absolute path, within `allowed_roots` if configured), `mode` (`"plan"` read-only by default, or `"accept-edits"`), and optional `role`:

- **PR / Code Reviewer**: `mode="plan"`, `role="reviewer"` (uses Antigravity's `pr-review` skill contract with `path:line` grounding and `[CRITICAL]`/`[WARNING]`/`[NIT]` severity).
- **Planner / Architect**: `mode="plan"`, `role="planner"`.
- **Security / Reliability Auditor**: `mode="plan"`, `role="auditor"`.
- **Bounded Coder / Refactorer**: `mode="accept-edits"`, `role="coder"` (isolate parallel edits with the `git-worktree-isolation` skill or dedicated branches).
- **Multi-turn Continuation**: Pass `continue_last=true` or `conversation_id="<id>"` (mutually exclusive).

## Guardrails

1. Never pass `continue_last=true` to `agy_run` inside parallel subagents; always run stateless calls (`continue_last=false`) with self-contained scope in `prompt`.
2. Never run `agy_run(mode="accept-edits")` and file-writing `delegate_task` concurrently in the same `workdir`; use the `git-worktree-isolation` skill.
3. Slice broad `agy_run` scopes by module or diff; on `"truncated": true` (`65,536`-char cap), rerun on smaller slices.

## Diagnostics

- Call `agy_status` to verify `agy.exe` path resolution, CLI version, installed Antigravity plugins, and live available `models` (`agy models`).
