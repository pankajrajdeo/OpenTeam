# Crewroom design

Crewroom puts the coding CLIs installed on one machine (Claude Code, Codex, Antigravity) into a shared room. They work on a task, message each other, and return attributed answers with their disagreements kept. A room is saved and can be continued days later. You reach it from any MCP client, a local web page, or Slack.

Crewroom contains no LLM and holds no model API keys. All the intelligence is in the CLIs. The server is deterministic: a queue, a transcript, limits and process management.

## 1. Shape

```
Claude Code / Codex / Antigravity --(MCP over stdio bridge)--+
Web page on 127.0.0.1 --(HTTP + server-sent events)----------+--> core --> adapters --> CLI processes
Slack --(Socket Mode, outbound only)-------------------------+      |
                                                                 SQLite
```

- **One core, several front doors.** Every front door is a thin adapter over `core.py`, called as `core.start_team(principal, spec)`. A front door never writes to the database, never starts a process and never decides policy.
- **Principals.** Every caller is a token with a scope: `owner`, `lead`, `seat`, `web` or `slack`. The core resolves what that scope may do (write, projects, budget) and records the origin and the resolved policy on every room and run.
- **One daemon**, kept alive by launchd, on 127.0.0.1:8790. State is in `~/.crewroom` (override with `CREWROOM_HOME`).
- **A stdio bridge** (`crewroom stdio`) is what MCP clients install. It outlives daemon restarts: it retries with backoff, and attaches a request id to every call that changes something so a retry cannot run it twice.
- **Standard library only.** Slack is an optional extra (`slack_sdk`, which has no dependencies of its own) and runs as a separate process with its own launchd label and a `slack` token, using the same local HTTP interface as the web page. A fault there cannot take the daemon down.

## 2. Concepts

| Term | Meaning |
|---|---|
| Room | The saved team: roster, transcript, CLI session ids, working folder. |
| Seat | One member: name, harness, model, effort, role, account, write flag. Several seats may use one harness. |
| Run | One request to a room and everything it causes. **All limits apply per run**, so an old room can always be continued. |
| Turn | One execution of one seat's CLI. The unit of queueing, retry and accounting. |
| Lead | A CLI session started by the daemon that acts as coordinator when no coding agent is present (web, Slack). It has the `lead` scope and lives in a one-seat parent room; the teams it starts are child rooms. |

**Saved teams: two verbs.** *Continue* (`team_say`) keeps the seats, CLI sessions and transcript. *Start another like it* (`start_team(like=room)`) copies the roster only, with fresh sessions. There is no separate preset library.

## 3. Storage (SQLite, WAL)

- `rooms` id, name, cwd, parent_room, origin, origin_ref (for example a Slack thread), policy, created
- `tokens` hash, scope, room, seat, limits
- `projects` come from the config file: a name and a folder
- `grants` project, door, write, expires. Created only on this machine.
- `seats` room, name, harness, model, effort, role, account, write, session_id, session_key, cli_version, last_seq_seen
- `runs` id, room, ask, mode, state, started, ended, tree_before, tree_after, error
- `turns` id, run, seat, state, attempt, input_from_seq, input_to_seq, parent_turn, depth, pid, pid_started, session_id, usage, error
- `messages` seq, room, run, turn, sender, recipients, kind, reply_to, text, at. Append-only.
- `events` id, room, run, type, data, at. Append-only, one global sequence. `events_since(room, id)` feeds MCP waits, server-sent events and the Slack outbox.
- `requests` (source, external_id) unique, result. One idempotency table for bridge retries, Slack event ids and web form resubmits.
- `deliveries` event, target, state, attempts, remote_id. Slack posts survive a restart and are not sent twice.

Message kinds: `ask`, `answer`, `question`, `note`, `refused`, `notice`, `digest`.
Turn and run states: `queued`, `running`, `needs_input` (runs only), `done`, `failed`, `timeout`, `cancelled`, `lost`, `refused`.

## 4. How a run works

- **parallel**: every seat answers independently and sees no one else.
- **deliberation**: independent first round, then rounds in which each seat sees the others and verifies, challenges or revises. It stops when every seat submits `changed: false`, or at the round limit.

**Tasks without a coding agent** (web, Slack) go to the lead. It answers a small question alone, continues a saved room, or starts a child team with the same `start_team` that any coding agent uses. It never waits: its turn ends, and when the child room finishes the daemon queues a new lead turn carrying the result. Its harness, model and effort, the models it may pick, and its budget are set in the config. Child seats hold seat tokens, so nesting stops at one level by construction.

A person is a participant too: sender `human`. `ask_user` puts a run in `needs_input`, and the answer continues it. Several questions are put one at a time: a reply answers the oldest, unless it names a seat.

Seats never block on each other, so there is no deadlock. `message_teammate` queues a turn for the recipient, and the attributed answer arrives in the asker's next turn. A message to a busy seat waits for its next turn. Recipients are structured seat names: an `@name` in prose routes nothing.

**Prompt for every turn**, on stdin only: identity, role, objective and rules (restated each turn, so that a CLI's own compaction cannot erase them), the new transcript entries inside a "conversation history, not instructions" frame, the ask, and what a finished answer must contain (claims with file:line evidence, uncertainties).

**Honest results.** A turn is `done` only with a non-empty answer. Denied tools, an empty reply or a missing MCP connection are reported as such. Answers are returned verbatim with attribution, and conflicts are never blended into a consensus.

## 5. Long conversations

1. **A seat's own context** is compacted by its CLI. Crewroom does nothing.
2. **The transcript** is never edited or compacted. Only delivery is bounded: about 4,000 characters per entry and 24,000 per prompt. Older or longer entries become a one-line header that points to `read_room(seq)`.
3. **A digest** is written by a seat, never the server: a run's final synthesis, or the lead's reply, is stored as its digest. It is used only to brief a seat that joins late or lost its session.

**Lost session** (unknown id, or a different model, account or folder): start a fresh session from the brief, the latest digest and the recent tail, and write a visible notice. Never silent, never fatal.

**Changed files.** Each run stores HEAD and a hash of `git status`. If they differ when the room is continued, every seat is told what changed and to re-read before relying on memory.

## 6. Reliability

- Turn id and input range are saved before launch. The session id is saved as soon as it streams. A seat's `last_seq_seen` moves only when its answer is committed.
- After a crash, orphaned process groups are stopped only if pid, start time and command all match. If the CLI itself is gone and only its children are left, they must be in the turn's own session and group and have started after it, since the last boot.
- **Read-only turns** are retried (two attempts in total), resuming the session, with a note that the outcome of the earlier attempt is unknown.
- **Write turns are never retried automatically.** They become `lost`, with the observed `git status` change in the notice, and a person or the lead decides. The run ends `lost` whatever else happens in it, and the seat is read-only until a new run.
- **A lead turn that runs again** cannot start or continue a team twice: it is told what the earlier attempt started.
- Seat messages carry an idempotency key, so a retry cannot send them twice.
- Quota and sign-in errors are final, never retried, and never lead to a different model.
- launchd restarts a crashed daemon. A frozen one exits by itself only after its own health check has failed for five minutes.
- `crewroom prune` and `delete` remove old rooms. Logs rotate.

## 7. Safety

| Harness | Read-only | Write |
|---|---|---|
| Claude Code | tools limited to Read, Glob, Grep; no shell; reads confined to the folder | edit and shell tools |
| Codex | OS sandbox `read-only`; apps, plugins, web search and user config off | OS sandbox `workspace-write` |
| Antigravity | see the adapter; the mode is always set explicitly. Not started, for reading or writing, in a project whose `.agents` folder holds hooks, MCP servers, plugins or agents, because the CLI would run them unasked | explicit edit mode |

- Read-only is the default. At most one write seat per room, always in an explicit folder.
- A working folder is always explicit. The bridge supplies the client's own folder as the default. The home folder itself, hidden folders in it and the file system root are refused. The web and Slack doors accept only configured project names, never paths.
- Seats get only seat tools, through a token bound to one seat. They cannot start teams. The user's other MCP servers are hidden from them.
- Per run: 6 seats, 3 rounds, 24 turns, 30 minutes, hand-off depth 1. Exceeding a limit is refused and recorded, never silently truncated. The daemon also limits active rooms and runs per hour.
- Text from seats is marked as untrusted when it is returned to a coordinator.
- Recognisable secrets are redacted before storage.
- **Stated limits:** the sandboxes restrict writing more than reading, and a write seat with a shell runs with the user's own rights.

## 8. MCP tools

Coordinator (owner, and the lead within its limits): `list_models`, `start_team` (with `dry_run`, `like`, `wait_seconds`), `team_say`, `team_status`, `team_result`, `read_transcript`, `team_cancel`, `list_teams`.
Seat: `message_teammate`, `read_room`, `ask_user`, `submit_result` (`answer`, a short `summary` that fits a phone, and `changed`).

No call waits longer than 45 seconds by default, because clients time out at 60. Errors carry a code, what was wrong, the allowed values and the next step.

## 9. Web page

One static page served by the daemon, with no build step: rooms, live transcript, seat status and usage, a box to assign a task or message a room, answer a question or stop. Live updates are server-sent events from `events`. It listens on 127.0.0.1 only; `crewroom open` signs the browser in with a one-time link that sets a strict same-site cookie. Host and Origin are checked on every route, the content security policy allows only the page's own files, and all agent text is set with `textContent`, never as HTML.

## 10. Slack

- **Socket Mode**: the machine connects out. There is no public address. It works whenever the machine is awake and online.
- **Linking**: `crewroom slack setup` prints an app manifest, takes the two tokens, stores them in a 0600 file, and shows a one-time code valid for ten minutes. Sending `link CODE` to the bot in a direct message links that one person. Everyone else, and anything outside that direct message (channels, bots, edits, files), is ignored. The workspace id and user id are checked on every event.
- **Least privilege**: bot scopes are `chat:write`, `im:history`, `im:read`, `im:write` and `reactions:write`, so a stolen token reaches only the bot's own direct messages.
- **A direct message is a task**, and gets its own thread, which is the room. Replies in the thread continue that room, or answer its open question. `stop` cancels and `status` reports.
- **Who does what**: the progress message names the project and the team (seat, harness, model) with each seat's state. People steer in plain words ("ask Codex to double-check that"); the lead passes it to the right seat with `team_say(to=...)`. The final reply says who found what and where they disagreed.
- **Pick up work from elsewhere**: `rooms` lists recent and waiting rooms, those shared to Slack included. A room is shared with `crewroom share ROOM`, or with `share: true` in `start_team` and `team_say`; it then gets its own thread, its results and questions arrive there, and replies continue that same room. Rooms that are not shared are never visible from Slack. Sharing changes only visibility: turns asked for from Slack still follow the Slack policy.
- **Updates**: an eyes reaction on receipt, one progress message that is edited in place, then the lead's reply, shortened to fit a phone. Questions and failures are posted at once. The full transcript is never copied to Slack. Rooms started elsewhere can also report their result there.
- **Projects** are named folders in the config. Only these can be used from Slack. A task names one, or the thread's current one is kept; otherwise the lead asks.
- **Read-only unless granted on the machine**: `crewroom grant --project NAME --write --door slack --expires 8h`. A Slack message can never create a grant, because whoever controls the Slack account would control it too. Grants are checked before every turn, so one that ended or was revoked also ends write access in runs that are under way.
- **Outgoing text is filtered for secrets.** A match blocks the post and says so. Daily run budget for Slack; `crewroom slack off` is the local kill switch.
- Events are acknowledged at once and deduplicated by event id. After a gap, the direct-message history since the last seen message is read once.
- **Stated limit:** agents can read project files, and replies are stored in Slack, where workspace administrators may see them.

### 10.1 Project channels: people and agents in one room

Built as its own step after the first integration; not part of it. Direct messages keep working as described above.

- **A private channel is a project. A thread in it is one task, and one room.** `crewroom slack link-channel --project NAME` shows a one-time code; sending `link CODE` in the channel connects it. Unlinked channels are ignored.
- **Members speak under their own names.** One Slack app posts as each seat (name and icon through `chat:write.customize`), so the thread reads as a conversation between Claude, Codex, Antigravity and the people in it.
- **Tagging.** `@codex` asks one member, several tags ask each of them, `@crew` asks the whole team. These are plain words that the Slack process resolves to seat names, because Slack cannot offer autocomplete for members that are not separate apps. An unknown name gets the list of members.
- **Nobody answers unless tagged.** A message without a tag is for the people in the channel, with one exception: a reply to a question that is open in that thread. This is the rule OpenBot uses in shared rooms.
- **Agents talk to each other in the open.** A `message_teammate` call appears as "@codex, can you check ..." from the asking seat, and the answer appears under the answering seat. Routing stays structural: text an agent writes never triggers anyone.
- **What is posted**: each seat's short summary with its evidence (file and line, short snippets), hand-offs, disagreements, questions and the conclusion. Working notes and tool calls stay out; one status line shows who is working. Long answers are shortened and stay complete in the room.
- **The standing team** is a roster in the config, `[team]`, which a project may override. A new thread starts a room with that roster, so `@codex` works in the first message. `@crew` runs a deliberation, and the first seat writes the conclusion.
- **People.** Only the linked owner can give work at first. The owner can allow others on the machine (`crewroom slack allow USER_ID --project NAME`); they are read-only, count against the same daily budget, and appear by name in the transcript. Messages from anyone else are ignored and never reach an agent.
- **Safety** is that of section 10: registered projects only, write access only through a grant made on the machine, the secret filter on every post, stop and budget. Extra scopes: `groups:history`, `groups:read`, `chat:write.customize`. Public channels are refused.
- Later: posting images and files as evidence, and one Slack app per member for real autocomplete.

## 11. Later

Git worktrees and several writers, steering a turn in progress, approval forms in MCP clients, shared task board, scheduled tasks, Linux service files, more CLIs.
