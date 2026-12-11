---
name: antigravity-bridge
description: Run the official Antigravity CLI (agy.exe) via agy_run and agy_status as a role-guided, sandboxed sub-agent alongside advanced-delegation.
---

# Antigravity Bridge (`agy.exe`)

Use `agy_run` and `agy_status` when you want to delegate a specialized or bounded task to the official Google Antigravity CLI (`agy.exe`) without replacing `advanced-delegation`.

## Orchestration Boundary

- **Standard Hermes subagents**: Use `delegate_task` (`advanced-delegation`) for normal Hermes-native parallel research and subagent delegation.
- **Official Antigravity CLI (`agy.exe`)**: Use `agy_run` when you want Gemini-family execution via the official CLI binary (ToS-compliant, sandboxed).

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

- Call `agy_status` to verify `agy.exe` path resolution, CLI version, and installed Antigravity plugins.
