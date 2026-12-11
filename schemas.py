"""OpenAI-compatible tool JSON schemas for antigravity-bridge."""

VALID_EFFORTS = ["none", "low", "medium", "high", "xhigh", "max"]
ALLOWED_RUN_MODES = ["plan", "accept-edits"]

AGY_RUN_SCHEMA = {
    "name": "agy_run",
    "description": (
        "Run a bounded, sandboxed task using the official Antigravity CLI (agy.exe). "
        "Supports any role (e.g. reviewer, planner, auditor, coder) and explicit "
        "plan (read-only) or accept-edits modes."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": "Task instructions, review target, or question for Antigravity.",
            },
            "workdir": {
                "type": "string",
                "description": "Absolute path to the repository or working directory.",
            },
            "mode": {
                "type": "string",
                "enum": ALLOWED_RUN_MODES,
                "default": "plan",
                "description": "Permission mode: 'plan' (read-only, default) or 'accept-edits'.",
            },
            "role": {
                "type": "string",
                "description": (
                    "Optional role hint (e.g. 'reviewer', 'planner', 'auditor', 'coder'). "
                    "Use 'reviewer' to invoke the Antigravity pr-review skill contract."
                ),
            },
            "model": {
                "type": "string",
                "description": "Optional Antigravity --model ID or display name.",
            },
            "effort": {
                "type": "string",
                "enum": VALID_EFFORTS,
                "description": "Optional reasoning effort level.",
            },
            "timeout_seconds": {
                "type": "integer",
                "minimum": 30,
                "maximum": 1800,
                "description": "Execution timeout in seconds (30..1800, default 300).",
            },
            "conversation_id": {
                "type": "string",
                "description": "Optional --conversation ID to resume (mutually exclusive with continue_last).",
            },
            "continue_last": {
                "type": "boolean",
                "default": False,
                "description": "Pass --continue to resume the most recent conversation.",
            },
        },
        "required": ["prompt", "workdir"],
    },
}

AGY_STATUS_SCHEMA = {
    "name": "agy_status",
    "description": (
        "Check official Antigravity CLI (agy.exe) availability, version, and installed plugins."
    ),
    "parameters": {
        "type": "object",
        "properties": {},
    },
}
