# OpenTeam

**Build your human and AI team with the subscriptions you already have.**

Ask one question, and Claude and Codex answer it separately, check each other, and show you where they disagree. Or give them a larger job: they share the parts, ask you before they change anything, and you can undo their changes. All of it in one conversation, on your own computer.

![A tea shop asks whether to open on Sundays. Ada, who works with Claude, and Grace, who works with Codex, answer side by side](docs/images/page.png)

- **A second opinion in one press.** Two answers side by side, then what they agree on and where they differ.
- **A team that shares the work.** Members with names, each on Claude Code, Codex or Antigravity. A board shows who does what and what waits for you.
- **You stay in charge.** You choose whether they only read, ask before each change, or work without asking. You see every change to your files and can undo it, in any folder; only very large files are not kept.
- **Not only for code.** Letters, tables, PDFs, research with sources. Results open beside the conversation.
- **It goes on without you.** Work lasts for hours and survives a restart. When a limit is used up, it waits and continues. Routines run at fixed times.
- **Your subscriptions, no API key.** OpenTeam starts the makers' own unchanged programs, signed in by you. It never reads, stores or passes on the sign-in of your Claude, ChatGPT or Google plan. It has no account of its own and sends no usage data.

## Install

You need a Mac and a Claude, ChatGPT or Google AI subscription. One is enough. With two different ones, they can check each other. Open Terminal (Command and Space, then type Terminal), paste this and press Return:

```sh
curl -LsSf https://raw.githubusercontent.com/pankajrajdeo/OpenTeam/main/install.sh | sh
```

It installs OpenTeam, builds the [Mac app](docs/mac-app.md) on your computer and opens it. It needs no administrator password.

- **None of Claude Code, Codex and Antigravity is there?** It asks which subscription you have, and after your yes runs the installer that Anthropic, OpenAI or Google publishes. The page can install the others later.
- **Not signed in?** The page has a "Sign in" button that starts the program's own sign-in. OpenTeam does not see your password or keep the sign-in.
- **The app** needs Apple's command line tools (`xcode-select --install`); without them the same page opens in your browser.

[Read the script](install.sh) first if you like. `curl … | sh -s -- --dry-run` only says what it would do, and `--verbose` shows every step.

<details>
<summary>Step by step, with uv or pipx</summary>

```sh
uv tool install git+https://github.com/pankajrajdeo/OpenTeam    # or: pipx install git+https://...
openteam                      # asks once, sets everything up and opens the page
openteam app install          # the Mac app, if you want it
```

pipx needs Python 3.11 or later. `openteam install --dry-run` shows each step before it is done.

</details>

OpenTeam keeps a private copy of itself in `~/.openteam`, starts at every login, and registers the MCP server `openteam` with each agent it finds, through the agent's own `mcp add` command. To update, run the same line again.

> **macOS folder permission.** The first time OpenTeam needs a folder such as Desktop, Documents or Downloads, macOS asks whether OpenTeam may read it. Click **Allow**. Until then nothing can work there; the page says so at the project and has a button that opens the right place in System Settings. Older versions asked as `openteamd`: after the update macOS asks once more, and the old entry can be switched off.

If something does not work, `openteam doctor` checks the agents, their sign-in, OpenTeam itself and the registration, and says how to fix what is wrong.

**Linux**: the tests pass there, but nobody has used it with the real agents yet. Nothing starts the daemon: keep `openteam serve` running yourself, for example as a user service. Windows is not supported.

## How it works

```
Web page on your computer or phone ------+
Claude Code, Codex, Antigravity --- MCP -+--> openteam daemon --> claude / codex / agy
Slack, Microsoft Teams, Telegram --------+          |
                                                 SQLite
```

OpenTeam contains no model. A small program on your computer keeps the conversations and starts the coding agents that are installed there. Every turn counts against your own plans.

| You want to | Read |
|---|---|
| see everything the page can do, all commands and settings | [Guide](docs/guide.md) |
| call the team from Claude Code, Codex or Antigravity | [From an agent](docs/guide.md#from-an-agent) |
| use it on your phone | [Phone](docs/phone.md) |
| write to it from a chat app | [Slack](docs/slack.md), [Telegram](docs/telegram.md), [Microsoft Teams](docs/teams.md) (preview) |
| add Gemini CLI, Cursor, Copilot, LangGraph and others | [Other agents](docs/develop/adapters.md#agents-that-a-person-adds) |
| know what was tried with the real services, and what was not | [Tracker](docs/develop/status.md) |

<!-- mcp-name: io.github.pankajrajdeo/openteam -->

## Safety

- **Nothing changes without you.** Agents only read, or wait for your yes at every change and every command that does more than look, and only in folders that you named.
- **"Work without asking" ends by itself** after some hours, and can be switched on only at the computer. No message can do it.
- **The page is served to this computer only** (127.0.0.1), and nothing is shown without a token.
- **What it does not protect against:** read-only is not equally strict in every program, a command that you allow runs with your rights, and text in a file can mislead an agent.

[SECURITY.md](SECURITY.md) says what each agent can read, write and run, with the exact options and all known limits.

## Similar projects

Others work on the same problem, and one of them may suit you better:

- [Deliberation](https://github.com/antonbabenko/deliberation): an MCP server and Claude Code plugin for a second opinion or a consensus of many models, also through API keys. It keeps the disagreement and measures which models help.
- [consensus-mcp](https://github.com/StGarca/consensus-mcp): a panel of models reviews each change, or a strong model plans while a cheaper one writes in a git worktree.
- [PAL MCP](https://github.com/BeehiveInnovations/pal-mcp-server): many models and CLIs behind one MCP server, with tools for review, debugging and consensus.
- [CLI Agent Orchestrator](https://github.com/awslabs/cli-agent-orchestrator): long-running sessions of many coding CLIs in tmux, led by one of them.
- [OpenBot](https://github.com/CopilotKit/OpenBot): a shared workspace of agents for a whole organisation. Some rules of OpenTeam, such as limits on hand-offs and answers passed on word for word, were learned from its documentation.

OpenTeam is for one person and one computer: the CLIs already installed there, with their own logins, in rooms that last, reached from an agent, a page or a phone. Agents are read-only by default, and a run always ends.

OpenTeam is an independent project. It is not affiliated with or endorsed by Anthropic, OpenAI, Google, GitHub, Microsoft or Slack; their product names belong to them. Everybody uses their own accounts, under the terms of each vendor. It is not a way to share one account between people.

## Cite

If you use OpenTeam in your research, "Cite this repository" on the page of the repository gives you the reference. It comes from [CITATION.cff](CITATION.cff).

## More

[Guide](docs/guide.md) · [Project tracker](docs/develop/status.md) · [Design](docs/develop/design.md) · [Internals](docs/develop/internals.md) · [Slack setup](docs/slack.md) · [Channel agents](docs/channel-agents.md) · [Microsoft Teams setup](docs/teams.md) · [Telegram setup](docs/telegram.md) · [Add a coding agent](docs/develop/adapters.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [For coding agents](AGENTS.md) · [Apache 2.0 licence](LICENSE)

The names and marks of other products belong to their owners and only say what OpenTeam works with. [Where the marks come from](src/openteam/web/assets/brands/SOURCES.md).
