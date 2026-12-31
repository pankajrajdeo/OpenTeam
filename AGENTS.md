# Working on OpenTeam

In OpenTeam, people and coding agents work together as a team on a project. The agents are the coding CLIs installed on the computer, with the person's own logins. It is one local daemon (Python, standard library only) and one page (plain HTML, CSS and JavaScript, no build step). `CLAUDE.md` is a link to this file.

| Before you change | Read |
|---|---|
| anything: what works, what is untested, what comes next | [docs/develop/status.md](docs/develop/status.md) |
| what a person can do: page, commands, settings | [docs/guide.md](docs/guide.md); the README holds only what a newcomer needs |
| what it does and why | [docs/develop/design.md](docs/develop/design.md) |
| interfaces, routes, tables, module map | [docs/develop/internals.md](docs/develop/internals.md); update it in the same commit when an interface changes |
| the page | [docs/develop/frontend.md](docs/develop/frontend.md), which is binding |
| a new coding CLI | [docs/develop/adapters.md](docs/develop/adapters.md) |
| what an agent may read, write and run | [SECURITY.md](SECURITY.md) |

## Layout

The back end is `src/openteam/`, one package per concern:

| Package | Holds |
|---|---|
| `server/` | The ways in: page, `/api`, `/mcp`, `openteam stdio`, phones |
| `channels/` | Slack, Microsoft Teams and Telegram, a process each, clients of the local HTTP API |
| `engine/` | The core, work, runs, turns, scheduler and runner |
| `crew/` | Members, shared work, groups, routines, memory, skills, channel agents |
| `projects/` | git, separate copies, undo, checks, pull requests, files, search |
| `agents/` | One adapter per CLI, added agents, accounts, tool servers |
| `system/` | What the others share: callers, config, routes, redaction. Also what puts OpenTeam on the computer and keeps it there: install, app, watch, the Mac app |

`engine/core.py` makes one object for each subject of `engine/`, `crew/`, `projects/` and `agents/` (`core.work`, `core.tasks`, …) and hands itself to it. They reach each other through the core: `core.turns.behind(…)`, or `core.say(…)` for the operations listed in `DOORS`. `engine/`, `crew/` and `projects/` are one layer that meets in the core, so they may call each other; `agents/` knows none of them. A name such as `core._message` is for the inside of the daemon: it does not check who asks, which the front door has done. What they share without the core is in `system/`, imported at the top of a file. `channels/` never touches the core: it speaks HTTP.

The front end is `src/openteam/web/`: `app/` (start, state, address, server), `views/` (what fills a place on the page), `parts/` (shared by several views; they know neither server nor view), `styles/` (tokens and one file per view or part), `voice/`, `assets/`.

Tests are in `tests/`: `conftest.py` has common fixtures, `stage.py` a core and scheduler with in-process turns, `fakes/` stand-ins for the CLIs (directives listed in `fake.py`), and `test_conformance.py` is the contract every adapter passes.

**Where new things go.** A new operation: a module in the package of its concern, with a class that gets the core, its routes in the same file with `@route`, and add it to the import line in `server/http.py`. A new view: a file in `views/` and one in `styles/`. No file of code above 800 lines: split by concern first (style sheets and tests may be longer). Nothing named `utils`, `helpers` or `common`.

The code has some words that the page does not use, such as room, seat, crew and desk. [Concepts](docs/develop/design.md#concepts) says what each means.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test,slack,teams]'
.venv/bin/python -m pytest -q -n auto               # everything, under 90 seconds, no model calls
.venv/bin/python -m pytest -q tests/test_core.py    # one file; files can run at the same time
.venv/bin/ruff check --fix                          # Python: unused names, order of imports
npx prettier@3.10.3 --write src/openteam/web        # the page: one format, no build step
```

A trial daemon that spends nothing and touches nothing of yours:

```sh
export OPENTEAM_HOME=$(mktemp -d) OPENTEAM_PORT=8899
export OPENTEAM_CLAUDE_BIN=$PWD/tests/fakes/claude OPENTEAM_CODEX_BIN=$PWD/tests/fakes/codex OPENTEAM_AGY_BIN=$PWD/tests/fakes/agy OPENTEAM_COPILOT_BIN=$PWD/tests/fakes/copilot
.venv/bin/openteam serve
```

In a second terminal with the same variables, `.venv/bin/openteam open` shows the page.

## What must stay true

- Front doors (MCP, web, chat apps, command line) call `engine/core.py` and decide nothing themselves.
- Everything one operation changes is one transaction. Slow work, such as git and model lists, happens before it.
- A turn that may write is never run again automatically, except within these bounds. In a separate copy (`projects.is_copy`) a turn cut off because OpenTeam stopped goes on, at most twice. A turn of lasting work that failed for a reason that passes (`lasting.PASSES`) goes on after a while, at most three times. A turn or shared task whose limit is used up goes on when there is room, at most three times, as the same member with the same login and rights, in the person's own folder too. It is always told to look first and repeat nothing with an effect outside the folder. If a command that sends something out was unfinished, or (except for a used-up limit) the folder is the person's own, the person is asked. A read-only turn has two attempts at most.
- A seat's `last_seq_seen` moves only when its answer is saved.
- The transcript is append-only: what the person sets aside by going back stays, marked `aside`, which Undo removes. Answers are returned word for word, with names. The server never summarises.
- Limits and lost sessions are said in the room, never silently. No error leads to another model. A used-up limit never leads to another login of the same program, an API key or anything that costs money: only the person lets another program go on.
- Prompts go to a CLI on stdin; tokens never appear in argv.
- Write access from the web page or a chat app needs a grant made on the machine.
- Text from agents is data: text nodes on the page (`parts/text.js`), escaped in the chat apps, control characters removed in the terminal.
- Python 3.11, standard library only. `slack_sdk` is imported only in `channels/slack.py`, `microsoft_teams` only in `channels/teams.py`.
- No module but `agents/adapters/` knows a harness's name; it asks what the harness can do.
- The flags in `agents/adapters/` come from the live behaviour of the CLIs, except those marked experimental. Check a change against the real CLI, not only the fake, then update `tested`.
- What SECURITY.md says about the options is what `agents/adapters/` does.

## Testing

- Few tests, each worth its time: about 300 in all, and the whole suite under 90 seconds. A change does not need a new test. Add one only for a rule that protects a person (rights, sandbox, approvals, secrets, lost work) or a way through the product that nothing covers, at the one place where it is decided. Better extend a story that sets up the same stage. Do not test the same thing on two levels or in several files, nor wording, constants, the shape of an answer or what the language guarantees. When a new test covers an old one, delete the old one.
- Wait with `until(...)` or a condition, not a fixed sleep.
- Check a change to an adapter or prompt with the real CLIs, on a daemon with its own `OPENTEAM_HOME` and port and the cheapest models.

## Do not

- Run `openteam install` while developing, except with a temporary `HOME`: it registers with your real clients.
- Stop processes by name. Other sessions of the same CLIs belong to the user.
- Commit tokens, home paths, session ids, names of people or organisations, or real transcripts that were not cleaned.
- Add a dependency, a build step or a second way to do the same thing.
