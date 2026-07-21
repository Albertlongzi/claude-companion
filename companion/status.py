"""Main-session awareness: track the MAIN Claude Code session's transcript.

Transcripts live under ~/.claude/projects/<munged-cwd>/ as JSONL, one file per
session (the exact layout varies by Claude Code version, so we glob recursively
instead of hardcoding it). We pick the most recently modified session file for
the current working directory, excluding the companion's own session(s), and
read it incrementally (only bytes appended since the last read).

The JSONL line format is INTERNAL to Claude Code and changes between versions.
Everything here parses defensively: unknown shapes are skipped, and failures
degrade to "main session status unavailable".

If .companion/progress.log exists in the repo, its tail is used instead — a
main-session Stop/PostToolUse hook can write it as a more robust channel.
"""

import json
import os
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from . import config


def project_transcript_dir(cwd: str) -> Path:
    """~/.claude/projects/ dir name = cwd with non-alphanumerics replaced by '-'."""
    munged = re.sub(r"[^A-Za-z0-9]", "-", cwd)
    return Path(config.CLAUDE_PROJECTS_DIR) / munged


@dataclass
class SessionInfo:
    path: Path
    session_id: str          # filename stem
    first_user_prompt: str   # best-effort "title"


@dataclass
class Tracker:
    cwd: str
    own_session_ids: set[str] = field(default_factory=set)

    # incremental-read state
    path: Path | None = None
    offset: int = 0

    # extracted state
    user_prompts: deque = field(default_factory=lambda: deque(maxlen=config.STATUS_MAX_USER_PROMPTS))
    tool_calls: deque = field(default_factory=lambda: deque(maxlen=config.STATUS_MAX_TOOL_CALLS))
    files_touched: dict = field(default_factory=dict)  # ordered set (path -> None)
    last_assistant_text: str = ""
    last_timestamp: str = ""
    events_seen: int = 0

    # ------------------------------------------------------------------
    # Session discovery
    # ------------------------------------------------------------------
    def discover(self) -> SessionInfo | None:
        """Find the most recently modified main-session transcript, or None."""
        try:
            root = project_transcript_dir(self.cwd)
            if not root.is_dir():
                return None
            candidates = []
            for p in root.rglob("*.jsonl"):
                if p.stem in self.own_session_ids:
                    continue
                try:
                    candidates.append((p.stat().st_mtime, p))
                except OSError:
                    continue
            if not candidates:
                return None
            candidates.sort(reverse=True)
            path = candidates[0][1]
            return SessionInfo(path=path, session_id=path.stem,
                               first_user_prompt=_first_user_prompt(path))
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Incremental refresh
    # ------------------------------------------------------------------
    def refresh(self) -> int:
        """Re-discover + read any new bytes. Returns number of new events parsed."""
        info = self.discover()
        if info is None:
            return 0
        if self.path != info.path:
            # New (or first) session file — start from the beginning.
            self.path = info.path
            self.offset = 0
        new = 0
        try:
            with open(self.path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size < self.offset:      # truncated/rewritten — re-read
                    self.offset = 0
                if size == self.offset:
                    return 0
                f.seek(self.offset)
                data = f.read()
                # Only consume complete lines; keep the offset at the last '\n'.
                last_nl = data.rfind(b"\n")
                if last_nl == -1:
                    return 0
                self.offset += last_nl + 1
                for raw in data[: last_nl + 1].splitlines():
                    if self._ingest_line(raw):
                        new += 1
        except Exception:
            return new
        return new

    def _ingest_line(self, raw: bytes) -> bool:
        try:
            entry = json.loads(raw)
        except Exception:
            return False
        if not isinstance(entry, dict):
            return False
        try:
            self._ingest_entry(entry)
        except Exception:
            return False
        self.events_seen += 1
        return True

    def _ingest_entry(self, entry: dict) -> None:
        etype = entry.get("type")
        ts = entry.get("timestamp")
        if isinstance(ts, str):
            self.last_timestamp = ts

        message = entry.get("message")
        if not isinstance(message, dict):
            return
        content = message.get("content")

        if etype == "user":
            # Real user prompts have string content (or text blocks); tool
            # results also arrive as user entries with tool_result blocks.
            text = _content_text(content, skip_tool_results=True)
            if text and not entry.get("isSidechain"):
                self.user_prompts.append(_trunc(text, config.STATUS_PROMPT_TRUNC))

        elif etype == "assistant":
            if not isinstance(content, list):
                return
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    text = block.get("text")
                    if isinstance(text, str) and text.strip():
                        self.last_assistant_text = _trunc(text.strip(), config.STATUS_TEXT_TRUNC)
                elif btype == "tool_use":
                    name = block.get("name")
                    if not isinstance(name, str):
                        continue
                    tin = block.get("input") if isinstance(block.get("input"), dict) else {}
                    self.tool_calls.append(f"{name}({_tool_arg(name, tin)})")
                    fp = tin.get("file_path") or tin.get("notebook_path")
                    if isinstance(fp, str) and name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                        self.files_touched[fp] = None
                        while len(self.files_touched) > config.STATUS_MAX_FILES:
                            self.files_touched.pop(next(iter(self.files_touched)))

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    def summary(self) -> str:
        """Short MAIN SESSION STATUS text (a few hundred tokens max)."""
        # Preferred channel: plain-text progress log written by a main-session hook.
        log = _progress_log_tail(self.cwd)
        if log is not None:
            return ("MAIN SESSION STATUS (from .companion/progress.log):\n" + log)

        if self.path is None or self.events_seen == 0:
            return "MAIN SESSION STATUS: unavailable (no readable main-session transcript found)."

        lines = [f"MAIN SESSION STATUS (session {self.path.stem[:8]}, last event {self.last_timestamp or 'unknown'}):"]
        if self.user_prompts:
            lines.append("Recent user prompts:")
            lines += [f"  - {p}" for p in self.user_prompts]
        if self.tool_calls:
            lines.append("Recent tool calls: " + "; ".join(self.tool_calls))
        if self.files_touched:
            lines.append("Files touched (Write/Edit): " + ", ".join(self.files_touched))
        if self.last_assistant_text:
            lines.append("Latest assistant text:\n  " + self.last_assistant_text.replace("\n", "\n  "))
        return "\n".join(lines)

    def status_line(self) -> str:
        """One-line description for the startup banner / /status command."""
        if self.path is None:
            return "no main session found"
        title = _first_user_prompt(self.path)
        return f"session {self.path.stem} — \"{_trunc(title, 80)}\""


# ----------------------------------------------------------------------
# Helpers (all defensive)
# ----------------------------------------------------------------------

def _trunc(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _content_text(content, skip_tool_results: bool = False) -> str:
    """Extract plain text from a message content field of unknown shape."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if skip_tool_results and block.get("type") == "tool_result":
                continue
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts).strip()
    return ""


def _tool_arg(name: str, tin: dict) -> str:
    """One short representative argument for a tool call."""
    for key in ("file_path", "pattern", "command", "path", "query", "url", "description"):
        val = tin.get(key)
        if isinstance(val, str) and val:
            return _trunc(val.replace("\n", " "), 60)
    return ""


def _first_user_prompt(path: Path) -> str:
    """Best-effort first real user prompt of a transcript (its 'title')."""
    try:
        with open(path, "rb") as f:
            for _ in range(200):  # don't scan huge files forever
                raw = f.readline()
                if not raw:
                    break
                try:
                    entry = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(entry, dict) or entry.get("type") != "user":
                    continue
                msg = entry.get("message")
                if isinstance(msg, dict):
                    text = _content_text(msg.get("content"), skip_tool_results=True)
                    if text:
                        return text
    except Exception:
        pass
    return "(unknown)"


def _progress_log_tail(cwd: str) -> str | None:
    try:
        path = os.path.join(cwd, config.PROGRESS_LOG)
        if not os.path.isfile(path):
            return None
        with open(path, "r", errors="replace") as f:
            lines = f.readlines()
        return "".join(lines[-config.PROGRESS_LOG_TAIL_LINES:]).strip() or None
    except Exception:
        return None
