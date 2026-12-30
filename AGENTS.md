# Working on Crewroom

Crewroom runs installed coding CLIs as seats of a saved room. Read [docs/DESIGN.md](docs/DESIGN.md) for what it does and why, and [docs/INTERNALS.md](docs/INTERNALS.md) for the interfaces between modules. Update INTERNALS.md in the same commit when an interface changes.

## Layout

| Path | What it holds |
|---|---|
| `src/crewroom/core.py` | Every operation and every policy decision; the only writer of the database |
| `saved_teams.py` | Saved teams and their ways of working, called by the core (`teams.py` is Microsoft Teams) |
| `scheduler.py`, `runner.py` | Threads for turns; one CLI process from start to end |
| `adapters.py` | One class per CLI: everything the rest knows about it. [docs/ADAPTERS.md](docs/ADAPTERS.md) says how to add one |
| `prompts.py`, `instructions/` | What seats, leads and clients are told |
| `server.py`, `mcp.py`, `bridge.py` | HTTP, the MCP tools, and `crewroom stdio` |
| `web/` | The page: plain HTML, CSS and JavaScript, no build step |
| `voice.py` | Fetches the pinned speech model for dictation |
| `slack.py`, `teams.py`, `telegram.py` | A separate process each, and clients of the local HTTP API |
| `door.py` | What these share |
| `install.py`, `__main__.py` | launchd, registration, `doctor`, the command line |
| `db.py`, `config.py`, `redact.py` | Schema and transactions, settings, secret patterns |
| `tests/fakes/` | Scriptable stand-ins for the CLIs. The directives are listed in `fake.py` |
| `tests/test_conformance.py` | The contract of an adapter, run for every one of them |
| `tests/stage.py` | A core and scheduler with in-process turns |

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test,slack,teams]'
.venv/bin/python -m pytest -q                       # everything, about a minute, no model calls
.venv/bin/python -m pytest -q tests/test_core.py    # one file; files can run at the same time
```

A trial daemon that spends nothing and touches nothing of yours:

```sh
export CREWROOM_HOME=$(mktemp -d) CREWROOM_PORT=8899
export CREWROOM_CLAUDE_BIN=$PWD/tests/fakes/claude CREWROOM_CODEX_BIN=$PWD/tests/fakes/codex CREWROOM_AGY_BIN=$PWD/tests/fakes/agy CREWROOM_COPILOT_BIN=$PWD/tests/fakes/copilot
.venv/bin/crewroom serve
```

In a second terminal with the same variables, `.venv/bin/crewroom open` shows the page.

## What must stay true

- Front doors (MCP, web, Slack, Teams, command line) call `core.py` and decide nothing themselves.
- Everything one operation changes is one transaction. Slow work, such as git and model lists, happens before it.
- A turn that may write is never run again automatically. A read-only turn has two attempts at most.
- A seat's `last_seq_seen` moves only when its answer is saved.
- The transcript is append-only. Answers are returned word for word, with names. The server never summarises.
- Limits and lost sessions are said in the room, never passed over in silence. No error leads to a different model.
- Prompts go to a CLI on stdin, and tokens never appear in argv.
- Write access from the web page, Slack or Teams needs a grant made on the machine.
- Text from agents is data: text nodes on the page (`text.js`), escaped in Slack and Teams, control characters removed in the terminal.
- Python 3.11, standard library only. `slack_sdk` is imported only in `slack.py`, and `microsoft_teams` only in `teams.py`.
- No module but `adapters.py` knows the name of a harness. It asks what the harness can do.
- The flags in `adapters.py` come from the live behaviour of the CLIs, except those marked experimental. Check a change against the real CLI, not only the fake, and then update `tested`.
- What SECURITY.md says about the options is what `adapters.py` does.

## Testing

- Add a test for a behaviour that a user would notice, at the level where it is decided, usually `tests/test_core.py`.
- Wait with `until(...)` or a condition, not with a fixed sleep.
- Check a change to an adapter or a prompt with the real CLIs, on a daemon with its own `CREWROOM_HOME` and port and with the cheapest models.

## Do not

- Run `crewroom install` while developing, except with a temporary `HOME`. It registers with your real clients.
- Stop processes by name. Other sessions of the same CLIs belong to the user.
- Commit tokens, home paths, session ids, names of people or organisations, or real transcripts that were not cleaned.
- Add a dependency, a build step or a second way to do the same thing.
