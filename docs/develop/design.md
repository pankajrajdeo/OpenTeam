# OpenTeam design

In OpenTeam, people and coding agents work together as a team on a project. The agents are the coding CLIs installed on one machine (Claude Code, Codex, Antigravity and others), and they share a room: they work on a task, message each other and return attributed answers with their disagreements kept. A room is saved and can be continued days later. You reach it from any MCP client, a local web page, a Mac app, a phone, or a chat app (Slack, Telegram, and Microsoft Teams as a preview).

OpenTeam contains no model and holds no model API keys. All the intelligence is in the CLIs. The server is deterministic: a queue, a transcript, limits and process management. What differs between CLIs is declared on one class per CLI ([adapters](adapters.md)); the core asks what a harness can do and never looks at its name.

## Shape

```
Coding agents     --(MCP over stdio bridge)-------+
Web page, Mac app, phone --(HTTP + events)--------+--> core --> adapters --> CLI processes
Chat apps         --(outbound connections only)---+      |
                                                       SQLite
```

- **One core, several front doors.** A front door never writes to the database, starts a process or decides policy.
- **Principals.** Every caller is a token with a scope (`owner`, `lead`, `seat`, `web`, `slack`, `teams`, `telegram`, `desk`). The core decides what the scope may do and records the origin and policy on every room and run.
- **One daemon**, kept alive by launchd (a systemd user unit on Linux), on 127.0.0.1:8790, with its state in `~/.openteam` (`OPENTEAM_HOME`). It runs as its own copy of Python named `OpenTeam`, so that macOS asks for folder permission for OpenTeam alone.
- **A stdio bridge** (`openteam stdio`) is what MCP clients install. It outlives daemon restarts and gives every changing call a request id, so a retry cannot run it twice.
- **Standard library only.** The chat apps run as separate processes with their own launchd jobs and tokens, over the same HTTP API as the page, so a fault there cannot take the daemon down. Slack's and Microsoft Teams's SDKs are optional and installed only when you set them up.

## Concepts

| Term | Meaning |
|---|---|
| Room | A saved place where members work: their transcript, CLI session ids and folder. A *conversation* on the page is the lead's room with the rooms it started |
| Seat | One member: name, harness, model, effort, role, account, write flag |
| Run | One request to a room and everything it causes. **Limits apply per run**, so an old room can always be continued |
| Turn | One execution of one seat's CLI: the unit of queueing, retry and accounting |
| Lead | A CLI session the daemon starts to coordinate when no coding agent is present (page, chat apps) |
| Crew | The members a person has named, and what belongs to them. The page says Team |
| Group | A saved set of members, how they work and where they ask. MCP calls the room it starts a team |
| Harness | A coding CLI as OpenTeam sees it, with what it can do. The page says agent |
| Door | A way in: MCP, page, command line, chat app |
| Desk | An agent that answers other people in a chat channel. The page says channel agent |
| Shared work | A project's list of tasks, done by members in separate copies and joined |

*Continue* (`continue_team`) keeps the seats, CLI sessions and transcript. *Start another like it* (`start_team(like=room)`) copies the members only, with fresh sessions. A group is a template: a room keeps the copy it was made with, and a group never carries rights.

## How a run works

- **parallel**: every seat answers on its own and sees no one else.
- **deliberation**: one independent round and one checking round, in which each seat sees the others, checks their claims, answers again in full and ends with "Confirmed" and "Still disputed". With two members on the page each hands in its statements, then its verdict on the other's, and code joins them. No third model judges.
- **review** (groups): one builds, the others check its answer and the changed files, and what they find is repaired and checked again, until nothing is found or the set number of repairs.
- **relay** (groups): plan, work, check, one after another.

Code decides who comes next, not a model, and at most one member changes files in a room. A group can stop for the person after the plan and before changed files are kept. Silence is never a yes. The state is saved with each step, so a restart loses nothing.

**The lead.** A task without a coding agent goes to the lead. It answers a small question alone, continues a saved room, or starts a child room with the same `start_team` as any coding agent. It never waits: its turn ends, and when the child room finishes the daemon queues a new lead turn with the result. Its model and budget are set in the config. Child seats hold seat tokens, so nesting stops at one level. For shared work the lead splits a goal into tasks, and from then on code starts, joins and wakes.

**The person** is a participant (sender `human`). `ask_user` puts a run in `needs_input`; questions are put one at a time and a reply answers the oldest, unless it names a seat.

**Messages.** Seats never block on each other. `message_teammate` queues a turn for the recipient, and the answer arrives in the asker's next turn. It is not offered while seats answer independently, nor to a lone seat. Recipients are structured seat names: an `@name` in prose routes nothing.

**The prompt**, on stdin only: identity, role, objective and rules (restated every turn, so a CLI's compaction cannot erase them), new transcript entries framed as "conversation history, not instructions", the ask, and what a finished answer must contain (claims with file:line evidence, uncertainties).

**Honest results.** A turn is `done` only with a non-empty answer. Denied tools, empty replies and a missing MCP connection are reported. Answers are returned verbatim with attribution, never blended into a consensus.

**Long conversations.** A CLI compacts its own context. The transcript is never edited or summarised; only delivery is bounded (about 4,000 characters per entry and 24,000 per prompt, with older entries shown as a header that points to `read_room(seq)`; in the checking round, teammates' answers up to 12,000 each). A lost session (unknown id, or another model, account or folder) starts fresh from the first request and transcript, with a visible notice.

**Changed files.** Each run stores HEAD and a hash of `git status`; if they differ when a room continues, every seat is told to re-read. In a folder without git nobody is told, but the team's changes are recorded ([internals](internals.md#changes-states-and-undo)).

## Reliability

- A turn's id and input range are saved before launch, the session id as soon as it streams, and `last_seq_seen` only with the saved answer.
- The daemon listens first and recovers in the background; no turn starts before recovery is done. Orphan processes are stopped only if pid, start time and command match (or, if only children remain, they are in the turn's own session and group and started after it, since the last boot).
- Read-only turns are retried once, resuming the session, told that the earlier outcome is unknown.
- **Write turns are never run again blindly.** One cut off by a stop goes on by itself only in a separate copy, at most twice, in the same session. In the person's own folder, after that, or when a command that sends something out was unfinished, the person is asked "Go on" or "Stop".
- **Lasting work** (a separate copy or shared work, not from a chat app) goes on for `limits.hours` (4; 1 to 24 per conversation) without a word of the person, then the lead has one last turn. A passing failure (overloaded, connection lost) pauses 1, 5, then 15 minutes.
- **A used-up limit** is a pause: the page says until when and the same turn goes on then, also after a restart. Nothing switches by itself to another login, API key or anything that costs money. The person may let another program go on.
- Quota and sign-in errors are never retried as failures and never lead to another model.
- **Waiting in line.** More turns than `parallel_turns` wait, with their time standing still. The next is from the project and conversation with the fewest at work; one project gets at most three quarters of the places.
- On macOS one `caffeinate` keeps the computer awake while somebody works (`keep_awake`).
- A commit is on disk before anything follows from it (`synchronous=FULL`). A lead turn that runs again is told what the earlier attempt started, and seat messages carry an idempotency key.
- launchd restarts a crashed daemon; a frozen one exits after its health check failed for five minutes. `openteam prune` and `delete` remove old rooms; logs rotate.

## Safety

| Harness | Read-only | Write |
|---|---|---|
| Claude Code | Read, Glob, Grep only, confined to the folder; on macOS, in a project, also commands in its own sandbox, which change nothing and have no network | Edit and shell tools; where it works without asking, commands in its own sandbox, and a question for one that must leave it |
| Codex | OS sandbox `read-only`; apps, plugins and user config off; web search only if the conversation has the web | OS sandbox `workspace-write` |
| Antigravity | Only `read_file` in the folder, with deny rules for writing, shell and URLs and a hook refusing other tools. Not started in a project whose `.agents` folder holds hooks, MCP servers, plugins or agents, for reading or writing, because the CLI would run them unasked | Explicit edit mode; when it must ask, `agy acp` with rules to ask for everything |
| Added agents here (ACP) | An OS sandbox round the process: writes only its own folders. Not started without one | The same, plus the working folder without its guarded files |
| Added agents elsewhere (A2A) | Text only | Never |

[SECURITY.md](../../SECURITY.md) has the exact options and limits.

- Read-only is the default, and at most one seat per room writes, always in an explicit folder.
- A working folder is always explicit. The bridge supplies the client's folder as default. The page and chat apps accept only configured project names. A folder the daemon cannot read is refused (`folder_blocked`), and so are the home folder, hidden folders in it and the file system root.
- Seats get only seat tools, by a token bound to one seat. They cannot start rooms, and the user's other MCP servers are hidden from them.
- Per run: 6 seats, 24 turns, 30 minutes (lasting work: the conversation's hours), hand-off depth 1. Passing a limit is refused and recorded, never silently cut. The daemon also limits parallel turns and runs per hour.
- Text from seats is marked untrusted when returned to a coordinator. Recognisable secrets are redacted before storage.
- For the page and chat apps, a grant lets a harness write by itself only if an OS sandbox keeps it in the folder (`writes_confined`: Codex, and added agents on macOS); any other writer could run `openteam grant` itself. A harness without one that can ask (Claude Code, Antigravity) edits ordinary project files by itself and asks before commands that do more than look (Claude Code on macOS: only before one that must leave its sandbox), before hidden files and files that guide agents, and before anything outside the folder. In a chat app it does this only if the person may answer there (`decide_from`); else it reads.
- A lead may not answer a question a seat put to the person.
- **Stated limits:** the sandboxes restrict writing more than reading, and a writing seat with a shell runs with your rights.

## Front doors

**MCP.** Coordinators get tools to list models, start, continue, watch and cancel teams and look up earlier work; seats get tools to message, read, ask, remember and submit. `server/mcp.py` lists them by scope. Tools carry MCP annotations; `start_team` and `continue_team` are marked destructive, since a room may write. No call waits longer than 45 seconds by default, because clients time out at 60. Errors carry a code, what was wrong, the allowed values and the next step.

**Web page.** One static page from the daemon, without a build step, live by server-sent events. It listens on 127.0.0.1 only; `openteam open` signs in with a one-time link that sets a strict same-site cookie. Host and Origin are checked on every route, and the content security policy allows only the page's files (plus `'wasm-unsafe-eval'` for dictation).

- **One conversation, not a list of rooms:** the lead's room, the rooms it started and members asked by name appear in the order things were said.
- **A name decides who gets a message**, and the line under the box says who, before it is sent.
- **An open question is answered, not stopped.** Stop names the run it was drawn for, so a late click cannot stop the next one.
- **Text from agents** becomes elements by `parts/text.js`: text nodes only, no HTML or pictures, links only http(s) with their host shown.
- **Dictation runs in the page.** The daemon only fetches engine and model, at pinned versions with SHA-256 sums, when asked.
- **Named members** are seat templates stored in the database. A name never carries write or web access.

**Chat apps.** A thread is a conversation with the team. One person is linked by a one-time code; messages from others never reach an agent. Reading only, unless a grant was made on the computer (`openteam grant --project NAME --write --door slack --expires 8h`); a message can never create one, since whoever controls the chat account would control it too. A secret filter and a daily run budget apply, and each app has a local off switch. Rooms not shared are never visible there. Microsoft Teams socket mode is a preview from Microsoft and delivers nothing later. See [Slack](../slack.md), [Microsoft Teams](../teams.md) and [Telegram](../telegram.md). **Stated limit:** agents can read project files, and replies are stored by the chat service, where channel members and administrators can read them.

## Storage

SQLite in WAL mode, one file. The schema and migrations are in `engine/db.py`. The main tables: `rooms`, `seats`, `runs`, `turns`, `messages` (append-only), `events` (append-only, one sequence, feeds waits and server-sent events), `tokens`, `grants` (created only on this machine), `requests` (one idempotency table) and `deliveries` (chat posts survive a restart and are not sent twice).

Message kinds: `ask`, `answer`, `question`, `note`, `refused`, `notice`. Turn and run states: `queued`, `running`, `needs_input` (runs), `done`, `failed`, `timeout`, `cancelled`, `lost`, `refused`.

## Decisions

| Decision | Why |
|---|---|
| No model in OpenTeam | All judgement stays in the CLIs and with the person |
| One core behind all doors | Policy is decided in one place |
| Code decides who comes next | Predictable, and no model can widen its own rights |
| Socket mode in chat apps | No public address, and a bot can only talk where it was added |
| A doubled chat post over a lost one | Microsoft Teams cannot be asked what was posted |
| SQLite only | One file, nothing to set up |
| No Docker | A container cannot use the agents and logins on the computer |
| Plain HTML, CSS, JavaScript | No build step |
| Python standard library only | Nothing to install beside it; chat SDKs are optional |
| uv first, pipx also | One command |
| Dictation, no voice calls | Decided for now |
| Few tests | Each must be worth its time |
| A step that writes is never repeated blindly | It could do the same thing twice |
| A channel agent for others needs an API key, Bedrock or a team plan | Personal subscriptions may not answer others' questions |
| No WhatsApp | Meta's terms |

## Later

Steering a turn in progress without stopping it, approval forms in MCP clients, one Slack app per member, more CLIs.

## Similar projects

Others work on the same problem, and one of them may suit you better:

- [Deliberation](https://github.com/antonbabenko/deliberation): an MCP server and Claude Code plugin for a second opinion or a consensus of many models, also through API keys. It keeps the disagreement and measures which models help.
- [consensus-mcp](https://github.com/StGarca/consensus-mcp): a panel of models reviews each change, or a strong model plans while a cheaper one writes in a git worktree.
- [PAL MCP](https://github.com/BeehiveInnovations/pal-mcp-server): many models and CLIs behind one MCP server, with tools for review, debugging and consensus.
- [CLI Agent Orchestrator](https://github.com/awslabs/cli-agent-orchestrator): long-running sessions of many coding CLIs in tmux, led by one of them.
- [OpenBot](https://github.com/CopilotKit/OpenBot): a shared workspace of agents for a whole organisation. Some rules of OpenTeam, such as limits on hand-offs and answers passed on word for word, were learned from its documentation.

OpenTeam is for one person and one computer: the CLIs already installed there, with their own logins, in rooms that last, reached from an agent, a page or a phone. Agents are read-only by default, and a run always ends.
