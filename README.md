# companion

A standalone, **read-only** chat CLI built on the [Claude Agent SDK (Python)](https://code.claude.com/docs/en/agent-sdk).

While your **main** Claude Code session grinds through a long task (e.g. on Opus),
open a second terminal and chat continuously about the same codebase on a cheaper
model (Sonnet by default). The companion can **never modify anything**, and it is
**aware of what your main session is currently doing**.

```
companion — read-only codebase chat
model: claude-sonnet-5   cwd: /path/to/your/repo
tools: Read, Grep, Glob (everything else hard-blocked)
tracking: session 8f3c21ab… — "Refactor the auth module to …"

you> what is the main session working on right now?
```

## Install

Requires Python 3.10+ and a logged-in Claude Code installation.

```sh
git clone <this repo> && cd chat_subagent
python3 -m venv .venv && .venv/bin/pip install -e .
```

The only dependency is `claude-agent-sdk` (which drives your installed Claude Code
under the hood).

## Run

From the root of the repo you want to chat about (the same directory your main
Claude Code session runs in):

```sh
cd /path/to/your/repo
/path/to/chat_subagent/.venv/bin/companion
# or: /path/to/chat_subagent/.venv/bin/python -m companion
```

Commands inside the REPL:

| command    | effect |
|------------|--------|
| `/exit`    | quit |
| `/clear`   | reset conversation context (new SDK session) |
| `/refresh` | re-read main-session status now |
| `/status`  | print the current MAIN SESSION STATUS summary |
| `/help`    | list commands |

A dim `⟳ status refreshed (N new events)` line appears whenever the tracker picks
up new main-session activity (it also auto-refreshes before each question).

## Auth

The companion authenticates through your **existing Claude Code login / plan**
(Agent SDK credit). No `ANTHROPIC_API_KEY` is required or read by this project.

> ⚠️ If `ANTHROPIC_API_KEY` **is** set in your environment, the SDK will use that
> key instead and bill per-token to that key. The companion prints a warning at
> startup when it detects this; `unset ANTHROPIC_API_KEY` to use your plan.

## Switching the model

Default model is Claude Sonnet (`claude-sonnet-5`). Two ways to change it:

```sh
COMPANION_MODEL=claude-haiku-4-5 companion     # per-run, via env var
```

or edit the `MODEL` constant at the top of [`companion/config.py`](companion/config.py).

## How the read-only guarantee works (defense in depth)

Two independent layers, both verified in testing:

1. **SDK tool configuration** — `ClaudeAgentOptions(allowed_tools=["Read", "Grep",
   "Glob"], disallowed_tools=[Write, Edit, NotebookEdit, Bash, WebFetch, …])`.
   Disallowed tools are stripped from the agent's toolset entirely — the model
   cannot even see a Write tool, let alone call it. `setting_sources=[]` also
   prevents inheriting any MCP servers, hooks, or permission rules from your
   user/project Claude Code settings.
2. **PreToolUse hook** ([`companion/guard.py`](companion/guard.py)) — a
   deny-by-default allowlist that inspects **every** tool call before it runs and
   returns `permissionDecision: "deny"` for anything that is not exactly `Read`,
   `Grep`, or `Glob` (including unknown/future tools and MCP tools). Even if
   layer 1 were misconfigured, no non-read tool can execute.

The same hook also keeps context lean by injecting a default `limit` into `Read`
calls and a `head_limit` into `Grep` calls when the model didn't set one.

## How main-session awareness works

Claude Code writes session transcripts as JSONL under
`~/.claude/projects/<cwd-with-non-alphanumerics-replaced-by-dashes>/`. The
companion:

1. globs that directory recursively for `*.jsonl` (the exact layout varies by
   Claude Code version, so nothing is hardcoded),
2. picks the **most recently modified** session file, excluding the companion's
   own SDK session(s),
3. reads it **incrementally** — only bytes appended since the last read,
4. distills a short **MAIN SESSION STATUS** summary (last few user prompts,
   recent tool calls, files touched by Write/Edit, latest assistant text —
   a few hundred tokens max), and
5. prepends that summary to each of your questions.

So you can ask things like *"what's it working on now?"*, *"did the tests pass?"*,
*"which files has it changed?"*.

### ⚠️ Version-fragility caveat

The transcript JSONL format is **internal to Claude Code and changes between
versions**. The parser is fully defensive — unknown fields and shapes are
skipped, and any failure degrades to
`MAIN SESSION STATUS: unavailable` instead of crashing — but after a Claude Code
update the extracted summary may become thinner until the parser is adjusted.

### More robust alternative: `.companion/progress.log`

If a plain-text file `.companion/progress.log` exists in the repo, the companion
uses its tail (last 40 lines) as the status source **instead of** parsing raw
JSONL. You can have your main session maintain it with a Stop/PostToolUse hook
that appends one line per event — a stable, self-controlled channel that doesn't
depend on the internal transcript format. (The hook itself is not part of this
project; the companion just prefers the file when present.)

## Non-goals / guarantees

- No writes, ever — enforced by two independent layers.
- No shell/Bash execution (disabled entirely in v1).
- No network tools (WebFetch/WebSearch disabled).
- Does not modify your main session's config or files.
- Your code goes only to the model via the SDK — nowhere else.
