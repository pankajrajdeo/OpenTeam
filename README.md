<p align="center"><img src="src/openteam/web/assets/icon-192.png" width="80" alt=""></p>
<h1 align="center">OpenTeam</h1>
<p align="center"><b>Build your human and AI team with the subscriptions you already have.</b><br>
Claude Code, Codex, Antigravity, OpenCode and more work with you on your projects, on your own computer.</p>

![A tea shop asks whether to open on Sundays: two agents answer side by side, then check each other. Then one agent changes the prices after asking, an agent of another company finds a price that was not rounded, and the change is taken back](docs/images/demo.gif)

<p align="center"><sub>Claude Code and Codex really gave these answers; only the waiting is cut out. Any two different agents can do this.</sub></p>

## Install

You need a Mac and a Claude, ChatGPT or Google AI subscription. One is enough to start; for a second opinion you need two different ones. Open Terminal, paste this and press Return:

```sh
curl -LsSf https://raw.githubusercontent.com/pankajrajdeo/OpenTeam/main/install.sh | sh
```

It asks for no administrator password and no API key. You can [read the script](install.sh) first. If you have uv or pipx, `uv tool install openteam` and then `openteam` do the same. For Linux, updating and uninstalling, see the [guide](docs/guide.md#install-update-uninstall).

## Start

1. Press "Sign in" on the page to connect an AI. If you have no agent yet, the installer offers to get one from Anthropic, OpenAI or Google.
2. Ask a question in plain words, or choose a folder with your files first.
3. Press "Second opinion" before you send, and two agents answer. You see what they agree on and where they differ.

If something does not work, `openteam doctor` finds out why.

## What it does

- A larger job is split among members with names, each running on Claude Code, Codex, Antigravity or another agent. A board shows who is doing what.
- An agent of another company checks a change before it counts as done. It only reads, its findings stand at the lines, and you decide what is repaired.
- You choose whether agents only read, ask before each change, or work without asking. You see every changed file and can undo it.
- The project's files, a search in them and a terminal are beside the conversation. You can also continue sessions that you began with Claude Code, Codex or Antigravity in a terminal.
- Work can go on for hours. It survives a restart and waits when a usage limit runs out. Routines run at set times.
- It is useful for letters, tables, PDFs and research with sources as well as for code.
- You can use it as a page in your browser, as a Mac app, or from inside your own coding agent (MCP). Your phone, Slack, Telegram and Microsoft Teams are in beta.

You can also [add other agents](docs/develop/adapters.md#agents-that-a-person-adds), such as OpenCode or Gemini CLI. Linux, and Windows through WSL 2, are a beta: not yet tried on a real machine. The [status page](docs/develop/status.md) lists what has been tried for real and what has not.

## Safety

OpenTeam starts the agents' original programs, unchanged. You sign in to them yourself, and OpenTeam never reads or stores the sign-in for your plan. It listens only on your computer and sends no usage data. A command that you allow runs with your rights, and text in a file can mislead an agent; [SECURITY.md](SECURITY.md) explains these limits and the others.

## More

[Documents](docs/README.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Similar projects](docs/develop/design.md#similar-projects) · [Apache 2.0 license](LICENSE)

OpenTeam is an independent project, not affiliated with or endorsed by Anthropic, OpenAI, Google, GitHub, Microsoft or Slack. Their product names belong to them. Everybody uses their own accounts, under each vendor's terms.

<!-- mcp-name: io.github.pankajrajdeo/openteam -->
