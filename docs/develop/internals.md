# Internals

For whoever changes the code: where things are, the HTTP API, and the rules that the code alone does not show. Read [the design](design.md) first.

## Module map

Paths are under `src/openteam/`. Only `engine/` and the objects the core makes write to the database. `channels/` only speaks HTTP.

### engine/

| File | Owns |
|---|---|
| `core.py` | The one door: who may do what, the transaction rule, writing rows; `DOORS` lists the operations called on the core itself |
| `db.py` | Schema, migrations by `user_version`, short transactions, one writer lock |
| `work.py`, `runs.py`, `turns.py` | Start, continue and stop work; a run from start to end; the life of a turn |
| `scheduler.py`, `runner.py` | Threads for queued turns; one CLI process from start to end |
| `prompts.py`, `instructions/` | The text of a turn, and the instructions of seat, lead and MCP server |
| `questions.py`, `approvals.py`, `allowances.py` | Questions to the person; actions that wait for a yes; what is allowed for longer |
| `seat_tools.py`, `steps.py`, `toolasks.py` | What a member does inside its turn; its steps; asking for a tool server |
| `conversations.py`, `reading.py`, `posts.py` | A conversation as one; what is read back; what goes out to a chat app |
| `sessions.py`, `shelf.py`, `yours.py` | Tokens; pin, archive, export; what waits for the person |
| `lasting.py`, `interrupt.py`, `awake.py` | Work that lasts and goes on after a failure; a message that counts now; keeping the Mac awake |
| `backs.py`, `branches.py` | Going back to a point; branches of a conversation |
| `backup.py`, `upkeep.py` | Backups, restoring, what is kept of them; the disk warning, the upkeep of the database (`reclaim`) |
| `earlier.py` | Earlier sessions of the person's own CLIs on the page, and bringing one in as a conversation that resumes it |
| `outcome.py`, `failures.py`, `waiting.py` | What a piece of work did; why a failure failed, in a few named reasons; what others ask for |

### crew/, how members and people work together

| File | Owns |
|---|---|
| `members.py`, `groups.py`, `comparing.py`, `giving.py` | Named members and seat checks; groups; "Check each other"; who has a skill or tool |
| `tasks.py`, `handout.py`, `joining.py` | Shared work: the list, starting and waking, joining finished work |
| `peers.py`, `terminal.py`, `progress.py`, `used.py` | Messages between tasks; a task in the person's terminal; how far; what it used |
| `memory.py`, `inside.py`, `notes.py`, `gate.py`, `recall.py` | What the team remembers and may save, its copy in the repository; looking up earlier work |
| `organizations.py` | Projects with one goal; which organization and group a conversation is in, decided only here |
| `routines.py`, `looks.py`, `goals.py`, `standing.py`, `proposals.py` | Tasks that run by themselves; what they look at first; goals; commands allowed every time; proposals |
| `skills.py`, `skill_sources.py`, `pictures.py` | Skills and where they come from; profile pictures |
| `findings.py`, `orders.py`, `review.py` | Notes at lines; reading a large change in order; a change checked by an agent of another maker |
| `desk/` | Channel agents: `service` (the clock), `agents`, `sources`, `channel`, `team`, `answers`, `run`, `counts`, `gaps`, `text`, `page`, `routes` |

### projects/, folders and files

| File | Owns |
|---|---|
| `folders.py`, `begin.py`, `opening.py` | Projects, git, separate copies, changes; a new project; asking macOS to show or open |
| `states.py`, `records.py` | Files before and after each change, and undo; the same for a folder without git |
| `removal.py` | Removing a separate copy: unsaved work kept in `refs/openteam/removed/ID`, Undo and bringing it back |
| `files.py`, `preview.py`, `search.py` | Uploads and shown files; what the page shows of a file; search |
| `editing.py`, `listing.py` | A file in a conversation's folder: read, changed by hand, earlier versions; names for `@`, Quick Open and the files of a project |
| `tree.py`, `grep.py` | The whole folder as a tree with git's word on each name, and changes by hand to it (one `edits` row each); search in the text of the files (ripgrep, else a reader with limits) |
| `formatting.py`, `epub.py` | What happens to a text saved by hand (a formatter, a final newline, line endings); an EPUB as chapters of blocks |
| `checks.py` | A project's setup and checks |
| `pulls.py`, `github.py`, `pullwatch.py` | Sending a pull request; the `gh` and git calls; what comes back |
| `links.py`, `github_in.py` | A conversation from an issue or pull request; comments and labels as a way in |
| `terminal.py`, `terminal_commands.py` | Shells of the page on this computer: a pty each, the kept output and the stream; commands saved for them |

### agents/

| File | Owns |
|---|---|
| `adapters/` | One class per CLI, the only place with their names ([adapters](adapters.md)): `base.py` (contract), `claude.py`, `codex.py`, `antigravity.py` with `antigravity_asks.py`, `copilot.py`, `acp.py`, `a2a.py`, `known.py`, `asked.py` (a tool server's question) |
| `added.py`, `fence.py`, `remote.py`, `programs.py` | Agents a person adds; the sandbox round them; A2A; installing a missing program |
| `accounts.py`, `share.py` | Logins, limits and use ([accounts](../accounts.md)); how much of a limit work took |
| `tools.py`, `signin.py`, `bring.py`, `foreign.py`, `ghbridge.py` | Tool servers: kept, signed in, brought in, parsed; GitHub through `gh` |
| `history.py`, `adapters/past.py` | The sessions the CLIs saved by themselves: one reader per format (`Adapter.past`), and a cache with a text index in `earlier.db` |

### server/, channels/, system/

| File | Owns |
|---|---|
| `server/http.py`, `api.py`, `mcp.py`, `bridge.py` | `/api`, `/mcp`, `/health` and the page; the routes for conversations, work and members; MCP tools; `openteam stdio` |
| `server/remote.py`, `qr.py`, `voice.py` | Phones; the pairing QR; dictation model |
| `channels/door.py`, `settings.py` | The bot that the chat apps share: commands, posts, cards, files; their page under Settings |
| `channels/saved.py`, `calls.py`, `formatting.py` | Their saved state and link codes; HTTP to `/api` and for files; the words of a message |
| `channels/slack.py`, `teams.py`, `telegram.py` | The process of each chat app |
| `channels/teams_places.py`, `project_channel.py`, `deskdoor.py`, `waiting_cards.py` | Teams channels; a project's channel; channel agents; others' requests |
| `system/config.py`, `callers.py`, `routes.py` | `config.toml` and paths; `Principal` and `Refused` (uses no other module); the `@route` table |
| `system/install.py`, `unit.py`, `app.py`, `client.py` | launchd and systemd, registration, doctor; `unit.py` is the Linux part: the user unit, desktop and WSL detection, the browser in WSL; the Mac app (`macapp/*.swift`); the command line's calls to the daemon |
| `system/checkup.py` | "Check everything" in the settings (the doctor) and the question for a newer version |
| `system/acts.py` | Steps as people see them; judging commands; files whose change needs its own yes |
| `system/redact.py`, `outside.py`, `trust.py`, `processes.py`, `watch.py` | Secret patterns, and `know`/`know_named` (values that are known as secrets, in four spellings, longest first; fed by `tools.known`, `clean_env`, a login's `keys.json`, a sign-in header); text of others (`tidy` takes out hidden characters, `quote` breaks `$name`, `@file`, `/command`, `steers` names injection phrases; `prompts.frame(strange=True)`, `waiting.add`, `skill_sources.warnings` use them); certificates and the probe of macOS's trust service; trees of processes and their memory, the free memory of the computer, and `failure()` (what a failed child may say: no command line, query or key, one line); `openteam watch` |
| `system/keys.py`, `signing.py`, `shellenv.py` | Saved keys and references; who signed a program (`codesign`); the environment of the login shell |
| `__main__.py` | The `openteam` command |

## HTTP API

Sign in with a bearer token, or the `openteam` cookie set by `POST /api/session`. JSON in and out. A POST from the page must send `Origin`. Errors are `{"error": {"code", "message", "allowed"?, "next"?}}`, some with more fields (`Refused.more`): 400 invalid, 401 no token, 403 not allowed, 404 not found, 409 wrong state, 429 a limit. Routes that start, stop or send work take `request_id`; repeating one returns the first result. A route is added with `@route` in the module that owns it.

**Who**: `O` owner token, `W` web (page; also a paired phone), `H` the page on this computer only, `C` chat apps (`slack`, `teams`, `telegram`), `L` lead. A paired phone may POST only the routes marked `P`; every other POST is refused.

### State, conversations, messages

| Route | Who | Does |
|---|---|---|
| `POST /api/session` `{code}` | none | One-time code from `openteam open` for a cookie; it ends 30 days after its last use (`/api/state` renews, at most daily) |
| `GET /api/state` | O W C | Version, scope, projects, harnesses, members, lead, limits, usage, teams, `page_ready_ms`. It waits for no program: a harness has `looking` (not answered yet) or `age` (seconds; the answer is old and being asked again). Same for `/api/usage` and `/api/logins` |
| `POST /api/page-ready` `{ms}` | W here | How long the page took until it could be used; the daemon log says "page ready in N ms" and `openteam doctor` reads it |
| `GET /api/models?harness=` | O L W C | Model catalogue |
| `GET /api/rooms?limit=&archived=1` | O L W C | Room summaries |
| `GET /api/rooms/ID` | O W C | Room, seats, runs, turns, messages, children, steps, approvals (each has `until`; unanswered by then it is not done) |
| `GET /api/conversations/ID` | O W | Every room of the conversation |
| `GET /api/thread?origin_ref=` | O W C | The rooms and members of a thread |
| `POST /api/thread` `{origin_ref, text, to?, way?, lead?, now?, web?, access?, place?, files?, project?}` P | O W C | Say something; `core.say_in_thread` picks who gets it. `way` (`relay`, `review`, `deliberation`) with two names in `to` makes a group |
| `POST /api/tasks` `{text, project?}` P | O W C | Start a lead conversation, returns `{room, run}` |
| `POST /api/rooms/ID/say` `{text, to?, now?}` P | O L W C | Continue or answer a question |
| `POST /api/rooms/ID/cancel` `{run?, seat?}` P | O L W C | Stop the run, one run, or one member |
| `POST /api/rooms/ID/model` `{seat, model, effort}` P | O W | Change a member's model in this room from its next turn |
| `POST /api/conversations/ID/access`, `/web`, `/rename` P | O W | Access (`read`, `ask`, `edits`, `auto`, `write`), web on or off, name. `edits` and `auto` only from the page of this computer (scope `web`, no phone) |
| `POST /api/conversations/ID/delete` | O W | Delete all of it |
| `POST /api/conversations/ID/hours` `{hours}` P | O W | 1, 2, 4, 8, 12 or 24 hours without a word of the person |
| `POST /api/conversations/ID/shelf` `{archived?, pinned?}` P | O W | Archive (`busy` while at work) or pin; pinned ones are never pruned for age |
| `GET /api/conversations/ID/export` | O W | The conversation as Markdown |
| `POST /api/conversations/ID/looked` `{on?}` P | O W | The person has seen how work ended |
| `GET /api/conversations/ID/again` | H | What a new routine form is filled with |
| `POST /api/rooms/ID/share` `{on}` | H | Also in the person's chat app |
| `POST /api/messages/SEQ/now`, `/take-back` | W | A waiting message counts now, or is taken back |
| `POST /api/rooms/ID/instead` `{run, seat}` | O W | Another program takes over a turn that waits for a limit |
| `POST /api/stop-everything` P | W | End all work |
| `GET /api/at-work`, `/usage` | O W | What goes on, and `items`, what waits for the person (`waits` is their number: `engine/yours.py` alone says what counts); limits and use |
| `POST /api/yours/wait` `{turn, until}` | H | Wait for a limit instead of letting another program go on; kept in the setting `limits_waited`; 400 `invalid` for a missing or wrong `turn` or `until`, or a turn that waits for no limit |
| `GET /api/overview?project=` | O W C | Where a project stands |
| `GET /api/search?q=` | O W | One entry per conversation, best first |
| `GET /api/steps/ID` | O W | One step in full |
| `GET /api/chats` | W | Places a routine can post to |
| `GET /api/events?after=&room=` | O W C | Server-sent events; `Last-Event-ID` resumes; a comment line every 15 s |
| `GET /api/deliveries`, `POST /api/deliveries/ID` `{state, remote_id?, error?}` | O C | A chat app takes and settles its own posts |
| `POST /api/approvals/ID` `{allow, scope?, note?, edited?}` P | W C | Yes or no. `scope`: `once`, `run`, `every` (a routine), `room` or `project` (from `detail.always`, page of this computer only). An approval's `detail.undo`: whether a kept copy lets the change be undone (of a command: its changes to kept files); `detail.danger` and `detail.hooks` (with `branch`) mean it is never remembered |
| `GET /api/projects/NAME/allowed`, `POST /api/allowed/ID/remove` | O W | What was allowed for longer in a project and its conversations (`engine/allowances.py`, table `allowances`); a phone is refused |
| `GET /api/approvals/ID/original` | H | The unmasked text of a cut or masked action |

### Members, groups, settings

| Route | Who | Does |
|---|---|---|
| `POST /api/members` `{name, harness, model?, effort?, role?, account?, skills?, tools?, sub?, web?, was?}`, `/members/NAME/delete` | O W | Add, change or remove a member |
| `POST /api/crew` `{lead?, off?}` | O W | Who leads; which harnesses are off |
| `GET /api/groups` | O W | Groups, each with its last five runs |
| `POST /api/groups`, `/groups/NAME/delete` | O H | Add, change, delete a group |
| `POST /api/give` `{what, name, members}` | H | Who has a skill or tool |
| `GET /api/voice?language=`, `POST /api/voice` `{language}` or `{remove}` | any signed in; POST: O W | Dictation state; download or remove a model |
| `GET /api/voice/NAME` | any signed in | A file listed in `server/voice.py` |
| `POST /api/pictures`, `GET /api/pictures/ID` | POST: H, GET: W | Profile pictures |
| `POST /api/keep-awake` `{on}`, `/settings-file/show`, `/choose-folder` | O H | Keep awake; show `config.toml` in Finder; folder dialog (macOS) |
| `POST /api/health`, `/health/version` | H | What the doctor finds; whether GitHub's public list has a newer release, asked only then |
| `POST /api/open` `{room, path \| file, what?}`, `/open-permissions`, `/apple-tools` | H | `what`: `finder`, `editor` (`open -t`), `home` (OpenTeam's folder), else its program; Files and Folders settings; Apple's command line tools |
| `GET /api/notice`, `GET`/`POST /api/push` P | W | What a phone notice says, `kind` `waits` or `ended`; web push |
| `GET`/`POST /api/remote`, `POST /api/remote/code`, `/remote/devices/ID`, `/devices/ID/revoke` | H | Phone access |

### Projects and files

| Route | Who | Does |
|---|---|---|
| `POST /api/projects`, `/projects/NAME/delete` | O H | Add a folder; remove it from the list |
| `POST /api/projects/new` `{name, within, from?}` | H | New repository or clone of `from`; failure leaves no folder |
| `GET /api/folders?at=` | H | Folders to choose from |
| `GET /api/projects/NAME/branches` | O W | Branches and the repository's web address |
| `POST /api/projects/NAME/allow` | H | Allow a folder macOS keeps back |
| `POST /api/projects/NAME/crew` | O H | Lead, members and people of a project |
| `GET /api/projects/NAME/checks`, `POST` `{setup, checks, after_join?}` or `{forget: ID}` | GET: O W, POST: H | Saved and proposed checks |
| `GET /api/rooms/ID/checks`; `POST .../checks/run` `{names?, setup?}`, `/checks/stop` | GET: O W, POST: H | Run checks by name, never by command |
| `GET /api/rooms/ID/changes` | O W | Changed files and their parts; without `run` also `mine: [{edit, name, at}]`, what the person changed by hand |
| `POST /api/rooms/ID/seen` `{path, hashes, on}`, `/order` `{to, run?}` | O W | Seen marks; ask a member to order a diff |
| `POST /api/rooms/ID/undo` | O W | Undo one run |
| `GET /api/rooms/ID/copy`; `POST` `{do: save\|remove\|back, message?, id?}` | O W | What removing would keep (`count`, `files`, `commits`, `checks`, `blocked`), or that the copy is gone with its `removal`; save on the branch; remove (answers `undo` id and `until`); bring back. 409 `not_saved` when work cannot be kept, `busy` |
| `GET /api/backups`, `POST /api/backups` | O W H | The list, last, failure, folder and how many conversations are at work; make one now |
| `POST /api/backups/restore` `{name}` | O W H | 409 `busy` while anybody is at work; makes `before-restore` first; answers `{restored, at, before}` |
| `POST /api/backups/import` `{path}` | O H | For `openteam restore FILE` while the daemon runs: copy a file among the backups as `imported` |
| `GET /api/storage`, `POST /api/storage/reclaim` `{dry?}` | O W H | Size of the database, free room; what would be freed (default), or free it and make the file smaller |
| `POST /api/rooms/ID/bring` `{settle?}` | W | Bring the result into the project's folder |
| `POST /api/findings/ID/dismiss` `{note}` | O W | Set a finding aside |
| `POST /api/rooms/ID/check` `{who?}` P | O W | Have the change checked; `changes` carries `review: {last, next, other, no, since, again, ran, tally}`. 409 `nothing`, `busy`, `twice`, `nobody`, `limit`, `not_kept` |
| `POST /api/files` (body is the file) P | O W C | Upload |
| `GET /api/files/ID` | O W C | A file of a message |
| `GET /api/files/ID/preview[?sheet=N&from=ROW]`, `GET /api/rooms/ID/file?path=P[&preview&sheet=&from=&part=&version=&text&download]` | O W | Preview, or the file itself; `text` gives the whole text and `hash` of a file that can be changed by hand |
| `POST /api/rooms/ID/file` `{path, text, hash}`, `/file-undo` `{edit}` | H | Change a text by hand, take that back: `{path, hash, edit}`; 409 `changed` `{who, at, hash, text}` or `busy` `{who}` |
| `GET /api/rooms/ID/file-versions?path=P`; `POST` `{path, version, hash}` | GET: O W, POST: H | Earlier versions of a file; put one back |
| `GET /api/rooms/ID/file-names?q=`, `GET /api/projects/NAME/file-names?q=`, `GET /api/projects/NAME/files?q=` | O W | Up to 12 names for `@`; what the conversations of a project brought or made |
| `GET /api/terminals?page=K`; `POST /api/terminals` `{page, room \| project, tab?, cols?, rows?, saved?}` | H | The page's terminals; open one (or a saved command's) in a conversation's folder or a project's. `tab` puts it beside others (4 at most), 16 at once in all |
| `POST /api/terminals/ID/keys` `{page, data}`, `/size` `{page, cols, rows}`, `/close` `{page}` | H | Keys as typed; the window's size; stop the shell and its tree |
| `GET /api/terminals/out?page=K&at=ID:N,…` | H, same origin | Server-sent events: `out` `{id, from, data}` (base64 bytes from place `from`), `state` `{terminals}`. Each shell keeps 5,000 lines or 8 MiB; `at` takes up after a reload or a lost connection |
| `GET /api/terminal-commands?project=`, `POST` `{project?, commands: [{id?, name, lines, how, only_here}]}` | H | Saved commands: `how` is `tab`, `split` or `here`; kept in `settings` as `terminal_commands` |
| `GET /api/rooms/ID/tree?path=&from=` | O W | One folder: `{entries: [{name, path, kind: dir/file/link, size, status, marks: key/hidden/made}], total, more, cut, git, stamp}`; names in natural order, folders first, a folder with one folder in it is one entry (`a/b/c`), 300 entries a page. `status` is git's word: modified, added, untracked, conflict, ignored, has changes |
| `POST /api/rooms/ID/tree-watch` `{dirs: {path: stamp}}`, `GET …/tree-about?path=` | O W | Which of the shown folders changed (the page asks every 3.5 s while the panel is seen); what a deletion takes away and whether a copy is kept |
| `POST /api/rooms/ID/tree-do` `{do: file/folder/rename/move/delete/bring/undo, …}` | H | The changes by hand to the tree; each answers `{path, edit}`. `bring {in, file}` copies a finished upload of `/api/files` into a folder under a free name |
| `GET /api/rooms/ID/grep?q=&regex=&word=&case=&include=&exclude=&in=` | O W | `{files: [{path, hits: [{line, text: [[words, is_hit]]}]}], hits, cut: hits/time/null, engine}`; at most 500 hits, 12 s |
| `GET /api/rooms/ID/quick?q=&recent=[…]` | O W | Quick Open: up to 30 `{path, name, folder, line?, why?}`; `name:12` gives `line`; nothing typed gives `recent` and the files with changes |
| `GET /api/rooms/ID/editors`; `POST /api/open` `{what: app, app, room, path?, line?}` | H | The editors installed on this computer and the last one used for the project; open a file or the folder in one |
| `GET`/`POST /api/projects/NAME/format` `{command, newline, ends}` | GET: O W, POST: H | What a save by hand does; `POST …/file` takes `tidy` (apply it) and `secret`, and answers `format: done/failed`, `program`, `why` |

### Earlier sessions

- **Reading.** Each adapter with `past` (a `Reader` in `agents/adapters/past.py`) says where its sessions lie in a login folder and how one file is read into a `Past`: id, folder, branch, model, title and what was said, with each stretch of tool calls as one line. Claude Code: `<login>/projects/*/*.jsonl`; Codex: `<CODEX_HOME>/sessions/**/rollout-*.jsonl` and `archived_sessions/`; Antigravity: `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl`, its folder from `conversation_summaries.db` (only id and folder are taken) or `history.jsonl`. OpenTeam runs Antigravity in a folder of its own, so `Reader.carry` copies the one session there when it is brought in; the original stays. The login folders are the usual one and those of `[accounts]`. A line that does not fit is passed over; a file without one readable line, or over 256 MB, is listed under `problems` and never guessed at.
- **Cache.** `agents/history.py` keeps table `sessions(path, key, harness, account, size, mtime, id, folder, branch, model, title, started, updated, count, problem)`, an FTS5 table `words(key, title, text)` (24,000 characters a session, through `tidy` and `redact`) and `brought(harness, id, room, at)` in `OPENTEAM_HOME/earlier.db` (0600). It is a cache: `FORM` rebuilds it, and deleting it loses only the marks of what was brought in (a seat with that session id still says so). A look runs in a thread, at most every 30 s, and reads only files whose size or time changed. Only the programs in the setting `earlier` are read; a list call names them.
- **Search.** `ask()` takes `agent:`, `since:` (`3d`, `2w`, `today`, a date), `folder:` and `branch:` out of the words; the rest is an FTS5 prefix match (without FTS5, the titles). Sessions whose id is in `turns` or `seats` were made by OpenTeam and are left out, unless brought in.
- **Bringing in** (`engine/earlier.py`). Refused when the folder is not on this computer or the file changed in the last 90 s. One room, no lead, one seat of the session's program with its login (`main` for the usual one); `session_id`, a `session_key` from `turns._session_key` and `last_seq_seen` at the last copied message, so the first turn resumes and is told nothing again. The first request and the latest 200 messages are copied with their times, through `tidy` and `redact`, `copied = -1` (no going back or branch into them); tool calls are notices. A seat that already has the session id answers `already`. Only from this computer (`here`), as a phone would carry the person's files elsewhere.

## Going back and branches

| Route | Who | Does |
|---|---|---|
| `GET /api/rooms/ID/back?seq=\|before=\|step=&what=&who=` | H | What going back would do |
| `POST /api/rooms/ID/back` `{seq\|before\|step, what, who?, stop?, seen?, say?}` | H | Go back; `say` `{text}` is sent in place of `before` |
| `POST /api/backs/ID/undo`, `GET /api/backs/ID/messages` | H, O W | Undo; what was set aside |
| `POST /api/rooms/ID/branch` `{seq\|before}` | H | New conversation from this point |
| `GET /api/rooms/ID/compare` | H | Original and branch; `file=` gives a patch |
| `POST /api/rooms/ID/keep` `{seen}` | H | Put the branch's files into the original |

### Earlier sessions

| Route | Who | Does |
|---|---|---|
| `GET /api/earlier?q=&after=&project=` | H | `programs` and which are `chosen`; one page of 50 `sessions` (newest first), `total`, `every`, `more`, `problems` (files that could not be read), `wrong` (operators not understood), `state` of the look in the background. Without a choice nothing is read |
| `POST /api/earlier/programs` `{programs}` | H | Which programs' sessions are read; what is untaken is forgotten in the cache |
| `GET /api/earlier/KEY` | H | One session read anew: first request and the latest 30 messages, cleaned; `resume` command, `id`, `path`, `room` if it is a conversation already |
| `POST /api/earlier/KEY/continue` `{request_id}` | H | A conversation in the session's folder that resumes it; `{room, already}` when there is one |

### Shared work, routines, memory

| Route | Who | Does |
|---|---|---|
| `GET /api/todo?room=` or `?project=` | O W C | Tasks |
| `POST /api/todo`, `/todo/ID` `{do}` | O W | Add; `start`, `done`, `open`, `again`, `drop`, `stop`, `change` |
| `POST /api/todo/done` | C | `done 3: …` in a thread |
| `POST /api/rooms/ID/check-results` `{on}` | H | The switch on the plan: check the result of shared work in this project |
| `GET /api/routines` | O W | Routines, check-backs and targets |
| `POST /api/routines` | H | Make or change one (`id`) |
| `POST /api/routines/ID/goal` `{decide, text}`, `/allowed` `{remove}` | H | The person's word on a goal; drop an allowed command |
| `POST /api/routines/ID/run\|pause\|resume\|delete`, `/checks/ID/cancel` | O H | Run, pause, delete; cancel a check-back |
| `GET /api/pause`, `POST /api/pause` `{on}` | O W C | Since when everything is paused; who waits for the fifth; pause or go on |
| `POST /api/keep-fifth` `{on}` | H | Keep a fifth of the plan for the person |
| `GET /api/proposals`, `POST /api/proposals/ID` `{keep}` | W, H | Proposed routines and skills |
| `GET /api/memory?project=` | O W | Lines, notes, waiting, history, settings |
| `POST /api/memory`, `/erase`, `/tidy`, `/history/ID` | O W | Write, erase, tidy, restore |
| `POST /api/memory/add`, `/take-out` | O W C | What the person says to remember or remove |
| `GET`/`POST /api/memory/note`, `POST .../note/remove` | O W | One note |
| `POST /api/memory/ID` `{keep, text?}`, `/memory/seen` | W | Yes or no to a waiting save; end new marks |
| `POST /api/memory/settings`, `/inside`, `GET /api/memory/found` | H | Settings; the copy in the repository |
| `POST /api/memory/move` `{project, line, to}` | O W | A project's line to its organization (`to: organization`) or back |
| `GET /api/organizations`, `POST /api/organizations` `{name, goal, projects, was}`, `/NAME/delete`, `/link` `{project, organization}` | O W (changes H) | Organizations, their goal and projects |

Every memory route takes `organization=NAME` or `group=NAME` in place of `project`.

### Agents, logins, tools, skills

| Route | Who | Does |
|---|---|---|
| `GET /api/agents`, `POST /api/agents` | H | List; add a known one `{id, env?}`, an own command `{kind: "command", label, command, env?, was?}` or an address `{kind: "url", label, url, header?, secret?, was?}` |
| `POST /api/agents/ID/check`, `/delete` | H | Start once, no model call, up to 45 s; delete (`in_use` while a member uses it) |
| `GET /api/logins`, `/logins/flow` | H | Logins and missing programs; sign-in progress |
| `POST /api/logins`, `/logins/again\|terminal\|cancel\|remove\|use\|default\|check\|takeover` | H | Manage logins |
| `GET /api/programs/flow`, `POST /api/programs/install` `{harness}`, `/cancel` | H | Install a missing program: `{state, stage: looking\|downloading\|checking\|installing, received, total, why, message}`; `why` of a failure is `offline`, `stalled`, `download`, `checksum`, `signature`, `disk`, `unsupported` or `setup` |
| `POST /api/keys/check` `{reference}` | H | Can an `op://` or `aws-sm://` reference be read: `{ok, how, message}`, never the value |
| `GET`/`POST /api/tools`, `POST /api/tools/NAME/try\|signin\|delete\|use` | GET: O H, POST: H | Tool servers |
| `GET /api/tools/elsewhere`, `/return-address`, `POST /api/tools/read`, `/bring` | H | Bring in from other programs |
| `POST /api/toolasks/ID` `{do: give\|later, tool?}` | H | Answer a member's request for a tool |
| `GET /api/skills` | O W | Skills |
| `GET /api/skills/one`, `POST /api/skills`, `/skills/look\|newer\|remove` | H | Read, keep, check for a newer one, remove |

### Chat apps, channel agents, GitHub

| Route | Who | Does |
|---|---|---|
| `GET /api/channels`, `POST /api/channels/APP/connect\|code\|start\|disconnect\|decide\|tell\|install` | H | Set up a chat app (never returns a token) |
| `GET /api/channels/slack/channels`, `POST .../channels/ID` `{project, access}` | H | Slack channels |
| `GET /api/desk`, `/desk/list`, `/desk/check/NAME`, `/desk/agents/ID/answers` | H (`list`, `check`: O too) | Channel agents |
| `POST /api/desk/agents`, `/agents/ID`, `/agents/ID/delete\|try`, `/agents/NAME/on`, `/questions/ID`, `/answers/ID`, `/gaps/ID` | H (`on`: O too) | Manage and decide |
| `GET /api/desk/door`, `.../door/outbox`, `POST .../door/message`, `/door/press`, `/door/outbox/ID` | C | What a chat door hands over and posts |
| `GET /api/pulls/ID` | O W | A pull request with checks and comments |
| `GET /api/rooms/ID/pull?base=`, `POST` `{head, tree, title, text, base, draft, careful, pull}`, `GET .../pull/text`, `POST .../pull/write` | H | Preview, send, let a member write the text |
| `POST /api/pulls/ID/look`, `/seen`, `/ask` `{what, event?}` P | W | Ask GitHub now; comments read; send the member to it |
| `POST /api/pulls/ID/auto` `{on}`, `/ready` `{head}`, `GET`/`POST .../review` | H | Automatic wake; mark ready; review |
| `GET /api/link?url=`, `POST /api/link/start` P (POST) | W | A conversation from an issue or pull request |
| `GET`/`POST /api/waiting`, `POST /api/waiting/ID` `{do}` | W C (`POST /waiting`: C) | What others ask for |
| `GET /api/waiting/ID/reply`, `POST` | W, H | The answer to them |
| `GET`/`POST /api/github-in` | W, H | GitHub as a way in |

MCP tools are in `server/mcp.py`; `TOOLS` says which scope has which.

### Rows and events

- Event types: `message`, `turn`, `run`, `room`, `notice`. An event is `{id, room, run, type, data, at}`; the stream sets `event:` to the type and `data:` to the object. `after=0` replays everything kept; without `after` it starts now. A message of kind `notice` or `refused` is sent as type `notice`. `data` for a turn is `{turn, seat, state, model, usage, error}`, for a run `{run, state, summary?, question?}`. Times are Unix seconds.
- A message row: `{seq, room, run, turn, sender, recipients, kind, reply_to, text, summary?, at}`. A question copied to the lead's room has the original as `reply_to` and the child run as `ref_run`.
- A delivery: `{id, room, run, origin_ref, kind: "ack"|"said"|"question"|"result"|"failure"|"approval", sender, harness, text, state, about}`. `said` is a member speaking under its own name. `result` is the lead's reply, or the end of work that was stopped or partly failed.
- A chat scope sees only rooms of its own origin and rooms shared with it; anything else is `not_found`.
- `rooms.origin_ref` is a thread in a chat app; `rooms.talk` is the reference the page chose. The page uses `talk`, else `origin_ref`, else `room:ID`.

## Rules that hold everywhere

- **Rights of a run.** `_begin`, `say` and `_restrict` cap a run by its `parent_run`'s policy, again before each turn, so a lead's work never has more than the lead. `_restrict(run, door, phone)` is called for everybody whose words reach a run; with `phone` the run asks from then on.
- **Whose rules apply.** Each run stores its door and whether it may write. A message from another door leaves only the rights both have, and the lower door (chat apps below `web` below `owner`). The grant is checked before every turn. From a chat app, a room whose folder is not a configured project is refused. A write from the page or a chat app needs a grant for that project and door, and a harness with `writes_confined` or `asks`.
- **Approvals.** `detail.hidden` means something was cut or masked. The original stays in `Approvals.originals` while it waits, never in the database; only the page on this computer may then allow it. `key` is a hash. OpenTeam's own words come from `acts.touches` (`detail.touches`, `alarm`, `fold`: the command may hide behind a fold). `detail.why` is the agent's reason, `detail.typed` (Antigravity) types into a running command, `detail.does` (ACP) says an edit deletes or moves.
- **git** runs only through `projects.git` (which starts no program the repository names) and `projects.add`. A tool server that is a command starts through `tools.start`, which passes only `PASSED` and its own keys.
- **MCP argument types** are checked against the schemas, so `"false"` is never read as true.
- **Turns.** A turn keeps its `pid` until the process ended, also when cancelled, and `recover` stops every process that has one. A turn token works only while its turn runs. A `round` turn gets the transcript since the seat's `last_seq_seen` up to `input_to_seq`, and moves the mark only when its answer is saved. `handoff`, `followup` and `inbox` turns get only the `seqs` listed and do not move it. A lead turn that runs again gets `already_started` from `start_team` and `continue_team`. The bridge passes the client folder and a request id as `openteam/cwd` and `openteam/request_id` in `params._meta`.
- **Questions.** A question in a child room is copied to the lead's room; an answer in either closes both. Without `to` an answer goes to the oldest open question, with `to` to the oldest of each named seat. A question gets a delivery only when it is the oldest open. A CLI's own question (a tool server's, or Codex `request_user_input`) goes through `core.questions.put` as an ordinary question and the answer returns into the same turn.
- A folder the daemon cannot read gives `folder_blocked` (503), from `folders.blocked`.

## Adapters and runner

```python
runner.run_turn(spec, *, on_start=(pid, pid_started), on_session=(id), cancel=threading.Event, ...) -> TurnResult
runner.kill_orphan(pid, pid_started, marker) -> bool
```

`TurnSpec`, `TurnResult` and `Invalid` are in `agents/adapters/base.py`; `base.py` documents each field. `TurnResult.status`: `done`, `failed`, `timeout`, `cancelled`, `session_lost`, `quota`, `auth`.

- Prompts go on stdin, never argv.
- Every process of a turn has `OPENTEAM_CHILD=openteam`, the marker for `kill_orphan`. `pid_started` is Unix seconds.
- A turn without `still_s` ends at `timeout_s`, or earlier after `SILENT_S` of silence.
- A CLI's error gets one advice sentence in front (`HELP` in `base.py`); its own words stay, because `lasting.PASSES` looks for them.
- The runner asks `refuses(cwd)` before `build`, starts no read-only turn on a harness without a read-only mode, and passes only session ids that match `session_ids`.
- **Usage** is of this turn only, `input` includes the cached part. Some CLIs count over a session (Codex tokens, Claude cost, Antigravity tokens), so `usage["cumulative"]` holds the totals and is passed back as `usage_before` on resume; a figure that cannot be derived is `None`. `usage["room"]`/`usage.context` is how much of the model's context is taken, where the CLI tells.
- Tests replace the programs through `OPENTEAM_<PROGRAM>_BIN`. `tests/fakes/fake.py` lists the directives (`[[fake answer=...]]` and so on) at its top.

## Agents a person adds

- `adapters.ADAPTERS` is a live view: the built-in ones plus `~/.openteam/agents.json` (mode 600), written only by `agents/added.py`. `adapters.get` refuses a removed name; `adapters.about` still answers so old conversations can be read.
- All `/api/agents` routes are `here=True`, because adding an agent makes a command run. A secret never comes back; an empty `env` value or `secret` keeps the old one only for the same command, or the same origin and header.
- An `outside` agent (`url`) never leads or writes. `prompts._outside` writes its prompt without folder, rules, memory, files or tools. Its session id is the `contextId`, with `~TASK` while a task waits for an answer.

## Tool servers and skills

- An entry in `tools.json` (or `[mcp.NAME]` in `config.toml`): `url` with `headers` and `client`, or `command` with `args` and `env`; `about`; `free`; `tools: {TOOL: free|ask|off}`. Once `tools` has anything it decides instead of `free`, and an unlisted tool asks first.
- `tools.of_seat` gives an adapter `ask`, `allow`, `off` and `only`. An adapter that cannot honour one must leave the server out.
- `tool-states.json` holds what was last seen (`works`, `sign_in`, `silent`, and each tool's `reads` hint), written by `tools.noted`.
- **Keys never go to the page.** `tools.shown` gives names; `foreign.veiled` cuts what looks like a key and says `veiled`, and the page then leaves the address out on save so the stored one is used.
- Bringing in: rows come without values, `POST /api/tools/bring` names the source again and the server takes keys from there. Nothing in a text or file is run.
- A GitHub entry with `gh: true` stores no key: `ghbridge.py` reads `gh auth token` itself, because an adapter writes headers into files of a turn.
- Sign-in fails with `own_client` where the service does not register OpenTeam by itself; the person then enters a client ID and secret.
- Skills live in `~/.openteam/skills`, with their source in `skills.json`. `look` and `newer` read into memory within the limits in `skill_sources.py` and give a token; `POST /api/skills {token, path}` keeps exactly what was shown.
- Settings pages: `web/views/settings/map.js` names the pages, `finds.js` what search finds. A page module has `draw(at)` and optionally `enter`, `tick`, `title`, `live`.

## Groups (saved teams)

A row of `saved_teams`: name, about, `spec`, and a `version` that changes on each save.

```
members: [{part: works|checks|plans, member: NAME} or {part, name, harness, model?, effort?, role?, account?, skills?, tools?, web?, sub?}]
way: parallel | deliberation | review | relay      rounds: 1 to 3, repairs at most (review)
ask_me: {plan, result}      limits: {turns?, minutes?}, never above the config
```

- Groups, members and coding agents share one namespace (`core.crew.name_free`); renaming a member renames it in groups.
- A group gives no rights: only the member that `works` may write, and only if the caller may let it.
- `@NAME` with several members makes a lead room that waits and a room under it; the lead only sums up. `rooms.team` is the copy the room was made with; the group goes on in its room unless its `version` changed.
- `way` on a message makes an unsaved group of the members in `to`. Order gives parts: `relay` with two is works, checks; with more, plans, works, checks; `review` works then checks; `deliberation` all check. Its `version` comes from members and way.
- **Run state.** `runs.flow` holds the copy and progress (`todo`, `now`, `repairs`, `open`, `turns`, `minutes`, `ask`, `paused`, `wishes`). Phases: `plan`, `work`, `check`, `repair`, `open` (each alone), `settle`. `core.advance` calls `step` when a round has no turn left, and `step` queues, asks or ends in one transaction.
- A checker gets the answer and the file changes (at most `CHANGES_CHARS`); its `submit_result` needs `findings: "none"|"some"`, else the check counts as not done.
- A group's own question has no seat; `ask.about` is `plan`, `limit`, `result` or `back`. Only the option itself is a yes. Minutes stand still while one is open. A plan or limit question unanswered for `WAIT_S` ends the run; a result question stays. Minutes are checked between turns.
- `message_teammate` is not offered. What the person says mid-run goes to members at work and into the next turn of the others.
- What a member may use (`skills`, `tools`, `web`, `sub`) belongs to the member.
- **Check each other** (`comparing.py`): only `deliberation` of exactly two, begun on the page. In `open`, `submit_result` asks for `claims`; in `settle` for `compare` (`[{claim, mine?, verdict: agree|differ|changed, why}]`). Code joins them, not a model: a claim either disputes is a difference. One senseless entry makes a member's whole list unreadable, since the dropped one could be the disagreement.

## Shared work

`plan_tasks` fills `tasks`; `Tasks.tick` (a scheduler thread) starts, joins and wakes. The lead's run stays open while `holds` says so.

- A member's task needs `done_when` (10 to 600 characters) and the member hands in proof; a person's task needs none. A later task gets up to 6,000 characters of each result it builds on.
- **Joining** merges one task after the other into the team's copy. Conflict marks, or a check that passed before and fails after, send it back (twice at most). `rooms.checked` `{at, checks}` is the last state of checks; they run before a join only when the commit differs, so what was broken before is held against nobody. A join that breaks a check is `git reset --hard` in the copy only. `tasks.onto` is the commit it began from, used to redo after a crash.
- `tasks.checked` is 1 when every check that could say something passed; otherwise "done, not checked". A timed-out or stopped check is reported and sends nothing back.
- **Limits.** A `quota` task is open again with `not_before` (the limit's end, or half an hour). No task starts while a limit for all models is known full. The person hears once; after three pauses the task fails. A limit on the lead's run sets a check-back, at most three times without the person. No model or login changes.
- `limits.tasks_at_once` counts per login across conversations. The lead may redo a task three times; the person's "again" resets that count.
- A person's task counts under "Needs you" once it can begin, and is mentioned once more after 24 hours.
- A question (`message_teammate` with `?`) to a finished member starts a read-only `handoff` run in that member's room, at most ten minutes, once per asker and task. The asker's run stays open until the answer arrives.
- `goes_out` of `plan_tasks` is what the lead says leaves the computer; it changes no right.
- A terminal takes a task with one `UPDATE … WHERE state='open' AND taken IS NULL`, which makes it the person's. After `finish_task` the team goes on with the conversation's door, never the owner's.
- A shown step of a command has `says` ("Runs the tests", "Checks the code", "Checks the types", "Builds the project") only when the command is one plain check (`outcome.says`).
- `did` of a run (`outcome.py`) lists files and saved checks from the record; a command behind a pipe or `;` is `unknown`.
- `runs.task` says which task a run works on, so `used` counts repairs and time before pauses. No money. `progress` keeps one line, shown and given back after a break.
- Stop ends all members' runs, join checks and everything not begun.

## Lasting work

- A run is lasting when `runs.until` is set: it works in a separate copy or became shared work, and its door is no chat app. Children share `until`. Behind it `_begin` refuses with `limit_time`, keeping `limits.minutes` for a last turn. Each word of the person moves it; sleep, time away, open approvals and limit pauses are added.
- A lasting turn ends by `still_s` (twice as long while a command runs) or `Runs.expire`.
- **Cut off.** A turn with `tree` is queued again under the same number with `attempt + 1`, and its old steps' keys get a suffix. Otherwise it is `lost` and the person is asked "Go on" or "Stop".
- `turns.not_before`, `turns.waits`: pause after a `PASSES` failure.
- **Used-up limit.** The same turn is queued with the same session, login and rights, `not_before` the told time or `AGAIN_S`, at most `WAITS` times. It goes earlier if the program reports room more than five minutes after, or another turn of that login succeeded. An unfinished command that sends something out makes it a question. Lead-called members, terminals and routines are only told. A word of the person retries; stop, archive, delete or writing to someone else ends it.
- `paused` of a turn may name `instead`: a ready member or program of another maker, on a subscription with room and the same rights; never another login of the same program. Using it keeps the files and loses what the first one read.
- `usage.share` `{harness, percent}` is the difference of two meter readings and is left out when unsure.
- **Pause everything** (`engine/pause.py`, setting `paused` = since when). The scheduler takes no turn, desks claim nothing, routines, check-backs and timers rest. Running turns are cancelled and queued again with their session; `go_on` is the only way back, so a turn that may write runs again only by the person's press, and one that may have sent something out is asked first. `go_on` adds the pause to deadlines (`core.slept`) and makes overdue routines due once. Project checks already running are not stopped.
- **The fifth** (setting `keep_fifth`, default on): `pause.held(core, seats)` holds only work that nobody asked for just now (routines, goals, check-backs, waking a lead) while a window of a subscription login is over 80%. `Adapter.draws(window, model)` says which windows count for a member: for Claude Code and Codex those of every model, for Antigravity those of the group of its model (without a model, Gemini). `accounts.no_room_until(seat)` asks the same of a used-up limit before new work is given.
- **Stall** (`crew/stall.py`): unsettled shared work with no turn, question, approval, check-back, join, open task of a person, `not_before` or full login for `STILL_S` wakes the lead once, then asks "Go on" or "Stop it". State is setting `stall:RUN`, keyed by what was done, so one standstill is asked about once.
- `core.turns.waits(turn)` is the page's sentence; `lasting.in_vain(room)` is asked before a check-back or redo.
- **A turn that goes round in circles** (`crew/stall.py` `Watch`, kept at `core.steps.watch`, fed by `Steps.record`). Only a top-level call that has just ended counts (`CALLS`: command, read, edit, search, web, tool, image; not `room: ` tools). The same call (kind, title, input, diff) with the same result (state, exit, output with its numbers left out, so a time is no news) three times among the last ten, or five failed calls in a row, or `limits.tool_calls` (500) calls of the whole work since the person last wrote in it (counted after each ten of the turn), or a process tree over 8 GB (at most half the memory; read every 10 s by `Scheduler._memory`) sets `Watch.stopped[turn]` and the cancel signal. `Scheduler._work` then calls `stall.stopped`: the turn is `lost` with `error` `stuck|calls|memory: …`, and the person is asked "Go on" or "Stop" as after a cut-off (`lasting.asked`/`answered`, the note names the reason). "Stop" is a `cancelled` turn. State is in memory and ends with the turn.
- **Memory.** `Turns.full` refuses a place while another turn is at work and `processes.free_memory()` (macOS `kern.memorystatus_level`, Linux `MemAvailable`, good for 2 s) is under 1 GiB: "Starts when there is more free memory." A turn alone always begins. Time stands still meanwhile, as for any wait for a place.
- **Process trees.** `processes.kill_group` remembers every process it sees below the leader (pid with its start time, from one `ps` table), sends TERM, then KILL, and looks again after 0.3, 0.7, 1.5 and 2.5 s, so a child that left the group or whose parent has gone is stopped too.
- **Named failures** (`engine/failures.py`): `reason(state, error)` is one of `auth quota capacity network filter model context program timeout stalled`, or none. `reading.room` gives each run and turn `why: {reason, says, next}`; the chat apps get `next` after the error text. The program's own words are never replaced.

## Logins and limits

- `TurnSpec.account` is the seat's login, else `default_accounts`, else the CLI's usual one (`main` means that). A session belongs to a login (`seats.session_key`).
- Page logins are in `OPENTEAM_HOME/logins.json`; `config.toml` wins. An entry is a folder or `{dir, kind, ...}` with `kind` `bedrock`, `vertex` or `api`; `secrets` names a mode 600 file.
- Adapters declare `login_env`, `limits` (a command, no model call), `limits_in`, `identity`. Whoever reads an event stream calls `accounts.seen`; `finish_turn` calls `accounts.turned`. The latest record is setting `limits:HARNESS:LOGIN`.
- An `auth` failure of a subscription turn sets `refused` until a turn works; `openteam doctor` shows a FIX line.
- `programs/install` downloads the program from the adapter's `hosts` (one at a time; the request holds only a name): `release` names the file and its digest, the download is hashed while it is written, a mismatch deletes it, `system/signing.py` (`codesign`, Team ID) must say `ok` on a Mac, only then `put` places it (Claude Code: its own `install`; Antigravity: copied to `~/.local/bin/agy`; Codex: a folder of OpenTeam's own, `OPENTEAM_HOME/programs/codex/VERSION`, linked from `programs/bin`, where `binary()` also looks). Staging is `programs/.staging-NAME`, removed always. `install.sh` still runs the makers' lines.
- `system/keys.py` keeps saved values in the Keychain (`security -i`, base64 so that nothing needs quoting) or the Secret Service, as `openteam-key://NAME` in the file that held them: chat tokens (`channels/saved.py` `Store`), cloud keys (`accounts.py`), tool servers (`tools._write`), added agents (`added._write`). `keys.live` reads a pointer or an `op://`/`aws-sm://` reference when a program starts (`tools.of_seat`, `base._secrets`, `clean_env` for `[env]`, `acp.env`, `a2a.given`); `server/http.py` `protect_keys` moves what older versions left in files. A copy of OpenTeam with its own `OPENTEAM_HOME` has its own service name; `OPENTEAM_KEYS=file` switches the keychain off (tests, trials). The stand-ins are `OPENTEAM_SECURITY_BIN`, `OPENTEAM_SECRET_TOOL`, `OPENTEAM_OP_BIN`, `OPENTEAM_AWS_BIN`.
- `system/shellenv.py`: where launchd or systemd started the daemon (`XPC_SERVICE_NAME`, `INVOCATION_ID`), `clean_env()` and `Adapter.binary()` use the environment of the login shell too (`$SHELL -ilc`, 8 s, kept 60 s). `clean_env()` drops `DAEMON_ONLY` variables.

## Daemon, command line and files

- `config.load()` rereads the whole config each call. `OPENTEAM_PORT` overrides the port.
- `openteam serve` runs `server.main()` (SIGTERM stops cleanly); `bridge.main()` is `openteam stdio`. Token files in `OPENTEAM_HOME`, mode 0600: `token`, `slack-token`, `teams-token`, `telegram-token`.
- **Backups** (`engine/backup.py`): `openteam-YYYYMMDD-HHMMSS-KIND.tar.gz`, KIND `auto`, `manual`, `before-restore`, `before-delete`, `imported`; mode 0600 in a 0700 folder. `manifest.json` (`format`, `schema`), `openteam.db` made with SQLite's backup API from a read-only connection, `settings/` with `config.toml`, `projects.json`, `tools.json`, `skills.json` and the folders `memory` and `skills` (nothing else: no key, token, login or attachment). `keep` is the rule of retention (14 days of `auto`, one a week for 8 weeks, the newest 10 of the rest). `Backups.tick` (scheduler, every 10 minutes) makes an `auto` one when the last is a day old, the database or its log changed since and there is a conversation; a failure is `settings.backup_failed` and is tried again after an hour. Restore: `unpack` writes only the known names inside a folder of its own, `prepare` checks the copy (`integrity_check`, schema not newer than `MIGRATIONS`), migrates it and puts into it the rows of `tokens`, `devices` and `grants` as they are now, then under the database lock `Backups.restore` checks that nothing runs (`at_work`, `core.holding`), makes `before-restore` and lays it over the live database with `DB.replace_with` (the backup API). With no daemon `restore_offline` replaces the file. `uninstall --delete-data` makes `before-delete` beside the folder first (`__main__.goodbye`) and `install.purge` deletes it.
- **Room** (`engine/upkeep.py`): `level(free, total)` is 1 below min(10 %, 20 GiB), 2 below min(3 %, 5 GiB); `Upkeep.disk` looks at the disks of the home, the copies and the projects once a minute and `state.disk` carries the worst or null. `reclaim` thins `steps.detail` (strings over 2,000 characters of finished `command`, `read`, `search`, `web`, `tool`, `think`, `agent` steps, except the keys a step line needs) of rooms not updated for 30 days and without an active run, cuts `check_runs.output` of old checks, deletes `events` older than that, then `DB.compact` (a connection of its own: `VACUUM` fails on one that has the views of `SHOWN`). `Upkeep.tick` does so by itself, without compacting, when the file is over 1 GiB, once a day.
- Local commands use `core.open_core()` (login code, grant, revoke, grants, prune, delete_room, reads) and need no daemon. Everything that starts or stops work goes over HTTP.
- `install.manager()` is `launchd`, `systemd` (a user unit, `unit.text`; `OPENTEAM_SYSTEMCTL` names a stand-in for tests) or nothing, and then the person is told what to keep running. Quoting of the unit: `:` before the program (no `$` substitution), `%` doubled, every word in double quotes; `Restart=on-failure`, `TimeoutStopSec` above `LEAVE_S`. Linux uses `xdg-open` (`projects/opening.py`; no text editor), `systemd-inhibit` with `cat` (`engine/awake.py`), `zenity` or `kdialog` (`projects/folders.py`); in WSL `wslview` or `cmd.exe /c start`. Unix-only imports (`fcntl`, `pwd`) sit inside the functions that use them, so that `openteam --version` runs on Windows, where `main` refuses everything else. `install.json` remembers extra login folders.
- `install.daemon_python()` is `venv/service/OpenTeam`, a copy of the interpreter; its file name is what macOS shows when asking for a folder. It has its own folder because `venv/bin/OpenTeam` and `venv/bin/openteam` are one file on most Mac disks. Of a framework Python the inner `Python.app` is copied.
- `plugin/` is what other programs install from the repository (`.claude-plugin/marketplace.json` names it). There is no `.agents/plugins/`, because Antigravity is not started in a project that has one.

## The page

- `web/` is served without sign-in: `app/`, `views/`, `parts/`, `styles/`, `voice/`, `assets/` (layout in [AGENTS.md](../../AGENTS.md)). `app/theme.js` runs before drawing.
- `index.html` gets `/v/<mark>/` before its scripts, styles and pictures, from names, sizes and times of all files (`http.py:_mark`). A module's own asset names go through `asset()` in `parts/element.js`.
- The terminal (`views/terminal/`): `link.js` holds the terminals of the page and their one stream, `screen.js` loads xterm.js from `assets/vendor` the first time and makes its style elements constructed sheets and its letter colours style properties, so the content policy stays as it is; `deck.js` draws tabs, panes, find and the saved commands (`saved.js`); `floating.js` is the one not tied to a conversation, a sheet along the bottom that shortens `.work` and `.panel` by `--term-h` (the height, kept in the browser; its top edge is a separator); `panel/terminal.js` is the panel's tab and the Control ` key.
- To work without spending quota, see the trial daemon in [AGENTS.md](../../AGENTS.md).

## Chat apps

- `channels/settings.py` (`web`, `here`) calls the same `connect` as the command line. Jobs are started or stopped only by the installed OpenTeam. `install` runs pip after the click only.
- `core.set_decide_from` keeps setting `decide_from`: an `approval` delivery is a card only in that app, else a line with the page address. `cards` in `APP.json` maps `a:ID` or `q:SEQ` to the message; only the linked person's press counts, and a cut card has no allow button.
- A chat app's `access` never gives more than a grant or yes; a room of members in a read-only chat conversation cannot write.
- **Sharing.** `share_room` shares a room with one app (`shared_door`); another app gets `shared_elsewhere` (409) until it is off there. When a delivery of a room without `origin_ref` is sent, its `remote_id` becomes `origin_ref`. Rooms not shared are invisible.
- Each app has `setup`, `run` (idles while off), `link_status`, `on`, `off`. Its token is `OPENTEAM_HOME/APP-token`, mode 0600; `OPENTEAM_URL` and `OPENTEAM_TOKEN` override. `redact` returning changed text blocks a post. Daily budget, grants and projects are the core's; a refusal reaches the person as `message` and `next`.
- Deliveries are settled `sent` or `failed`; one that could not reach the service stays and is retried.
- `door.Bot` is the base class: a bot gives `post`, `edit`, `parts`, `later`, `reason`, `known`, `post_delivery` and calls `act`.

**Slack.** `origin_ref` is `CHANNEL:THREAD_TS`; `request_id` is `slack:CHANNEL:TS`, so a message runs once. History read after a gap identifies messages by `ts`. A delivery without `origin_ref` opens the thread in a direct message.

**Microsoft Teams.** `origin_ref` is `CHAT;messageid=ROOT`; `request_id` `teams:CHAT:ACTIVITY_ID`. The SDK (`microsoft_teams`, imported only in `_sdk()`, which restores the environment because it loads `.env`) runs on its own thread, one thread does the work. `teams.json` (0600) holds bot, link, `flat`, `current`, `project`, `posts`, `posting` (ids of parts sent; whether the next is `unsure`), `seen`, and for channels `places`, `in_teams`, `people`, `desk_at`, `cards_here`, `channels`. `places[].all` is learned from messages (Teams never says), false on a Graph 403. After a gap, `catch_up` rereads watched channels from Graph before handling new messages. Tests: `tests/fake_teams.py`; `test_teams_sdk.py` needs the SDK.

**Telegram.** Standard library. One thread polls `getUpdates`; `offset` is saved after each message, and dropped if older than 6 days (numbering can restart). No threads: a conversation is `BOT_ID-MESSAGE_ID`, `origin_ref` `CHAT:BOT_ID-MESSAGE_ID`; a reply follows the quoted message, else `current` if under 4 hours old. The token is in every URL, so errors are scrubbed. Text is split counting UTF-16 units; unparseable HTML is sent plain. `telegram.json` (0600). Tests: `tests/fake_telegram.py`.

## Channel agents

- Not rooms: tables `desk_agents`, `desk_questions`, `desk_answers`, `desk_gaps`, `desk_posts`, `desk_runs`.
- A door posts what it reads to `door/message` (`{mine}` means do nothing else with it), presses to `door/press`, and empties `door/outbox`, settling each with its `remote_id`.
- The `Desk` thread runs one question per turn with a `desk`-scope token whose only tool is `submit_answer`, in `desk/ID/public`; `internal/` is added only when a person will read the draft. An adapter says with `confines_reads` whether it may answer a channel.
- A posted answer is `kind="answer"`; `take_back` queues an edit plus a new message to the asker, so `edit_card` must work on a `post` message.
- The second look (`stage="look"`) is a fresh turn with an empty folder; anything but `sure: true` goes to the team. `outcome` is kept when taken back. `desk_answers.checked` is 0 once an answer built on it was wrong. `desk_gaps` hold question ids, never names; states `hidden`, `open`, `written`, `not_a_gap`.

## Routines, check-backs, search, interrupting

- `routines.py` owns `routines`, `routine_runs`, `checks`; `tick()` runs every second (tests set `core.routines.clock`). The next time is claimed in a transaction before anything starts. A routine runs as `Principal("web")` with `read` or `ask`, never `write`. A check-back (`check_back`) wakes its room with no more rights than then and now.
- Auto runs (`policy.auto`) are capped at `limits.auto_per_day` in 24 h (`limit_day`, retried in 5 minutes). A conversation may look again 6 times in a row without the person (`limit_chain`).
- **Failed runs** wait 30 minutes, doubling to 6 hours (`routines.retry`, count in setting `routine_tries:ID`). Only failures that do not pass by themselves (not a used-up limit, an overload or no network) count toward the pause after 3. The first is told (`failed` in the event).
- **Looks first** (`looks.py`): `{"kind": "files"|"git"|"command"}`; no model until something differs. `seen` moves only when the run started. Only such a routine may run every 5 to 59 minutes. `look` is taken from the page on this computer only, and a command runs outside every sandbox. A fetch is refused if repository settings could start a program.
- **Goals** (`goals.py`): routine with `until`; only its runs get `goal` in `submit_result`. It pauses as `reached`, `blocked`, `circles` (3 runs with no change) or `most`; only the person goes on or ends it.
- **Allowed every time** (`standing.py`): exact command and folder for that routine. Never offered for commands that send out or name a secret, contain a variable, `~` or `..`, are guarded, or for edits and tools. Gone if the routine's project or place changes.
- **Proposals:** only the page reads them; a yes rechecks rights. Five may wait per conversation.
- A routine with `web` off keeps the web off for runs it hands out. `post` delivers runs to a chat place; setting `tell_me` sends questions, approvals and results of long page runs to one app (`rooms.shared = 2`).
- **Quiet runs.** Work OpenTeam started offers `quiet`; a run is `quiet` if all turns said so and it left nothing; the page folds rows.
- **Interrupting** (`now`): the running turn ends as `interrupted` and a new one of the same kind gets the message in `turns.told`; interrupted turns do not count. `take-back` works only until a member read it; `interrupt.withdrawn` keeps it out of prompts.
- **Search** (`search.py`): FTS5 table `search` (rowid `messages.seq`) with triggers, older ones indexed in background; titles and everything said but OpenTeam's notices; fuzzy from 5 letters; `LIKE` without FTS5.

## Changes, states and undo

- `/changes` gives each file `parts: [{id, hash, seen}]`; a hash is of lines, not numbers, and marks live in table `seen`. Line remarks stay in browser `localStorage` until sent as one message.
- Every change OpenTeam makes (writing turn, task join, `settle`, undo) has an `edits` row, with commits under `refs/openteam/e/ID/a` and `/b`: `begin` before, `end` while the folder is held. No change, no row. No state (over 200 MB unknown to git, over 20 s, a crash) puts the reason in `why`. States go after 60 days or with the conversation. When the states in a git repository take more than 5 GB beyond its history (`States.spent`: `rev-list --objects --disk-usage` of `refs/openteam/e/*` against the branches, tags and remotes), the oldest half goes, as for a record; `why` says so.
- **Removing a copy** (`projects/removal.py`): what `git status` shows (also new files) is saved as a state commit in `refs/openteam/removed/ID`, the worktree is removed, and an entry `{id, room, folder, top, repo, branch, parent, commit, count, at}` is added to `settings.removed_copies` (14 days; `Upkeep.tick` and `States.forget` clear them). Bringing back adds the worktree on the branch again and lays `parent` to `commit` over it with `states.fit`, so a branch that moved on is respected. A repository inside with changes blocks the removal; ignored files are not kept.
- `states.fit` takes changes out, latest first, never restoring the folder as it was: an untouched file reverts, a later-changed one is `git merge-file`d, a conflict or binary stays and is named. `take_back` is all or nothing; `held(folder)` blocks other writers.
- **Folder without git** (`records.py`): the same scheme in `records/HASH/`. `folders.*` know nothing of records, so copies, branches, pull requests and check validity need a repository; use `states.did` for what a turn changed. git runs without the person's settings and with conversions off. No link is followed. What is not kept sits in the tree as mode `160000` with a mark (reason, size, time hash), so a change still shows. Not kept: secret-looking names, hidden files, over 50 MB, cloud-only files (never opened), inner repositories, program folders, unreadable ones. No record at all for the home folder or above, `~/Library`, over 20,000 files or 1 GB, under 1 GB free, or no git. Above 5 GB the oldest half of states goes.
- **A change by hand** (`editing.py`) is an `edits` row with `seat='human'` (`states.HAND`), made while `held` keeps every writer out; while a member writes it is refused (`busy`). It lands only on the content that the person began from, checked again just before the rename, by way of opened folders so that no link leads out. Mark, encoding, line endings, mode, owner and the Mac's extended attributes stay. Such a row is nobody's work: `Backs._changes` leaves it out, so going back keeps it (joined, or the file stays and is named), `States.not_its_own` keeps it out of what a run changed, and `prepare` tells each member with a session which files it was (`States.by_hand`). A file that no state holds (ignored by git, changed by a filter, named like a key) has a row without states: told, not undoable.
- **Versions** are the states `ID` + `a` or `b` of `edits` rows whose content of that file differs. Nothing more is kept for them.
- A lead does not begin a turn while OpenTeam itself holds its folder for a moment (`BRIEF`), since it would then only read.

## Going back and branches

- A point is the last message number that still counts. A member goes back if a turn of its ended after it: `keep`, `copy` (session copied at its mark, `TurnSpec.copy_of`), `fresh` (no mark, or model, login or sub-agents changed) or `new`. The old session is never changed.
- What is set aside keeps its rows in `messages`, `turns`, `runs`, `tasks`, `rooms` with `aside` = the `backs` row. Views of the same names hide them. **A query that must see everything names `main.turns`** (use and limits, lookup by number, end of turns after a crash, deleting, search).
- Order of a go-back: save files' state, `backs` row `doing` with the target, files, then all marks in one transaction. `recover` finishes a `doing` row. Refused while another conversation writes there. Undo works until someone writes or works there.
- `states.after_step` saves files after each finished step of a writing turn (skipped if the next began or it takes over a second); `/back` with `step` moves only files.
- A branch copies messages (`messages.copied`, no run or turn, so nothing counts twice) and takes no tasks, runs, questions or check-backs. Every member with memory gets a session copy. Files are the state before the first change after the point. `keep` is one `backs` row: `fit` removes the original's later changes and adds the branch's, or refuses with names; `start` and `branch_seq` then advance.

## Memory

- Under `memory/`: `everywhere.md` (2,000 characters) and per project `memory.md` (6,000), `notes/NAME.md` (12,000, 100 notes) and `index.md`. No writer cuts a file; over the limit it saves only when shorter. Only the prompt copy is cut, in whole lines.
- Notes are Open Knowledge Format 0.3; only the keys in `KEYS` are read, other lines stay. Names are lower-case, digits, hyphens; a link on the way is refused.
- `memory_saves` is `auto`, `ask` or `off` (hides `remember`).
- **The gate** (`gate.py`, code only, over the whole conversation family) makes a save wait, first reason wins: others read it or wrote in it, `web` or `tools` steps really ran, the person's own agent saves, then `asked`, `many` (after five in a run). At most 20 wait, 14 days, in no prompt.
- A new member gets all memory; a continuing session only what changed since `seats.memory_given`, all again after a failed turn and every 20th. `everywhere.md` is left out where others read, and a CLI whose own memory cannot be off is not used there.
- `tick` starts a read-only tidy run above 80% of the limit, at most weekly; its rewrite always waits.
- **Organizations and groups** (`organizations.py`, table `organizations(id, name, goal, created, updated)`). A project's `organization` is in its entry of `projects.json` or `[projects.NAME]`, a group's in `saved_teams.spec`. Their memory uses the same code under a key in place of the project's name, `organization:ID` (3,000 characters, notes as a project) or `group:NAME` (2,000, lines only), in `memory/@organizations/ID` and `memory/@groups/NAME`; `memory_history.project` and `memory_proposals.project` hold the key. `of_project` is the only place that says which organization a conversation is in, read from its project; `told`, `recall`, `project_overview` and the page ask it before any text is read. `told` gives Everywhere, the organization with its goal, the group, the project, then 10 titles of the organization's notes (`NAME/note`) and 20 of the project's (30 where there are none of an organization); with neither organization nor group lines it is as before. `remember(where=organization|group)` always waits (reason `wide`, after the gate's own). `Groups.ready` refuses a tied group in a project of another organization or of none (`other_organization`). A conversation's group is the saved group of its room or its parent (`rooms.team`, `rooms.crew`); members named in one message have none. Deleting an organization deletes its memory; its projects and groups belong to none.

## Findings, reading order, checks

- `submit_result` `points` (at most 20) and `settled` are stored in `findings` over the room family. The server reads the quoted line itself; a wrong path or line keeps the point without a place. A dismissed finding's repeat is dismissed. Two members on one place is not proof.
- A check (`crew/review.py`) is a run of its own, beside the work in the same conversation, with an unsaved group flow of one member at phase `check` and `flow.review`. Its policy has `write: False, web: False`, whatever the seat may do. Its prompt has the person's requests (without those that only passed on findings, `findings.asked`), the tasks' `done_when`, the diff since the last check, and what OpenTeam recorded as run (`outcome.checked`, the commands with exit codes); never the author's answer. The checker: a member whose program has another maker than the one that changed most files (`edits`), with room in its limit, else a fresh seat `NAME-2` of the same maker. Two checks after one request of the person, then 409 `twice`. Table `reviews(id, room, home, run, project, seat, harness, edit, tree, round, auto, state, found, why, at, ended)`: `auto` 0 pressed, 1 the result of shared work, 2 the check inside a group (counted only). The tally is one query over `project, state='done'`.
- Shared work: `handout._wake` asks `reviews.of_work` first. With the switch on (default: two makers can check), the joined result is checked before the lead hears of the tasks; a refusal or a failed check is kept as a row with `why` and the lead hears "Not checked by a second agent, because …". A check never waits for a limit (`lasting.limit`).
- A diff's parts are hunks `file#1`; `views/panel/order.js` cuts the same way. A part not offered or given twice is refused; the page shows the rest as "The rest".
- `projects.json` holds `{NAME: FOLDER}` or `{NAME: {folder, setup, checks, after_join}}`; `[projects.NAME]` in `config.toml` wins. A project has `setup` and up to six checks. They run with the person's rights, outside every sandbox, so only a click on this computer starts them (by name); `propose_check` only adds a proposal.
- Exception: `after_join` (off by default) runs checks after each join, in the team's copy only, never on a stranger's code, and removes what they changed. `check_runs.tree` and `after` decide whether a result is `current`.

## Pull requests and others' requests

- Only from a separate copy, while nobody works there. `github.py` holds every network call; `gh` never runs inside the repository; no token is read.
- `send` rebuilds the preview and stops with `changed` if `head` or `tree` differs; commits that tree with `commit-tree`; pushes without force; opens a pull request only if none is open. If it cannot tell, it says `unclear`.
- Refused: a secret found in added lines, unsent commits or messages, title or text (`secret`); repository settings that could start a program or redirect (`config_diverts`); unticked `.github/workflows`, guarded or unreadable files (`careful`).
- `pullwatch` polls (2 minutes while checks run, else 10, slower after refusals; stops when merged, closed or idle 3 days). It works out state without a model; `pull_events` is unique by `key`, and `told` is set in the transaction that starts a run. Automatic wake (`pulls.auto`, off) only for a failed check or a member's or collaborator's non-bot comment: once per failure and commit, 3 per commit, 10 comments, 5 without the person. Nothing is sent by it.
- A link read by `links` is kept one hour; `start` uses exactly that text, framed as GitHub's. A pull request copy (`openteam/review/N-…`, ref `refs/openteam/pull-N`) is a stranger's: every change needs a yes, no checks or setup, no `.worktreeinclude`, no pull request from it. A review is always `COMMENT`.
- `acts.sends_out` flags usual ways out (`detail.sends`); it decides nothing.
- `waiting`: at most 20 per channel, 7 days; `run` uses the person's rights in that place. `github_in` polls every three minutes, insiders only. Quoted earlier lines: at most six. A card has `notes` (hidden characters taken out, phrases that steer an agent); a skill preview has `warnings`.

## Phone, Mac app, MCP revisions, files

- **Phone:** a second listener (`[remote] port`) with its own `Host`, `Origin` and identity checks, per `~/.openteam/remote.json`. Sessions are in `devices`; principal `Principal("web", device=ID)`. `PHONE_POSTS` lists every allowed POST, `here=True` closes GET too, and core allows one-time approvals and read access at most. `GET /api/remote` `step`: 0 Tailscale installed, 1 signed in, 2 name and certificate, 3 ready. `notify` runs outside transactions. `here-only` hides elements on a phone.
- **Mac app:** `openteam app install` compiles `system/macapp` to `~/Applications/OpenTeam.app` (`com.openteam.app`). It relies on the first line `open --no-browser` prints, `/health`, the `openteam` cookie, `/api/at-work`, `/api/notice`, `#gate`, `#new`, `#settings`, `#work`, `#room=ID` and `OpenTeamApp` in the user agent. See [Mac app](../mac-app.md).
- **MCP:** `/mcp` and `openteam stdio` serve both kinds of client. One that starts with `initialize` gets revisions up to 2025-11-25. A 2026-07-28 request needs no handshake, carries the version and `clientCapabilities` in `params._meta`, supports `server/discover`, `tools/list`, `tools/call`; results have `resultType`, lists `ttlMs: 0` and `cacheScope: private`; HTTP headers `MCP-Protocol-Version`, `Mcp-Method` and `Mcp-Name` must repeat the body.
- **File viewer** (`preview.py`): data, never HTML. `kind`: `table`, `text`, `code`, `markdown`, `document`, `slides`, `image`, `pdf`, `none`. `masked` means secrets were removed, `held` means not sent as a file. Hidden files, `files.SECRET` names and links out of the folder are refused. PDF is the one download without CSP `sandbox`, framed by the page only. Mermaid, SVG and HTML previews run in a sandboxed `<iframe>` with no origin and `connect-src 'none'`; text arrives by `postMessage`. `vendor/` is the only third-party JavaScript, pinned in `vendor/README.md`.
- `opening.py` opens only documents, tables and pictures checked by ending and first bytes, never a file that names its own program. A text by its bytes can go to the text editor (`open -t`), but no HTML, RTF or Word file, which TextEdit draws. Anything else is only shown in Finder. Editors come from a table (`EDITORS`: Mac program names, command, how a line is named); one is offered only where its program or command is found, and is started with the absolute path as its last argument, detached, never through a shell. The last one used is the setting `editors` (project -> id).
- **The tree** (`tree.py`): `preview.inside(folder, path, listed, secret)` is the one rule for what may be opened. Without `listed` it is as before (nothing hidden, nothing that looks like a key). With `listed` (the page sends `tree=1`, from the tree, Quick Open or a hit) hidden files are fine, `.git` never; a key file only with `secret` (the page asks the person first). Links are listed and never followed; `_fds` opens each folder on the way without following a link, so that no link put there meanwhile leads out. Git's word comes from one `git status --porcelain -z --ignored=traditional` per folder, kept 4 s (longer when it was slow). A change by hand is `states.begin(room, seat=HAND)` … `end`, so it stands in Changes; `tree.undo` takes one back with `states.fit` and `lay` as `take_back` does, and only what the states hold comes back (ignored files do not: the page says so before a deletion). `listing._all(folder, hidden)` is the list of names (git's list, else a walk with limits) for `@`, Quick Open and the Python search.
- **Search in files** (`grep.py`): `rg` if it is on the PATH (the text goes in on its standard input, key files are named in `--glob` and checked again in the answer), else a reader over `listing._all` that skips files over 2 MB, binary files and lines over 2,000 characters; a pattern with a repeat inside a repeat is refused there (the `re` engine could take for ever). A line with a secret is `redact`ed whole.
- **Saving by hand** (`formatting.py`): the formatter is split with `shlex` and run without a shell, with the clean environment, in the folder, 15 s, its output at most 5 MB; the text goes in on standard input. Nothing runs from `POST …/file` unless the page sends `tidy` (a press on Save); autosaves never do.

- `adapters.available()` asks each program in a thread of its own and keeps the last answer in `programs.json` in the home folder. Inside `adapters.at_once()` (what the page reads) it returns what is known and asks in the background; elsewhere it waits only for a program of which nothing good is known. The daemon asks all at start. A program whose binary is gone is never ready, because the path is looked up on every call without starting anything.
