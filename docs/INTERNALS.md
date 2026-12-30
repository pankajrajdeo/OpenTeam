# Internals: module map and interfaces

Read [DESIGN.md](DESIGN.md) first. This file fixes the interfaces between modules so that they can change independently.

| Module | Owns |
|---|---|
| `db.py` | Schema, migrations by `user_version`, short transactions, one writer lock |
| `core.py` | Every operation and every policy decision. The only module that writes to the database |
| `scheduler.py` | Claims queued turns, calls `runner.run_turn`, recovers after a crash, decides the next round, wakes the lead |
| `prompts.py`, `instructions/` | Turn prompts, seat and lead instructions, MCP server instructions |
| `adapters.py` | One class per harness: argv, stdin, env, output parsing, model list |
| `runner.py` | Process groups, streaming, timeout, cancel, orphan cleanup |
| `redact.py` | Secret patterns, used before storage and before anything is posted out |
| `server.py` | HTTP: `/mcp`, `/api/*`, `/health`, static page. Thin |
| `mcp.py` | Tool definitions and JSON-RPC, over `core` |
| `bridge.py` | `crewroom stdio` |
| `slack.py` | The Slack process. An HTTP client of `/api/*` only |
| `install.py`, `__main__.py` | launchd, client registration, doctor, command line |
| `config.py` | `config.toml`, defaults, paths |

## Adapters and runner

```python
@dataclass
class TurnSpec:
    harness: str                 # "claude" | "codex" | "antigravity"
    prompt: str                  # stdin only, never argv
    cwd: str
    model: str | None = None
    effort: str | None = None
    write: bool = False
    web: bool = False            # web access for the seat
    account: str | None = None   # key of [accounts.<harness>] in the config
    session_id: str | None = None
    token: str = ""              # seat or lead token
    mcp_url: str = ""            # http://127.0.0.1:PORT/mcp
    timeout_s: float = 900

@dataclass
class TurnResult:
    status: str                  # done | failed | timeout | cancelled | session_lost | quota | auth
    text: str = ""
    session_id: str | None = None
    model_used: str | None = None
    usage: dict = field(default_factory=dict)   # this turn only: input, cached, output, cost_usd or None
    error: str | None = None
    denied: list[str] = field(default_factory=list)
    mcp_connected: bool | None = None

runner.run_turn(spec, *, on_start=(pid, pid_started), on_session=(session_id), cancel=threading.Event) -> TurnResult
runner.kill_orphan(pid, pid_started, marker) -> bool
adapters.available() -> {harness: {"path", "version", "ok", "reason"}}
adapters.list_models(harness, refresh=False) -> [{"id", "name", "efforts": [...], "default_effort", "source", "age_s"}]
adapters.validate(harness, model, effort) -> None, or raises Invalid(code, message, allowed)
adapters.capabilities(harness) -> {"read_only": "...", "shell_when_read_only": bool, "seat_tools": bool}
```

Tests replace the binaries through `CREWROOM_CLAUDE_BIN`, `CREWROOM_CODEX_BIN` and `CREWROOM_AGY_BIN`. `tests/fakes/` holds one scriptable fake per harness, controlled by directives in the prompt or by environment variables: answer text, delay, crash, hang, call a seat tool, quota error, lost session.

## HTTP API for the web page and Slack

Bearer token, or the `crewroom` cookie set by `POST /api/session`. JSON in and out. Errors are `{"error": {"code", "message", "allowed"?, "next"?}}` with a matching status. Every POST takes a `request_id`; repeating one returns the first result.

| Route | Purpose |
|---|---|
| `POST /api/session` `{code}` | Exchange the one-time code from `crewroom open` for a cookie |
| `GET /api/state` | `{version, me: {scope}, projects: [{name}], harnesses, limits, usage_today}` |
| `GET /api/rooms?limit=` | `[{id, name, origin, project, state, ask, seats: [name], parent_room, updated_at}]` |
| `GET /api/rooms/ID` | `{room, seats, runs, turns, messages, children, last_event}` |
| `POST /api/tasks` `{text, project?, origin_ref?, request_id}` | Start a lead conversation. Returns `{room, run}` |
| `POST /api/rooms/ID/say` `{text, to?, request_id}` | Continue, or answer an open question |
| `POST /api/rooms/ID/cancel` `{request_id}` | Stop the active run |
| `GET /api/rooms?origin_ref=` | Find the room of a Slack thread |
| `GET /api/events?after=&room=` | Server-sent events; `id:` is the event id, `Last-Event-ID` resumes, a comment line every 15 s |
| `GET /api/deliveries`, `POST /api/deliveries/ID` `{state, remote_id?, error?}` | The Slack process takes and settles its outgoing posts |
| `GET /api/models` | Model catalogue |

Event types: `message`, `turn`, `run`, `room`, `notice`. `data` for a message is the message row; for a turn `{turn, seat, state, model, usage, error}`; for a run `{run, state, summary?, question?}`.

A message row: `{seq, room, run, turn, sender, recipients, kind, reply_to, text, summary?, at}`.
A delivery: `{id, room, run, origin_ref, kind: "ack"|"question"|"result"|"failure", text, state}`.

The `slack` scope sees only rooms with origin `slack` and rooms set to report there.
