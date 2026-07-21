"""Interactive multi-turn REPL on top of ClaudeSDKClient."""

import asyncio
import os
import sys

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    ResultMessage,
    SystemMessage,
    TextBlock,
)

from . import config
from .guard import readonly_guard
from .status import Tracker

DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"

HELP = """commands:
  /exit     quit
  /clear    reset conversation context
  /refresh  re-read main-session status now
  /status   show what the companion is tracking
  /help     this help"""


def _options(cwd: str) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=config.MODEL,
        cwd=cwd,
        system_prompt=config.SYSTEM_PROMPT,
        allowed_tools=list(config.ALLOWED_TOOLS),
        disallowed_tools=list(config.DISALLOWED_TOOLS),
        permission_mode="default",
        # Don't load user/project settings: no inherited MCP servers, hooks,
        # or permission rules — the companion's toolset stays exactly as above.
        setting_sources=[],
        hooks={
            # No matcher: the guard sees EVERY tool call (deny-by-default).
            "PreToolUse": [HookMatcher(hooks=[readonly_guard])],
        },
    )


class Repl:
    def __init__(self) -> None:
        self.cwd = os.getcwd()
        self.tracker = Tracker(cwd=self.cwd)
        self.client: ClaudeSDKClient | None = None

    # ------------------------------------------------------------------
    async def run(self) -> None:
        self._banner()
        self.tracker.refresh()
        print(f"{DIM}tracking: {self.tracker.status_line()}{RESET}\n")

        self.client = ClaudeSDKClient(options=_options(self.cwd))
        await self.client.connect()
        try:
            while True:
                try:
                    line = await asyncio.to_thread(input, f"{BOLD}you>{RESET} ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                line = line.strip()
                if not line:
                    continue
                if line in ("/exit", "/quit", "/q"):
                    break
                if line == "/help":
                    print(HELP)
                    continue
                if line == "/clear":
                    await self._reset_client()
                    print(f"{DIM}⟳ context cleared{RESET}")
                    continue
                if line == "/refresh":
                    n = self.tracker.refresh()
                    print(f"{DIM}⟳ status refreshed ({n} new events){RESET}")
                    continue
                if line == "/status":
                    print(self.tracker.summary())
                    continue
                if line.startswith("/"):
                    print(f"unknown command {line!r} — try /help")
                    continue
                await self._ask(line)
        finally:
            if self.client is not None:
                await self.client.disconnect()

    # ------------------------------------------------------------------
    async def _reset_client(self) -> None:
        if self.client is not None:
            await self.client.disconnect()
        self.client = ClaudeSDKClient(options=_options(self.cwd))
        await self.client.connect()

    async def _ask(self, question: str) -> None:
        assert self.client is not None
        n = self.tracker.refresh()
        if n:
            print(f"{DIM}⟳ status refreshed ({n} new events){RESET}")
        # Inject the status summary before the question so the companion is
        # always aware of the main session. Cheap (a few hundred tokens).
        prompt = f"{self.tracker.summary()}\n\n---\n\n{question}"

        try:
            await self.client.query(prompt)
            async for message in self.client.receive_response():
                self._render(message)
        except Exception as e:
            print(f"\n{BOLD}error:{RESET} {e}")
            print(f"{DIM}(try /clear to reset the session){RESET}")

    # ------------------------------------------------------------------
    def _render(self, message) -> None:
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text)
                elif hasattr(block, "name"):  # ToolUseBlock
                    arg = ""
                    tin = getattr(block, "input", None)
                    if isinstance(tin, dict):
                        for key in ("file_path", "pattern", "path", "query"):
                            if isinstance(tin.get(key), str):
                                arg = f" {tin[key]}"
                                break
                    print(f"{DIM}  [{block.name}{arg}]{RESET}")
        elif isinstance(message, SystemMessage):
            # Capture our own session id so the tracker never follows ourselves.
            if getattr(message, "subtype", None) == "init":
                data = getattr(message, "data", None)
                if isinstance(data, dict) and isinstance(data.get("session_id"), str):
                    self.tracker.own_session_ids.add(data["session_id"])
        elif isinstance(message, ResultMessage):
            cost = getattr(message, "total_cost_usd", None)
            if isinstance(cost, (int, float)):
                print(f"{DIM}  (${cost:.4f}){RESET}")
            sid = getattr(message, "session_id", None)
            if isinstance(sid, str):
                self.tracker.own_session_ids.add(sid)
            print()

    # ------------------------------------------------------------------
    def _banner(self) -> None:
        print(f"{BOLD}companion{RESET} — read-only codebase chat")
        print(f"{DIM}model: {config.MODEL}   cwd: {self.cwd}")
        print(f"tools: {', '.join(config.ALLOWED_TOOLS)} (everything else hard-blocked)")
        print(f"type /help for commands{RESET}")


def main() -> None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print(f"{DIM}note: ANTHROPIC_API_KEY is set — the SDK will bill this key "
              f"per-token instead of using your Claude Code plan.{RESET}")
    try:
        asyncio.run(Repl().run())
    except KeyboardInterrupt:
        pass
    sys.exit(0)
