"""antigravity-bridge Hermes plugin: general-purpose official agy.exe bridge."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .schemas import AGY_RUN_SCHEMA, AGY_STATUS_SCHEMA
from .tools import make_handlers, resolve_agy_executable

logger = logging.getLogger(__name__)


def _load_skill_frontmatter(skill_md: Path) -> tuple[dict[str, Any], str]:
    raw = skill_md.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not raw.startswith("---\n"):
        return {}, ""
    end = raw.find("\n---\n", 4)
    if end == -1 and raw.endswith("\n---"):
        end = len(raw) - 4
    if end == -1:
        return {}, ""
    fm_block = raw[4:end]
    import yaml

    parsed = yaml.safe_load(fm_block) or {}
    if not isinstance(parsed, dict):
        parsed = {}
    return parsed, str(parsed.get("description") or "")


def _read_config(ctx: Any) -> dict[str, Any]:
    get_cfg = getattr(ctx, "get_config", None)
    if not callable(get_cfg):
        return {}
    return {
        "executable": get_cfg("executable", "agy"),
        "default_timeout_seconds": get_cfg("default_timeout_seconds", 300),
        "default_model": get_cfg("default_model", ""),
        "default_effort": get_cfg("default_effort", ""),
        "allowed_roots": get_cfg("allowed_roots", ""),
    }


def register(ctx: Any) -> None:
    """Register agy_run, agy_status tools and the bundled antigravity-bridge skill."""
    config = _read_config(ctx)
    configured_exe = str(config.get("executable") or "agy")
    handlers = make_handlers(config)

    def _check_agy() -> bool:
        return resolve_agy_executable(configured_exe) is not None

    ctx.register_tool(
        name="agy_run",
        toolset="antigravity-bridge",
        schema=AGY_RUN_SCHEMA,
        handler=handlers["agy_run"],
        is_async=True,
        check_fn=_check_agy,
    )
    ctx.register_tool(
        name="agy_status",
        toolset="antigravity-bridge",
        schema=AGY_STATUS_SCHEMA,
        handler=handlers["agy_status"],
        is_async=True,
        check_fn=_check_agy,
    )

    skill_dir = Path(__file__).resolve().parent / "skills" / "antigravity-bridge"
    skill_md = skill_dir / "SKILL.md"
    if skill_md.is_file():
        try:
            frontmatter, description = _load_skill_frontmatter(skill_md)
            ctx.register_skill(
                name=str(frontmatter.get("name") or "antigravity-bridge"),
                path=str(skill_dir),
                description=description,
                frontmatter=frontmatter,
            )
        except Exception as exc:
            logger.warning("antigravity-bridge: failed to register bundled skill: %s", exc)
