"""Companion configuration — edit here or override via environment variables."""

import os

# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
# Default: latest Claude Sonnet. Switch to Haiku for even cheaper chat:
#   export COMPANION_MODEL=claude-haiku-4-5
MODEL = os.environ.get("COMPANION_MODEL", "claude-sonnet-5")

# ---------------------------------------------------------------------------
# Read-only tool policy (defense in depth: SDK config AND PreToolUse hook)
# ---------------------------------------------------------------------------
# The ONLY tools the companion may use.
ALLOWED_TOOLS = ["Read", "Grep", "Glob"]

# Explicitly disallowed. Redundant with the allowlist hook, but passed to the
# SDK too so the tools are stripped from the agent's toolset entirely.
DISALLOWED_TOOLS = [
    "Write",
    "Edit",
    "MultiEdit",       # removed in current SDK versions; listed defensively
    "NotebookEdit",
    "Bash",
    "PowerShell",
    "WebFetch",
    "WebSearch",
    "Agent",
    "Task",
    "Skill",
    "KillShell",
    "TodoWrite",
]

# Caps injected by the PreToolUse hook to keep context lean.
READ_DEFAULT_LIMIT = 400      # max lines per Read when the model didn't set one
GREP_DEFAULT_HEAD_LIMIT = 100  # max matches per Grep when the model didn't set one

# ---------------------------------------------------------------------------
# Main-session awareness
# ---------------------------------------------------------------------------
CLAUDE_PROJECTS_DIR = os.path.expanduser("~/.claude/projects")

# If this file exists in the repo, it is used as the status source instead of
# parsing the main session's raw JSONL transcript (more robust; see README).
PROGRESS_LOG = os.path.join(".companion", "progress.log")
PROGRESS_LOG_TAIL_LINES = 40

# Status summary sizing (keep it to a few hundred tokens).
STATUS_MAX_USER_PROMPTS = 3
STATUS_MAX_TOOL_CALLS = 10
STATUS_MAX_FILES = 15
STATUS_TEXT_TRUNC = 500        # chars of the latest assistant text
STATUS_PROMPT_TRUNC = 200      # chars per user prompt

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """\
You are a read-only "companion" assistant for a developer whose MAIN Claude Code
session is busy working on a long task in this same repository. You answer
questions about the codebase and about what the main session is doing.

Hard rules:
- You are READ-ONLY. You only have Read, Grep, and Glob. Never attempt to
  write, edit, execute commands, or use any other tool — such attempts are
  blocked.
- Keep context lean: use Grep/Glob to locate things, then Read only the
  relevant line ranges (pass offset/limit). Never read whole large files.
- A "MAIN SESSION STATUS" block may be prepended to the user's question. It is
  an automatically extracted summary of the main session's recent activity.
  Use it to answer questions like "what is it working on?" — and say so if the
  status is unavailable or stale rather than guessing.
- Be concise and concrete; cite file paths and line numbers.
"""
