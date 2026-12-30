# Security

Crewroom starts coding agents on your computer, with your own logins. This page says what each agent can read, write and run, and with which options it is started. The options are in [`agents/adapters.py`](src/crewroom/agents/adapters.py), and the tests check that they are set on every turn, also when a session is resumed.

## Report a problem

Please report in private: [open a security advisory](https://github.com/OWNER/crewroom/security/advisories/new). Say which version you use, what you did and what could happen. Please do not open a public issue before there is a fix. Only the latest version gets fixes.

These count above all: a read-only agent that writes, runs a command or reads outside its folder in a way that this page does not name; a message from Slack or the web page that gets write access without a grant; a token or a prompt that others can read; a page or a program without a token that reaches the daemon.

## A read-only agent (the default)

| | Can read | Can write | Can run | What enforces it |
|---|---|---|---|---|
| Claude Code | The working folder | Nothing | Nothing | Its tools are removed |
| Codex | **Every file that you can read** | Nothing | Commands without write access and network | The operating system's sandbox |
| Antigravity | The working folder. It cannot list or search | Nothing | Nothing | Its permission rules, and an agent with one tool |
| GitHub Copilot (experimental) | The working folder | Nothing | Nothing | Its tools are removed, and deny rules. **From its documentation only: never tried with the real CLI** |

The options that matter:

- **Claude Code**: `--tools Read,Glob,Grep --permission-mode dontAsk --allowedTools mcp__room --strict-mcp-config --setting-sources ""`. `Read` is left out of `--allowedTools` on purpose, because that would let it read any path.
- **Codex**: `--sandbox read-only --ignore-user-config --ignore-rules --web-search disabled -c approval_policy="never"`, with apps, plugins and sub-agents disabled.
- **Antigravity**: `--mode accept-edits --agent crewroom-reader`, and `--settings` with the rules `deny: write_file(*), command(*), execute_url(*)` and `allow: read_file(FOLDER)`. The deny rules win over the mode. The default mode is not used, because it reads files anywhere. It runs with its own settings folder. It is not started in a project that brings its own hooks, MCP servers, plugins or agents, because it would run them without asking.
- **GitHub Copilot**: `--available-tools=view,grep,rg,glob,room-...`, `--deny-tool=shell,write,memory,url`, `--allow-tool=room`, `--disallow-temp-dir`, `--disable-builtin-mcps`. It runs with its own settings folder, in which no project is trusted. It is not started in a project that brings its own language servers.

With `web` an agent can also read web pages: `WebFetch,WebSearch` for Claude Code, `--web-search live` for Codex, `web_fetch` and `--allow-all-urls` for GitHub Copilot, and nothing for a read-only Antigravity. **The address of a page can carry out what the agent has read.** It is off by default, and never on for work from Slack or the web page.

## An agent that may write

At most one in a team, only when it was asked for, and always in a folder that was named.

| | Can write and run | Options |
|---|---|---|
| Claude Code | **Anything that you can**: it has a shell without a sandbox | `--permission-mode bypassPermissions --tools Bash,Read,Edit,Write,Glob,Grep,NotebookEdit` |
| Codex | In the working folder and the temporary folders; no network from its shell | `--sandbox workspace-write` |
| Antigravity | **Anything that you can** | `--mode accept-edits`, rule `allow: command(*)` |
| GitHub Copilot (experimental) | **Anything that you can** | `--allow-tool=shell,write,room` |

For work from Slack or the web page only Codex may write, and only during a grant that was made on the computer: `crewroom grant --project NAME --write`. The others could run that command themselves.

## Channel agents

A [channel agent](docs/CHANNEL-AGENT.md) lets people who are not you put text in front of an agent. It runs Claude Code read-only (as above, with no web) in a private copy of the named sources, with one tool, `submit_answer`. Code checks each quoted passage. An answer is posted without a person only when you chose that, and such a run sees only sources marked as public. A draft made with internal sources can repeat their content in other words: a person has to read it. Secrets of known forms are removed from the copy; others are not recognised. Questions and answers are kept in the database for the days you set.

## The rest of the program

- A login for a company cloud that was given a key keeps it in `~/.crewroom/logins/claude/NAME/keys.json`, readable by you alone. It is given to Claude Code in the environment of its turns, so an agent that may run commands can read it, and Codex in read-only mode can read the file. A profile with single sign-on leaves no key to read. Variables that decide who is asked and who pays (`ANTHROPIC_*`, `AWS_*`, `CLAUDE_CODE_USE_*`) are not passed on from Crewroom's own environment unless the login asks for them.
- The daemon listens on 127.0.0.1 only. Every request about your rooms needs a token. The tokens are in `~/.crewroom`, readable by you alone. **Every program that runs as you can read them.**
- An agent gets a token that works only during its turn and only for its seat. It is in the environment, or for Antigravity in a file that only you can read and that is removed after the turn. It is never in the arguments, and neither is the prompt.
- Agents do not see your own MCP servers, and cannot start teams. Only a lead can, within its limits.
- "Run checks" and "Set up this copy" run commands that you saved for a project, with your rights and in no sandbox. They run code that an agent may just have changed. They start only when you press the button on this computer, never by themselves, from a phone or from a chat app.
- A pull request leaves this computer only when you press the last button of its dialog, on this computer. What is sent is the commit and the text that the dialog showed; if a file changed meanwhile, nothing is sent. Crewroom never forces a push and never sends to the branch that others work from. No member has a tool for it. It uses `gh` with your sign-in, and never reads the token.
- Before that it looks for keys in the change, in every commit that goes along, in the title and in the text, and stops at the first find. It knows common forms of keys only, so read what you send. It also stops when the repository's own `.git/config` could start a program or lead the branch elsewhere: an agent could have written that file. Settings in your own `~/.gitconfig` count as yours. Git hooks do not run.
- After that Crewroom reads the checks and comments of the pull request every few minutes with `gh`. Whatever stands there is given to agents as a quotation. "Go on by itself" is off until you switch it on. Then a failed check, or a comment of somebody with rights in the repository, starts the member that did the work, with the rights it had. A comment of anybody else or of a bot starts nothing. New work is sent only by your next press.
- When you begin from the address of an issue or a pull request, `gh` reads it with your sign-in as soon as the address stands in the message box. What others wrote there is given to agents as a quotation, which makes it less likely that they follow it, not impossible. The code of a pull request goes into a separate copy. In it every change needs your yes, your saved setup and checks do not run, no files of yours are copied in, and Crewroom sends nothing from it except a review that you send yourself. Codex can still run commands of its own choice there in its read-only sandbox, which has no network but can read your files. What you say yes to runs with your rights.
- A review is posted only when you press its button on this computer: the words in the dialog, once, as a comment, for the commit that was read.
- When an agent asks to run a command that is known to send something out, the question on the page says so. A script can hide it, so a missing hint does not mean that nothing leaves.
- Phone access is off until you switch it on. It adds one listener on 127.0.0.1:8791 that is meant to be reached only through `tailscale serve`; see [docs/PHONE.md](docs/PHONE.md) for what it checks and what a phone may not do. A program that runs as you can send that listener the same headers as Tailscale does, and can read your token files anyway.
- The cookie of the web page is valid for 30 days. Cookies do not know ports, so your browser also sends it to other servers on 127.0.0.1.
- **Decide from here** (off by default, switched on on the computer) lets the linked person allow single actions with a button in a chat app. Whoever takes over that chat account can then do the same. The button is offered only when the whole action is shown.
- Files that the person sends to a bot are fetched only from the app's own hosts; files that agents share are posted into the chat and stored there.
- Slack: the computer connects out, and only the one linked person can give work. What the agents answer is stored by Slack.
- Telegram: the same, with one linked account in a private chat. Bot chats are not end-to-end encrypted, and Telegram stores them.
- Rooms are kept in a database that is not encrypted, until you run `crewroom prune` or `delete`. Known forms of secrets are removed first; other secrets are not recognised.
- Text in a file or on a web page can mislead an agent. Answers of agents are marked as untrusted, but a person has to judge them.
- What an agent reads goes to its vendor, under the terms of your own account.
