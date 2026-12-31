# Internals: module map and interfaces

Read [DESIGN.md](DESIGN.md) first. This file fixes the interfaces between modules so that they can change independently.

| Module | Owns |
|---|---|
| `engine/db.py` | Schema, migrations by `user_version`, short transactions, one writer lock |
| `engine/core.py` | The one door. Who may see and do what, answering a request once (`_once`), and writing rows. It makes the objects below and gives them itself; only they and the core write to the database. `DOORS` lists the operations that are called on the core itself, such as `core.say` |
| `engine/work.py` | `core.work`: starting a room or a task, going on with a room, waking it, stopping it |
| `engine/runs.py` | `core.runs`: a run begins, takes its next step after each turn, and ends |
| `engine/turns.py` | `core.turns`: who is next, what a turn is told (`prepare`), what becomes of its answer, recovery |
| `engine/lasting.py` | `core.lasting`: for how many hours work goes on without the person, and a turn that was cut off, met a used-up limit or failed for another reason that passes |
| `engine/outcome.py` | What a piece of work made, changed and checked, from the record (see Shared work) |
| `engine/yours.py` | `core.yours`: what waits for the person and its number, what was looked at, and "Stop everything" |
| `engine/awake.py` | Keeps the Mac awake while somebody works |
| `engine/questions.py` | `core.questions`: what a member asks the person, and the answer |
| `engine/seat_tools.py` | `core.seat_tools`: what a member can do from inside its turn |
| `engine/conversations.py` | `core.conversations`: the lead's room and its other rooms as one conversation; its access, web, name and deletion |
| `engine/reading.py` | `core.reading`: rooms, results, transcript, state for the page, and waiting for news |
| `engine/posts.py` | `core.posts`: which chat app shows a room, and the posts that wait for it |
| `engine/sessions.py` | `core.sessions`: the tokens of the doors and of the page |
| `crew/members.py` | `core.crew`: named members, which agents may be used, who leads, and the check of seats (`_roster`) |
| `crew/saved_teams.py` | Groups (saved teams): the list, who may be in them, the ways of working and the questions to the person (see Groups). `channels/teams.py` is Microsoft Teams |
| `crew/comparing.py` | Where two members who check each other agree and where they differ (see Groups) |
| `crew/tasks.py` | Shared work: the team of a project, its lead, and the list of tasks (see Shared work) |
| `crew/handout.py` | The part of `Tasks` that starts tasks, reminds, and wakes the lead |
| `crew/joining.py` | The part of `Tasks` that joins finished work, and `bring` and `settle` between the team's copy and the project |
| `crew/memory.py` | What the team remembers, with `notes.py` (its longer notes) and `gate.py` (what waits for a yes) |
| `crew/proposals.py` | Routines and skills that a member proposes, until the person says yes or no |
| `crew/standing.py` | Commands that the person allowed every time for one routine |
| `crew/terminal.py`, `crew/used.py`, `crew/progress.py` | A task that the person's own terminal session does; what the work used; the one line on how far it is |
| `crew/peers.py` | Messages between members on different tasks, and the answer of one who has finished |
| `engine/scheduler.py` | Claims queued turns, calls `runner.run_turn`, recovers after a crash (in the background, before the first turn). The core decides the next round and wakes the lead |
| `engine/prompts.py`, `engine/instructions/` | Turn prompts, seat and lead instructions, MCP server instructions |
| `agents/adapters/` | One file per harness (Antigravity has a second, `antigravity_asks.py`, for turns that ask): argv, stdin, env, output parsing, model list, abilities, sign-in, registration. The only place with the names ([ADAPTERS.md](ADAPTERS.md)) |
| `agents/added.py`, `agents/fence.py`, `agents/remote.py` | Agents that the person added (see there): the routes, the sandbox around those on this computer, the program that talks to one on another |
| `agents/tools.py`, `agents/signin.py`, `agents/foreign.py`, `agents/bring.py` | Tool servers of the person (see Tool servers and skills) |
| `crew/skills.py`, `crew/skill_sources.py`, `crew/giving.py` | Skills, where new ones come from, and who has what |
| `engine/runner.py` | One turn: streaming, timeout, cancel, orphan cleanup |
| `projects/preview.py` | What the page shows of a file (see Files on the page) |
| `engine/backs.py` | `core.backs`: going back to a point, undoing that, and what is set aside (see Going back) |
| `engine/branches.py` | `core.branches`: a branch of a conversation from a point, the two compared, and the branch kept (see Branches) |
| `projects/states.py` | `core.states`: the files before and after everything that OpenTeam changes, and taking a change out again (see States of files) |
| `projects/records.py` | The record of a folder that is no git repository: which folders have one, what is kept of them, their state, and tidying up |
| `projects/checks.py` | The setup and checks of a project, and running them (see Checks of a project) |
| `projects/pulls.py`, `projects/github.py` | Pull requests: what would be sent, and sending it; the calls of `gh` and git behind them (see Pull requests) |
| `projects/pullwatch.py` | What becomes of a pull request: its checks and comments, and who goes on with it |
| `projects/links.py` | A conversation that begins from an issue or a pull request of others, and the review that goes back |
| `system/redact.py` | Secret patterns, used before storage and before anything is posted out |
| `agents/accounts.py` | Logins, limits and what was used ([ACCOUNTS.md](ACCOUNTS.md)) |
| `server/http.py` | HTTP: `/mcp`, `/api/*`, `/health`, static page. Thin |
| `server/mcp.py` | Tool definitions and JSON-RPC, over `core` |
| `server/bridge.py` | `openteam stdio` |
| `channels/door.py` | What the chat apps share: the client of `/api/*`, saved state and link codes, commands and names, progress, cards, files and deliveries |
| `channels/settings.py` | The routes behind Settings > Phone and chat apps (page only, on this computer) |
| `channels/slack.py`, `channels/teams.py`, `channels/telegram.py` | The process of each chat app. HTTP clients of `/api/*` only |
| `channels/teams_places.py` | Microsoft Teams in channels and group chats: where the bot is, what is said there, reading again what was missed |
| `channels/project_channel.py` | The team in a channel that belongs to a project. Slack and Microsoft Teams |
| `system/install.py`, `__main__.py` | launchd, client registration, doctor, command line |
| `system/config.py` | `config.toml`, defaults, paths |
| `system/callers.py` | `Principal` (who calls), `Refused` (the answer no), and the checks of a text and a number. It uses no other module |
| `system/client.py` | How the command line asks the running daemon (`get`, `post`, `request`, `Failed`), and `printable` |
| `system/processes.py` | `start_time(pid)` and `kill_group(pgid, proc)`, for turns, checks and the commands of routines. It uses no other module |

## Adapters and runner

```python
@dataclass
class TurnSpec:
    harness: str                 # a key of adapters.ADAPTERS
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
    began: bool = False          # with session_lost: work was done before that, so the turn is not simply run again
    mark: str | None = None      # the place in the CLI's own session where this turn ended; kept in turns.mark

runner.run_turn(spec, *, on_start=(pid, pid_started), on_session=(session_id), cancel=threading.Event) -> TurnResult
runner.kill_orphan(pid, pid_started, marker) -> bool
adapters.available() -> {harness: {"path", "version", "ok", "reason"}}
adapters.list_models(harness, refresh=False) -> [{"id", "name", "efforts": [...], "default_effort", "source", "age_s"}]
adapters.validate(harness, model, effort) -> None, or raises Invalid(code, message, allowed)
adapters.read_only(harness) -> str | None    # what read-only means for this CLI, for people; None: it has no such mode
adapters.lists_files(harness), adapters.reads_web(harness, write), adapters.writes_confined(harness) -> bool
adapters.session_form(harness) -> str      # part of the session key: a new one starts new sessions
adapters.newer(version, tested) -> bool; adapters.labels() -> str    # the products, without the experimental ones
```

A turn without `still_s` ends at `timeout_s`, and earlier when no line at all came from the CLI for `SILENT_S`. The error then names the command that was still running. An error in the words of a CLI gets one sentence on what to do in front (`HELP` in `base.py`); the CLI's own words stay behind it, because `lasting.PASSES` looks for some of them.

Every process a turn starts has `OPENTEAM_CHILD=openteam` in its environment, so `openteam` is the marker to pass to `kill_orphan`. `pid_started` is Unix seconds.

`TurnSpec`, `TurnResult` and `Invalid` are defined in `agents/adapters/base.py` and given by `agents.adapters` (also importable from `runner`).

`input` includes the cached part. Some CLIs count over the whole session (Codex tokens, Claude cost, Antigravity tokens). `usage` is always this turn only, and `usage["cumulative"]` holds the session totals seen. The scheduler stores `usage` as it is and passes the last `cumulative` of the same session back as `usage_before`. Without it, a figure that cannot be derived on a resume is `None`. `usage["room"]` is `{used, of}`: the tokens of the last answer with all that went into it, and what the model can hold at once (Codex app server and Claude; left out by the others).

The runner asks `refuses(cwd)` before `build`, starts no read-only turn on a harness without a read-only mode, and gives a CLI only a session id that matches its `session_ids`.

Tests replace the binaries through `OPENTEAM_<PROGRAM>_BIN`, such as `OPENTEAM_CLAUDE_BIN`; `tests/conftest.py` sets them all. `tests/fakes/` holds one scriptable fake per harness, controlled by directives in the prompt or by environment variables: answer text, delay, crash, hang, call a seat tool, quota error, lost session. The directives (`[[fake answer=...]]`, `[[fake:codex tool=submit_result {...}]]` and so on) are listed at the top of `tests/fakes/fake.py`.

## HTTP API for the web page and the chat apps

Bearer token, or the `openteam` cookie set by `POST /api/session`. JSON in and out. Errors are `{"error": {"code", "message", "allowed"?, "next"?}}` with a matching status. Every POST takes a `request_id`; repeating one returns the first result.

| Route | Purpose |
|---|---|
| `POST /api/session` `{code}` | Exchange the one-time code from `openteam open` for a cookie. It ends 30 days after its last use: `GET /api/state` renews it, at most once a day |
| `GET /api/state` | `{version, me: {scope}, projects: [{name, write, blocked, allow}], harnesses, members, lead, limits, usage_today}` |
| `GET /api/rooms?limit=` | `[{id, name, origin, project, state, ask, seats: [name], parent_room, updated_at}]` |
| `GET /api/rooms/ID` | `{room, seats, runs, turns, messages, children, last_event, steps, approvals, live}`. An approval has `until`: without an answer by then it is not done |
| `POST /api/tasks` `{text, project?, request_id}` | Start a lead conversation. Returns `{room, run}` |
| `POST /api/rooms/ID/say` `{text, to?, request_id}` | Continue, or answer an open question |
| `GET /api/rooms/ID/back?seq=\|before=\|step=&what=&who=` | What going back would do: `{words, what, files, stays, members, count, work, rest, why, seen}`. The page on this computer only, like the next two |
| `POST /api/rooms/ID/back` `{seq\|before\|step, what, who?, stop?, seen?, say?, request_id}` | Go back to after answer `seq`, or to before the person's message `before`; `say` `{text}` is sent in its place. With `step` only the files go back, to how that step left them |
| `POST /api/backs/ID/undo` | Undo that. `GET /api/backs/ID/messages` gives what was set aside (owner and page) |
| `POST /api/rooms/ID/branch {seq\|before, request_id}` | A new conversation from this point: `{room, name, words}`. The original stays as it is. The page on this computer only |
| `GET /api/rooms/ID/compare` | For a branch: `{original, branch, files, stuck, why, seen}`, each side with its last answer; with `file=`, `{patch}` from the original to the branch |
| `POST /api/rooms/ID/keep {seen, request_id}` | Put the files of this branch into the original, in place of what changed there since the point. All or nothing; undone by `/api/backs/ID/undo` |
| `POST /api/rooms/ID/cancel` `{run?, seat?, request_id}` | Stop the active run; with `run`, only that one (else `not_active`). With `seat` only that member, and the run goes on where it can without them |
| `POST /api/conversations/ID/hours` `{hours}` | 1, 2, 4, 8, 12 or 24: how long work goes on here without a word of the person. `room.hours` and `until` of a run in `GET /api/rooms/ID` |
| `POST /api/keep-awake` `{on}` | Only on this computer. `keep_awake` in `GET /api/state` |
| `GET /api/conversations/ID` | `{ref, rooms: [room in full]}`: everything of the conversation that a room belongs to. Owner and page only, like the next two |
| `POST /api/conversations/ID/rename` `{name}`, `/delete` | Rename its room; delete all of it |
| `POST /api/conversations/ID/shelf` `{archived?, pinned?}` | Archive (`busy` while the team is at work) or pin. `GET /api/rooms` leaves archived ones out, `?archived=1` gives only those. The next message in one brings it back (trigger `unarchive`). Pinned ones are never deleted for age |
| `GET /api/conversations/ID/export` | `{name, text}`: the whole conversation as Markdown |
| `GET /api/models?harness=` | The catalogue of each harness, or of one |
| `POST /api/members` `{name, harness, model?, effort?, role?, account?, was?}` | Add a named member, or change the one named `was` |
| `POST /api/members/NAME/delete`, `POST /api/crew` `{lead?, off?}` | Remove one; choose who leads and which harnesses are off |
| `GET /api/teams` | The groups, each with its last five `runs` `{room, ask, state, error, project, access, started, ended}` |
| `POST /api/teams` `{name, about?, members, way, rounds?, ask_me?, limits?, was?}`, `POST /api/teams/NAME/delete` | Add a group, or change the one named `was`; delete one. Only from this computer |
| `GET /api/voice?language=`, `POST /api/voice` `{language}` | Dictation: `{ready, downloading, error, bytes, done, pack, languages}`; begin the download |
| `GET /api/voice/NAME` | One of the files listed in `server/voice.py` |
| `GET /api/thread?origin_ref=` | `{rooms, waiting, members}` of a conversation. A chat app finds only its own threads; the page also knows `web:...` and `room:ID` |
| `POST /api/thread` `{origin_ref, text, to?, way?, lead?, now?, web?, access?, place?, files?, project?, request_id}` | Say something in it; `core.say_in_thread` chooses who gets it. `way` (`relay`, `review`, `deliberation`) with at least two names in `to` lets them work together like a group. `lead` for a new conversation: the name of a member, or `{harness, model?, effort?}`. Returns `{room, run}` |
| `GET /api/events?after=&room=` | Server-sent events; `id:` is the event id, `Last-Event-ID` resumes, a comment line every 15 s |
| `GET /api/deliveries`, `POST /api/deliveries/ID` `{state, remote_id?, error?}` | A chat app takes and settles its own outgoing posts. The owner sees all |

Event types: `message`, `turn`, `run`, `room`, `notice`. `data` for a message is the message row; for a turn `{turn, seat, state, model, usage, error}`; for a run `{run, state, summary?, question?}`.

A message row: `{seq, room, run, turn, sender, recipients, kind, reply_to, text, summary?, at}`. A question that was copied to the lead's room has the original as `reply_to` and the child run as `ref_run`.
A delivery: `{id, room, run, origin_ref, kind: "ack"|"said"|"question"|"result"|"failure"|"approval", sender, harness, text, state, about}`. `said` is a member of a room speaking under its own name (`sender`); a room that the lead started from a chat app speaks in the lead's thread. `result` is the lead's reply, or the end of a room's work that was stopped or went wrong in part.

The `slack`, `teams` and `telegram` scopes (`config.CHATS`) each see only the rooms with their own origin and the rooms shared with them. Everything else is `not_found`.

`rooms.origin_ref` is a thread in a chat app. `rooms.talk` is the reference the page chose for a conversation that began there. `ref` in a room's summary is the one the page uses: `talk`, else `origin_ref`, else `room:ID`.

The web page is the files in `web/`, served without sign-in: `app/` (`start.js` draws and moves about, `state.js`, `address.js`, `server.js`, `load.js`, `live.js`, and `hooks.js`: what a view may ask of the page around it), `views/` (one file for each place on the page), `parts/` (the one button, field, dialog, menu, row and so on, `text.js` for Markdown to elements), `voice/voice.js` (dictation) with `voice/voice-mic.js` (sound to 16 kHz), `voice/voice-worker.js` and `voice/voice-helper.js` (the engine and its threads), and `app/theme.js`, which runs before the page is drawn. To work on it without spending quota, run `openteam serve` with a scratch `OPENTEAM_HOME`, another `OPENTEAM_PORT` and the `OPENTEAM_*_BIN` variables set to `tests/fakes/`.

**Rights of a run.** `_begin`, `say` and `_restrict` cap a run by the policy of its `parent_run` (`_under`), again before each turn, so work of a lead never has more than the lead. `_restrict(run, door, phone)` is called for everybody whose words reach a run; with `phone` the run asks from then on.

**Approvals.** `detail.hidden` says that something was cut or removed as a secret. The original is in `Approvals.originals` while it waits, never in the database; `GET /api/approvals/ID/original` (this computer only) gives each text as `[[piece, is it a secret], ...]`. Only the page on this computer may then allow it. `key` is a hash. `approvals.ask` adds OpenTeam’s own words with `acts.touches`: `detail.touches` (one sentence), `detail.alarm` (it warns) and `detail.fold` (the command may wait behind a fold; without it the card shows the command). `detail.why` is the reason the agent gave. `detail.typed` (Antigravity) says that this is typed into a running command, `detail.does` (ACP) that an edit deletes or moves.

**The settings file.** `POST /api/settings-file/show` (this computer only, macOS) shows `config.toml` in Finder.

**git.** Everything runs through `projects.git`, which starts no program that the repository names (`_without_programs`), and `projects.add`. Do not call git in another way. A tool server that is a command is started through `tools.start`, which passes only `PASSED` and its own keys.

## Agents that a person adds

`adapters.ADAPTERS` is a live view: `built_in`, and those in `~/.openteam/agents.json` (mode 600), which only `agents/added.py` writes. `adapters.get` refuses a name that is not there; `adapters.about` also answers for one that was taken away, so that its old conversations can be read.

All routes are for the page on this computer only (`here=True`), because adding an agent makes a command run.

| Route | Purpose |
|---|---|
| `GET /api/agents` | `{known: [{id, label, about, site, install, command, installed, added, ok, reason, version, note, env}], own: [{id, label, kind: "command"\|"url", command\|url, ok, reason, version, header, env}]}`. `install` is the maker's line or null, `command` one line of text, `note` how far it was tried or null, `env` the names of its variables. Nothing is started for this: `version` is what it said when it was last used |
| `POST /api/agents` `{id, env?}` | Add a known one, or set its variables (`env: {NAME: value}`). Answers with its entry |
| `POST /api/agents` `{kind: "command", label, command: [..], env?, was?}` | Add an own one, or change the one named `was`. An `env` value that is left empty stays, for exactly the same command |
| `POST /api/agents` `{kind: "url", label, url, header?, secret?, was?}` | The same for one behind an address. An empty `secret` stays, for the same origin and header |
| `POST /api/agents/ID/check` | Starts it once and asks nothing of a model; up to 45 s. `{ok, reason, label, models: [{id, name, efforts}], can: {asks, resumes, images}, sign_in}`. `sign_in` is a sentence or null. The models are kept: only this fills them for `GET /api/models` |
| `POST /api/agents/ID/delete` | `{deleted}`. `in_use` (409) with the names while a member works with it |

Errors have `field`: `label`, `command`, `env`, `url`, `header` or `secret`. A secret never comes back. `harnesses[ID]` in `GET /api/state` has `label` and `kind` (`cli`, `acp`, `url`).

An `outside` agent (`kind` `url`) neither leads nor writes, and `prompts._outside` writes its prompt: no folder, rules, memory, files or tools. Once it knows the talk it gets only what is new, because an answer to its question has to be all there is. Its session id is the `contextId`, with `~TASK` while a task waits for an answer.

**Context.** `usage.context` of a turn is `{used, size}`: how much of what the model can hold is taken. `context` in a room's summary is `{MEMBER: {used, size}}`, the latest of its present session. Both are absent where the program does not tell it.

## Tool servers and skills

All routes that change something are for the page on this computer only.

**An entry** in `tools.json` (or `[mcp.NAME]` in `config.toml`): `url` with `headers` and `client`, or `command` with `args` and `env`; `about`; `free` (all of it only looks things up); `tools: {TOOL: free|ask|off}`. Once `tools` holds anything it decides instead of `free`, and a tool that is not in it asks first. `tools.of_seat` turns that into what an adapter needs: `ask` (a call waits for the person), `allow` (tools that do not), `off` (tools that are not offered), `only` (nothing but `allow` is there, for a turn that reads). An adapter that cannot do one of these must leave the server out.

**`tool-states.json`** holds what was last seen of each: `state` (`works`, `sign_in`, `silent`), `since`, `why`, and its tools with `reads`, the server's own hint. `tools.noted` writes it, after a try on the page and after turns.

**Keys** never go to the page. `tools.shown` gives their names; `foreign.veiled` cuts what looks like a key out of an address or a command and says so with `veiled`. The page then leaves the address out when it saves, and the kept one is used. A value that is left empty stays, but only for the same address, or the same command with the same arguments.

**Bringing in.** `GET /api/tools/elsewhere` asks each `Adapter.servers()`; `POST /api/tools/read` reads a pasted text. Both give rows without values. `POST /api/tools/bring {source, name, …}` names the source again (`{from, of, name, project}` or `{pasted, name}`), and the server takes the keys from there. `foreign.py` only parses: nothing in a text or a file is run, and variables are not looked up.

**Sign-in.** `POST /api/tools/NAME/signin` fails with `own_client` where the service does not register OpenTeam by itself. The person then enters a client ID and secret; `GET /api/tools/return-address` is what the service has to know.

**Skills** of OpenTeam are in `~/.openteam/skills`, and `skills.json` says where each came from. `POST /api/skills/look` reads one from a folder, a zip file (the id of an upload), GitHub or a text into memory, within the limits at the top of `skill_sources.py`, and gives a token; `POST /api/skills {token, path}` keeps exactly what was shown. `POST /api/skills/newer` compares with GitHub and gives such a token as well.

**Who has it.** `POST /api/give {what: skills|tools, name, members}` changes the lists of the members.

**The page.** `web/views/settings/map.js` names the pages and their groups, `finds.js` what the search finds. A page is a module with `draw(at)` and, when it needs them, `enter(at)`, `tick(at)`, `title(at)` and `live`; it has an address of its own (`#settings=tools&of=linear`). `page.js` holds what they share: the head, a line with a control, reading from the server, what went wrong, undo. `views/find/` is Cmd-K and the list of keys.

A tool server entry with `gh: true` (GitHub's address only) stores no key. `tools.of_seat` turns it into a program entry, `agents/ghbridge.py`, which reads `gh auth token` itself and passes messages to the server, because an adapter writes headers into files of a turn. The seat tool `ask_for_tool` (`engine/toolasks.py`, table `tool_asks`, one per top room and name) puts a card into `room.tool_asks`; `POST /api/toolasks/ID {do: give|later, tool?}` is the person's answer.

## Groups

In code and in the API a group is a saved team.

`core.teams` is a `SavedTeams`. A group is a row of `saved_teams`: name, about, a `spec` and a `version` that changes with each save.

```
members: [{part: works|checks|plans, member: NAME} or {part, name, harness, model?, effort?, role?, account?, skills?, tools?, web?, sub?}]
way: parallel | deliberation | review | relay      rounds: 1 to 3, repairs at most (review)
ask_me: {plan, result}      limits: {turns?, minutes?}, never above the config
```

Groups, members and coding agents share one set of names: `core.crew.name_free`. A member that is renamed is renamed in the groups. A group gives no rights: `ready(name, write)` returns the seats, of which only the one that `works` may write, and only if the caller may let it.

**Starting.** `start_team(team=NAME, write=False)` on MCP and in the core, `@NAME` in `say_in_thread` (page, chat apps and `openteam group run`). With several members, `@NAME` makes a lead room whose run waits and a room for the group under it; the lead's only turn is the summing up. `rooms.team` is the copy the room was made with. The same group called again in a conversation goes on in its room, unless its `version` is another one by then.

**Two who check each other** (`crew/comparing.py`). Only for `deliberation` with exactly two members, begun on the page (door `web`); chat apps and MCP work as before. In the phase `open` `submit_result` also asks for `claims` (the statements that the answer stands on), in `settle` for `compare` (`[{claim, mine?, verdict: agree|differ|changed, why}]`, one entry for each statement of the other). Code joins the two, no model does: a statement that either of them disputes is a difference. One entry that makes no sense makes the whole list of that member unreadable, because the entry left out could be the one that disagrees; the check is then shown as text. `flow.rounds_of` says which round each phase was. A run in `GET /api/rooms/ID` has `two`: `{names, open, settle, asked, read, agree: [{text, changed}], differ: [{sides: {NAME: {text, why}}}], left}`; `left` counts statements that nobody compared. The page draws it in `views/conversation/two.js`, the export with `comparing.lines`, and the lead is told not to repeat it.

**Without saving.** `way` in a message makes a group of the members in `to` for this conversation (`unsaved`), with the rights and limits of a saved one. The order of the names gives the parts: `relay` with two works, checks; with more plans, works, checks; `review` works, then checks; `deliberation` all check. Its `version` comes from the members and the way, so the same members go on in the same room.

**The run.** `runs.flow` holds the copy and how far the run has come: `todo` (`[[phase, [seat]]]`), `now`, `repairs`, `open`, `turns`, `minutes`, `ask`, `paused`, `wishes`. The phases are `plan`, `work`, `check`, `repair`, `open` (each answers alone) and `settle` (the checking round). A phase is a round. `core.advance` calls `step` when no turn is left in a round; `step` queues the next phase, asks the person or ends the run, in the same transaction. A run without `flow` works as before.

- A checker gets the answer and what changed in the files (at most `CHANGES_CHARS`, from the trees before and now). Its `submit_result` needs `findings: "none"|"some"`; without it the check counts as not done, and the end of the run says so.
- Questions of the group itself have no seat (`OpenTeam asks`). `ask.about` is `plan`, `limit`, `result` or `back`. Only the option itself is a yes. While one is open the minutes stand still. A plan or limit question without an answer for `WAIT_S` ends the run as stopped; one about the result stays.
- Minutes are looked at between turns; a turn that runs is held by its own time limit.
- `message_teammate` is not offered. What the person says in the middle goes to the members that work now and into the next turn of the others (`say(under=)` names the lead's message it belongs to).
- What a member may use (`skills`, `tools`, `web`, `sub`) belongs to the member, named or not. A group has no such setting.

`GET /api/state` has `teams` (for the page: members with what they work with now, and `problem` when it cannot start), and a run in `GET /api/rooms/ID` has `team` `{way, phase, ...}`. `projects.changed`, `states.of_run` and `states.take_back` are the parts of `/changes` and `/undo` that a group uses too.

## Shared work (`crew/tasks.py`, `handout.py`, `joining.py`)

`plan_tasks` puts tasks into the table `tasks`; from then on `Tasks.tick`, in a thread of the scheduler, starts, joins and wakes. The run of the lead stays open while `holds` says so.

- **Done when.** A member's task in a plan needs `done_when` (10 to 600 characters). It stands in the prompt of the member, which hands in the proof. Tasks of a person, or added by a person, need none. A later task gets up to 6,000 characters of each result that it builds on, and the names of the joined files.
- **Joining.** Finished work is merged into the copy of the team, one task after the other. Marks of git, or a check that passed before the join and fails after it, send it back to its member, twice at most. `rooms.checked` is `{at: COMMIT, checks: [{name, command, state}]}`, how the checks stood last; they run before a join only when that commit is not the present one. So what was broken before is never held against anybody. While the checks run, the join has a thread of its own, and other conversations go on. A join that breaks a check is taken back with `git reset --hard`, in the copy only. `tasks.onto` is the commit it began from: after a crash it is taken back to there and made again.
- **Checked.** `tasks.checked` is 1 when each check that could say something passed. The word for joined work without it is "done, not checked". A check that took too long or was stopped is told, and sends nothing back.
- **Limits of a subscription.** A task whose run ended with `quota` is open again with `not_before`, the end of the limit as `accounts.full_until` knows it, or half an hour when nobody says. No task begins while a limit that holds for all models is known to be full. The person hears of it once; the lead is not woken. After three such pauses the task fails. When the limit ends the lead's own run, a check-back is set for that time, also three times at most without a word of the person. No model and no login is changed.
- **How many at once.** `limits.tasks_at_once` (3), counted for each login over all conversations.
- **Again.** The lead may have a task done again three times (`limit_tries`). The person's "again" sets that count and the pauses back.
- **The end.** When a run of the lead ends in which tasks were settled, a notice gives the facts from the list: how many are done, what failed or was left out, how the checks stood, and which work nobody but its author looked at.
- **A person's task** counts under "Needs you" once it can begin. After 24 hours it says so once more, in the chat thread or by a notice to the phone.
- **A question to one who has finished** (`crew/peers.py`). `message_teammate` with a question mark to a member whose task is done begins a run in the room of that member: one `handoff` turn, read-only, in its own session, ten minutes at most, with `policy.answers` `{seat, note, task}`. Its `parent_run` is the run of the one who asked, which stays open until then and gets the answer in a `followup` turn. Once for each asker and each task that was asked about. Where it cannot begin (a limit, no copy any more) the message is only kept, and the one who asked is told why.
- **What leaves the computer.** `plan_tasks` takes `goes_out`, a list of short lines. They stand in the question before the plan begins and in the notice of the split. An empty list says that nothing leaves; without the field the question says that the lead did not tell. It is what the lead says and changes no right.
- **What was done** (`engine/outcome.py`, shown by `web/views/conversation/did.js`). `room` gives each run without a parent, for the last 40 turns, `did`: `{files: {made, changed, deleted}, made: [{name, path}], more, own, asked, checks}`, or null when nothing was changed or checked. The files come from `edits.files`, which `states.end` writes for each turn; where no state was kept, from the steps of the kind `edit`, and `more` says that there may be others. `checks` are the saved checks that ran and the commands that `check_in` knows; `state` is `unknown` when the command goes on behind a pipe or a `;`, because then its end says nothing. For shared work it is null: the facts of the lead have the checks.
- **A person's own terminal** (`crew/terminal.py`). The owner's tools `take_task` and `finish_task`. Taking is one `UPDATE … WHERE state='open' AND taken IS NULL`, which makes the task the person's (`kind` person, `taken`, and in `taken_from` whose it was); `_ready` and `_begin` then pass it by. Only a task that nothing holds up and that is not another person's. The client gets the text, what the tasks before it brought, and the folder where the team's work comes together. `terminal` in a task and in `count` says so, `give_back` on the page undoes it. After `finish_task` the team goes on with the door that the conversation had, never with the owner's.
- **What it used** (`crew/used.py`). `runs.task` says for which task a run works; `Tasks._runs` sets it wherever a task gets a run, so the time before a pause and a repair count too. `used` of a task and of the whole answer has `input`, `cached`, `output`, `helpers`, `seconds` (of turns, with the time they waited for a yes), `parts` and `untold`: turns of which the program told nothing. What was set aside by going back is counted. No money.
- **Progress** (`crew/progress.py`). The tool `progress` keeps one line (`tasks.progress`, `progress_at`) of a task that is being done. It wakes nobody; `count` has `said`, so the page reads the list again, and `at-work` has `progress` `[{who, text}]`. `prepare` gives the line back to a turn that has a note, to one without a session and after a limit. "Again" clears it.
- **Stop** on the conversation ends the runs of all its members, the checks of a join, and everything that had not begun.

| Route | Purpose |
|---|---|
| `GET /api/todo?room=` or `?project=` | `{tasks, doubt}` or `{tasks, crew}`. `word` of a task is its state in words. `doubt`: a task failed or a check fails, so the button should say "Bring it in anyway" |
| `POST /api/todo`, `POST /api/todo/ID {do}` | The person adds a task; `start`, `done`, `open`, `again`, `drop`, `stop`, `change` |
| `POST /api/todo/done` | `done 3: …` in a chat thread |
| `GET /api/projects/NAME/branches` | The branches of a project for the menus below the message box, and `web`: the address of its repository where `origin` is on github.com, else null |
| `POST /api/projects/NAME/crew` | Lead, members and people of a project; on this computer only |
| `GET /api/at-work` | What goes on in all projects at once: for each conversation `project`, `busy` (who works), `since`, `run`, `tasks`, `approvals`, `questions`, and `people` whose task is open. With `active: false` nobody works and it waits for one of them, or `news` says how it ended and that nobody has looked. `paused` as in a room. `waits` and `works` are the two numbers of the list, the Dock and the menu bar |
| `POST /api/conversations/ID/looked {on?}` | The person has seen how the work ended (`rooms.looked`), on whichever device; `on: false` marks it as unread |
| `POST /api/stop-everything` | Ends all work that goes on. What is done and the plans of routines stay. The page and a paired phone |
| `POST /api/rooms/ID/instead {run, seat}` | Another program goes on with a turn that waits for a limit, see below |
| `GET /api/folders?at=` | The folders inside one, for the choice of a project: `branch` (null outside git), `project` when it is one already. The page on this computer only |
| `POST /api/projects/new {name, within, from?}` | A project in a new folder: an empty git repository with a first commit, or a clone of `from` (`OWNER/REPO` or an address on GitHub). What fails leaves no folder. The page on this computer only, see `projects/begin.py` |
| `POST /api/rooms/ID/bring {settle?}` | Bring the result into the project's own folder; the page only |

## Work that lasts (`engine/lasting.py`)

- **`runs.until`** makes a run a lasting one: it works in a separate copy, or it became shared work (`lasting.shares`, called by `tasks` when the first task begins), and its door is no chat app. A child has the `until` of its parent. Behind it `_begin` refuses with `limit_time`, and `lasting.deadline(run)` still leaves `limits.minutes` for a last turn. `lasting.heard(run)` moves it on with each word of the person, `set_hours` at once. Sleep, time away, open approvals and a pause for a used-up limit are added to it.
- **The end of a lasting turn** comes from `TurnSpec.still_s` in the runner (nothing new for `turn_minutes`; twice as long while a command or tool runs), or from `Runs.expire`, which ends the process when the time of the run is over.
- **Cut off.** `turns.interrupted` gives a turn that had `tree` to `lasting.cut_off`. It is queued again under the same number with `attempt + 1` (so `_once` and the messages know what it did), and the keys of its old steps get a suffix, because a CLI counts from the start. Else the turn is `lost` and `core._ask` puts the question of OpenTeam with `turn`; `questions._close` finds it with `lasting.asked`. Any answer but "Stop" lets it go on.
- **`turns.not_before`, `turns.waits`** (columns): a pause after a failure that matches `PASSES`. `claim` leaves such a turn out until then.
- **A used-up limit** (`lasting.limit`, called by `finish_turn` on `quota`): the same turn is queued again with the same session, login and rights, `not_before` the time that the program told, or 30 minutes (`AGAIN_S`), at most three times (`WAITS`). `lasting.has_room` lets it go earlier: when the program tells, more than five minutes after the limit was hit, that the same limit has room (`accounts._keep`), or when another turn with this login came through. The time does not count for the run. An unfinished command that sends something out makes it a question. Not for a member that a lead called, a terminal and a routine: those are told, and a task has its own pause with the same times. A word of the person tries it at once (`heard`); stopping, archiving, deleting, or writing to somebody else in the conversation ends it (`give_up`).
- **`paused` of a turn** is `{harness, login, until, known, instead?}`. `instead` is a member or program of another maker that is ready, has room, runs on a subscription and may do the same here; never another login of the same program. `instead` (route above) stops the turn and gives the other one the conversation; the lead of a team keeps its place and changes its program. The files are as they are, and what the first one read or thought is lost: the page says so.
- **How much it took** (`agents/share.py`). `usage.share` `{harness, percent}` of the last turn is the difference of two readings of the program's own five hours, right before and right after the work. It is left out when a reading is missing or old, the five hours began anew, the work took under 30 seconds, or anything else in OpenTeam used that program meanwhile. Use outside OpenTeam cannot be seen, so the page says "about".
- **`core.turns.waits(turn)`** is the sentence of a queued turn for the page: when it goes on, or that no place is free (`full`). `core.turns.waiting` has the runs whose time stands still.
- **`lasting.in_vain(room)`** is asked before a check-back wakes somebody and before a lead has a task done again.

## Logins and limits

`TurnSpec.account` is the login a turn runs under: the seat's, else the team's default (setting `default_accounts`), else None for the CLI's usual one. `main` in a seat or member means the usual one. A session belongs to the login: `seats.session_key` holds it, and a change starts a new session. Logins added on the page are in `OPENTEAM_HOME/logins.json`; `config.load()["accounts"]` merges them with `config.toml`, which wins. An entry is a folder, or `{dir, kind, region, profile, project, base_url, mantle, models, refresh, export, secrets}` with `kind` `bedrock`, `vertex` or `api` (none: the CLI's own sign-in). `secrets` names a file of mode 600.

An adapter declares `login_env(entry)`, `limits(entry)`, `limits_in(event)`, `identity(entry)` and the sign-in attributes beside them. `limits` returns `{plan, windows: [{name, used, resets_at}]}` from a command of the CLI that calls no model. Whoever reads an adapter's event stream calls `accounts.seen(core, harness, spec.account, event)`; `core.finish_turn` calls `accounts.turned`, which marks a limit that was hit, notes the login in the turn's usage (`login`) and reads the limits again after five minutes at the soonest. The newest record of each login is in the settings table as `limits:HARNESS:LOGIN`.

`GET /api/usage` (also from a paired phone) gives limits and use, without folders or addresses. Every route under `/api/logins` is for the page on this computer.
A subscription turn that ends with `auth` sets `refused` in the login's record until a turn is done. `GET /api/usage` then has `limits.refused` and says in `limits.note` what happened, and that the program was updated when it is newer than the last one tried. `openteam doctor` prints it as a FIX line.

## Chat apps from the page

`channels/settings.py`, all scope `web` and `here`: `GET /api/channels` (state of each app, never a token), `POST /api/channels/APP/connect|code|start|disconnect|decide|install`, `GET /api/channels/slack/channels`, `POST /api/channels/slack/channels/ID` `{project, access: read|ask}`. `connect` calls `slack.connect(app_token, bot_token)`, `teams.connect(client_id, tenant_id, client_secret)` or `telegram.connect(token)`, which the command line uses too. A job is started or stopped only by the installed OpenTeam (`channels.installed()`); elsewhere the page names the command. `install` runs pip for `install.SDKS`, after the click only.

`core.set_decide_from(principal, door, on)` keeps the setting `decide_from`; `GET /api/state` names it. A chat app may pass `access` `read` or `ask` to `/api/thread`, which never gives more than a grant or a yes does, and a room of members in a read-only chat conversation cannot write. `GET /api/files/ID` also serves the chat apps, for files of rooms they see.

**Cards and progress** (`channels/door.py`). A delivery of kind `approval` (`about` is its id) becomes a card when `decide_from` names the app, else a line with the page address. A `question` with options gets buttons. `cards` in `APP.json` maps `a:ID` or `q:SEQ` to the posted message; each step brings them up to date and removes the buttons. A button sends the same key with a choice; only the linked person's press counts, and the state is checked again. A card that was cut has no allow button. The progress message is built from the `steps`, latest `plan` and `approvals` of `GET /api/rooms/ID`.

## Slack process

`__main__.py` calls `slack.setup()`, `slack.run()` (the launchd job; it idles while Slack is off), `slack.link_status() -> dict`, `slack.on()` and `slack.off()`. What it relies on:

- Its token (scope `slack`) is in `OPENTEAM_HOME/slack-token`, mode 0600, written by the daemon when it starts. `OPENTEAM_URL` and `OPENTEAM_TOKEN` override the address and the token.
- `redact.redact(text) -> str` returns the text unchanged when it holds no secret. A changed text blocks the post.
- `origin_ref` of a Slack room is `CHANNEL:THREAD_TS`. A delivery without one is the first of a shared room: it goes to the linked person as a new message with the room's name, and is settled with that message as `remote_id`, which gives the room its thread.
- `GET /api/deliveries` returns `[delivery]`, the unsettled ones, oldest first. The Slack process settles each as `sent` (with `remote_id` `CHANNEL:TS`) or `failed` (with `error`); one it could not reach Slack for stays unsettled and is tried again.
- The daily budget, grants and allowed projects are decided by the core. A refusal reaches the person as the error's `message` and `next`.
- Slack and the history read after a gap identify a message by its `ts`, not by the event id, which the history does not carry. `request_id` is `slack:CHANNEL:TS`, so a message runs once whichever way it arrives, also after a restart.
- Progress is read by polling `GET /api/rooms/ID` (and its `children`) while a run is active, so the process needs no event stream.

## Microsoft Teams process

`channels/teams.py` has the same functions, and the same things hold with `teams` for `slack`. `link_status()` adds `problem`: the last trouble with the connection, or None. What differs:

- `door.Bot` is the base of the bots. A door gives it `post`, `edit`, `parts`, `later`, `reason`, `known` and `post_delivery`, may override `ref_of_delivery`, and calls `act` with one message for the team.
- `Connection` runs Microsoft's SDK (`microsoft_teams`, imported only in `_sdk()`) on a thread and event loop of its own. Incoming messages go into a queue; one thread does all the work. The SDK reconnects by itself. When it gives up, `_serve` starts a new connection every 30 seconds.
- `_sdk()` restores the environment after the import, because the SDK loads the `.env` file of the current folder.
- `origin_ref` is `CHAT;messageid=ROOT`, and `request_id` is `teams:CHAT:ACTIVITY_ID`.
- `teams.json` (0600) holds the bot's values, the link and: `flat` (None, `absent` or `refused`: whether the chat has threads), `current` (the conversation of a chat without threads), `project`, `posts` (the bot's last 300 messages and their conversation, for quotes), `posting` (the delivery being posted: the ids of its parts so far and whether the next one is `unsure`) and `seen` (the last 500 message ids).
- **Channels and group chats** are `Places` in `teams_places.py`, mixed into the bot. It hands messages and presses to the channel agents (`deskdoor.Link`) and, from the linked person in a connected channel, to the team with `access="read"`. A thread is its root message id. A user is the Entra object id, or `OID@TENANT` for somebody of another organisation.
- For them `teams.json` also has `places` (id: `name`, `kind` standard, shared, private or chat, `service_url`, `team`, `threads`, `all`), `in_teams`, `people` (for mentions, the last 500), `desk_at` (how far each watched channel was read), `cards_here` and `channels` (channel: project, as in Slack). `all` becomes true with the first message that does not mention the bot, because Microsoft Teams never says whether it has the consent, and false when Microsoft Graph answers 403.
- `Connection.missed` is set when no socket was open. `catch_up` then reads the watched channels that have `all` again from Microsoft Graph, with the app's own sign-in, before anything new is handled. `graph()` is the only call to it.
- `tests/fake_teams.py` stands in for the SDK. `tests/test_teams_sdk.py` runs the real one against a local socket and is skipped where the SDK is not installed.

## Telegram process

`channels/telegram.py` has the same functions as `channels/teams.py`, plus `connect(token) -> {bot, code, url, topics}`, which checks a token, saves it and returns a link code; it raises `door.Refused` with words for the person, so a page can call it as `setup` does. Standard library only. What differs:

- One thread: a `getUpdates` poll of at most 2 seconds, then progress and deliveries. `offset` is saved after each message; a message met while the daemon is down is not confirmed and comes again. An offset older than 6 days is dropped, because Telegram may number from a new place after a quiet week.
- A private chat has no threads. A conversation is `BOT_ID-MESSAGE_ID` of the message it began with, `origin_ref` is `CHAT:BOT_ID-MESSAGE_ID`, and `request_id` is `telegram:CHAT:BOT_ID-MESSAGE_ID`. A reply goes to the conversation of the quoted message (`posts`, the last 1000 messages), else a message goes to `current` if that is less than 4 hours older.
- The token is part of every address, so errors of `call()` are reworded and scrubbed; nothing else may carry the address.
- Text is cut as Markdown, counted in UTF-16 units, and each message becomes Telegram HTML when it is sent; a message Telegram cannot parse is sent as plain text.
- `telegram.json` (0600) holds the token, the bot, the link, `offset`, `offset_at`, `seen`, `posts`, `current`, `posting` (as for Microsoft Teams) and `problem`.
- `tests/fake_telegram.py` stands in for the Bot API over HTTP.

## Channel agents (`crew/desk/`, `channels/deskdoor.py`)

`Desk` in `service.py` is the clock, joined from one class for each concern: `agents.py` (settings, logins, what is missing), `sources.py` (the reading copy, the check of quotes), `channel.py` (what a door hands over, the queue of posts), `team.py` (the draft and the decisions), `answers.py` (what the team said before), `run.py` (one turn and what becomes of it), `counts.py` (what became of the questions), `gaps.py` (what the sources do not say), `page.py`, `routes.py`.

Not rooms: tables `desk_agents`, `desk_questions`, `desk_answers`, `desk_gaps`, `desk_posts`, `desk_runs`. A door posts what it reads in a watched channel to `POST /api/desk/door/message` (`{mine}`: then it does nothing else with it), button presses to `.../press`, and empties `GET .../outbox`, settling each post with its `remote_id` (scope: the chat app). The page and CLI use `/api/desk*` (`here`). The daemon's `Desk` thread runs one question as one turn through `runner.run_turn`, with a token of scope `desk` whose only MCP tool is `submit_answer`, the copy of the sources in `OPENTEAM_HOME/desk/ID/public` as folder, and `internal/` added only when a person will read the draft. An adapter says with `confines_reads` whether it may answer a channel, else `unconfined` says why.

- **A posted answer** is queued as `kind="answer"` (a door sees `say`); its place comes back as `answer_ref`. `take_back` queues an `edit` of that message and a new one for the person who asked: `card["to"]` is their id, and the door's `mention(user)` says how to name them, or nothing. A door's `edit_card` must therefore work on a message of `post`.
- **The second look** is `stage="look"` of a question: the same queue and login, no session, an empty folder, and only the passages in the prompt. Anything but a handed-in `sure: true` goes to the team.
- **`outcome`** is set once a question ends (`ended`) and kept when the answer is taken back (`taken_back`). `counted` is the line for people, for the page and, by `weekly`, for the core channel (setting `desk_week:ID`).
- **`desk_answers.checked`** is when a person last said that it holds; 0 after an answer that rested on it was wrong. `GET /api/desk/agents/ID/answers` lists them, `POST /api/desk/answers/ID` takes `text` or `delete`.
- **`desk_gaps`** hold question ids, never names. `state`: `hidden`, `open`, `written`, `not_a_gap`. `POST /api/desk/gaps/ID` takes `do`: `begun`, `written`, `not_a_gap`, `open`, `join` (`with`).

## Core, as used by the command line and the front doors

`config.load()` returns the whole config with defaults (read again on every call); `config.home()`, `config.path()`, `config.url()`, `config.write_private(path, text)`. `OPENTEAM_PORT` overrides the port.

`server.main()` runs the daemon in the foreground (SIGTERM is a clean stop). `bridge.main()` is `openteam stdio`. Token files in `OPENTEAM_HOME`, mode 0600, written by the daemon when missing: `token` (owner), `slack-token`, `teams-token` and `telegram-token`.

Local commands open the same database with `core.open_core()` and need no running daemon:

```python
c = core.open_core()
c.login_code() -> str                                    # one-time, ten minutes; the link is URL/#code=CODE
c.grant(project, door, write=True, hours=8) -> dict      # door: "web" | "slack" | "teams" | "telegram"
c.revoke(project, door) -> int
c.grants() -> [{project, door, write, expires}]
c.prune(days) -> int                                     # rooms idle for that long, never an active one
c.delete_room(room_id) -> None
c.rooms(core.OWNER, limit=50)                            # any read operation takes a principal first
```

Everything that starts or stops work goes to the daemon over HTTP, not through `open_core()`.

An event, in `/api/events` and in the database: `{id, room, run, type, data, at}`; the stream sets `event:` to the type and `data:` to the whole object. Times are Unix seconds. A message of kind `notice` or `refused` is sent with type `notice`, every other one with type `message`. `after=0` replays everything kept; without `after` the stream starts at now.

A write from the web page or a chat app needs a grant for that project and door, and a harness with `writes_confined` or one that `asks`. `say` while a run is active adds the message to that run instead of refusing. Errors use 400 invalid, 401 no token, 403 not allowed, 404 not found, 409 wrong state, 429 a limit.

**Sharing.** A room has a `shared` flag, set with `share: true` in `start_team` and `continue_team` (owner only) or `core.share_room(principal, room, on, door=None) -> {room, shared, door}`. It is shared with one chat app, kept in `shared_door`: the one named, else the one it was in, else the one that is on (`config.chat_is_on`), else Slack. `start_team` returns it as `shared_in`. A room that is in another app is refused with `shared_elsewhere` (409) until it is no longer shared there; then it moves, without its `origin_ref` and its pending deliveries. Shared rooms are visible to that scope and create deliveries, each with its `door`, for results, questions and failures. When a delivery of a room without `origin_ref` is settled as `sent`, its `remote_id` becomes the room's `origin_ref`, so replies in that thread find the room; the origin stays. Sharing an existing room queues one delivery that opens its thread.

**Whose rules apply.** Each run stores its door (`owner`, `web`, `slack`, `teams`) and whether it may write. A message or an answer from another door leaves the run only the rights that both doors have, and the run keeps the lower door (the chat apps below `web` below `owner`). The grant is checked again before every turn. From a chat app, a room whose folder is not a configured project is refused.

**Turns.** A `round` turn gets the transcript since the seat's `last_seq_seen` up to its `input_to_seq` and moves that mark when its answer is saved. `handoff`, `followup` and `inbox` turns get only the entries listed in `seqs` and do not move it; one without a session also gets the transcript. A turn token works only while its turn runs. The bridge passes the client's folder and a request id in `params._meta` as `openteam/cwd` and `openteam/request_id`.

A lead also has `ask_user` and `submit_result`. A question asked in a child room is copied to its lead's room, and an answer in either place closes both. Without `to` an answer goes to the oldest open question of the run, with `to` to the oldest of each named seat; `say` returns `answered` and `still_open`. A question gets its delivery only when it is the oldest one open.

A CLI can also ask by itself in the middle of a turn: a tool server that wants to know something (`adapters/asked.py` says which forms are shown), or `request_user_input` of Codex. The parser calls `put`, the runner `on_ask` with the kind `question`, and `core.questions.put` posts an ordinary question of that member and waits. The answer goes back into the same turn (`held`). When nobody waits any more, or with `later` (Codex asks without waiting), it begins a turn like any other answer.

A turn keeps its `pid` until its process has ended, also when it is cancelled, and `recover` stops every process that still has one. `start_team` and `continue_team` of a lead turn that runs again return `already_started` with what the earlier attempt started.

`continue_team` is `core.say`. A deliberation has two rounds (`ROUNDS` in `engine/runs.py`). `core.seat_tools.may_message` decides whether a turn is offered `message_teammate`. `blocked(folder)` in `projects/folders.py` says why the daemon cannot read a folder; `start_team` and `say` turn that into `folder_blocked` (503).

`install.install(folders)` and `uninstall(folders)` take more login folders by harness; `install.json` remembers them. Without launchd nothing is started, and the person is told what to keep running.

`install.daemon_python()` is `venv/service/OpenTeam`, the copy of the interpreter that launchd starts; its file name is what macOS shows when it asks for a folder. It has a folder of its own because `venv/bin/OpenTeam` and `venv/bin/openteam` are one file on most Mac disks. Of a framework Python (python.org, Homebrew) the inner `Python.app` program is copied, or the process would show as "Python". Where no copy runs it is a link, and macOS shows the name of the Python. `older_python()`, `venv/bin/openteamd`, is removed once the new one is loaded. `install.start()` loads the existing plist without changing it (`openteam start`). `install.blocked_projects()` asks the running daemon (`/api/state`) which project folders it cannot read.

`server/mcp.py` checks the types of all arguments against the tool schemas, so `"false"` is refused and never read as true.

**The files of the page.** `index.html` is sent with `/v/<mark>/` before the addresses of its scripts, styles and pictures, where the mark comes from the names, sizes and times of all files in `web/` (`server/http.py:_mark`). Modules load each other by relative addresses, so they carry it too, and what a module names itself goes through `asset()` in `parts/element.js`. With the present mark a browser may keep a file for good; with an old one, or none, it asks again.

**MCP revisions.** `/mcp` and `openteam stdio` serve both kinds of client. One that begins with `initialize` gets the revisions up to 2025-11-25 as before. A request of 2026-07-28 is known by `io.modelcontextprotocol/protocolVersion` in `params._meta` (or by `server/discover`, or that version in the header) and needs no handshake: it has to carry that and `clientCapabilities`; the methods are `server/discover`, `tools/list` and `tools/call`; every result has `resultType`, the two lists also `ttlMs: 0` and `cacheScope: private`. Over HTTP the headers `MCP-Protocol-Version`, `Mcp-Method` and, for a call, `Mcp-Name` must repeat the body (the bridge adds them), and a refused request has status 400, or 404 for an unknown method. The bridge sends nothing more for a request of this revision that was cancelled.

`plugin/` is what other programs install from the repository (`.claude-plugin/marketplace.json` at the root names it): the manifests, the MCP server as `openteam install` registers it, the skill `call-the-team`, and `server.json` for the MCP Registry. There is no `.agents/plugins/` in the repository, because Antigravity is not started in a project that has one.

## Files on the page

`projects/preview.py` turns a file into data for the viewer and never into HTML. Two routes, both for `owner` and `web`:

| Route | Answer |
|---|---|
| `GET /api/files/ID/preview[?sheet=N&from=ROW]` | a file of a message |
| `GET /api/rooms/ID/file?path=P&preview[&sheet=N&from=ROW]` | a file in the folder of a conversation; `path` is relative, absolute, or a bare name that only one file has |
| the same without `preview`, or with `&download` | the file itself; only pictures and PDF are shown in place |
| either preview with `&part=NAME` | a picture inside a document or notebook |

`kind` is `table` (`header`, `rows`, `from`, `total`, `counted`, `types`, `columns_cut`; a workbook also `sheets`, `sheet`, `letters`, `first`, `spans`), `text`, `code` or `markdown` (`text`, `language`, `cut`), `document` (`blocks`), `slides`, `image`, `pdf` or `none` (`why`). A file of the folder also has `path`, `masked` (secrets were removed from what is shown) and `held` (it is not sent as a file). Hidden files, names that `files.SECRET` matches and links that lead outside the folder are refused.

A PDF is the one download without the CSP `sandbox` (`routes.Download.framed`): the browser's PDF viewer needs that, and only the page may frame it.

On the page:

- `parts/text.js`: `markdown(text, context)` and `update(box, text, { live, ...context })` for text that is still being written (blocks that did not change keep their elements; new ones get the class `fresh`). The context is `{ open(path, line), picture(target, words), root, stamp }`.
- `views/panel/viewer.js`: `openFile({id, files?} | {room, path, line})`, `fileCards(files, {room})`, `fileContext(room, files, {root})`, `thumb(file, {onRemove})` with `.progress()`, `.done()`, `.fail()`, and `upload(file, onProgress)`.
- `parts/diagram.js` with `frame.html` and `frame.js`: Mermaid, SVG and HTML previews run in `<iframe sandbox="allow-scripts">`, which has no origin, under a CSP of its own with `connect-src 'none'`. They get their text by `postMessage`. Its two scripts carry `Cross-Origin-Resource-Policy: cross-origin`, because a frame without an origin could not load them otherwise.
- `vendor/`: Temml (formulas) and Mermaid, the only third-party JavaScript, pinned in `vendor/README.md`.

**Getting a program** (`agents/programs.py`). All of it from the page on this computer only. `GET /api/logins` has `missing`: `[{name, label, maker, plan, address, page}]`, the built-in programs that are not here. `POST /api/programs/install` `{harness}` fetches the installer that the adapter names, whole, and runs it with the shell it is written for; the request holds a name and nothing else. `GET /api/programs/flow` is `{state: none|working|done|failed|cancelled, harness, message}`, `POST /api/programs/cancel` stops it. One at a time. Afterwards the program is told about OpenTeam as `openteam install` does. Signing in the usual login is the sign-in of the accounts with `account: null`.

**A folder that is kept back.** A project in `GET /api/state` has `blocked`, a sentence or null, and `allow`, whether macOS is what keeps it. `POST /api/open-permissions` opens Files and Folders in System Settings, a fixed address, from the page on this computer only.

**Apple's command line tools.** Undo, changes and separate copies need git. On a Mac without it `GET /api/state` has `needs_tools` (for the page on this computer only), and the page shows “Install Apple’s tools” where that matters. `POST /api/apple-tools`, from this computer only, runs exactly `/usr/bin/xcode-select --install`, which opens Apple's own window; nothing of the request goes into it. The page then reads the state every few seconds until git is there (`folders.has_git` looks again after 30 seconds).

**Opened on this computer** (`projects/opening.py`). `POST /api/open` `{what: open|finder, file | room, path}`, from the page on this computer only and on a Mac only (`me.opens`). It resolves a path as the viewer does, so nothing hidden, nothing outside the folder of the conversation and nothing that is not in OpenTeam's folder of results. `open` takes documents, tables and pictures by their ending and their first bytes, and no file that names its own program in an extended attribute; everything else is only shown in the Finder.

## Routines, check-backs, search, interrupting

`crew/routines.py` owns `routines`, `routine_runs` and `checks`. A thread of the scheduler calls `core.routines.tick()` every second; tests set `core.routines.clock`. The next time is claimed in one transaction before anything starts. A routine starts through `core.say_in_thread` as `Principal("web")` with access `read` or `ask`, never `write`; its conversation is `web:routine-ID` or `web:routine-ID-TIME`. A check-back (seat tool `check_back`) continues its room through `core.work.wake`, with no more rights than the run that set it had and the room has now; it waits while the conversation is at work.

**What starts by itself.** A run that a routine or a check-back starts has `policy.auto`; `core._begin` asks `routines.marked` and refuses with `limit_day` when `limits.auto_per_day` (60) of them began within 24 hours. Both callers try again in 5 minutes, and a check-back that waits like this is not counted as missed. A conversation may look again 6 times in a row without a word of the person (`limit_chain`); `person_spoke` leaves out what a routine posts in the person's name, and the pull-request watcher counts the same way. A routine run that ends at a used-up limit is `limit` in the history and no failure.

**Looking first** (`crew/looks.py`). A routine with `look` asks no model at its time. `look` is `{"kind": "files", "paths"}`, `{"kind": "git", "ref"}` or `{"kind": "command", "run"}`; `looks.look(folder, spec, seen)` gives `{same, seen, told}` or refuses with `look_failed`. The history entry is `looking`, then `nothing` (entries in a row are one row with `looks`), `failed`, or a run whose prompt holds `told` inside a frame. `seen` moves only when that run has started, and the first look only remembers. Only a routine that looks first may run every 5 to 59 `minutes`. `look` is taken from the page on this computer alone, and a command runs outside every sandbox with the person's rights. A fetch is refused when the repository's own settings could start a program.

**Goals** (`crew/goals.py`). A routine with `until` (`{done_when, most, runs, still, last, said, next, word}`) stays in one conversation. Its runs have `policy.goal`, and only there does `submit_result` take `goal` (`going`, `reached`, `blocked`). After a run that ended `done`, `goals.ran` counts it and pauses the routine as `reached`, `blocked`, `circles` (3 runs of a member that may change files with the same files before and after and no task touched) or `most`. Only the person goes on or ends it, with `goals.decide` from the page of this computer (`done` is the end); `resume` and `run` refuse with `decide`. A check of the project runs by itself after `reached` only where `core.checks.automatic(project)` exists and says so.

**Repeat on a schedule** (the menu of the newest answer and of a conversation). `GET /api/conversations/ID/again` (the page on this computer) gives what the form of a new routine is filled with: `{name, text, to, project, access, place}`, from the first message of the conversation (the routine's own task where a routine began it). `access` is `read` or `ask` and never more than the conversation had. It saves and starts nothing; only `POST /api/routines` does.

**The web.** A routine has `web` (on unless switched off; `again` gives that of the conversation). Off, its new conversation has the web off, and its runs have `policy.web` false, which every turn holds, also for a member that reads the web otherwise; runs that they hand out and check-backs keep it.

**Allowed every time** (`crew/standing.py`). A run that a routine starts has `policy.routine`; the runs of its shared work find it over `parent_run`. An approval of a command there offers the scope `every`, and the yes puts `{key, command, folder, at}` into `routines.allowed`. `approvals.ask` then answers without a card: the same text in the same folder, for this routine. The scope is not offered for a command that `acts.sends_out` or `names_secret` knows, that has a variable, `~` or `..` in it, that has a word which `guarded` holds back, or whose card says anything that the module does not know; nor for edits and tools. Given on the page on this computer only, removed with `POST /api/routines/ID/allowed` `{remove: key}`, and gone when the routine gets another project or place.

**Proposed by a member** (`crew/proposals.py`). The tools `propose_routine` and `propose_skill` put a row into `proposals`; nothing reads that table but the page. A routine is for the project of its conversation, asks before changes only where the run may change files, and works in a separate copy where the conversation does. `_seen` looks at that again for the page and at the yes, so rights that were taken back in between are gone. Five may wait from one conversation; they go with it when it is deleted. `me.proposed` has the counts, `GET /api/proposals` all of it, `POST /api/proposals/ID` `{keep}` the answer: the page on this computer only, not the owner's token, which a coding agent has.

| Route | Purpose |
|---|---|
| `GET /api/routines` | `{routines, checks, targets}`; `targets()` says who besides the team a routine can be for |
| `POST /api/routines` | Make or change one (`id`); the page only |
| `POST /api/routines/ID/goal` | `{decide: yes\|no\|answer\|keep\|more\|stop, text}`: what the person says about a goal that waits; the page on this computer only |
| `POST /api/routines/NAME_OR_ID/run\|pause\|resume\|delete`, `POST /api/checks/ID/cancel` | The page and the owner, on this computer |
| `GET /api/search?q=` | one entry for each conversation, the best first: `[{room, name, title: [[text, hit]], archived, messages, seq, sender, at, line: [[text, hit]]}]`. `messages` is how many fit (0: only the title, and `line` is how it began); `seq` is null in an empty conversation |

`GET /api/conversations/ID` has `checks`, `GET /api/state` has `routines_stuck`, and an event of type `room` with state `routine` means both may have changed. The page opens a hit as `#room=ID&at=SEQ`.

`projects/search.py` keeps the FTS5 table `search` (rowid is `messages.seq`) with two triggers, and indexes older messages in the background (setting `search`). It covers the titles and everything said except OpenTeam's own notices, archived conversations too. Words that contain the one looked for, or are only like it (one wrong letter from 5 letters on, two from 8), are found in the list of all words of the index (`search_terms`) and count less. At least half of the words must be somewhere in the conversation. Without FTS5 it compares with `LIKE`.

`say` and `say_in_thread` take `now`. Then the running turn of each addressed member ends as `interrupted` (only the turn, not the run) and a new turn of the same kind is queued, with the message in `turns.told`; the session goes on and the note says that the last step may be half done. An interrupted turn does not count for the rounds or the result of its run. A queued turn gets the message with it, and a turn whose answer is handed in already is left alone.

A message of the person waits while its `seq` is in the `seqs` or `told` of a turn that never began; `core.room` returns both for each turn. `POST /api/messages/SEQ/now` does for it what `now` would have done, and `/take-back` removes it from those turns and returns `{text, files}` (scope `web`, refused with `too_late` once a member read it). The message stays in the transcript with the notice `interrupt.TAKEN_BACK` in reply to it, and `interrupt.withdrawn(room)` keeps both out of prompts and of `read_room`. An inbox turn that is left empty is deleted, so it does not count as the member's last turn.

A run that OpenTeam started (the message it began with is from `openteam`, or it stands in `routine_runs`) offers `submit_result` the argument `quiet`: there is nothing new. `core.room` marks a run `quiet` when every turn said so, it ended `done`, and it left no question, file, changed file or room of members. The page folds two or more quiet runs in a row into one row.

A routine may name `post`, a place from `GET /api/chats` (`door` or `door:channel`); its runs are delivered there (`deliveries.place`). The setting `tell_me` names one chat app that also gets questions, approvals and results of runs of five minutes or more from conversations of the page (`rooms.shared = 2`; `engine/posts.py`), switched by `POST /api/channels/APP/tell {on}`.

## Changes: remarks and seen marks (`projects/folders.py`, `web/views/panel/changes.js`)

`GET /api/rooms/ID/changes` gives each file its `parts` and `seen`. `POST /api/rooms/ID/seen {path, hashes, on}` (scope `web`) keeps the marks in the table `seen(room, path, hash, at)`, so it holds on every device and goes when the lines change. Remarks on lines stay in the browser (`localStorage.remarks`, by conversation) until they are sent as one ordinary message through `/api/thread`, each as `path:from-to`, the quoted lines and the words. In a folder that is no git repository `/changes` has `git: false` and `kept`, with `why` when there is no record. Its `files` are what the team changed in this conversation (or in `run`), from the state before the first change to now; `runs` is `[room, run]` of each work that changed something, `apart` and `left` are `[name, why]` of what was changed without a copy and of what is never kept (`more`: how many are not listed). Another module adds a part to the panel with `hooks.changesParts.push((box, room, changes) => ...)`: it gets an empty box, the room and what `/changes` answered (with `run`, or null), each time the panel is drawn.

## States of files (`projects/states.py`)

Everything through which OpenTeam changes a folder has a row in `edits` (a turn that may write, a task that is joined, `settle`, "Undo these changes"), with the files before and after it as commits under `refs/openteam/e/ID/a` and `/b`: `begin(room, turn=|task=)` before it, `end(id)` while the folder is still held. A change that changed nothing leaves no row. Without a state (more than 200 MB unknown to git, more than 20 s, a crash in between) `why` says so in words that follow a colon. `tick` removes them after 60 days; deleting a conversation removes its states at once (`forget`).

`fit(top, now, [(from, to), ...]) -> (state, names)` takes changes out of the state `now`, the latest first, and never restores a folder as it was. A file that is as the change left it becomes what it was; one that was changed since is joined with `git merge-file`; when both changed the same place, or it is no text, it stays whole and is named. `lay(top, now, state)` then writes the files that differ. "Undo these changes" (`take_back`) is all or nothing. `held(folder)` keeps everybody else from writing there meanwhile.

**A folder that is no git repository** (`projects/records.py`). The same rows, commits and rules, in a git directory `records/HASH/` of OpenTeam's folder that has the person's folder as its work tree. `states.git`, `states.state` and `states.top_of` choose by the folder: `records.of(folder)` is None where `.git` lies in it or above it, and in OpenTeam's own folder. **`folders.git`, `folders.state`, `folders.top_of` and `folders.tree` know nothing of records**, so copies, branches, pull requests and the validity of checks stay for repositories, and `turns.tree` and `runs.tree_before` are `{}` in such a folder. Whoever wants to know what a turn or run changed there asks `states.did(cwd, turn=|run=)`.

- `git` runs there without the person's settings, without `GIT_*` of the environment, and with `info/attributes` that switch off every conversion, so a file comes back byte for byte.
- OpenTeam walks the folder itself (`_look`) and hands git the names. No link is followed; a link is kept as a link. System files that come and go (`NOISE`) are passed over.
- What is not kept stands in the tree under its name with the mode `160000`, which git uses for a repository inside another, and in place of a commit a mark: the reason, the size and a hash of the time (`_mark`). So a change to it is a difference, `fit` leaves it alone by the rule that it has for such entries, and `states.not_kept` says why. For a folder there is only the reason: what happens inside is not seen.
- Not kept: names that look like secrets (`files.SECRET`, `KEYS`; a `.key` that is a zip file is a Keynote presentation), hidden files and folders, files above 50 MB, files and folders that are only in the cloud (`SF_DATALESS`; they are never opened or listed, because that would download them), repositories inside, folders of programs (`node_modules`, a Python environment, a photo library, an app), and what cannot be read. No record at all: the home folder or one above it, `~/Library`, more than 20,000 files or 1 GB together, less than 1 GB free on the disk, no git. Then `edits.why` says so, and the person gets one notice.
- `state(top, seconds, like)`: with `like`, a file that was only in the cloud in that state and has the same size and time is taken as it was there, since somebody only opened it.
- The first state copies everything into one pack (60 s at most). Later ones read only what changed: the index stays in the record. One lock for each record. 5,000 files of 500 MB took about 5 s the first time and 0.3 s before and after each later turn. A turn that only reads makes no state.
- `States.tick` drops states after 60 days and then tidies the record; above 5 GB the oldest half of the states goes, and their rows keep the reason. A record goes with the last conversation in its folder, or is emptied when no state is needed. `HEAD` is written once: its time says since when every change is known (`since`).
- A folder that became a repository since, or was one, cannot use its older states (`reached`), and says so.

## Going back (`engine/backs.py`)

A point is the number S of the last message that still counts. A member goes back when it had a turn that ended after S, because a turn is the only way in which it hears anything. `moves` says how: `keep`; `copy`, in a copy of its session made at the mark of its last turn before S (`seats.copy_of`, which `prepare` hands to the runner as `TurnSpec.copy_of`); `fresh`, with the reason, when there is no mark or its model, login or sub-agents changed; `new`, when it had not worked yet. The old session is never changed. A copy that fails is started fresh once, with a notice.

What is set aside keeps its rows in `messages`, `turns`, `runs`, `tasks` and `rooms`, with the number of the `backs` row in `aside`. `db.py` puts views of the same names before these tables that leave such rows out, so every query sees only what counts. **A query that must see everything names the table: `main.turns`.** These do: use and limits, the lookup of one turn or run by its number, the end of turns after a crash, deleting, and the search of the page, which labels what it finds.

**A step inside an answer.** `states.after_step` keeps the files as a finished step of a writing turn left them (`steps.saved`, below the refs of its `edits` row), in a thread of its own. There is none when the next step has begun, another one is at work, or the folder takes longer than a second. `/back` with `step` moves only the files, for every program alike, since only one of them can cut its memory there; the member is told. `/api/rooms/ID` marks such a step with `back`.

The order is: state of the files saved, `backs` row `doing` with the state to reach, files, then all marks in one transaction. `recover` puts the files back when it finds a row `doing`. Files are refused while another conversation writes there; a files-only step (`what="files"`, `who`) changes no session and sets nothing aside. Undo works until somebody writes or works in the conversation. `team_status`, `team_result` and `read_transcript` say `went_back: {to, at, messages}`.

On the page `views/conversation/back.js` has the menu of a message (`moreOf`), the one form for going back, editing and trying again, and the row that stays (`backRow`). `timeline()` in `talk.js` puts that row in the place of the notices to the members (`backs[].seqs`). A message that is sent again keeps its receivers, files and way of working.

## Branches (`engine/branches.py`)

A branch is a conversation of its own, made from the rows of the original up to the point. `rooms.branch_of` names the room it came from, `branch_seq` the last message that both share, `start` the commit with which its files began. Its messages are copies: `messages.copied` is the number of the original, and they have no `run` or `turn`, so nothing is counted twice; the search leaves them out as long as the original is there, and `read_room` finds them by their old number too. Tasks, runs, questions and check-backs are not taken along, and `branch` works while the original is at work.

Every member with a memory goes on in a copy of its session (`_move(branch=True)`), because two conversations never share one. `seats.born` keeps the copy with which it began, its reading mark and the messages it had been given (`had`), so that nothing is handed to it twice, and so that going back to the first message of a branch works. The note of the copy tells it the new folder, and that what was handed out or sent in the original stays there.

The files are those of the point: the state before the first change in that folder after it (`edits`), else the files now, in a separate copy whose first commit is that state. `keep` is one `backs` row of the kind `keep`: `states.fit` takes out what the original changed since the point and puts in what the branch changed since `start`, or refuses with the names of the files. Afterwards `start` and `branch_seq` move on, so a second `keep` brings only what is new. A point in the part that a branch shares with its original is looked up there (`_source`).

On the page `views/conversation/branches.js` has the entry in the menu of a message, the rows at both ends and the comparison.

## Memory (`crew/memory.py`)

Under `memory/` in the data folder: `everywhere.md`, and for each project a folder with `memory.md` (the lines every member is given), `notes/NAME.md` (longer notes) and `index.md`. A project's lines may have 6,000 characters, `everywhere.md` 2,000, a note 12,000, and a project 100 notes. The one file that a project had before is moved into its folder at start. No writer cuts a file: `read` returns the whole of it (200,000 characters as a guard, and beyond that nothing may write), and a text over the limit is saved only when it is shorter than the one before. Only the copy for the prompt is cut, in whole lines and saying so. `memory_history` keeps each change with its `path` (of a note), `run`, `why` and `seq`, the newest message of a person at the time.

**Notes** (`crew/notes.py`) are Open Knowledge Format 0.3 files: frontmatter, then text. Only the top-level keys in `KEYS` are read, and every other line stays as it stands. A name has small letters, digits and hyphens; a link on the way is refused. A prompt has the titles; `recall {note}` returns one.

**Saving.** The tool `remember` (members, and the person's own agent) takes a line or a note, and `replaces`. It counts at once, can be undone, and leaves a notice for the person. The setting `memory_saves` is `auto`, `ask` or `off`; `off` hides the tool.

**The gate** (`crew/gate.py`) says why a save has to wait. It is code only, and looks at the whole family of the conversation, its parent and what it was branched from, because a session keeps what it read. The first reason wins: `others` (others read it, a link from somebody else, an agent on another computer, or a frame with other people's words), `web` or `tools` (a step of that kind really ran; OpenTeam's own tools make none; a turn with as many steps as are kept counts as `tools`), `own agent` (the person's own agent saves, gives tasks or does them). Then `asked`, and `many` after five saves in one run. That the web is allowed does not count.

What waits is in `memory_proposals` (at most 20 for a project, for 14 days) and in no prompt. The notice of a save or of a wait goes to `["human", "openteam"]`, which neither a prompt nor a member's `read_room` takes.

**The prompt.** A member that begins gets everything. A session that goes on gets only what changed since `seats.memory_given`, and everything again after a turn that did not end well and at every 20th turn, since a CLI may have compacted it away. `everywhere.md` is left out where others read the answers. A member in such a conversation is not started with a CLI whose own memory cannot be switched off (`TurnSpec.others`).

**Tidying.** `tick` starts a read-only run of the lead where a project's lines are over 80% of the limit, at most once in seven days, unless the setting `memory_tidy` is off. Its `remember_rewrite` always waits.

| Route | |
|---|---|
| `GET /api/memory?project=` | Lines, notes, what waits, earlier versions, settings |
| `GET`, `POST /api/memory/note`; `POST /api/memory/note/remove` | One note |
| `POST /api/memory/settings` `{saves?, tidy?}` | Only the page on this computer |
| `POST /api/memory/ID` `{keep, text?}` | The yes or no; only the page on this computer |
| `POST /api/memory/seen` | Ends the marks of what is new |

The other routes (write, add, take out, erase, history, tidy, the copy in the repository) are listed at the end of `memory.py`.

## Findings (`crew/findings.py`)

In a group's check, `submit_result` also takes `points` (at most 20: `title, file, line, end, why, fix, weight`), and in a later check `settled` (`id, state, note`; state `repaired` or `still`). They are kept in the table `findings` over the conversation's family of rooms. The lines quoted (`quote`) are read from the file by the server; a path outside the folder or a line that is not there keeps the point without a place. `findings: "some"` without points works as before. `/changes` returns them with `at`, the line where the quote stands now, or null. `POST /api/findings/ID/dismiss {note}` (scope `web`) sets one aside; it and its reason are told to later checks, and a point that repeats it is set aside at once. When the group ends, a notice gives the count. That two members report the same place is not treated as proof.

## Reading in order (`crew/orders.py`)

The parts of a diff are its hunks, `file#1`, `file#2`; `views/panel/order.js` cuts patches the same way. `POST /api/rooms/ID/order {to, run?}` (scope `web`) sends that member an ordinary message of the person and notes the offered parts in the table `orders(room, run, tree, parts, seq, seat, steps, at)`. The turn that has this message gets the parts in its prompt and the tool `order_changes(steps: [{title, text, parts}])`, at most ten steps; a part that was not offered or stands twice is refused with the list. `/changes` returns `order` (`pending`, or `steps` naming parts by file and hash, and `current`). The page draws every step from the diff and adds all that no step names as "The rest". `tree` names the state of the files that was ordered; another state is shown as an order for an earlier state.

"Seen" is now kept for each part: `/changes` gives each file `parts: [{id, hash, seen}]` and `POST /seen {path, hashes, on}` marks them, so the list of files and the reading order agree. A part's hash is of its lines, not their numbers.

## Checks of a project (`projects/checks.py`)

`core.checks` is a `ProjectChecks`. A project has a `setup` command and up to six `checks` `[{name, command}]`. `projects.json` holds `{NAME: FOLDER}` or `{NAME: {folder, setup, checks, after_join}}`, and `[projects.NAME]` in `config.toml` may do the same and wins. `config.load()["projects"]` is still `{name: folder}`; `config.project(name)` gives the rest.

They run with the person's rights and outside every sandbox, so a click on this computer starts one: `POST /api/rooms/ID/checks/run` `{names?, setup?}` takes names, never a command. Members that may change files are told the commands and run them in their own sandbox. The tool `propose_check` only adds to the setting `check_proposals`.

There is one exception, which the person switches on for a project in the dialog of its checks (`after_join`, off at first, saved by the same route). Then `run_here(room, names?)` runs them after each join of shared work, in the calling thread and in the copy of the team only: the setup once before the first ones, never in a copy of a stranger's code (`by_itself(room)` says which may run). It takes away what the commands changed or left behind in that copy. The rows are those that the Checks panel shows.

A row of `check_runs` keeps `tree`, the id of the state of all files before it (`projects.files_tree`), and `after`, the one behind the last command of the same click unless a member wrote meanwhile. A result is `current` while the files are in one of the two states.

| Route | Purpose |
|---|---|
| `GET /api/projects/NAME/checks`, `POST` the same `{setup, checks, after_join?}` or `{forget: ID}` | What is saved and proposed; changed by the page on this computer only |
| `GET /api/rooms/ID/checks` | `{project, copy, running, files, setup, checks: [{name, command, last}]}` |
| `POST /api/rooms/ID/checks/run`, `/stop` | The page on this computer only |

## Pull requests (`projects/pulls.py`, `projects/github.py`)

`core.pulls` is a `Pulls`. It works from a separate copy only, on the copy's own branch, while nobody works there. `projects/github.py` holds every call to the network: `gh` with the sign-in of the person (`OPENTEAM_GH_BIN` names another program, for tests), and git over https with `gh auth git-credential`. `gh` never runs inside the repository. No token is read.

`preview` asks GitHub and gives everything the dialog shows: `{head, tree, branch, base, bases, repo, public, address, ssh, login, commits, files, careful, secrets, checks, pull, title, text, writer, written}`. `tree` is the state of all files, so `head` and `tree` together name exactly what the person sees. `send` makes the preview again and stops with `changed` if one of the two is another now. It then commits that tree (`commit-tree`, so nothing that is written meanwhile gets in), pushes that commit without force, looks for an open pull request of the branch, and opens one only when there is none. The address of a pull request is taken only from an answer of `gh`. After a failure it looks again; when nobody can tell, it says so (`unclear`).

It is refused when `redact()` finds something in the added lines of the change, in a commit that was not sent before, in a commit message, the title or the text (`secret`); when the repository's own settings could start a program or lead elsewhere (`config_diverts`, see `github.origin`); and when a file under `.github/workflows`, one that `approvals.guarded` knows, or one that could not be looked through was not ticked (`careful`).

"Let Codex write it" starts an ordinary run in which that member only reads. `rooms.pull_text` is the number of that run; its answer begins with `Title:`.

| Route | Purpose |
|---|---|
| `GET /api/rooms/ID/pull?base=` | The preview |
| `POST /api/rooms/ID/pull` `{head, tree, title, text, base, draft, careful, pull, request_id}` | Send. `pull` is the number of the open one that only gets new commits |
| `POST /api/rooms/ID/pull/write`, `GET /api/rooms/ID/pull/text` | Let a member write the text, and how far that is |

All four are for the page on this computer (`web`, `here`): not for the owner's token, a member, a phone or a chat app. `pulls` holds one row for each pull request of a conversation, and `GET /api/conversations/ID` lists them as `pulls`.

**What comes back (`projects/pullwatch.py`).** `core.pull_watch` asks `gh` in a thread of the scheduler: every 2 minutes while checks run, else every 10, more slowly after a refusal, and no more once it is merged, closed or without a change for three days. `pulls.data` is the last answer in our form; `parts`, `tone` and `next` of `shown()` are worked out from it, without a model. `pull_events` (unique by `key`) holds each failed check of a commit and each comment. `told` is set in the transaction in which a run begins with it, so a restart loses and doubles nothing.

A wake is a row in `checks` with `about` `{pull, head, checks: [event], comments: [event], person?, why?}`, and `core.work.wake` starts it with the rights that the member had. By itself that happens only while `pulls.auto` is on (off at first), and only for a failed check or a comment of an owner, member or collaborator who is no bot: once per failure and commit, 3 times per commit, 10 times for comments, 5 times in a row without a message of the person. Comments, logs and names go into one frame (`wording`). Nothing is sent by it.

| Route | Purpose |
|---|---|
| `GET /api/pulls/ID` | Everything for the panel, with checks and comments |
| `POST /api/pulls/ID/look`, `/seen` | Ask GitHub now; the comments were read. Page and phone |
| `POST /api/pulls/ID/ask` `{what: repair\|why\|comment, event?}` | Send the member to it. From a phone each change needs a yes |
| `POST /api/pulls/ID/auto` `{on}`, `/ready` `{head}` | The page on this computer only |

**From a link (`projects/links.py`).** An address of one issue or pull request in the text of a new conversation is read with `gh` (`core.links.read`), and the page shows a card. What was read stays in memory for an hour under the `id` of the answer, and `start` uses exactly that. It goes behind the message as `## What GitHub says`, in a frame; the page cuts it off there. For a pull request, `start` fetches the commit that was shown to `refs/openteam/pull-N` and makes a copy from it, on `openteam/review/N-…`. `links.strange(room)` knows such a copy by that branch: each change there needs a yes whatever the access is (Codex still runs what its read-only sandbox lets it), setup and checks are refused (`not_yours`), no `.worktreeinclude` files are copied, and no pull request can be sent from it. Its row in `pulls` has `kind` `review`.

`review` and `send` are for "Send as a review…". The findings are the open rows of the table `findings` of the conversation. A finding on a line that the change shows becomes a remark there, any other goes into the text. The event is always `COMMENT`. When the pull request has another commit than the one that was read, nothing is sent (`changed`).

| Route | Purpose |
|---|---|
| `GET /api/link?url=` | `{id, kind, number, url, repo, title, state, draft, author, comments, projects, room}`. Page and phone |
| `POST /api/link/start` `{link, origin_ref, text, to, project, access, lead, files, web, request_id}` | The first message. Without `project` only the text of GitHub goes along. Page and phone |
| `GET`, `POST /api/pulls/ID/review` `{head, text, findings: [{path, line, end, text}], request_id}` | What would be sent, and sending it. The page on this computer only |

**Commands that send.** `acts.sends_out(command)` knows usual ways out (`git push`, `gh pr create`, `npm publish`, `curl -d`, `scp`). `approvals.ask` then sets `detail.sends`, and the card on the page says so. It is a hint and decides nothing.

**What others ask for** (`engine/waiting.py`, table `waiting`): `POST /api/waiting` (chat apps: a colleague's message in a project channel), `GET /api/waiting`, `POST /api/waiting/ID {do: run|ignore}`; at most 20 per channel, 7 days; a run is `say_in_thread` with the person's rights in that place. `projects/github_in.py` asks `gh` every three minutes for comments and labels of insiders (setting `github_in`, `GET/POST /api/github-in`); `GET/POST /api/waiting/ID/reply` shows and sends the answer. Events: `room` with state `waiting` or `tool`. `say_in_thread(..., earlier=[[who, text]])` adds up to six quoted lines of a thread.

## Phone access (`server/remote.py`, `server/qr.py`)

- A second listener (`PhoneServer`, `[remote] port`) with its own `Host`, `Origin` and identity checks. `Door`, started by the daemon, opens and closes it as `~/.openteam/remote.json` says.
- `GET /api/remote` has `step`, the first of the setup that does not hold: 0 Tailscale installed, 1 signed in (also when it does not answer), 2 name and certificate, 3 all do. The page shows these as steps and asks again while one does not hold.
- A phone's session is in the table `devices`, not in `tokens`. Its principal is `Principal("web", device=ID)`, and `state` has `device`.
- A phone may POST only what `PHONE_POSTS` names; any other route that changes something is refused without being listed. `here=True` closes a route to phones for GET too. Core refuses it more than one-time approvals and more than read access.
- `notify(core, "waiting" | "ended", room)` tells the paired phones and sets what `GET /api/notice` returns. `Door` calls it from the events table, outside every transaction.
- On the page, `here-only` hides an element on a phone. `hooks.stream(source)` and `hooks.reconnect()` are for the live stream.

## The Mac app

`openteam app install|remove` (`system/app.py`) compiles `system/macapp/*.swift` into `~/Applications/OpenTeam.app`, bundle id `com.openteam.app`. `Info.plist` holds `OpenTeamCommand` (`[python, script, "open", "--no-browser"]`), `OpenTeamEnvironment` (`OPENTEAM_HOME`, `OPENTEAM_PORT`) and, for a trial only, `OpenTeamDownloads`. The app relies on: the first line that the command prints is the link; `GET /health`; the cookie `openteam`; `GET /api/at-work` and `GET /api/notice` with it; `#gate` of the page, shown when not signed in; `#new`, `#settings`, `#work` and `#room=ID`; and `OpenTeamApp` in its user agent. See [MAC-APP.md](MAC-APP.md).
