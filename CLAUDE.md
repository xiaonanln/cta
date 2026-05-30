# CLAUDE.md — CTA (Claude Telegram Agent)

Self-hosted Telegram bot that uses Claude Code CLI (`claude --print`) as the backend. Runs on Max/Pro subscription — no API tokens, no extra cost.

## Architecture

```
Telegram → agent.py (pyTelegramBotAPI) → subprocess claude --print → response → Telegram
```

Config and sessions in `~/.cta/`.

## Common Commands

```sh
# Run the bot (reads ~/.cta/config.json)
python agent.py

# Run all tests (mocked — no real Claude calls)
python -m unittest test_agent test_cron test_notify
```

## Files

- `agent.py` — Main bot code (Telegram handlers, web UI, message processing).
- `backends/` — Per-chat execution backends (`print`, `stream`, `pty` for Claude; `codex` for the Codex CLI), each behind the `ClaudeBackend.send()` interface.
- `claude_code.py` — PTY wrapper around the `claude` CLI (interactive mode).
- `cron.py` — CLI for managing per-chat cron jobs (calls the local web API).
- `notify.py` — CLI for cross-agent messaging (sends to another chat by label or id).
- `test_agent.py`, `test_cron.py`, `test_notify.py` — Tests (all mocked, no real Claude calls).
- `requirements.txt` — Python dependencies.
- `~/.cta/config.json` — Bot configuration.
- `~/.cta/agents.json` — Per-chat persistence: session_id, cwd, model, last_active, label, backend_mode, engine.
- `~/.cta/memory/<uid>:<chat>.md` — Per-chat agent memory.
- `~/.cta/crons/<uid>:<chat>.json` — Per-chat cron jobs.
- `~/.cta/preamble/<uid>:<chat>.md` — Per-chat custom preamble.
- `~/.cta/global_preamble.md` — Preamble injected into every chat.
- `~/.cta/weightman.db` — SQLite DB for weight-tracking chat (150+ records since 2024-09-04).

## Key Design Decisions

- **`claude --print --dangerously-skip-permissions`** — Full tool access (file read/write, shell commands).
- **Codex engine** — A chat can switch to the Codex CLI with `/codex` (back with `/claude`). Runs `codex exec --json --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check` (full tool access, mirroring the Claude flag). Engine is a separate per-chat axis from `backend_mode`; switching engine resets the session and model override (Claude/Codex use different session-id namespaces and model names). Codex defaults to `gpt-5.5` (override per-chat with `/model`, globally with `codex_model` in config.json; binary via `codex_bin`). Note: `gpt-5.5-codex` is rejected on a ChatGPT-account login, so the default is the plain `gpt-5.5`.
- **Config** — Always `~/.cta/config.json`. No CLI args, no env vars.
- **Per-chat persistence** — `~/.cta/agents.json` holds session_id, cwd, model, last_active, and chat label per `(uid, chat_id)`. Survives restarts.
- **Working directory** — Defaults to `os.getcwd()`. Change with `/cd` command.
- **User whitelist** — `allowed_users` in config.json. Empty = allow all.
- **Concurrency** — Claude calls run in parallel across different chats; per-chat they're serialized via `claude_active_keys`. Anthropic rate limits still apply.
- **Bot initialization** — Lazy (in `create_bot()`) so tests can import without a real token.
- **CTA_UID / CTA_CHAT_ID env vars** — Injected into every Claude subprocess so helper scripts (`cron.py`, `notify.py`) know which chat is calling them.

## Telegram Bot Commands

- `/start` — Hello message
- `/clear` — Clear conversation (reset session)
- `/cd <path>` — Change working directory
- `/pwd` — Show current working directory
- `/model <name>` — Switch Claude model (keeps session)
- `/opus`, `/sonnet` — Shortcuts for switching to Opus / Sonnet (implies the Claude engine)
- `/codex` — Use the Codex CLI for this chat (resets session)
- `/claude` — Use Claude for this chat (resets session)
- `/timeout <seconds>` — Override the per-chat Claude timeout
- `/status` — Show engine, model, cwd, and session info
- `/cancel` — Kill an in-flight Claude call for this chat

## Agent-Specific Data Stores

Some chats maintain their own data beyond the standard memory/preamble files:

**Weight tracking assistant** (`~/.cta/weightman.db`):
```sql
weight_log (date TEXT UNIQUE, weight REAL, diet_score INTEGER, exercise_kcal INTEGER, notes TEXT)
```
- `diet_score`: 1–5 scale (5=clean/high-protein, 3=average, 1=overate/junk)
- `exercise_kcal`: calories burned that day
- Query pattern: `SELECT * FROM weight_log ORDER BY date DESC LIMIT 14`

## Testing

- All tests use `unittest.mock.patch` — zero Claude calls.
- Bot handlers tested with fake bot (`MagicMock`).
- Concurrent user tests use threading barriers.

## Guidelines

- Keep it simple — no database for the bot itself, minimal dependencies. Splitting `agent.py` into focused modules is fine when it makes the code clearer (e.g. backends/, web/).
- Agent-specific data (e.g. weight tracking) may use SQLite under `~/.cta/`; that is per-agent data, not bot infrastructure.
- All changes must pass `python -m unittest test_agent -v`.
- Don't hardcode paths or tokens.
- Always create a PR after completing a task. Commit changes, push to a feature branch, and open a PR against main.
