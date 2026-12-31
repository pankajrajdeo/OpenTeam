# OpenTeam design

In OpenTeam, people and coding agents work together as a team on a project. The agents are the coding CLIs installed on one machine (Claude Code, Codex, Antigravity), and they share a room. They work on a task, message each other, and return attributed answers with their disagreements kept. A room is saved and can be continued days later. You reach it from any MCP client, a local web page, Slack, or (as a preview) Microsoft Teams.

What differs between the CLIs is declared on one class per CLI ([ADAPTERS.md](ADAPTERS.md)). The core asks what a harness can do and never looks at its name. A harness without an enforced read-only mode can only be a seat that may write.

OpenTeam contains no LLM and holds no model API keys. All the intelligence is in the CLIs. The server is deterministic: a queue, a transcript, limits and process management.

## 1. Shape

```
Claude Code / Codex / Antigravity --(MCP over stdio bridge)--+
Web page on 127.0.0.1 --(HTTP + server-sent events)----------+--> core --> adapters --> CLI processes
Slack, Microsoft Teams --(socket mode, outbound only)--------+      |
                                                                 SQLite
```

- **One core, several front doors.** Every front door is a thin adapter over the core (`engine/core.py`), called as `core.start_team(principal, spec)`. A front door never writes to the database, never starts a process and never decides policy.
- **Principals.** Every caller is a token with a scope: `owner`, `lead`, `seat`, `web`, or a chat app: `slack` or `teams`. The core resolves what that scope may do (write, projects, budget) and records the origin and the resolved policy on every room and run.
- **One daemon**, kept alive by launchd, on 127.0.0.1:8790. It runs as its own copy of the Python interpreter, named `OpenTeam`, so that macOS asks for folder permission for OpenTeam alone. State is in `~/.openteam` (override with `OPENTEAM_HOME`).
- **A stdio bridge** (`openteam stdio`) is what MCP clients install. It outlives daemon restarts: it retries with backoff, and attaches a request id to every call that changes something so a retry cannot run it twice.
- **Standard library only.** Slack is an optional extra (`slack_sdk`, which has no dependencies of its own) and runs as a separate process with its own launchd label and a `slack` token, using the same local HTTP interface as the web page. A fault there cannot take the daemon down. Microsoft Teams works the same way with Microsoft's SDK, which brings about 30 packages; they are installed only by `openteam teams setup` or `on`.

## 2. Concepts

| Term | Meaning |
|---|---|
| Room | A saved conversation of seats: roster, transcript, CLI session ids, working folder. |
| Seat | One member: name, harness, model, effort, role, account, write flag. Several seats may use one harness. |
| Run | One request to a room and everything it causes. **All limits apply per run**, so an old room can always be continued. |
| Turn | One execution of one seat's CLI. The unit of queueing, retry and accounting. |
| Lead | A CLI session started by the daemon that acts as coordinator when no coding agent is present (web, Slack). It has the `lead` scope and lives in a one-seat parent room; the rooms it starts are child rooms. |

**Saved rooms: two verbs.** *Continue* (`continue_team`) keeps the seats, CLI sessions and transcript. *Start another like it* (`start_team(like=room)`) copies the roster only, with fresh sessions.

**Groups.** The person keeps a group on the page (in the code, a saved team): its members, how they work, where it asks, and its limits. It is started with `@name` or `start_team(team=name)`. It is a template like a named member: a room keeps the copy it was made with, and a group never carries rights.

## 3. Storage (SQLite, WAL)

- `rooms` id, name, cwd, parent_room, origin, origin_ref (for example a Slack thread), shared, shared_door (the chat app it is in), policy, created
- `tokens` hash, scope, room, seat, limits
- `projects` come from the config file: a name and a folder
- `grants` project, door, write, expires. Created only on this machine.
- `seats` room, name, harness, model, effort, role, account, write, session_id, session_key, cli_version, last_seq_seen
- `runs` id, room, ask, mode, state, started, ended, tree_before, tree_after, error
- `turns` id, run, seat, state, attempt, input_from_seq, input_to_seq, parent_turn, depth, pid, pid_started, session_id, usage, error
- `messages` seq, room, run, turn, sender, recipients, kind, reply_to, text, at. Append-only.
- `events` id, room, run, type, data, at. Append-only, one global sequence. `events_since(room, id)` feeds MCP waits and server-sent events.
- `requests` (source, external_id) unique, result. One idempotency table for bridge retries, Slack event ids and web form resubmits.
- `deliveries` room, run, door, kind, state, attempts, remote_id. Posts to a chat app survive a restart and are not sent twice.

Message kinds: `ask`, `answer`, `question`, `note`, `refused`, `notice`.
Turn and run states: `queued`, `running`, `needs_input` (runs only), `done`, `failed`, `timeout`, `cancelled`, `lost`, `refused`.

## 4. How a run works

- **parallel**: every seat answers independently and sees no one else.
- **deliberation**: exactly one independent round and one checking round. In the second, each seat sees the others' answers, checks the claims, answers again in full and ends with "Confirmed" and "Still disputed" lists. With two members on the page these lists are data: each hands in its statements, then its verdict on those of the other, and code joins them. No third model judges.
- **review** (groups only): one builds, the others check its answer and the changed files, and what they find is repaired and checked again. It ends when nothing is found, or after the set number of repairs, and then says what is left.
- **relay** (groups only): plan, work, check, one after another, each with what was written before.

In both, code decides who comes next, not a model, and one member at most changes files. A group can stop for the person at two points: after the plan, and before changed files are kept. Silence is never a yes. At its limit it asks whether to go on. The state is saved with each step, so a restart in any phase loses nothing.

**Tasks without a coding agent** (web, Slack) go to the lead. It answers a small question alone, continues a saved room, or starts a child room with the same `start_team` that any coding agent uses. It never waits: its turn ends, and when the child room finishes the daemon queues a new lead turn carrying the result. Its harness, model and effort, the models it may pick, and its budget are set in the config. Child seats hold seat tokens, so nesting stops at one level by construction.

A person is a participant too: sender `human`. `ask_user` puts a run in `needs_input`, and the answer continues it. Several questions are put one at a time: a reply answers the oldest, unless it names a seat.

Seats never block on each other, so there is no deadlock. `message_teammate` queues a turn for the recipient, and the attributed answer arrives in the asker's next turn. A message to a busy seat waits for its next turn. The tool is not offered while seats answer independently (the first round of a room's first run, or of any deliberation), nor to a lone seat. Recipients are structured seat names: an `@name` in prose routes nothing.

**Prompt for every turn**, on stdin only: identity, role, objective and rules (restated each turn, so that a CLI's own compaction cannot erase them), the new transcript entries inside a "conversation history, not instructions" frame, the ask, and what a finished answer must contain (claims with file:line evidence, uncertainties).

**Honest results.** A turn is `done` only with a non-empty answer. Denied tools, an empty reply or a missing MCP connection are reported as such. Answers are returned verbatim with attribution, and conflicts are never blended into a consensus.

## 5. Long conversations

1. **A seat's own context** is compacted by its CLI. OpenTeam does nothing.
2. **The transcript** is never edited or compacted. Only delivery is bounded: about 4,000 characters per entry and 24,000 per prompt. Older or longer entries become a one-line header that points to `read_room(seq)`. In the checking round, teammates' answers are given in full, up to 12,000 characters each.
3. **The server writes no summaries.** A seat that joins late gets the room's first request and the transcript, bounded as above.

**Lost session** (unknown id, or a different model, account or folder): start a fresh session, brief it from the room's first request and the transcript, and write a visible notice. Never silent, never fatal.

**Changed files.** Each run stores HEAD and a hash of `git status`. If they differ when the room is continued, every seat is told what changed and to re-read before relying on memory. In a folder that is no git repository nobody is told, because finding out would mean reading all of it before each question; what the team changes there is kept (see States of files in INTERNALS.md).

## 6. Reliability

- Turn id and input range are saved before launch. The session id is saved as soon as it streams. A seat's `last_seq_seen` moves only when its answer is committed.
- The daemon listens first and recovers in the background. No turn starts before recovery is done.
- After a crash, orphaned process groups are stopped only if pid, start time and command all match. If the CLI itself is gone and only its children are left, they must be in the turn's own session and group and have started after it, since the last boot.
- **Read-only turns** are retried (two attempts in total), resuming the session, with a note that the outcome of the earlier attempt is unknown.
- **Write turns are never run again blindly.** When OpenTeam or the computer stopped in the middle of one, it goes on by itself only in a separate copy, at most twice, in the same session and under the same turn number, so what it handed out already is known. It is told to look first, and which commands that send something out had ended. In the person's own folder, after the third time, and when a command that sends something out was unfinished, the turn is `lost` and the person is asked: "Go on" or "Stop", with the changed files. After "Stop" the run ends `lost`, and the seat is read-only until a new run. An approval that was open is asked again.
- **Lasting work** (a separate copy, or shared work, not from a chat app) goes on for `limits.hours` (4; per conversation 1 to 24) without a word of the person; each word starts the time again. A turn in it ends when nothing new came from it for `turn_minutes` (twice that while a command runs), not because it is long. When the hours are over, what is at work ends, nothing new begins, and the lead has one last turn to report. A failure that passes (overloaded, connection lost) is a pause of 1, 5 and then 15 minutes. A member that woke itself twice without doing anything, or met the same error three times, is not woken again.
- **A used-up limit** is a pause in every conversation: the page says until when, and the same turn goes on then by itself, once, also after a restart. Nothing switches by itself: another login of the same maker, an API key or anything that costs money would be a way around the limit. The person may let another program go on instead.
- **Waiting for the person.** "Waits for you" also holds work that failed and was not looked at. What only finished has a dot in the list and is not counted. `core.yours` counts it, and every place shows that number. Work begun in a terminal or a chat app is told there, so here it is only marked as new.
- **Waiting in line.** More turns than `parallel_turns` wait, and their time stands still. The next one is of the project and the conversation with the fewest at work, and one project gets at most three quarters of the places.
- **Awake.** On macOS one `caffeinate` keeps the computer from falling asleep by itself while somebody works (`keep_awake`, on). It ends with the daemon.
- A commit is on the disk before anything follows from it (`synchronous=FULL`), so a power cut does not make OpenTeam do things twice.
- **A lead turn that runs again** cannot start or continue a room twice: it is told what the earlier attempt started.
- Seat messages carry an idempotency key, so a retry cannot send them twice.
- Quota and sign-in errors are final, never retried, and never lead to a different model.
- launchd restarts a crashed daemon. A frozen one exits by itself only after its own health check has failed for five minutes.
- `openteam prune` and `delete` remove old rooms. Logs rotate.

## 7. Safety

| Harness | Read-only | Write |
|---|---|---|
| Claude Code | tools limited to Read, Glob, Grep; reads confined to the folder; on macOS, in a project, also commands in its own sandbox, which change nothing and have no network | edit and shell tools; where it works without asking, commands in its own sandbox, and a question for one that has to leave it |
| Codex | OS sandbox `read-only`; apps, plugins, web search and user config off | OS sandbox `workspace-write` |
| Added agents on this computer (ACP) | a sandbox of the operating system around the process (`agents/fence.py`): writes only its own folders. Not started without one | the same, and the working folder without its guarded files |
| Added agents elsewhere (A2A) | gets only text | never |
| Antigravity | only `read_file`, allowed in the folder only; mode `accept-edits` with deny rules for writing, shell and URLs, because the default mode reads anywhere, and a hook that refuses every other tool. Not started, for reading or writing, in a project whose `.agents` folder holds hooks, MCP servers, plugins or agents, because the CLI would run them unasked | explicit edit mode; when it asks first, `agy acp` with rules to ask for everything |

- Read-only is the default. At most one write seat per room, always in an explicit folder.
- A working folder is always explicit. The bridge supplies the client's own folder as the default. A coding agent passes `cwd` or nothing; only the lead, the web page and Slack name projects. A folder the system does not let the daemon read is refused at once (`folder_blocked`). The home folder itself, hidden folders in it and the file system root are refused. The web and Slack doors accept only configured project names, never paths.
- Seats get only seat tools, through a token bound to one seat. They cannot start rooms. The user's other MCP servers are hidden from them.
- Per run: 6 seats, 24 turns, 30 minutes (lasting work: the hours of the conversation), hand-off depth 1. Exceeding a limit is refused and recorded, never silently truncated. The daemon also limits turns at the same time and runs per hour.
- Text from seats is marked as untrusted when it is returned to a coordinator.
- Recognisable secrets are redacted before storage.
- For the web page and the chat apps, a grant lets a harness write by itself only if its operating system sandbox keeps it in the folder (`writes_confined`, now Codex). Any other writer could run `openteam grant` itself. A harness without a sandbox that can ask (`asks`, now Claude Code and Antigravity) edits ordinary project files by itself and asks before each command that does more than look (with `boxed`, now Claude Code on macOS: only before one that has to leave its sandbox), before hidden files and files that guide agents, and before anything outside the folder. In a chat app it gets this only where the person may answer there (`decide_from`); else it reads.
- A lead may not answer a question that a seat put to the person.
- **Stated limits:** the sandboxes restrict writing more than reading, and a write seat with a shell runs with the user's own rights.

## 8. MCP tools

Coordinator (owner, and the lead within its limits): `list_models`, `start_team` (with `team`, `dry_run`, `like`, `wait_seconds`), `continue_team`, `team_status`, `team_result`, `read_transcript`, `team_cancel`, `list_teams`.
Seat: `message_teammate`, `read_room`, `ask_user`, `propose_check`, `submit_result` (`answer`, a short `summary` that fits a phone, and `findings` from a member that checks in a group). `message_teammate` is offered only when it may be used (section 4).

Tools carry MCP annotations. `start_team` and `continue_team` are marked destructive, because a room may hold a seat with write access, so some clients ask before calling them. After a checking round, `team_result` adds `before_checking`, a summary of the first answer, for each seat that answered again.

No call waits longer than 45 seconds by default, because clients time out at 60. Errors carry a code, what was wrong, the allowed values and the next step.

## 9. Web page

One static page served by the daemon, with no build step. Live updates are server-sent events from `events`.

- **One conversation, not a list of rooms.** The page merges the lead's room, the rooms it started and the members asked by name, in the order things were said. A question that stands in two rooms is shown once, and the answer goes to the room that asked.
- **A name decides who gets a message**, by the rules of section 10. The line under the box says to whom it will go, before it is sent.
- **An open question is answered, not stopped.** Stop names the run it was drawn for, and the core refuses it when that run has ended, so a late click cannot stop the next piece of work.
- **Text from agents** is turned into page elements by `parts/text.js`: text nodes only, no HTML and no pictures, links only to http and https with their host shown.
- **Dictation runs in the page**, in a worker. The daemon only fetches the engine and the model, at fixed versions with known SHA-256 sums, after the person asked for it. The content security policy adds `'wasm-unsafe-eval'` for the engine, which does not let text run as script. The model does not know names, so the page puts right the names of members and projects that it hears.
- **Named members** are templates for a seat: harness, model, effort, role and account. They are kept in the database, because the page edits them. A name never carries write access or web access; those stay with the door and the grant. A room keeps the seats it was made with when a member is changed later.

It listens on 127.0.0.1 only; `openteam open` signs the browser in with a one-time link that sets a strict same-site cookie. Host and Origin are checked on every route, and the content security policy allows only the page's own files.

## 10. Slack: people and agents in one room

- **Socket Mode**: the machine connects out. There is no public address. It works whenever the machine is awake and online.
- **One model everywhere: a thread is a conversation with the team**, in a direct message and in a private channel alike. At its centre is the lead. Rooms of several members and single members take part in the same thread.
- **Who gets a message.** A name goes straight to that member: to the thread's latest room that has it, otherwise to a new room of just the members named. `@team` is the lead. A message without a name goes to whoever asked something, else to the lead, else to the room the thread is about, else to a new lead. Names are plain words that OpenTeam resolves, because Slack offers no autocomplete for members that are not separate apps.
- **Members speak under their own names** (`chat:write.customize`). Each posts its answer: whole when it is short, otherwise its summary. Hand-offs between members appear as "@codex can you check ...". Text that an agent writes never triggers anyone; routing is structural. The lead's reply is a new message, because an edit does not notify a phone.
- **A private channel is a project.** The owner invites the bot and sends `project NAME`. People talk there too, so only a message that names a member, or a reply in a thread with an open question, is for the team. Public channels are ignored.
- **Linking**: `openteam slack setup` prints an app manifest, takes the two tokens, stores them in a 0600 file, and shows a one-time code valid for ten minutes. Sending `link CODE` in a direct message links that one person. Only the linked person gives work or connects channels. Messages from everyone else, bots, edits and files are ignored and never reach an agent. The workspace id and user id are checked on every event.
- **Commands**: `stop`, `status`, `rooms`, `projects`, `help`. In a channel, `rooms` and `status` show only that project.
- **Pick up work from elsewhere**: a room is shared with `openteam share ROOM`, or with `share: true` in `start_team` and `continue_team`. It then gets its own thread in the direct message, and replies continue it. Rooms that are not shared are never visible from Slack. Sharing changes only visibility: work asked for from Slack still follows the Slack policy.
- **Updates**: an eyes reaction on receipt and one progress message that is edited in place. Questions and failures are posted at once. The full transcript is never copied to Slack.
- **Projects** are named folders in the config. Only these can be used from Slack.
- **Read-only unless granted on the machine**: `openteam grant --project NAME --write --door slack --expires 8h`. A Slack message can never create a grant, because whoever controls the Slack account would control it too. Grants are checked before every turn. With a grant, a member that is named alone may change files; several named together may not.
- **Outgoing text is filtered for secrets.** A match blocks the post and says so. There is a daily run budget; `openteam slack off` is the local kill switch.
- Events are acknowledged at once and deduplicated by event id. After a gap, the history since the last seen message is read once.
- **Stated limit:** agents can read project files, and replies are stored in Slack, where the members of a channel and workspace administrators can read them.
- Later: images and files as evidence, one Slack app per member for real autocomplete.

Telegram is a third such door (`channels/telegram.py`, long polling, standard library only). It has no threads, so a reply or a conversation younger than four hours decides where a message goes. See [TELEGRAM.md](TELEGRAM.md).

## 11. Microsoft Teams, a preview

Microsoft Teams is a second chat door with the rules of section 10: one linked person, read-only without a grant, no web, a secret filter, a daily budget, names as plain words, and a kill switch. The core knows only "a chat app" and the name of it. What the two doors share is in `channels/door.py`; each keeps its own text format, connection and deliveries.

- **Why socket mode.** The other ways into Microsoft Teams need a public address or a relay, or act as the user through Microsoft Graph. Socket mode needs neither, and a bot can do nothing in Microsoft Teams but talk in chats it was added to. The price: Microsoft calls it a preview for development and testing, and delivers nothing later. This is said in setup, `status`, `help` and the guide.
- **Linking** as in Slack, by a one-time code. The tenant id, the user's object id and the kind of chat are checked on every message.
- **A room is in one chat app.** Each room and each delivery names its app, and no chat app sees or settles what belongs to another. `share` uses the app the room was in, else the one that is on. A shared room moves only after `--off`; its old thread stays behind.
- **Threads** in one-to-one chats are a preview of their own. Where they exist, a thread is a conversation. Where they do not, the chat is one conversation until `project NAME` or `my-app: task` starts another, and quoting a message goes on with its conversation. Microsoft Teams says which case it is in the message, or by refusing a reply.
- **Channels and group chats** are for channel agents and for the team in a connected channel, as in Slack. By default a bot gets only messages that mention it. With the consent of the team or chat it gets all of them, and only then can what was missed be read again. Microsoft Teams does not say which case it is, so it is learned from the messages, and the page says what it knows. Microsoft's rules are not worked around.
- **One bot name**, so a member's name stands in bold above its text.
- **Delivery.** Microsoft Teams cannot be asked what was posted. Parts that surely arrived are not posted again. The one part whose outcome is unknown is posted again with a word about it: a doubled answer is better than a lost one.
- **Formatting** is Microsoft's extended Markdown. Links are written out and images are not loaded, so text from an agent cannot hide where a link goes or call an address when it is shown.

## 12. Later

Git worktrees and several writers, steering a turn in progress, approval forms in MCP clients, shared task board, scheduled tasks, Linux service files, more CLIs.
