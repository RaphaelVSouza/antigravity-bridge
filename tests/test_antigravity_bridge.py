"""Unit tests and offline register(ctx) smoke test for antigravity-bridge."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _load_plugin_module():
    pkg_name = "antigravity_bridge_testpkg"
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        PLUGIN_DIR / "__init__.py",
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_async_proc(returncode=0, stdout=b"", stderr=b"", communicate_side_effect=None):
    proc = MagicMock()
    proc.pid = 4242
    proc.returncode = returncode
    if communicate_side_effect is not None:
        proc.communicate = AsyncMock(side_effect=communicate_side_effect)
    else:
        proc.communicate = AsyncMock(return_value=(stdout, stderr))
    proc.kill = MagicMock()
    proc.wait = AsyncMock(return_value=returncode)
    return proc


class FakeCtx:
    def __init__(self, config=None):
        self._config = config or {}
        self.tools = {}
        self.skills = {}

    def get_config(self, key, default=None):
        return self._config.get(key, default)

    def register_tool(self, *, name, toolset, schema, handler, is_async=False, check_fn=None, **kwargs):
        self.tools[name] = {
            "toolset": toolset,
            "schema": schema,
            "handler": handler,
            "is_async": is_async,
            "check_fn": check_fn,
        }

    def register_skill(self, *, name, path, description, frontmatter=None):
        self.skills[name] = {
            "path": path,
            "description": description,
            "frontmatter": frontmatter or {},
        }


class AntigravityBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_plugin_module()
        cls.tools_mod = sys.modules["antigravity_bridge_testpkg.tools"]

    def test_register_smoke_and_check_fn(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            exe_path = Path(tmpdir) / "agy.exe"
            exe_path.write_text("", encoding="utf-8")
            ctx = FakeCtx({"executable": str(exe_path)})
            self.mod.register(ctx)
            self.assertEqual(set(ctx.tools.keys()), {"agy_run", "agy_status"})
            for name, info in ctx.tools.items():
                self.assertEqual(info["toolset"], "antigravity-bridge")
                self.assertTrue(info["is_async"], f"{name} must be async")
                self.assertTrue(callable(info["check_fn"]))
                with patch.object(self.tools_mod.sys, "platform", "win32"):
                    self.assertTrue(info["check_fn"]())
            self.assertIn("antigravity-bridge", ctx.skills)
            self.assertTrue(ctx.skills["antigravity-bridge"]["description"])

    def test_frontmatter_eof_without_trailing_newline(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            md = Path(tmpdir) / "SKILL.md"
            md.write_text("---\nname: test-skill\ndescription: hello\n---", encoding="utf-8")
            fm, desc = self.mod._load_skill_frontmatter(md)
            self.assertEqual(fm.get("name"), "test-skill")
            self.assertEqual(desc, "hello")

    def test_clamp_timeout_and_truncate(self):
        self.assertEqual(self.tools_mod._clamp_timeout(1), 30)
        self.assertEqual(self.tools_mod._clamp_timeout(9999), 1800)
        self.assertEqual(self.tools_mod._clamp_timeout("bad", 120), 300)
        self.assertEqual(self.tools_mod._clamp_timeout(None, 120), 120)
        text, trunc = self.tools_mod._truncate("a" * 20, limit=10)
        self.assertTrue(trunc)
        self.assertTrue(text.startswith("a" * 10))
        self.assertEqual(self.tools_mod._truncate("ok", limit=10), ("ok", False))

    def test_resolve_agy_executable_windows_and_posix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cmd_path = Path(tmpdir) / "agy.cmd"
            cmd_path.write_text("@echo off\n", encoding="utf-8")
            with patch.object(self.tools_mod.sys, "platform", "win32"), \
                 patch.dict(os.environ, {"PATH": f".{os.pathsep}{tmpdir}"}, clear=False):
                self.assertIsNone(self.tools_mod.resolve_agy_executable("agy"))
                self.assertIsNone(self.tools_mod.resolve_agy_executable("agy.cmd"))
                self.assertIsNone(self.tools_mod.resolve_agy_executable(r".\agy.exe"))

            exe_path = Path(tmpdir) / "agy.exe"
            exe_path.write_text("", encoding="utf-8")
            with patch.object(self.tools_mod.sys, "platform", "win32"), \
                 patch.dict(os.environ, {"PATH": tmpdir}, clear=False):
                self.assertEqual(self.tools_mod.resolve_agy_executable("agy"), str(exe_path))
                self.assertEqual(self.tools_mod.resolve_agy_executable(f'"{exe_path}"'), str(exe_path))

            posix_bin = Path(tmpdir) / "agy"
            posix_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            with patch.object(self.tools_mod.sys, "platform", "linux"):
                self.assertEqual(self.tools_mod.resolve_agy_executable(str(posix_bin)), str(posix_bin))
                with patch.object(self.tools_mod.shutil, "which", return_value="/usr/local/bin/agy"):
                    self.assertEqual(self.tools_mod.resolve_agy_executable("agy"), "/usr/local/bin/agy")

    def test_agy_run_reviewer_role_and_config_defaults(self):
        ctx = FakeCtx({
            "default_model": "Gemini 3.1 Pro",
            "default_effort": "medium",
            "default_timeout_seconds": 120,
        })
        self.mod.register(ctx)
        handler = ctx.tools["agy_run"]["handler"]

        stream_out = (
            json.dumps({"event": "progress", "message": "thinking"}) + "\n"
            + json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "VERDICT: APPROVE"}}) + "\n"
        ).encode("utf-8")
        fake_proc = _make_async_proc(returncode=0, stdout=stream_out)
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
             patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=fake_proc)) as mock_exec:
            raw = asyncio.run(handler({
                "prompt": "Review HEAD~1",
                "workdir": tmpdir,
                "role": "reviewer",
            }))
            data = json.loads(raw)
            self.assertTrue(data["ok"])
            self.assertEqual(data["stdout"], "VERDICT: APPROVE")
            self.assertEqual(data["mode"], "plan")
            self.assertEqual(data["role"], "reviewer")
            argv = mock_exec.call_args[0]
            self.assertEqual(
                argv[:11],
                (
                    "C:/bin/agy.exe",
                    "-p=",
                    "--input-format",
                    "stream-json",
                    "--output-format",
                    "stream-json",
                    "--mode",
                    "plan",
                    "--sandbox",
                    "--print-timeout",
                    "120s",
                ),
            )
            self.assertIn("Gemini 3.1 Pro", argv)
            self.assertIn("medium", argv)
            stdin_sent = fake_proc.communicate.call_args[0][0].decode("utf-8")
            self.assertTrue(stdin_sent.endswith("\n"))
            payload = json.loads(stdin_sent)
            self.assertEqual(payload["event"], "user")
            self.assertIn("pr-review", payload["message"]["content"])
            self.assertIn("Review HEAD~1", payload["message"]["content"])

    def test_agy_run_validation_guards_and_errors(self):
        with tempfile.TemporaryDirectory() as root_dir, tempfile.TemporaryDirectory() as outside_dir:
            ctx = FakeCtx({"allowed_roots": root_dir})
            self.mod.register(ctx)
            handler = ctx.tools["agy_run"]["handler"]

            # Empty prompt
            res = json.loads(asyncio.run(handler({"prompt": "   ", "workdir": root_dir})))
            self.assertFalse(res["ok"])
            self.assertIn("prompt", res["error"])

            # Over-limit prompt
            res_big = json.loads(asyncio.run(handler({"prompt": "x" * (self.tools_mod.MAX_PROMPT_CHARS + 1), "workdir": root_dir})))
            self.assertFalse(res_big["ok"])
            self.assertIn("maximum length", res_big["error"])

            # Relative / missing / outside allowed_roots workdir
            res_rel = json.loads(asyncio.run(handler({"prompt": "x", "workdir": "relative/dir"})))
            self.assertFalse(res_rel["ok"])
            self.assertIn("absolute", res_rel["error"])

            missing_dir = str(Path(root_dir) / "nope")
            res_missing = json.loads(asyncio.run(handler({"prompt": "x", "workdir": missing_dir})))
            self.assertFalse(res_missing["ok"])
            self.assertIn("does not exist", res_missing["error"])

            res_outside = json.loads(asyncio.run(handler({"prompt": "x", "workdir": outside_dir})))
            self.assertFalse(res_outside["ok"])
            self.assertIn("allowed_roots", res_outside["error"])

            # Invalid mode, effort, role, flag injection, non-bool continue_last, mutual exclusion
            for bad_args, err_sub in [
                ({"prompt": "x", "workdir": root_dir, "mode": "auto"}, "Invalid mode"),
                ({"prompt": "x", "workdir": root_dir, "effort": "ultra"}, "Invalid effort"),
                ({"prompt": "x", "workdir": root_dir, "role": "bad\nrole"}, "Invalid role"),
                ({"prompt": "x", "workdir": root_dir, "model": "--exec=evil"}, "Invalid model"),
                ({"prompt": "x", "workdir": root_dir, "conversation_id": "-rf"}, "Invalid conversation_id"),
                ({"prompt": "x", "workdir": root_dir, "continue_last": "false"}, "boolean"),
                ({"prompt": "x", "workdir": root_dir, "conversation_id": "abc", "continue_last": True}, "mutually exclusive"),
            ]:
                with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"):
                    r = json.loads(asyncio.run(handler(bad_args)))
                self.assertFalse(r["ok"], bad_args)
                self.assertIn(err_sub, r["error"], bad_args)

    def test_agy_run_edits_conversation_nonzero_and_timeout(self):
        ctx = FakeCtx()
        self.mod.register(ctx)
        handler = ctx.tools["agy_run"]["handler"]

        with tempfile.TemporaryDirectory() as tmpdir:
            edit_out = (json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "edited"}}) + "\n").encode("utf-8")
            edit_proc = _make_async_proc(returncode=0, stdout=edit_out)
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=edit_proc)) as mock_exec:
                res_edit = json.loads(asyncio.run(handler({
                    "prompt": "Fix bug",
                    "workdir": tmpdir,
                    "mode": "accept-edits",
                    "role": "coder",
                    "conversation_id": "conv-123",
                })))
                self.assertTrue(res_edit["ok"])
                self.assertEqual(res_edit["stdout"], "edited")
                self.assertEqual(res_edit["mode"], "accept-edits")
                argv = mock_exec.call_args[0]
                self.assertIn("accept-edits", argv)
                self.assertIn("--conversation", argv)
                self.assertIn("conv-123", argv)

            fail_proc = _make_async_proc(returncode=2, stdout=b"", stderr=b"boom")
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=fail_proc)):
                res_fail = json.loads(asyncio.run(handler({"prompt": "Fail", "workdir": tmpdir})))
                self.assertFalse(res_fail["ok"])
                self.assertEqual(res_fail["exit_code"], 2)
                self.assertEqual(res_fail["stderr"], "boom")

            to_proc = _make_async_proc(communicate_side_effect=asyncio.TimeoutError())
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=to_proc)), \
                 patch.object(self.tools_mod, "_kill_process_tree", AsyncMock()) as mock_kill:
                res_to = json.loads(asyncio.run(handler({"prompt": "Slow", "workdir": tmpdir, "timeout_seconds": 30})))
                self.assertFalse(res_to["ok"])
                self.assertTrue(res_to["timed_out"])
                mock_kill.assert_awaited_once()

    def test_agy_run_stream_json_edge_cases(self):
        ctx = FakeCtx()
        self.mod.register(ctx)
        handler = ctx.tools["agy_run"]["handler"]

        with tempfile.TemporaryDirectory() as tmpdir:
            # Last result event wins; non-JSON lines ignored; multiline prompt with literal --mode preserved
            mixed_out = (
                "non-json log line\n"
                + json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "first"}}) + "\n"
                + json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "OK73"}}) + "\n"
            ).encode("utf-8")
            ok_proc = _make_async_proc(returncode=0, stdout=mixed_out)
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=ok_proc)):
                res = json.loads(asyncio.run(handler({
                    "prompt": "line1\n--mode accept-edits\nline3",
                    "workdir": tmpdir,
                })))
                self.assertTrue(res["ok"])
                self.assertEqual(res["stdout"], "OK73")
                payload = json.loads(ok_proc.communicate.call_args[0][0].decode("utf-8"))
                self.assertEqual(payload["message"]["content"], "line1\n--mode accept-edits\nline3")

            # Non-SUCCESS result treated as failure with error detail
            err_out = (json.dumps({"event": "result", "result": {"status": "ERROR", "error": "quota exceeded"}}) + "\n").encode("utf-8")
            err_proc = _make_async_proc(returncode=0, stdout=err_out)
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=err_proc)):
                res_err = json.loads(asyncio.run(handler({"prompt": "hi", "workdir": tmpdir})))
                self.assertFalse(res_err["ok"])
                self.assertEqual(res_err["exit_code"], 1)
                self.assertEqual(res_err["stderr"], "quota exceeded")

            # Empty/whitespace response treated as failure with fallback stderr
            empty_out = (json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "   "}}) + "\n").encode("utf-8")
            empty_proc = _make_async_proc(returncode=0, stdout=empty_out)
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=empty_proc)):
                res_empty = json.loads(asyncio.run(handler({"prompt": "hi", "workdir": tmpdir})))
                self.assertFalse(res_empty["ok"])
                self.assertEqual(res_empty["exit_code"], 1)
                self.assertEqual(res_empty["stderr"], "Missing Antigravity response")

            # Malformed non-dict result field handled cleanly without AttributeError
            bad_shape = (json.dumps({"event": "result", "result": "unexpected"}) + "\n").encode("utf-8")
            bad_proc = _make_async_proc(returncode=0, stdout=bad_shape)
            with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                 patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=bad_proc)):
                res_bad = json.loads(asyncio.run(handler({"prompt": "hi", "workdir": tmpdir})))
                self.assertFalse(res_bad["ok"])
                self.assertEqual(res_bad["exit_code"], 1)
                self.assertEqual(res_bad["stderr"], "Missing Antigravity response")

            # Tier-suffixed models (display or canonical ID) suppress --effort
            for tier_model in ("Gemini 4 Hydrogen (Medium)", "gemini-4-neon-high"):
                tier_proc = _make_async_proc(
                    returncode=0,
                    stdout=(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "ok"}}) + "\n").encode("utf-8"),
                )
                with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
                     patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(return_value=tier_proc)) as mock_exec:
                    res_tier = json.loads(asyncio.run(handler({
                        "prompt": "hi",
                        "workdir": tmpdir,
                        "model": tier_model,
                        "effort": "high",
                    })))
                    self.assertTrue(res_tier["ok"])
                    self.assertNotIn("--effort", mock_exec.call_args[0])

    def test_agy_status_success_and_missing_exe(self):
        ctx = FakeCtx()
        self.mod.register(ctx)
        handler = ctx.tools["agy_status"]["handler"]

        with patch.object(self.tools_mod, "resolve_agy_executable", return_value=None):
            res = json.loads(asyncio.run(handler({})))
            self.assertFalse(res["ok"])
            self.assertIsNone(res["executable"])

        ver_proc = _make_async_proc(returncode=0, stdout=b"1.5.30\n")
        plug_proc = _make_async_proc(returncode=0, stdout=b"pr-reviewer (enabled)\n")
        models_proc = _make_async_proc(
            returncode=0,
            stdout=b"Fetching available models...\ngemini-4-neon-high\tGemini 4 Neon (High)\nclaude-sonnet-5-5-medium\tClaude Sonnet 5.5 (Medium)\n",
        )
        with patch.object(self.tools_mod, "resolve_agy_executable", return_value="C:/bin/agy.exe"), \
             patch.object(self.tools_mod.asyncio, "create_subprocess_exec", AsyncMock(side_effect=[ver_proc, plug_proc, models_proc])):
            res_ok = json.loads(asyncio.run(handler({})))
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["version"], "1.5.30")
            self.assertTrue(res_ok["plugins_ok"])
            self.assertIn("pr-reviewer", res_ok["plugins"])
            self.assertTrue(res_ok["models_ok"])
            self.assertEqual(
                res_ok["models"],
                [
                    {"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High)"},
                    {"id": "claude-sonnet-5-5-medium", "label": "Claude Sonnet 5.5 (Medium)"},
                ],
            )


if __name__ == "__main__":
    unittest.main()
