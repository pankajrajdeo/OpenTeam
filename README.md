<p align="center"><img src="src/openteam/web/assets/icon-192.png" width="80" alt=""></p>
<h1 align="center">OpenTeam</h1>
<p align="center"><b>Ask once. Your AI agents answer separately, check each other, and show you where they disagree.</b><br>
Claude Code, Codex, Antigravity, OpenCode and more, in one team with you. On your own computer, with the subscriptions you already have.</p>

![A tea shop asks whether to open on Sundays. Two agents answer side by side, then check each other. After that the team asks before it changes a file, and the change is taken back](docs/images/demo.gif)

<p align="center"><sub>Real answers, here of Claude Code and Codex. Any two different agents can do it. The waiting is cut.</sub></p>

## Install

You need a Mac and a Claude, ChatGPT or Google AI subscription. A second opinion needs two different ones. Open Terminal, paste this and press Return:

```sh
curl -LsSf https://raw.githubusercontent.com/pankajrajdeo/OpenTeam/main/install.sh | sh
```

It asks for no administrator password and no API key. You can [read the script](install.sh) first. For uv, pipx, Linux, updating and uninstalling, see the [guide](docs/guide.md#install-update-uninstall).

## Start

1. **Connect an AI.** Press "Sign in" on the page. If no agent is installed yet, the installer offers the maker's own.
2. **Ask a question** in plain words, or choose a folder with your files.
3. **Press "Second opinion"** and send. You see both answers, what they agree on and where they differ.

If something does not work, run `openteam doctor`.

## What it does

- **Shares the work.** Members with names, each on Claude Code, Codex, Antigravity or another agent, split a larger job. A board shows who does what.
- **Keeps you in charge.** Agents only read, ask before each change, or work without asking: you choose. You see every changed file and can undo it.
- **Goes on without you.** Work lasts for hours, survives a restart, and waits when a limit is used up. Routines run at fixed times.
- **Handles more than code.** Letters, tables, PDFs, and research with sources.
- **Comes to where you work.** A page, a Mac app, and tools inside your own coding agent (MCP). In beta: your phone, Slack, Telegram and Microsoft Teams.

You can also [add other agents](docs/develop/adapters.md#agents-that-a-person-adds), such as OpenCode or Gemini CLI. On Linux the tests pass, but nobody has used it there with real agents yet. Windows is not supported. The [status page](docs/develop/status.md) says what was tried and what was not.

## Safety

OpenTeam starts the makers' own unchanged programs, signed in by you, and never reads or stores the sign-in of your plan. It listens only on your computer and sends no usage data. A command that you allow runs with your rights, and text in a file can mislead an agent. [SECURITY.md](SECURITY.md) has all limits.

## More

[Documents](docs/README.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Similar projects](docs/develop/design.md#similar-projects) · [Apache 2.0 license](LICENSE)

OpenTeam is an independent project, not affiliated with or endorsed by Anthropic, OpenAI, Google, GitHub, Microsoft or Slack. Their product names belong to them. Everybody uses their own accounts, under each vendor's terms.

<!-- mcp-name: io.github.pankajrajdeo/openteam -->
