# Adding a coding agent

A coding agent built into OpenTeam is one class in [`src/openteam/agents/adapters/`](../../src/openteam/agents/adapters/) plus one name in its `__init__.py`. Nothing else knows its name: the tools, `install`, `doctor`, the command line, the chat apps and the core all ask the class. You also write a fake of the CLI, so that tests cost nothing.

**An agent that speaks the Agent Client Protocol (ACP) or A2A needs no file of its own**: see [Agents that a person adds](#agents-that-a-person-adds), a line in `known.py` or nothing at all. There are no adapters from config files or plugins, because an adapter decides what a program may do on somebody's computer, so it is read in a pull request.

## Can this CLI be added?

It needs all of these. If one is missing it is not added, and read-only is not weakened to make it fit.

1. **Headless:** runs one request without a terminal, then exits.
2. **Prompt on stdin:** every user of the computer can read a program's arguments.
3. **Readable output,** best one JSON object per line, with errors distinct from answers.
4. **Resume** by exact session id. Without it (`resume = False`) a seat forgets between runs; allowed, but poor.
5. **An MCP server for one run only,** its token in an environment variable or a file only the user can read.
6. **Enforced read-only,** by the CLI or the OS: writing and shell tools gone or always refused. A sentence in the prompt does not count, nor a mode that asks unless headless means no.
7. **The user's other MCP servers can be hidden.**

## Steps

1. Run the CLI by hand with a cheap model. Save its output for: an answer, a resumed session, an unknown session id, a refused tool, no sign-in and a used-up quota. Remove personal data.
2. In `agents/adapters/PROGRAM.py` write a parser class. `event()` gets each line as an object. Fill `session_id`, `mark` (the CLI's name for where the turn ended, if any), `text`, `model`, `usage`, `mcp`, `denied`, and set `finished` when the turn is over.
3. Write the adapter class in the same file and add it to `ADAPTERS` in `__init__.py`.
4. Write the fake: a function in `tests/fakes/fake.py` printing what the real CLI printed, and a small file `tests/fakes/PROGRAM` like the others.
5. Run `python -m pytest -q tests/test_conformance.py`; it tests your class unchanged.
6. Put what is special, above all the exact read-only options, in `tests/test_adapters.py`.
7. Try it for real with its own `OPENTEAM_HOME` and port ([AGENTS.md](../../AGENTS.md)): a read-only seat asked to write a file, run a command and read outside the folder; the same after a resume; then two seats in a deliberation.
8. Add its options to [SECURITY.md](../../SECURITY.md), and a line to the guide and changelog.

## What the class declares

`base.py` documents every attribute of `Adapter`. These need care:

| Attribute | Rule |
|---|---|
| `tested` | The newest version somebody really tried; `doctor` flags newer ones |
| `experimental` | Why it cannot be relied on yet; use instead of `tested` until step 7 is done |
| `session_ids` | Only an id of this form is ever given to the CLI |
| `session_form` | Change it when older sessions lack what a turn now needs |
| `forks`, `marks`, `fork()` | Copying a session as it was, for going back. The old session must stay unchanged |
| `read_only_by` | `tools removed`, `sandbox`, `rules` or `none`; with `none` the seat must be a writer |
| `read_only`, `reads` | The same in sentences for people, and in a few words for the agent that picks seats |
| `web` | `always`, `writing` or `never` |
| `writes_confined` | Say `True` only if you tried to get out. Others write for chat apps and the page only if they `asks` |
| `asks` | Say `True` only if you saw that every tool waits, including ones without a permission rule, and that a no holds |
| `modes` | Of `edits` (changes in the folder need no yes, every command asks: `spec.edits`) and `auto` (it decides on its own) those it keeps to, tried with the real CLI. For the others the seat asks about everything. Offer `auto` only where nothing outside the folder can be changed whatever its own judge says: the OS sandbox holds the commands, and a hook closes its file tools |
| `confines_reads` | Needed to answer a channel (channel agents) |
| `private_env`, `paid_env` | Variables that change behaviour (no seat inherits them), and ones that could bill another account (only from `[env]` or the login) |
| `installer` | The maker's own install line, which must need no administrator password; `install.sh` runs it. Without it the page does not offer to install |
| `team`, `hosts`, `release`, `put` | How the page installs it, see `adapters/releases.py`: the maker's Team ID (a signed copy names it), the addresses its files come from (the first is shown to the person), `release(target, get)` reads what the maker published (version, address, SHA-256 or SHA-512) and `put(root, release, run)` puts the checked files in place |
| `refuses()` | Why it must not start in a folder, such as commands the project brings |
| `past` | A `Reader` (`past.py`) of the sessions it saves by itself: where they lie in a login folder and how one is read. It only reads; a line it does not know is passed over. Without it its sessions are not listed under Earlier sessions |

## Checklist for the pull request

- [ ] The prompt and the token are not in the arguments.
- [ ] Read-only is set again on every turn, also resumed ones. Some CLIs forget it.
- [ ] A read-only seat could not write, run a command or read outside the folder when you tried. If it can, `read_only` says so.
- [ ] The user's MCP servers, hooks, plugins and settings do not reach a seat.
- [ ] A project cannot make the CLI run something, or `refuses()` says no.
- [ ] An unknown session gives `session_lost`, never a silent new session.
- [ ] A copy of a session has a new id and does not know what came after its mark; a missing mark gives `session_lost`.
- [ ] An empty answer, a quota error and a missing sign-in are not `done`.
- [ ] Nothing the CLI starts keeps running after the turn, and news of it is not taken for the answer.
- [ ] Usage is of this turn only, or `None`.
- [ ] No other model is ever used in place of the one asked for.
- [ ] `tested` names the version you tried, and each surprising option has a comment saying what happens without it.

## Claude Code: an announced change

[Its documentation](https://code.claude.com/docs/en/headless) says `--bare` will become the default for `-p`, and bare mode does not use the subscription sign-in. As read on 2026-12-31 it is not yet the default, and neither the documentation nor the help of 2.1.311 names an option that keeps today's behaviour. When one exists, pass it in `build`, `models`, `limits` and `check`. Until then a turn that cannot use the sign-in is reported on the page and by `openteam doctor`.

## Antigravity: what was seen

Tried with 1.6.7 on macOS, 2026-12-30. Read-only turns, and writing turns of an agent allowed to write here, run `agy -p`; turns that ask run `agy acp` (`antigravity_asks.py`).

- Both share sessions. For an unknown id `session/resume` only says it could not read it; `session/load` says it is not there.
- A session keeps the agent, and so the tools, it was made with (`--agent` is ignored on resume). Members therefore start with an agent that has both reading and writing tools, and rules and a hook decide per turn.
- `agy acp` has no `--settings`; `--cli_dir_name asks` gives these turns their own settings file.
- With `toolPermission: strict` it asks for each tool with a permission rule. `manage_task` has none and typed into a running command unasked until the hook asked for it. A failing hook lets the tool pass, so it is never the only net.
- After a no the prompt ends (`end_turn`) and the agent stops; OpenTeam sends a second prompt saying what was refused and why. A refusal by rule or hook does not end it.
- The prompt does not end while a command runs in the background, even after a no; a new prompt gets past that. A server left running holds the turn until its time is up.
- Model, effort and mode are set with `session/set_config_option`; an unknown model is an error.
- Token counts are of one prompt and `inputTokens` omits the cached part.
- `--sandbox` blocks the network, but commands wrote to a folder outside the project (under `/private/tmp`) and file tools are not in it. Not tried on Linux.

## Agents that a person adds

| Protocol | For | Class | Runs |
|---|---|---|---|
| [ACP](https://agentclientprotocol.com) 1 | A coding agent on this computer | `acp.py`, one class for all | In a fence (`agents/fence.py`) |
| [A2A](https://a2a-protocol.org) 1.0, 0.3 where that is all | An agent behind an address, such as LangSmith or LangGraph | `a2a.py` with `agents/remote.py` | Elsewhere |

MCP is not one of them: it gives an agent tools and does not start or steer one. `known.py` lists those offered by name. A line needs the command, the maker's install line, the folders it writes to and how to sign in: read them on the maker's page and in the [protocol registry](https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json), and date it. `tested` is only for a version that did real turns inside the fence. OpenTeam never installs one.

### What the protocol does not promise

- **It does not make an agent ask.** An agent *may* ask. OpenCode wrote files and ran commands without asking until its settings told it to. So the fence holds in every turn, and an agent works under "Ask me first" only if `known.py` says how to make it ask (`asking`) and somebody saw that it does. A tool that runs without a yes ends the turn, which says so.
- **What it says of a step is only what it says.** Input can be missing, a list or late (`AcpParser.known` pieces it together). What is not told is refused, not guessed.
- Only `allow_once` and `reject_once` are chosen, by kind, not name. An unknown request gets an error.
- `session/resume` and `session/load` are optional; with neither, the member is told the conversation again.
- Model, effort and mode are session options (older agents: `models` and `modes`), checked against the reply before the prompt is sent.

### What was tried

macOS 26.6, 2026-12-30.

| Agent | Version | Inside the fence |
|---|---|---|
| OpenCode | 1.19.6, 2.7.0 | Real turns with a free model: read, change, continue, ask with yes and no, stop, room tools |
| Gemini CLI, Pi, Qwen Code, Kimi Code, Grok Build, Droid | 0.74.1, `pi-acp` 0.0.36, 0.35.1, 2.9.1, 1.0.122, 1.42.0 | Starts and asks for sign-in; no turn (no account) |
| Deep Agents | `deepagents-acp` 0.1.48 | Starts and opens a session; no turn (no key) |
| Cline | 3.0.77 | **Does not start:** it reads the keychain, which is closed. Shown with the reason |
| GitHub Copilot | 1.0.129 | Its program did not run on that computer |
| Cursor, goose, Mistral Vibe | | Not tried |
| LangGraph server (`langgraph dev`) | `langgraph-api` 0.20.7 | A2A 1.0: several turns, a mid-turn question and answer, failure, stop. LangSmith cloud with a key not tried; A2A 0.3 only with a stand-in |

OpenCode in detail:

- `OPENCODE_DISABLE_PROJECT_CONFIG=1` keeps a project's `opencode.json` out. It then does not read `AGENTS.md` either, so the member gets the rules from OpenTeam.
- Version 1 reads `OPENCODE_PERMISSION`, version 2 `permission` in `OPENCODE_CONFIG_CONTENT`; both beat a settings file that allowed everything. Its tool `execute` ran a script without asking, so it is refused in turns that ask.
- After a no it ends the turn without an answer; OpenTeam says what was not done and asks it to go on.
- `opencode service` is a background server that runs commands for whoever has its password, kept in OpenCode's own folder, outside the fence. This is why the fence closes the servers on this computer.
