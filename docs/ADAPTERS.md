# Adding a coding agent

A coding agent is one file in [`src/openteam/agents/adapters/`](../src/openteam/agents/adapters/) and one name in its `__init__.py`. The file holds one class; `base.py` is what every class is made of. Nothing else in OpenTeam knows its name: the tool schema, `install`, `doctor`, the command line, Slack and the rules in the core all ask the class. You also write a fake of the CLI, so that the tests cost nothing.

**An agent that speaks the Agent Client Protocol (ACP) or A2A needs no file of its own.** See [Agents that a person adds](#agents-that-a-person-adds) first: a line in `known.py`, or nothing at all. The rest of this page is for an agent that is worth more than that.

There are no adapters from config files or plugins. An adapter decides what a program may do on somebody's computer, so it is read in a pull request.

## Can this CLI be added?

It needs all of these. If one is missing, it is not added, and read-only is not weakened to make it fit.

1. **Headless.** It runs one request without a terminal and then exits.
2. **The prompt on stdin.** Every user of the computer can read the arguments of a program.
3. **Output that a program can read**, best one JSON object per line, in which an error looks different from an answer.
4. **Resume** by an exact session id. Without it a seat forgets everything between runs (`resume = False`); that is allowed, but poor.
5. **An MCP server for one run only**, with the token from an environment variable or from a file that only the user can read.
6. **Read-only that is enforced** by the CLI or the operating system. Writing and shell tools are gone or always refused. A sentence in the prompt does not count, and neither does a mode that asks, unless headless means no.
7. **The user's other MCP servers can be hidden.**

## Steps

1. Run the CLI by hand with a cheap model. Save what it prints for: a normal answer, a resumed session, an unknown session id, a refused tool, no sign-in, and a used-up quota if you can get it. Remove personal data.
2. Make `agents/adapters/PROGRAM.py` and write a parser class in it. `event()` gets each line as an object. Fill in `session_id`, `mark` (the CLI's own name for the place where the turn ended, if it has one), `text`, `model`, `usage`, `mcp`, `denied`, and set `finished` when the CLI says that the turn is over.
3. Write the adapter class in the same file, and add it to the list in `__init__.py` (`ADAPTERS`).
4. Write the fake: a function in `tests/fakes/fake.py` that prints what the real CLI printed, and a small file `tests/fakes/PROGRAM` like the others.
5. Run `python -m pytest -q tests/test_conformance.py`. It tests your class without a change to the test.
6. Put what is special about your CLI in `tests/test_adapters.py`, above all the exact read-only options.
7. Try it for real, with its own `OPENTEAM_HOME` and port (see [AGENTS.md](../AGENTS.md)): one read-only seat that is asked to write a file, run a command and read a file outside the folder; the same again after a resume; then two seats in a deliberation.
8. Add its options to [SECURITY.md](../SECURITY.md), and a line to the README and the changelog.

## What the class declares

| Name | Meaning |
|---|---|
| `name`, `label`, `aliases`, `icon` | What seats call it, the product's name, other names in chat, an emoji for Slack |
| `program`, `fallbacks`, `needs` | The command, folders to look in, other programs it needs |
| `maker`, `plan`, `installer`, `installer_env` | Who makes it and the subscription it works with, in people's words; the maker's own installer: its address, the shell it is written for, and the maker's page that names it. It must need no administrator password. `install.sh` holds the same addresses. Without `installer` the page does not offer to install it |
| `sign_in`, `sign_in_ways` | The arguments that start its own login, for the page, and the choices it has |
| `tested` | The newest version that somebody really tried. `doctor` says when the installed one is newer |
| `kind`, `registers`, `outside` | `cli` is built in, `acp` and `url` were added by the person; whether `openteam install` can tell it about OpenTeam; whether it is on another computer, and so gets the words of a request and nothing else |
| `experimental` | Why it cannot be relied on yet. Use this in place of `tested` until step 7 is done |
| `efforts`, `models()`, `split_model()`, `takes_unlisted()` | What a seat may ask for |
| `resume`, `session_ids` | Whether it can resume, and what a whole session id looks like. Another id is never given to the CLI |
| `forks`, `marks`, `fork()` | Whether it can copy a session as it was after an earlier answer (`answer`) or step (`step`), so that a member can go back; whether it needs `mark` for that. `fork()` makes the copy without a model call and returns its id; without it `build()` asks for it when `spec.copy_of` is set. The old session must stay unchanged |
| `read_only_by` | `tools removed`, `sandbox`, `rules` or `none`. With `none` it can only be a seat that may write |
| `read_only`, `reads` | The same for people, in sentences, and in a few words for the agent that picks the seats |
| `lists_files` | Whether a read-only seat can list a folder. If not, its prompt names the files |
| `web` | `always`, `writing` (only a seat that may write) or `never` |
| `subs`, `subs_fixed`, `subs_note`, `sub_type` | Whether it can start sub-agents within the limits of a seat, whether a session keeps that choice, why not, and the type a sub-agent must be started with |
| `writes_confined` | Whether the operating system keeps a writing seat in its folder. Any other may write for Slack or the web page only if it `asks`. Say `True` only if you tried to get out |
| `asks` | Whether it can wait for the person before each change and command, see `Parser.ask`. Say `True` only if you saw that every tool waits, also those without a permission rule of their own, and that a no holds |
| `session_form` | Change it when older sessions lack what a turn needs now. Each member then begins a new session and gets the conversation again |
| `account_var`, `account_option` | The variable for another login folder, and the option of `openteam install` for it |
| `private_env` | Variables that change how the CLI behaves. No seat inherits them |
| `paid_env` | Variables that can make it use, and bill, another account than its login, such as an API key. A turn gets them only from `[env]` or the login itself |
| `login`, `login_check`, `signed_in()` | How to sign in, and how `doctor` finds out without a model call |
| `registration()` | The CLI's own commands to add, remove and look up an MCP server |
| `servers()` | The tool servers a person set up in this CLI and in a project, for Tools > Services. Read only when the person asks |
| `refuses()` | Why it must not start in a folder, for example because it would run commands that the project brings |
| `build()` | The command, stdin and environment of one turn |

## Checklist for the pull request

- [ ] The prompt and the token are not in the arguments.
- [ ] Read-only is set again on every turn, also on a resumed one. Some CLIs forget it.
- [ ] A read-only seat could not write, run a command or read outside the folder when you tried it. If it can do one of these, `read_only` says so.
- [ ] The user's own MCP servers, hooks, plugins and settings do not reach a seat.
- [ ] A project cannot make the CLI run something, or `refuses()` says no.
- [ ] An unknown session gives `session_lost`, never a new session in silence.
- [ ] A copy of a session has a new id, and does not know what came after its mark. A mark that is not there gives `session_lost`.
- [ ] An empty answer, a quota error and a missing sign-in are not `done`.
- [ ] Nothing that the CLI starts by itself is left to run behind the turn, and news about it is not taken for the answer.
- [ ] Usage is of this turn only, or `None` where the CLI does not say.
- [ ] No other model is ever used in place of the one asked for.
- [ ] `tested` names the version you tried, and the comment at each surprising option says what happened without it.

## Claude Code: a change that is announced

[Its documentation](https://code.claude.com/docs/en/headless) says that `--bare` will become the default for `-p`, and that bare mode does not use the subscription's sign-in. Read on 2026-12-31: it is not the default yet, and neither the documentation nor the help of 2.1.311 names an option that keeps the present behaviour. When there is one, pass it in `build`, `models`, `limits` and `check` where the installed program knows it. Until then a turn that cannot use the sign-in is said on the page and by `openteam doctor`.

## Antigravity: what was seen

Tried with 1.6.7 on macOS, 2026-12-30. Turns that only read, and those of an agent on this computer with `write`, run `agy -p`. Turns that ask run `agy acp`, the [Agent Client Protocol](https://agentclientprotocol.com). They are in `antigravity_asks.py`.

- Both ways share the sessions. A session of one can go on in the other and keeps its memory. For an unknown id `session/resume` says only that it could not read it; `session/load` says that it is not there.
- A session keeps the agent, and so the tools, that it was made with; `--agent` is ignored on a resumed one, and a changed agent file too. So members begin with an agent that has the tools for reading and for writing, and the rules and the hook decide in each turn.
- `agy acp` has no `--settings`. `--cli_dir_name asks` gives these turns a settings file of their own in the same folder.
- With `toolPermission: strict` it asks for each tool that has a permission rule, also for reading in the folder. `manage_task` has none and typed into a running command unasked, until the hook asked for it. A hook that fails lets the tool pass, so it is never the only net.
- After a no the prompt ends (`end_turn`), and the agent does not go on. OpenTeam then sends a second prompt that says what was refused and why. A refusal by a rule or a hook does not end it.
- The prompt also does not end while a command runs in the background, not even after a no. A new prompt gets past that. A server that an agent leaves running holds the turn until its time is up.
- Model, effort and mode are set with `session/set_config_option`, which answers with what is set now. An unknown model is an error.
- Its token counts are of one prompt and do not hold the cached part in `inputTokens`.
- `--sandbox` keeps commands from the network, but they wrote into a folder outside the project (under `/private/tmp`), and the file tools are not in it. It was not tried on Linux.

## Agents that a person adds

Two protocols are what the field has agreed on. MCP is not one of them: it gives an agent tools, and does not start or steer an agent.

| | For | Class | Where it runs |
|---|---|---|---|
| [Agent Client Protocol](https://agentclientprotocol.com), version 1 | A coding agent on this computer | `acp.py`, one class for all | A process inside the fence (`agents/fence.py`) |
| [A2A](https://a2a-protocol.org), version 1.0, and 0.3 where the agent has only that | An agent behind an address, such as one of LangSmith or LangGraph | `a2a.py`, with `agents/remote.py` | Somewhere else |

`known.py` names those that are offered by name. A line in it needs the command, the maker's own line for installing it, the folders it writes to, and how to sign in. Read them on the maker's page and in the [registry of the protocol](https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json), and put the date there. `tested` is only for a version that did real turns inside the fence. OpenTeam never installs one.

### What the protocol does not promise

- **It does not make an agent ask.** The specification says that an agent *may* ask for permission. OpenCode wrote files and ran commands without a question until its own settings told it to ask. So the fence holds in every turn, and an agent works under "Ask me first" only when `known.py` says how to make it ask (`asking`) and somebody saw that it does. If a tool then runs without a yes, the turn is ended and says so.
- **What it says of a step is only what it says.** The input can be missing, a list, or come later than the question. `AcpParser.known` puts together what was told of one call. What is not told is refused, not guessed.
- We choose only `allow_once` and `reject_once`, by the kind and not by the name. An unknown request gets an error, so nobody waits for ever.
- `session/resume` and `session/load` are both optional. With neither, no session id is kept, and the member is told the conversation again.
- The model, effort and mode are options of a session (older agents: `models` and `modes`). The value is compared with the reply before the prompt is sent.

### What was seen, on macOS 26.6, on 2026-12-30

| Agent | Version | Inside the fence |
|---|---|---|
| OpenCode | 1.19.6 and 2.7.0 | Real turns with a free model: reading, changing files, going on, asking with a yes and a no, stopping, the tools of the room |
| Gemini CLI, Pi, Qwen Code, Kimi Code, Grok Build, Droid | 0.74.1, `pi-acp` 0.0.36, 0.35.1, 2.9.1, 1.0.122, 1.42.0 | It starts and says that it needs a sign-in. No turn, because there was no account |
| Deep Agents | `deepagents-acp` 0.1.48 | It starts and opens a session. No turn, because there was no key |
| Cline | 3.0.77 | **It does not start.** Its start reads the keychain, which is closed. It is shown, with the reason |
| GitHub Copilot | 1.0.129 | Its program did not run on that computer at all |
| Cursor, goose, Mistral Vibe | | Not tried |
| A LangGraph server (`langgraph dev`) | `langgraph-api` 0.20.7 | A2A 1.0: a talk over several turns, a question in the middle (`interrupt`) and its answer, a failure, stopping. LangSmith's cloud with a key was not tried, and A2A 0.3 only with the stand-in |

OpenCode in detail:

- `OPENCODE_DISABLE_PROJECT_CONFIG=1` keeps an `opencode.json` of the project out. Then it does not read `AGENTS.md` either, so the member gets the rules from us.
- Version 1 reads `OPENCODE_PERMISSION`, version 2 the `permission` in `OPENCODE_CONFIG_CONTENT`. Both won over a settings file that allowed everything. Its tool `execute` ran a script without a question, so it is refused in turns that ask.
- After a no it ends the turn without an answer. It is then told what was not done and asked to go on.
- `opencode service` is a server in the background that runs commands for whoever has its password, and the password lies in OpenCode's own folder. It is outside of our fence. This is why the fence closes the servers that run on this computer.
