# OpenTeam

In OpenTeam, people and coding agents work together as a team on a project. The agents are those installed on your computer: Claude Code, Codex and Antigravity. They work on the same task, message each other, and return their answers under their own names, with their disagreements kept. Their conversation is kept in a room, so you can continue it with the same agents days later.

GitHub Copilot can join as an [experiment](docs/ADAPTERS.md#github-copilot-cli-what-its-documentation-says): that part was written from its documentation and never tried with the real program.

You reach a room from any of those agents (as an MCP server), from a local web page, or from Slack on your phone. [Telegram](docs/TELEGRAM.md) works too, and Microsoft Teams as a [preview](docs/TEAMS.md).

OpenTeam contains no model and needs no API key. It starts the command-line tools you already have, signed in as you are, and every turn counts against those plans. [A shortened real session](examples/deliberation.md) shows what comes out.

```
Claude Code, Codex, Antigravity --- MCP ---+
Web page on 127.0.0.1 ---------------------+--> openteam daemon --> claude / codex / agy
Slack, Teams, Telegram (outgoing only) ----+          |
                                                   SQLite
```

OpenTeam is an independent project. It is not affiliated with or endorsed by Anthropic, OpenAI, Google, GitHub or Slack; their product names belong to them. Everybody uses their own accounts, under the terms of each vendor. It is not a way to share one account between people.

## Install

You need macOS, Python 3.11 or later (check with `python3 --version`; the one that comes with macOS is older), and at least one of `claude`, `codex` and `agy`, signed in. Two different ones make a better team than two copies of one.

The package is not on PyPI yet. Install it from a clone:

```sh
git clone https://github.com/OWNER/openteam
cd openteam
PYTHONPATH=src python3 -m openteam install --dry-run    # shows what would change
PYTHONPATH=src python3 -m openteam install
```

This makes a private copy in `~/.openteam`, starts the daemon with launchd, and registers the MCP server `openteam` with each client it finds, through the client's own `mcp add` command. The clone is not used after that. To update, pull and run `install` again.

> **macOS folder permission.** The daemon runs as its own program, `~/.openteam/venv/bin/openteamd`. The first time it needs a folder such as Desktop, Documents or Downloads, macOS asks whether `openteamd` may read it. Click **Allow**, or switch the folder on for openteamd in System Settings > Privacy & Security > Files and Folders. Until then a team cannot be started or continued there (error `folder_blocked`), and `openteam install` and `openteam doctor` name the blocked project folders.

The command is `~/.openteam/venv/bin/openteam`. To have it on your path:

```sh
mkdir -p ~/.local/bin
ln -s ~/.openteam/venv/bin/openteam ~/.local/bin/openteam
openteam doctor
```

For a window of its own with a menu bar item and notices, `openteam app install` builds a small [Mac app](docs/MAC-APP.md) on your computer.

`doctor` checks the clients, their sign-in, the daemon and the registration, and says how to fix what is wrong. It also tells you when a CLI is newer than the version that was tried with OpenTeam.

**Linux**: the tests pass there, but nobody has used it with the real CLIs yet. `install` works, except that nothing starts the daemon: keep `openteam serve` running yourself, for example as a user service. Windows is not supported.

## First use, from an agent

Restart your agent so that it sees the new tools, then ask in your own words:

> Use openteam: let Claude and Codex independently find out why the login test is flaky, then have them check each other's explanation. Tell me where they disagree.

The agent calls `start_team` with something like this, goes on working, and collects the answers with `team_result`:

```json
{
  "task": "tests/test_login.py fails about one time in five. Find the cause ... (goal, what is known, what an answer must contain)",
  "seats": [
    {"harness": "claude", "role": "Look at the test and its fixtures."},
    {"harness": "codex", "role": "Look at the session code."}
  ],
  "mode": "deliberation"
}
```

- `parallel` (the default): every seat answers alone and sees nobody else.
- `deliberation`: an independent first round, then one checking round in which each seat checks the others' claims and answers again. Its answer ends with what it confirmed and what is still disputed. Twice the turns, for when a wrong answer is costly.

The team works in your agent's folder and is read-only unless a seat is given `write`. Several seats may use the same CLI, each with its own model, effort and role. Because a seat may be given `write`, some clients ask you before they start or continue a team. In Codex you can approve this for good, which `codex exec` needs because it cannot ask: put `default_tools_approval_mode = "approve"` under `[mcp_servers.openteam]` in its `config.toml`.

The team sees nothing of your conversation, so the task must stand alone. The agent is told this too.

## Saved teams

Every team is a room with an id such as `r-1a2b3c4d`.

- **Continue it**: "ask that team whether the fix also covers logout" becomes `continue_team`. Each seat resumes its own CLI session, and the room keeps its transcript. If files changed since the last run, the seats are told which.
- **Start another like it**: `start_team` with `like` copies the seats and starts with no memory.

If a CLI has lost a session, that seat gets a new one, briefed from the transcript, and the room says so.

## Web page

```sh
openteam open
```

This opens `http://127.0.0.1:8790`, signed in by a link that works once. It is a room for you and your agents: write to the crew, or write `@codex` or `@ada` to ask one of them. What the lead, its teams and single members say stands in one conversation, and questions for you are gathered under "Needs you".

![A conversation in which two agents check the same bug](docs/page.png)

**Dictation.** The microphone in the message box turns speech into text on your computer, with [TinyASR](https://github.com/dkaraush/tinyasr), a small open model by Telegram. The first time, it asks for your language and downloads about 35 MB from GitHub and Hugging Face; each file is checked against a known fingerprint. Your voice is not sent anywhere. 73 languages are known; how well each is understood differs.

**Members with names.** On the page "Crew" you give an agent a name, a model, an effort and something it is good at: Ada works with Claude and reads tests, Grace works with Codex and knows the pricing code. Then `@ada` works here, in Slack and in Teams, and any agent can put her in a team by name. There you also choose who leads and switch off agents that you do not use: with only Claude or only Codex left on, the whole crew works with that one.

**Teams with names.** Under Settings > Crew > Teams you save members that work together the same way each time: one builds and the others review, one after another, or everyone alone. They may all be on Claude, all on Codex or mixed, each with its own model. A team can show you its plan first and ask before changes are kept. Then `@build` works like a member's name.

**Tools and skills.** Under Settings > Crew > Tools you connect tool servers (MCP), such as an issue tracker. They can be brought in from Claude Code, Codex, Antigravity and Copilot, pasted from the maker's instructions, or entered. You decide which members have one, and for each of its tools whether it asks first, only looks things up, or is off. Under Settings > Crew > Skills you give members instructions for a kind of work, from a folder, a zip file, GitHub or your own words. You read a skill before it is added.

A task from the web page, Slack or Teams goes to a *lead*: one CLI session that answers small questions itself, continues a saved team, or starts a new one and reports the result. It can use only the folders you name in the [configuration](#configuration).

## Slack

Write to the bot, and the thread becomes a conversation with your crew. `@codex` or `@claude` goes straight to that member, no name goes to the lead, and members answer under their own names. In a private channel for a project, people and agents share the room: the crew answers only when it is named. It works from any device. Your computer connects out to Slack, so no public address is needed. It must be on, awake and online.

```sh
openteam slack setup
openteam slack on
```

The [setup guide](docs/SLACK.md) takes about five minutes. A room that you started at your desk gets its own thread with `openteam share ROOM`; other rooms stay invisible to Slack.

### Telegram

The same crew in a private chat with your own bot: `openteam telegram setup`, then `openteam telegram on`. It needs no extra package, and answers what you sent while the computer slept, up to 24 hours later. Bot chats are not end-to-end encrypted. The [Telegram guide](docs/TELEGRAM.md) has five steps.

### Microsoft Teams (preview)

The same crew in a one-to-one chat with a bot: `openteam teams setup`, then `openteam teams on`. Microsoft calls the connection it uses a preview for development and testing. What you send while the computer is asleep or offline is not delivered later. [Channel agents](docs/CHANNEL-AGENT.md) can answer in team channels and group chats too; that has not been tried in a real organisation yet. You need a work or school account that may upload custom apps. The [Teams guide](docs/TEAMS.md) has the steps and a text for your administrator.

## Safety

[SECURITY.md](SECURITY.md) says what each agent can read, write and run, with the exact options.

- **Read-only is the default.** At most one seat of a team may write, in a folder that is always named. The home folder itself and hidden folders in it are refused.
- **The web page, Slack, Teams and Telegram are read-only** until you allow more, on the computer itself and for a limited time: `openteam grant --project my-app --write --door slack --expires 8h` (or `--door teams`, `--door telegram`, `--door web`). No message can do that. Even then only a Codex seat may write for them, because its sandbox keeps it in the project folder; any other seat could run any command, `openteam grant` included. When the grant ends, the next turn is read-only again, also in a run that began earlier. Separately, **Say yes from Slack** (or the other apps, under Settings > Phone and chat apps, off until you switch it on) lets you allow single actions with a button in a chat app.
- **Seats cannot start teams** and do not see your other MCP servers, only the tool servers you gave to that member. Each has a token that works only during its turn.
- **Every run is bounded**: 6 seats, 24 turns and 30 minutes by default. Reaching a limit is reported, never hidden.
- **The daemon listens on 127.0.0.1 only**, and nothing about your rooms is served without a token.
- **After a crash**, read-only turns are tried once more. A turn that may have changed files is never repeated: it is marked `lost`, with the files that changed, and that seat stays read-only until you send a new request.

What it does not protect against:

- Read-only is not equally strict everywhere. Codex runs in an operating system sandbox, but its shell can read any file you can read. The others are kept in the folder by tool and permission rules, not by a sandbox. Antigravity cannot list or search folders when read-only, and a turn in which it tries to read elsewhere ends without an answer.
- Antigravity runs the hooks and MCP servers that a project brings along (`.agents/hooks.json`, `mcp_config.json`, plugins and agents), even for a read-only seat, and has no switch against it. So OpenTeam does not start Antigravity in such a project and says which files are the reason.
- A seat that may write has a shell. It runs with all your rights, except with Codex, which keeps its workspace sandbox.
- A seat with `web` can send out what it has read, inside the address of a page. It is off by default, and never on for work from the web page or a chat app.
- Two rooms that write in the same folder are not kept apart.
- Text in your files can mislead an agent. Answers from seats are marked as untrusted, but judge them yourself.
- Known forms of secrets are removed before anything is stored or posted. Other secrets are not recognised.
- What is said in Slack, Teams or Telegram is stored there, and administrators of Slack or Teams may be able to read it.
- Programs that run as you can read the token in `~/.openteam`.

## Commands

| Command | What it does |
|---|---|
| `openteam install`, `uninstall` | Set up or remove the daemon and the registration. `--claude-profile DIR` and `--codex-home DIR` add more logins. |
| `openteam doctor` | Check everything and say how to fix it |
| `openteam status` | The daemon and recent rooms |
| `openteam open` | The web page, signed in |
| `openteam app install`, `remove` | The [Mac app](docs/MAC-APP.md), built on your computer |
| `openteam tail [ROOM]` | Follow one room, or everything new |
| `openteam team list`, `team run NAME "TASK"` | Your saved teams; give one a task (`--project NAME`, `--access read\|ask\|write`, read only unless you say more) |
| `openteam export ROOM` | A room as Markdown, or `--json` |
| `openteam grant` | List write grants; with `--project NAME --write` make one, with `--revoke` take it back |
| `openteam share ROOM` | Show a room in Slack, Teams or Telegram (`--door telegram`), in a thread of its own; `--off` hides it again |
| `openteam slack setup`, `on`, `off`, `status` | The Slack connection |
| `openteam teams setup`, `on`, `off`, `status` | The Teams connection (preview) |
| `openteam telegram setup`, `on`, `off`, `status` | The Telegram connection |
| `openteam prune --days 30`, `delete ROOM` | Remove old rooms |
| `openteam serve`, `stdio` | What launchd and the clients start |

An agent has these tools: `list_models`, `start_team`, `continue_team`, `team_status`, `team_result`, `read_transcript`, `team_cancel` and `list_teams`.

## Configuration

Settings are in `~/.openteam/config.toml`. None is required, but a task from the web page or a chat app can use only the folders you name here. Without a project the lead can talk, but reads no files:

```toml
[projects]
my-app = "~/code/my-app"
```

[config.example.toml](config.example.toml) lists everything: projects, more logins, the lead, and the limits. `OPENTEAM_HOME` moves the whole folder and `OPENTEAM_PORT` changes the port; set them when you run `install`, and it passes them on.

## Uninstall

```sh
openteam uninstall
rm -r ~/.openteam      # also deletes rooms, settings and logs
```

The sessions that the CLIs saved in their own folders stay there.

## Similar projects

Others work on the same problem, and one of them may suit you better:

- [Deliberation](https://github.com/antonbabenko/deliberation): an MCP server and Claude Code plugin for a second opinion or a consensus of many models, also through API keys. It keeps the disagreement and measures which models help.
- [consensus-mcp](https://github.com/StGarca/consensus-mcp): a panel of models reviews each change, or a strong model plans while a cheaper one writes in a git worktree.
- [PAL MCP](https://github.com/BeehiveInnovations/pal-mcp-server): many models and CLIs behind one MCP server, with tools for review, debugging and consensus.
- [CLI Agent Orchestrator](https://github.com/awslabs/cli-agent-orchestrator): long-running sessions of many coding CLIs in tmux, led by one of them.
- OpenBot: a shared workspace of agents for a whole organisation. Some rules of OpenTeam, such as limits on hand-offs and answers passed on word for word, were learned from [its documentation](docs/openbot-notes.md).

OpenTeam is for one person and one computer: the CLIs already installed there, with their own logins, in rooms that last, reached from an agent, a page or a phone. Agents are read-only by default, and a run always ends.

## More

[Project tracker](docs/TRACKER.md) · [Design](docs/DESIGN.md) · [Internals](docs/INTERNALS.md) · [Slack setup](docs/SLACK.md) · [Channel agents](docs/CHANNEL-AGENT.md) · [Teams setup](docs/TEAMS.md) · [Telegram setup](docs/TELEGRAM.md) · [Add a coding agent](docs/ADAPTERS.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [For coding agents](AGENTS.md) · [MIT licence](LICENSE)
