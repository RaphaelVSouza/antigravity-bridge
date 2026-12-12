"""Async tool handlers for the antigravity-bridge Hermes plugin."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .schemas import ALLOWED_RUN_MODES as _SCHEMA_MODES
from .schemas import VALID_EFFORTS as _SCHEMA_EFFORTS

MAX_OUTPUT_CHARS = 65536
MAX_PROMPT_CHARS = 200_000
MIN_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 1800
DEFAULT_TIMEOUT_SECONDS = 300
ALLOWED_RUN_MODES = frozenset(_SCHEMA_MODES)
VALID_EFFORTS = frozenset(_SCHEMA_EFFORTS)

_SAFE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/()+@-]{0,127}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SAFE_ROLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$")
_EMBEDDED_TIER_RE = re.compile(r"-(?:none|low|medium|high|xhigh|max)$", re.IGNORECASE)


def _has_embedded_effort_tier(model: str | None) -> bool:
    m = str(model or "").strip()
    if not m:
        return False
    return m.endswith(")") or bool(_EMBEDDED_TIER_RE.search(m))


def _parse_agy_models_output(raw_stdout: str) -> list[dict[str, str]]:
    """Parse tab-separated `agy models` lines into [{id, label}]."""
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in (raw_stdout or "").splitlines():
        if "\t" not in line:
            continue
        model_id, label = line.split("\t", 1)
        model_id = model_id.strip()
        label = label.strip()
        if not model_id or model_id in seen:
            continue
        if model_id.startswith("-") or not _SAFE_MODEL_RE.match(model_id):
            continue
        seen.add(model_id)
        rows.append({"id": model_id, "label": label or model_id})
    return rows

ROLE_PREFIXES = {
    "reviewer": (
        "Act as a strict code/PR reviewer. Follow the pr-review skill instructions "
        "(read-only, path:line grounding, [CRITICAL]/[WARNING]/[NIT] severity, Summary/Findings/Verification/Verdict)."
    ),
    "pr-reviewer": (
        "Act as a strict code/PR reviewer. Follow the pr-review skill instructions "
        "(read-only, path:line grounding, [CRITICAL]/[WARNING]/[NIT] severity, Summary/Findings/Verification/Verdict)."
    ),
    "planner": (
        "Act as a technical architect/planner. Inspect the codebase, identify risks and trade-offs, "
        "and return a concrete, step-by-step plan without modifying files."
    ),
    "auditor": (
        "Act as a security and reliability auditor. Trace trust boundaries, inputs, and failure modes "
        "with path:line evidence without modifying files."
    ),
}


def _truncate(text: str | None, limit: int = MAX_OUTPUT_CHARS) -> tuple[str, bool]:
    if not text:
        return "", False
    if len(text) <= limit:
        return text, False
    return text[:limit] + "\n...[truncated]", True


def _clamp_timeout(raw: Any, default_val: int = DEFAULT_TIMEOUT_SECONDS) -> int:
    try:
        val = int(raw) if raw is not None else int(default_val)
    except (TypeError, ValueError):
        val = DEFAULT_TIMEOUT_SECONDS
    return max(MIN_TIMEOUT_SECONDS, min(MAX_TIMEOUT_SECONDS, val))


def _parse_allowed_roots(raw: Any) -> list[Path]:
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        items = [str(x).strip() for x in raw]
    else:
        items = [part.strip() for chunk in str(raw).split(";") for part in chunk.split(",")]
    roots: list[Path] = []
    for item in items:
        if not item:
            continue
        p = Path(item)
        if p.is_absolute():
            roots.append(p.resolve())
    return roots


def resolve_agy_executable(configured: str = "agy") -> str | None:
    """Resolve the official agy executable, requiring .exe and absolute paths on Windows."""
    candidate = (configured or "agy").strip().strip('"').strip("'")
    if not candidate:
        candidate = "agy"

    if os.path.sep in candidate or "/" in candidate:
        p = Path(candidate)
        if sys.platform == "win32":
            if not p.is_absolute():
                return None
            if p.suffix.lower() == ".exe" and p.is_file():
                return str(p)
            if p.suffix == "":
                exe_p = p.with_suffix(".exe")
                if exe_p.is_file():
                    return str(exe_p)
            return None
        return str(p) if p.is_file() else None

    if sys.platform == "win32":
        if Path(candidate).suffix and Path(candidate).suffix.lower() != ".exe":
            return None
        exe_name = candidate if candidate.lower().endswith(".exe") else f"{candidate}.exe"
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            entry = entry.strip().strip('"').strip("'")
            if not entry or not os.path.isabs(entry):
                continue
            full = Path(entry) / exe_name
            if full.is_file():
                return str(full)
        return None

    return shutil.which(candidate)


def _validate_workdir(workdir: str, allowed_roots: list[Path] | None = None) -> tuple[str | None, str | None]:
    if not workdir:
        return None, "workdir is required"
    p = Path(workdir)
    if not p.is_absolute():
        return None, f"workdir must be an absolute path: {workdir!r}"
    resolved = p.resolve()
    if not resolved.is_dir():
        return None, f"workdir does not exist: {workdir!r}"
    if allowed_roots and not any(resolved == root or resolved.is_relative_to(root) for root in allowed_roots):
        return None, f"workdir {str(resolved)!r} is outside configured allowed_roots"
    return str(resolved), None


def _validate_cli_token(value: str, field_name: str, pattern: re.Pattern[str]) -> str | None:
    if not value:
        return None
    if value.startswith("-") or "\x00" in value or "\n" in value or "\r" in value:
        return f"Invalid {field_name}: disallowed leading '-' or control characters"
    if not pattern.match(value):
        return f"Invalid {field_name}: contains unsupported characters or exceeds length limit"
    return None


def _subprocess_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return kwargs


async def _kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if sys.platform == "win32" and getattr(proc, "pid", None):
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/PID",
                str(proc.pid),
                "/T",
                "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                **_subprocess_kwargs(),
            )
            await asyncio.wait_for(killer.wait(), timeout=5)
        except Exception:
            pass
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except Exception:
        pass


async def _run_async(
    argv: list[str],
    cwd: str | None,
    stdin_text: str | None,
    timeout_s: int,
) -> dict[str, Any]:
    start = time.monotonic()
    timed_out = False
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd,
            stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_subprocess_kwargs(),
        )
        stdin_bytes = stdin_text.encode("utf-8") if stdin_text is not None else None
        try:
            out_b, err_b = await asyncio.wait_for(proc.communicate(stdin_bytes), timeout=timeout_s)
            exit_code = proc.returncode if proc.returncode is not None else -1
            raw_out = (out_b or b"").decode("utf-8", errors="replace")
            raw_err = (err_b or b"").decode("utf-8", errors="replace")
        except asyncio.TimeoutError:
            timed_out = True
            await _kill_process_tree(proc)
            exit_code = -1
            raw_out = ""
            raw_err = f"Process timed out after {timeout_s}s"
    except asyncio.CancelledError:
        if proc is not None:
            await _kill_process_tree(proc)
        raise
    except Exception as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
            "duration_ms": duration_ms,
            "timed_out": False,
            "truncated": False,
        }

    duration_ms = int((time.monotonic() - start) * 1000)
    # Extract the final answer before truncation; intermediate events are not user output.
    if "--input-format" in argv and not timed_out:
        result = {}
        for line in reversed(raw_out.split("\n")):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("event") == "result":
                event_result = event.get("result")
                result = event_result if isinstance(event_result, dict) else {}
                break
        raw_out = str(result.get("response") or "")
        if result.get("status") != "SUCCESS" or not raw_out.strip():
            exit_code = exit_code or 1
            raw_err = raw_err or str(result.get("error") or "Missing Antigravity response")
    stdout, out_trunc = _truncate(raw_out)
    stderr, err_trunc = _truncate(raw_err)
    return {
        "ok": (exit_code == 0 and not timed_out),
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "duration_ms": duration_ms,
        "timed_out": timed_out,
        "truncated": out_trunc or err_trunc,
    }


def _build_agy_argv(
    exe: str,
    mode: str,
    timeout_s: int,
    model: str,
    effort: str,
    conversation_id: str | None = None,
    continue_last: bool = False,
) -> list[str]:
    argv = [
        exe,
        "-p=",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--mode",
        mode,
        "--sandbox",
        "--print-timeout",
        f"{timeout_s}s",
    ]
    if model:
        argv.extend(["--model", model])
    # Models with embedded tier suffixes (display "(Medium)" or canonical "-medium") reject --effort.
    if effort and effort in VALID_EFFORTS and not _has_embedded_effort_tier(model):
        argv.extend(["--effort", effort])
    if conversation_id:
        argv.extend(["--conversation", conversation_id])
    elif continue_last:
        argv.append("--continue")
    return argv


def _compose_prompt(prompt: str, role: str) -> tuple[str | None, str | None]:
    if not role:
        full_prompt = prompt
    else:
        key = role.lower().strip()
        if key in ROLE_PREFIXES:
            directive = ROLE_PREFIXES[key]
        elif _SAFE_ROLE_RE.match(role):
            directive = f"Act in the role of: {role}."
        else:
            return None, "Invalid role: must be a single-line alphanumeric role name"
        full_prompt = f"{directive}\n\n{prompt}"

    if len(full_prompt) > MAX_PROMPT_CHARS:
        return None, f"Prompt exceeds maximum length ({len(full_prompt)} > {MAX_PROMPT_CHARS} chars)"
    return full_prompt, None


def make_handlers(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build async tool handlers bound to plugin config."""
    cfg = config or {}
    configured_exe = str(cfg.get("executable") or "agy")
    default_timeout = _clamp_timeout(cfg.get("default_timeout_seconds"), DEFAULT_TIMEOUT_SECONDS)
    default_model = str(cfg.get("default_model") or "").strip()
    default_effort = str(cfg.get("default_effort") or "").strip()
    allowed_roots = _parse_allowed_roots(cfg.get("allowed_roots"))

    async def agy_run(args: dict[str, Any], **kwargs: Any) -> str:
        try:
            prompt = str(args.get("prompt") or "").strip()
            workdir = str(args.get("workdir") or "").strip()
            mode = str(args.get("mode") or "plan").strip()
            role = str(args.get("role") or "").strip()

            if not prompt:
                return json.dumps({"ok": False, "error": "prompt is required"})
            resolved_workdir, workdir_err = _validate_workdir(workdir, allowed_roots)
            if workdir_err or not resolved_workdir:
                return json.dumps({"ok": False, "error": workdir_err or "Invalid workdir"})
            if mode not in ALLOWED_RUN_MODES:
                return json.dumps({"ok": False, "error": f"Invalid mode {mode!r}; allowed: {sorted(ALLOWED_RUN_MODES)}"})

            exe = resolve_agy_executable(configured_exe)
            if not exe:
                return json.dumps({"ok": False, "error": f"Antigravity CLI executable not found: {configured_exe!r}"})

            timeout_s = _clamp_timeout(args.get("timeout_seconds"), default_timeout)
            model = str(args.get("model") or default_model).strip()
            if model_err := _validate_cli_token(model, "model", _SAFE_MODEL_RE):
                return json.dumps({"ok": False, "error": model_err})

            effort = str(args.get("effort") or default_effort).strip()
            if effort and effort not in VALID_EFFORTS:
                return json.dumps({"ok": False, "error": f"Invalid effort {effort!r}; expected one of {sorted(VALID_EFFORTS)}"})

            conversation_id = str(args.get("conversation_id") or "").strip() or None
            if conversation_id:
                if cid_err := _validate_cli_token(conversation_id, "conversation_id", _SAFE_ID_RE):
                    return json.dumps({"ok": False, "error": cid_err})

            raw_continue = args.get("continue_last", False)
            if not isinstance(raw_continue, bool):
                return json.dumps({"ok": False, "error": "continue_last must be a boolean"})
            if conversation_id and raw_continue:
                return json.dumps({"ok": False, "error": "conversation_id and continue_last are mutually exclusive"})

            full_prompt, prompt_err = _compose_prompt(prompt, role)
            if prompt_err or full_prompt is None:
                return json.dumps({"ok": False, "error": prompt_err or "Invalid prompt"})

            argv = _build_agy_argv(
                exe=exe,
                mode=mode,
                timeout_s=timeout_s,
                model=model,
                effort=effort,
                conversation_id=conversation_id,
                continue_last=raw_continue,
            )
            payload = json.dumps({"event": "user", "message": {"content": full_prompt}}) + "\n"
            res = await _run_async(argv, resolved_workdir, payload, timeout_s + 15)
            res["mode"] = mode
            res["workdir"] = resolved_workdir
            if role:
                res["role"] = role
            return json.dumps(res)
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    async def agy_status(args: dict[str, Any], **kwargs: Any) -> str:
        try:
            exe = resolve_agy_executable(configured_exe)
            if not exe:
                return json.dumps({
                    "ok": False,
                    "executable": None,
                    "error": f"Antigravity CLI executable not found: {configured_exe!r}",
                })

            ver_res, plugins_res, models_res = await asyncio.gather(
                _run_async([exe, "--version"], None, None, 15),
                _run_async([exe, "plugin", "list"], None, None, 15),
                _run_async([exe, "models"], None, None, 15),
            )
            return json.dumps({
                "ok": ver_res["ok"],
                "executable": exe,
                "version": ver_res["stdout"].strip() or ver_res["stderr"].strip(),
                "plugins_ok": plugins_res["ok"],
                "plugins": plugins_res["stdout"].strip() or plugins_res["stderr"].strip(),
                "models_ok": models_res["ok"],
                "models": _parse_agy_models_output(models_res["stdout"]) if models_res["ok"] else [],
            })
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    return {
        "agy_run": agy_run,
        "agy_status": agy_status,
    }
