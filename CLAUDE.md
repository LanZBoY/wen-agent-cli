# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-user interactive chatbot with a full-screen terminal UI (prompt_toolkit) that streams replies token-by-token from OpenRouter. Async throughout (asyncio + httpx). Requires Python >= 3.14.3. Comments and user-facing strings are in Traditional Chinese.

## Commands

```bash
uv sync                          # install deps into .venv
uv run python main.py            # run the chatbot TUI
uv run python main.py --debug    # + DEBUG logging to debug.log
uv run python main.py --debug foo.log   # custom log path
```

`--debug` calls `config.enable_debug()`, which raises the root level to DEBUG and adds a `FileHandler` (pinning `httpcore` to WARNING to avoid TCP-level spam). Since the full-screen TUI suppresses stderr, the log file is the only place to observe behavior while running — `tail -f debug.log` in another pane.

There is no test suite, linter, or build step configured.

### Environment (.env, loaded via python-dotenv)

- `OPENROUTER_API_TOKEN` — required; defaults to the string `"unknown"`, which triggers an in-app warning and failing requests.
- `OPENROUTER_MODEL` — default model id (falls back to `poolside/laguna-xs-2.1:free`).
- `LOG_LEVEL` — default `INFO`; set `DEBUG` for verbose logs.
- `LOG_FILE` — path to write logs to (e.g. `debug.log`). See logging note below.

### In-app slash commands

`/models` (list free models), `/model <編號或id>` (switch), `/clear` (reset history), `/help`, `/exit` / `/quit`.

## Architecture

Package `wen_agent/` plus a thin root `main.py` entrypoint. Dependency direction: `main.py` → `wen_agent.ui` / `wen_agent.worker` → `wen_agent.{client, protocol, config}`. The UI and worker never import each other — they communicate only through the queue protocol.

```text
main.py                  # entrypoint: main(), logging handler swap, task wiring
wen_agent/
  config.py              # .env + logging init (import side effects), endpoints, MODEL, Message alias
  client.py              # OpenRouter I/O: stream_reply(), list_free_models()
  protocol.py            # queue signals shared by UI ↔ worker (Clear/ListModels/SetModel, QueueItem)
  worker.py              # background worker() + _resolve_model() + prefetch_models(), owns conversation state
  ui/
    app.py               # build_app() → (app, emit); BANNER/HELP; handle_line pushes to queue
    completer.py         # SlashCompleter + COMMANDS (slash-command / model-id autocomplete)
    lexer.py             # ChatLexer (colors bot>/you> line prefixes)
```

- **config.py** — loads `.env`, initializes root logging via `basicConfig` (this is where all logging is configured — importing config has side effects), defines endpoints, `MODEL`, and the `Message = dict[str, str]` type alias. `main.py` imports it first so init happens before anything logs.
- **client.py** — pure OpenRouter I/O, no printing. `stream_reply()` is an async generator yielding text deltas; it parses SSE `data:` lines and raises `RuntimeError` on HTTP >= 400 *and* on inline error objects that OpenRouter sometimes returns inside a 200 stream. `list_free_models()` is cached via `alru_cache` (300s TTL, in-flight dedup) — call with `force_refresh=True` to bust it.
- **protocol.py** — the UI↔worker contract. Queue items are `QueueItem = str | Clear | ListModels | SetModel`; plain strings are user messages, the sentinel classes are control signals. Both `ui/app.py` and `worker.py` import from here to avoid a circular dependency.
- **worker.py** — the single background `worker()` task that owns all conversation state, plus `prefetch_models()` (startup background fetch to warm autocomplete).
- **ui/** — full-screen prompt_toolkit layout. `build_app()` returns `(app, emit)`; autocomplete lives in `completer.py`.

### The producer/worker/queue model (the core design)

The UI thread never talks to the network. `main()` creates one `asyncio.Queue`; the UI's `handle_line` (in `ui/app.py`) pushes items onto it and `worker()` (in `worker.py`) consumes them. This is what lets the user keep typing while the AI is responding.

- Queue items are the `protocol.QueueItem` union — plain strings are user messages, the sentinel classes (`Clear`/`ListModels`/`SetModel`) are control signals for slash commands.
- `worker()` owns `messages` (the conversation history, including the system prompt) and `current_model`. The `free_models` list is shared with the UI (same list object, mutated in place via `[:]`) so autocomplete sees fresh data; nothing else mutates worker state.
- **Batching:** when the worker wakes, it drains the queue with `get_nowait()` and joins all pending user messages into one request (with `\n`). Messages typed during a streaming response queue up and are sent together on the next turn.
- **`emit(text)`** is the one channel from worker → UI: it appends to the read-only output `TextArea` (via `bypass_readonly`) and calls `app.invalidate()` to redraw. Background tasks call it safely.

### Error-handling invariants (don't break these)

- The worker must never let an exception escape its loop — that would kill the task and silently freeze the chat. Each turn is wrapped: a per-stream `try` (pops the failed user message and continues) inside an outer catch-all. Preserve this structure when editing `worker()`.
- **Never use `timeout=None`** for requests — a stalled model would hang forever without raising. Use the module-level `REQUEST_TIMEOUT` (read=90s to tolerate slow free models).

### Full-screen logging conflict (subtle)

The full-screen TUI owns the terminal, so any `StreamHandler` writing to stderr corrupts the display. During `app.run_async()`, `main()` removes console handlers and adds a `NullHandler` (without it, Python's `lastResort` handler would dump tracebacks to stderr and wreck the screen); `FileHandler` is kept so `LOG_FILE` still captures everything. Handlers are restored in `finally`. To watch logs while running, set `LOG_FILE` and `tail -f` it in another pane.
