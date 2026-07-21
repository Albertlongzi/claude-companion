"""PreToolUse hook: hard read-only guarantee.

This is the second layer of defense (the first is allowed_tools/disallowed_tools
in the SDK options). Deny-by-default: any tool not on the allowlist is blocked,
including unknown/future tools and MCP tools.
"""

from typing import Any

from . import config


def _decision(decision: str, reason: str, updated_input: dict | None = None) -> dict:
    out: dict[str, Any] = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    if updated_input is not None:
        out["hookSpecificOutput"]["updatedInput"] = updated_input
    return out


async def readonly_guard(input_data: dict, tool_use_id: str | None, context: Any) -> dict:
    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input") or {}

    if tool_name not in config.ALLOWED_TOOLS:
        return _decision(
            "deny",
            f"Companion is read-only: tool '{tool_name}' is not on the "
            f"allowlist {config.ALLOWED_TOOLS}.",
        )

    # Cap result sizes to keep the companion's context lean, without
    # overriding an explicit choice by the model.
    if tool_name == "Read" and isinstance(tool_input, dict) and "limit" not in tool_input:
        capped = dict(tool_input)
        capped["limit"] = config.READ_DEFAULT_LIMIT
        return _decision("allow", "Read allowed (default line limit injected).", capped)

    if tool_name == "Grep" and isinstance(tool_input, dict) and "head_limit" not in tool_input:
        capped = dict(tool_input)
        capped["head_limit"] = config.GREP_DEFAULT_HEAD_LIMIT
        return _decision("allow", "Grep allowed (default head_limit injected).", capped)

    return _decision("allow", "Read-only tool allowed.")
