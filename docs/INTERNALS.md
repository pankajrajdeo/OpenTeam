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
    usage_before: dict | None = None   # on a resume: usage["cumulative"] of the last turn that had this session_id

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

Every process a turn starts has `CREWROOM_CHILD=crewroom` in its environment, so `crewroom` is the marker to pass to `kill_orphan`. `pid_started` is Unix seconds.

`TurnSpec`, `TurnResult` and `Invalid` are defined in `adapters.py` (also importable from `runner`). `capabilities(h)["read_only"]` is a sentence for people.

Some CLIs count over the whole session (Codex tokens, Claude cost, Antigravity tokens). `usage` is always this turn only, and `usage["cumulative"]` holds the session totals seen. The scheduler stores `usage` as it is and passes the last `cumulative` of the same session back as `usage_before`. Without it, a figure that cannot be derived on a resume is `None`.

Tests replace the binaries through `CREWROOM_CLAUDE_BIN`, `CREWROOM_CODEX_BIN` and `CREWROOM_AGY_BIN`. `tests/fakes/` holds one scriptable fake per harness, controlled by directives in the prompt or by environment variables: answer text, delay, crash, hang, call a seat tool, quota error, lost session. The directives (`[[fake answer=...]]`, `[[fake:codex tool=submit_result {...}]]` and so on) are listed at the top of `tests/fakes/fake.py`.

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

The web page is three files in `web/`, served without sign-in: `/` (index.html), `/app.css` and `/app.js`. `tests/dev_server.py` stands in for the routes above with sample rooms.

## Slack process

`__main__.py` calls `slack.setup()`, `slack.run()` (the launchd job; it idles while Slack is off), `slack.link_status() -> dict`, `slack.on()` and `slack.off()`. What it relies on:

- Its token (scope `slack`) is in `CREWROOM_HOME/slack-token`, mode 0600, written by the daemon when it starts. `CREWROOM_URL` and `CREWROOM_TOKEN` override the address and the token.
- `redact.redact(text) -> str` returns the text unchanged when it holds no secret. A changed text blocks the post.
- `origin_ref` of a Slack room is `CHANNEL:THREAD_TS`. A delivery without one is the first of a shared room: it goes to the linked person as a new message with the room's name, and is settled with that message as `remote_id`, which gives the room its thread.
- `GET /api/deliveries` returns `[delivery]`, the unsettled ones, oldest first. The Slack process settles each as `sent` (with `remote_id` `CHANNEL:TS`) or `failed` (with `error`); one it could not reach Slack for stays unsettled and is tried again.
- The daily budget, grants and allowed projects are decided by the core. A refusal reaches the person as the error's `message` and `next`.
- Slack and the history read after a gap identify a message by its `ts`, not by the event id, which the history does not carry. `request_id` is `slack:CHANNEL:TS`, so a message runs once whichever way it arrives, also after a restart.
- Progress is read by polling `GET /api/rooms/ID` (and its `children`) while a run is active, so the process needs no event stream.

## Core, as used by the command line and the front doors

`config.load()` returns the whole config with defaults (read again on every call); `config.home()`, `config.path()`, `config.url()`, `config.write_private(path, text)`. `CREWROOM_PORT` overrides the port.

`server.main()` runs the daemon in the foreground (SIGTERM is a clean stop). `bridge.main()` is `crewroom stdio`. Token files in `CREWROOM_HOME`, mode 0600, written by the daemon when missing: `token` (owner) and `slack-token`.

Local commands open the same database with `core.open_core()` and need no running daemon:

```python
c = core.open_core()
c.login_code() -> str                                    # one-time, ten minutes: http://127.0.0.1:PORT/#code=CODE
c.grant(project, door, write=True, hours=8) -> dict      # door: "slack" | "web"
c.revoke(project, door) -> int
c.grants() -> [{project, door, write, expires}]
c.prune(days) -> int                                     # rooms idle for that long, never an active one
c.delete_room(room_id) -> None
c.rooms(core.OWNER, limit=50)                            # any read operation takes a principal first
```

Everything that starts or stops work goes to the daemon over HTTP, not through `open_core()`.

An event, in `/api/events` and in the database: `{id, room, run, type, data, at}`; the stream sets `event:` to the type and `data:` to the whole object. Times are Unix seconds. A message of kind `notice` or `refused` is sent with type `notice`, every other one with type `message`. `after=0` replays everything kept; without `after` the stream starts at now.

A write from the web page or Slack needs a grant for that project and door. `say` while a run is active adds the message to that run instead of refusing. Errors use 400 invalid, 401 no token, 403 not allowed, 404 not found, 409 wrong state, 429 a limit.

When a delivery of a room with `origin_ref` `slack` is settled as `sent`, its `remote_id` becomes the room's `origin_ref`, so replies in that thread find the room.

A lead also has `ask_user` and `submit_result`. A question asked in a child room is copied to its lead's room, and an answer in either place closes both.

## To finish during integration (remove this section when done)

DESIGN.md section 10 gained "Who does what" and "Pick up work from elsewhere" after the parts were started. Required, and small:

1. **Sharing.** A `shared` flag on rooms, set with `share: true` in `start_team` and `team_say` (owner scope only) and by `core.share_room(principal, room, on)`; command `crewroom share ROOM [--off]`. Shared rooms are visible to the `slack` scope and create deliveries for results, questions and failures. Unshared rooms from other doors stay invisible to it.
2. **Thread of a shared room.** Its first delivery has no `origin_ref`. The Slack process creates a thread and settles the delivery with `remote_id`; the core stores it as the room's Slack thread, so that later deliveries and `GET /api/rooms?origin_ref=` find it. The room keeps its original origin.
3. **Policy.** A run asked for through the `slack` scope in a shared room follows the Slack policy (read-only without a grant), whatever the room was started with. If the room's folder is not a configured project, refuse and say how to add it.
4. **Slack display.** The progress message names the project and each seat (harness, model, state), child rooms included. A `rooms` command lists recent and waiting rooms that the scope may see.
5. **Lead instructions.** Pass a request aimed at one member on with `team_say(to=...)`. A reply says who found what and where they disagreed.

Tests: 1, 2 and 3 in the core; a shared room continued from the fake Slack client.
