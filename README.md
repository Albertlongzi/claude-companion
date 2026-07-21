<div align="center">

# 🛰️ Claude Companion

**A read-only sidekick for your Claude Code sessions.**

Chat about your codebase in a second terminal — on a cheaper model — *while your main Claude Code session keeps working.* It can read and search your code, it knows what your main session is doing right now, and it **can never change a single byte.**

<p>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10+-3776AB?logo=python&logoColor=white">
  <img alt="Built on Claude Agent SDK" src="https://img.shields.io/badge/built%20on-Claude%20Agent%20SDK-D97757">
  <img alt="Read-only" src="https://img.shields.io/badge/mode-read--only-brightgreen">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue">
</p>

</div>

---

```text
🛰️ companion — read-only codebase chat
model: claude-sonnet-5   cwd: ~/dev/my-app
tools: Read, Grep, Glob (everything else hard-blocked)
tracking: session 8f3c21ab… — "Refactor the auth module to use JWT rotation"

you> what's the main session working on right now?
The main session is mid-refactor of the auth module. Recent tool calls show it
Edit-ing src/auth/tokens.py and src/auth/middleware.py, and its latest message
says it's adding a rotation window and updating the expiry check. No tests run yet.

you> did the token expiry check change?  which file?
```

## Why

You kick off a big task in Claude Code — a refactor, a migration, an overnight
build — usually on **Opus**. Now you want to *think out loud about the code*:
"where's this defined?", "what did it just change?", "is that the right file?"

You don't want to interrupt the working session. You don't want to burn Opus
tokens on Q&A. And you **really** don't want a second agent editing files behind
the first one's back.

**Claude Companion** is that second window: a cheap **Sonnet** (or Haiku) chat
that reads your repo, watches your main session, and is physically incapable of
writing.

## ✨ Features

- 🔒 **Read-only, guaranteed twice.** `Read`, `Grep`, `Glob` — nothing else.
  Enforced by the SDK toolset *and* a deny-by-default `PreToolUse` hook. Two
  independent layers; both tested live.
- 👀 **Main-session awareness.** Discovers your main Claude Code session's live
  transcript, reads it incrementally, and tells you what it's doing: recent
  prompts, tool calls, files touched, latest message.
- 💸 **Cheap by default.** Runs Claude **Sonnet 5** out of the box; one env var
  switches to Haiku.
- 🔑 **No API key needed.** Uses your existing Claude Code login / plan.
- 🪶 **Tiny.** One small package, one dependency (`claude-agent-sdk`), a plain
  terminal REPL. `python -m companion` and you're chatting.
- 🧠 **Context-lean.** Never dumps whole files — it greps and reads targeted line
  ranges, and caps tool output automatically.

## 🚀 Quick start

> Requires **Python 3.10+** and a logged-in [Claude Code](https://code.claude.com) install.

```bash
git clone https://github.com/Albertlongzi/claude-companion.git
cd claude-companion
python3 -m venv .venv
.venv/bin/pip install -e .
```

Then, from the repo you want to talk about (the same folder your main session runs in):

```bash
cd ~/dev/my-app
/path/to/claude-companion/.venv/bin/companion
```

That's it — start typing questions.

<details>
<summary>💡 Tip: make it a one-word command</summary>

Add an alias so you can just type `companion` from any repo:

```bash
echo 'alias companion="/path/to/claude-companion/.venv/bin/companion"' >> ~/.zshrc
```
</details>

## ⌨️ Commands

| Command    | What it does |
|------------|--------------|
| *(type anything)* | Ask a question about the codebase or the main session |
| `/status`  | Show what the companion is tracking about your main session |
| `/refresh` | Re-read the main session's transcript right now |
| `/clear`   | Reset the conversation context |
| `/help`    | List commands |
| `/exit`    | Quit |

A dim `⟳ status refreshed (N new events)` line flashes whenever the companion
picks up new activity from your main session (it also auto-refreshes before every
question).

## 🔑 Authentication

Companion authenticates through your **existing Claude Code login / plan** (Agent
SDK credit). There is **no API key to set** — if you're logged into Claude Code,
you're done.

> [!WARNING]
> If `ANTHROPIC_API_KEY` is set in your environment, the SDK uses **that key**
> instead and bills you **per token**. Companion prints a warning at startup when
> it detects this. Run `unset ANTHROPIC_API_KEY` to use your plan.

## 🎛️ Choosing the model

Default is **Claude Sonnet 5** (`claude-sonnet-5`). Switch anytime:

```bash
COMPANION_MODEL=claude-haiku-4-5 companion      # per-run
```

…or edit the `MODEL` constant at the top of [`companion/config.py`](companion/config.py).

## 🔒 How the read-only guarantee works

Defense in depth — two independent layers, both verified in testing:

1. **SDK tool configuration.** The agent is created with
   `allowed_tools=["Read", "Grep", "Glob"]` and an explicit `disallowed_tools`
   list (`Write`, `Edit`, `NotebookEdit`, `Bash`, `WebFetch`, …). Disallowed
   tools are **stripped from the toolset entirely** — the model never even sees a
   Write tool. `setting_sources=[]` also stops it inheriting any MCP servers,
   hooks, or permission rules from your Claude Code settings.

2. **A `PreToolUse` hook** ([`companion/guard.py`](companion/guard.py)) — a
   deny-by-default allowlist that inspects **every** tool call before it runs and
   returns `deny` for anything that isn't exactly `Read`, `Grep`, or `Glob`
   (including unknown, future, or MCP tools). Even if layer 1 were misconfigured,
   nothing else can execute.

The same hook keeps context lean by capping `Read` line counts and `Grep` match
counts when the model doesn't set its own limits.

## 👀 How main-session awareness works

Claude Code writes each session as a JSONL transcript under
`~/.claude/projects/<your-repo-path-with-dashes>/`. Companion:

1. globs that directory for `*.jsonl` (layout varies by version, so nothing is
   hardcoded),
2. picks the **most recently modified** session file — excluding its own,
3. reads it **incrementally**, only the bytes appended since last time,
4. distills a short **MAIN SESSION STATUS** summary (last few prompts, recent
   tool calls, files touched, latest assistant text — a few hundred tokens), and
5. prepends that summary to each of your questions.

So you can ask *"what's it working on now?"*, *"did the tests pass?"*, *"which
files has it changed?"* — and get a grounded answer.

> [!NOTE]
> **Version fragility.** The transcript format is internal to Claude Code and
> changes between versions. The parser is fully defensive — unknown shapes are
> skipped and any failure degrades gracefully to `MAIN SESSION STATUS:
> unavailable` — but after a Claude Code update the summary may get thinner until
> the parser is tuned.

### Even more robust: `.companion/progress.log`

If a plain-text file `.companion/progress.log` exists in your repo, companion
uses its tail instead of parsing raw JSONL. Have your main session append one
line per event to it (via a Stop/PostToolUse hook) and you get a stable,
self-controlled status channel that never breaks on a format change. *(The hook
itself isn't part of this project — companion just prefers the file when it's
there.)*

## 🧭 Non-goals

- **No writes. Ever.** Enforced by two layers.
- **No shell / Bash execution** (disabled entirely in v1).
- **No network tools** (`WebFetch` / `WebSearch` disabled).
- **Doesn't touch your main session's config or files.**
- **Your code goes only to the model via the SDK** — nowhere else.

## 🤝 Contributing

Issues and PRs welcome. The whole thing is ~700 lines of readable Python across
`config.py`, `guard.py`, `status.py`, and `repl.py` — easy to fork and bend to
your own workflow.

## 📄 License

[MIT](LICENSE) © Albertlongzi

---

<div align="center">
<sub>Built on the <a href="https://code.claude.com/docs/en/agent-sdk">Claude Agent SDK</a>. Not affiliated with Anthropic.</sub>
</div>
