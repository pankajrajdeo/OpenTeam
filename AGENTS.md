# Working on OpenTeam

In OpenTeam, people and coding agents work together as a team on a project. The agents are the coding CLIs that are installed on the computer, with the person's own logins. It is one local daemon (Python, standard library only) and one page (plain HTML, CSS and JavaScript, no build step).

Read before you change something:

| For | Read |
|---|---|
| What works, what is not tested yet, what comes next | [docs/TRACKER.md](docs/TRACKER.md) |
| What a person can do with it: page, commands, settings | [docs/GUIDE.md](docs/GUIDE.md); the README holds only what a newcomer needs |
| What it does and why | [docs/DESIGN.md](docs/DESIGN.md) |
| The interfaces between modules, all routes and tables | [docs/INTERNALS.md](docs/INTERNALS.md). Update it in the same commit when an interface changes |
| The page | [docs/FRONTEND.md](docs/FRONTEND.md). It is binding: words, look, movement, access, and the checks before a change is finished |
| A new coding CLI | [docs/ADAPTERS.md](docs/ADAPTERS.md) |
| What an agent may read, write and run | [SECURITY.md](SECURITY.md) |

`CLAUDE.md` is a link to this file.

## Layout

The back end is `src/openteam/`, one package for each concern. `engine/core.py` makes one object for each subject of `engine/`, `crew/`, `projects/` and `agents/` (`core.work`, `core.tasks`, `core.pulls`, …) and hands itself to it. They reach each other through the core: `core.turns.behind(…)`, or `core.say(…)` for the operations that many call, which are listed in `DOORS` in `core.py`. What they share without the core lies at the bottom, in `system/`, and is imported at the top of a file. `channels/` never touches the core: it speaks HTTP.

| Package | What it holds |
|---|---|
| `server/` | The ways in: `http.py` (page, `/api`, `/mcp`), `mcp.py` (the tools), `bridge.py` (`openteam stdio`), `remote.py` (phones), `voice.py` |
| `channels/` | `slack.py`, `teams.py` (with `teams_places.py` for its channels), `telegram.py`: a separate process each, clients of the local HTTP API. `project_channel.py` is a channel that belongs to a project, `door.py` is what they share, `settings.py` the page's part |
| `engine/` | `core.py` (the one door: who may do what, the transaction rule, writing rows), and what it does by subject: `work.py` (start, continue, stop), `runs.py`, `turns.py`, `questions.py`, `seat_tools.py`, `conversations.py`, `reading.py`, `posts.py` (to a chat app), `sessions.py` (tokens). `scheduler.py` (threads for turns), `runner.py` (one CLI process from start to end), `prompts.py` with `instructions/`, `db.py`, `approvals.py`, `steps.py`, `outcome.py` (what was done, from the record), `yours.py` (what waits for the person, and its number) |
| `crew/` | How members and people work together: `members.py` (the named members, and the check of seats), `tasks.py` (shared work, with `handout.py`: who starts when, and `joining.py`: git, and bringing the result in), `peers.py` (messages between tasks), `terminal.py` (a task in the person's own terminal), `progress.py`, `used.py`, `proposals.py` (routines and skills a member proposes), `saved_teams.py`, `comparing.py` (where two who check each other agree and differ), `findings.py`, `orders.py`, `routines.py`, `standing.py` (what a routine may run without asking), `memory.py`, `recall.py`, `skills.py`, `skill_sources.py`, `giving.py`, `desk/` (channel agents) |
| `projects/` | `folders.py` (git, separate copies, the state of a folder, changes), `states.py` and `records.py` (undo: the files before and after each work, in the repository or in OpenTeam's own record), `checks.py`, `pulls.py`, `pullwatch.py`, `links.py`, `github.py`, `files.py`, `preview.py`, `search.py` |
| `agents/` | `adapters/` (one file for each CLI, two for Antigravity: everything the rest knows about it; `base.py` is the contract, `acp.py`, `a2a.py` and `known.py` are for the agents that a person adds, `__init__.py` has the list), `added.py`, `fence.py` (the sandbox around those) and `remote.py` (A2A), `accounts.py`, `share.py` (how much of a limit a piece of work took), `tools.py`, `signin.py`, `bring.py` and `foreign.py` (tool servers) |
| `system/` | `callers.py` (who calls, `Refused` and `refuse`), `client.py` (the command line asks the daemon), `processes.py` (process groups), `config.py`, `routes.py`, `redact.py`, `install.py`, `app.py` (the Mac app, with its Swift in `macapp/`), `watch.py` |

The front end is `src/openteam/web/`:

| Folder | What it holds |
|---|---|
| `app/` | The start, the state, the address, and what is asked of the server |
| `views/` | What fills a place on the page: `conversation/`, `panel/`, `project/`, `settings/`, `find/` (Cmd-K and the list of keys) |
| `parts/` | What several views use. A part gets its data and calls back; it knows neither the server nor a view |
| `styles/` | One file for each view or part, and the tokens |
| `voice/`, `assets/` | Dictation; icons, fonts and vendored libraries |

Tests are in `tests/`: `conftest.py` has the common fixtures, `stage.py` is a core and scheduler with in-process turns, `fakes/` holds stand-ins for the CLIs (their directives are listed in `fake.py`), and `test_conformance.py` is the contract that runs for every adapter.

**Where new things go.** A new operation: a module in the package of its concern, with a class that gets the core, and its routes in the same file with `@route`; add it to the import line in `server/http.py`. A new view: a file in `views/` and one in `styles/`. No file above 800 lines: split it by concern first. Nothing named `utils`, `helpers` or `common`.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test,slack,teams]'
.venv/bin/python -m pytest -q -n auto               # everything, about a minute, no model calls
.venv/bin/python -m pytest -q tests/test_core.py    # one file; files can run at the same time
```

A trial daemon that spends nothing and touches nothing of yours:

```sh
export OPENTEAM_HOME=$(mktemp -d) OPENTEAM_PORT=8899
export OPENTEAM_CLAUDE_BIN=$PWD/tests/fakes/claude OPENTEAM_CODEX_BIN=$PWD/tests/fakes/codex OPENTEAM_AGY_BIN=$PWD/tests/fakes/agy OPENTEAM_COPILOT_BIN=$PWD/tests/fakes/copilot
.venv/bin/openteam serve
```

In a second terminal with the same variables, `.venv/bin/openteam open` shows the page.

In code `crew` means what the page calls the team.
In code `teams` (saved teams) means what the page calls groups.

## What must stay true

- Front doors (MCP, web, Slack, Microsoft Teams, command line) call `engine/core.py` and decide nothing themselves.
- Everything one operation changes is one transaction. Slow work, such as git and model lists, happens before it.
- A turn that may write is never run again automatically, with these exceptions, and each has a bound. In a separate copy (`projects.is_copy`) a turn that was cut off because OpenTeam stopped goes on, at most twice; a turn of lasting work that failed for a reason that passes (`lasting.PASSES`) goes on after a while, at most three times; a turn, or a task of shared work, whose limit is used up goes on when there is room again, at most three times, as the same member with the same login and the same rights, in the person's own folder too. It is always told to look first at what is there and to repeat nothing that has an effect outside the folder. If a command that sends something out was unfinished, or (but for a used-up limit) in the person's own folder, the person is asked. A read-only turn has two attempts at most.
- A seat's `last_seq_seen` moves only when its answer is saved.
- The transcript is append-only: what the person sets aside by going back stays, with the mark `aside`, which Undo takes away. Answers are returned word for word, with names. The server never summarises.
- Limits and lost sessions are said in the room, never passed over in silence. No error leads to a different model, and a used-up limit never to another login of the same program, an API key or anything that costs money: only the person lets another program go on instead.
- Prompts go to a CLI on stdin, and tokens never appear in argv.
- Write access from the web page, Slack or Microsoft Teams needs a grant made on the machine.
- Text from agents is data: text nodes on the page (`parts/text.js`), escaped in Slack and Microsoft Teams, control characters removed in the terminal.
- Python 3.11, standard library only. `slack_sdk` is imported only in `channels/slack.py`, and `microsoft_teams` only in `channels/teams.py`.
- No module but `agents/adapters/` knows the name of a harness. It asks what the harness can do.
- The flags in `agents/adapters/` come from the live behaviour of the CLIs, except those marked experimental. Check a change against the real CLI, not only the fake, and then update `tested`.
- What SECURITY.md says about the options is what `agents/adapters/` does.

## Testing

- Few tests, each worth its time: about 300 in all, and the whole suite under 90 seconds. A change does not need a new test by itself. Add one only for a rule that protects a person (rights, the sandbox, approvals, secrets, lost work) or for a way through the product that nothing covers, at the one place where it is decided. Better extend a story that sets up the same stage. Do not test the same thing on two levels or in several files, and do not test wording, constants, the shape of an answer or what the language guarantees. When a new test covers an old one, delete the old one.
- Wait with `until(...)` or a condition, not with a fixed sleep.
- Check a change to an adapter or a prompt with the real CLIs, on a daemon with its own `OPENTEAM_HOME` and port and with the cheapest models.

## Do not

- Run `openteam install` while developing, except with a temporary `HOME`. It registers with your real clients.
- Stop processes by name. Other sessions of the same CLIs belong to the user.
- Commit tokens, home paths, session ids, names of people or organisations, or real transcripts that were not cleaned.
- Add a dependency, a build step or a second way to do the same thing.
