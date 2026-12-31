# OpenTeam

**Build your human and AI team with the subscriptions you already have.**

In OpenTeam, people and coding agents work together as a team on a project. The agents are the ones already installed on your computer: Claude Code, Codex and Antigravity. You write to the team in one conversation; they share the work, ask you when something is yours to decide, and answer under their own names, with their disagreements kept.

![A conversation about a shop: who works on which task, one task that waits for you, and a member running the tests](docs/page.png)

OpenTeam contains no model and needs no API key. OpenTeam starts the makers' own unchanged programs, signed in by you, and never reads, stores or passes on the sign-in of your Claude, ChatGPT or Google plan. Every turn counts against those plans.

```
Web page on your computer or phone ------+
Claude Code, Codex, Antigravity --- MCP -+--> openteam daemon --> claude / codex / agy
Slack, Microsoft Teams, Telegram --------+          |
                                                 SQLite
```

OpenTeam is an independent project. It is not affiliated with or endorsed by Anthropic, OpenAI, Google, GitHub, Microsoft or Slack; their product names belong to them. Everybody uses their own accounts, under the terms of each vendor. It is not a way to share one account between people.

## Install

You need a Mac and a Claude, ChatGPT or Google AI subscription. One is enough. With two different ones, they can check each other. Open Terminal (Command and Space, then type Terminal), paste this and press Return:

```sh
curl -LsSf https://raw.githubusercontent.com/pankajrajdeo/OpenTeam/main/install.sh | sh
```

It installs OpenTeam, builds the [Mac app](docs/MAC-APP.md) on your computer and opens it. It needs no administrator password.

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

## The page

`openteam open` opens `http://127.0.0.1:8790`, signed in by a link that works once.

- **Ask the team, or one of them.** Without a name your message goes to the lead, who answers it or calls the others. `@team` also goes to the lead. `@ada` or `@codex` goes straight to that member.
- **Get a second opinion.** Press "Second opinion" under the message box, or choose it as the first task. Two members with different programs answer the same question on their own and then check each other. You see both answers side by side, and below them what they agree on and where they differ. It uses about twice as much of each limit, and two can still be wrong in the same way.
- **Share the work.** For something larger the team makes a plan, and a board shows who does what, what comes next and what waits for you. You can add a task, take one yourself, or stop one member.
- **Choose where they work.** Pick the project, and whether they look only, ask first, or change files. A separate copy of the project keeps your own files undisturbed until you take the changes over.
- **See everything they do.** Each step, each changed file with its differences, and each answer in Markdown with tables, formulas and pictures. PDF, Word, Excel, CSV and images open beside the conversation.
- **Go back.** Return to an earlier answer, edit your message and send it again, or try an answer again: the conversation, the files, or both, with Undo. This works in any folder, also one with only letters and tables. What it keeps no copy of, such as very large files, is named.
- **Find it again.** Conversations last, and the same members continue them days later. Search looks through everything that was said, also with typing errors.
- **Dictate.** The microphone turns speech into text on your computer with [TinyASR](https://github.com/dkaraush/tinyasr), a small open model. The first time it downloads about 35 MB. Your voice is not sent anywhere.

The list on the left has **Team**, **Routines** and **Tools**:

- **Members** have a name, an agent, a model, an effort and something they are good at: Ada works with Claude and reads tests, Grace works with Codex and knows the pricing code. All of them may be on one agent, or mixed.
- **Groups** are members who work together the same way each time: one builds and the others review, one after another, or everyone alone. `@build` then works like a member's name.
- **Memory** is what the team remembers about each project.
- **Routines** are work at a fixed time, or a goal that is followed until it is reached.
- **Services** are tool servers (MCP) such as an issue tracker. For each tool you say whether it asks first, only looks things up, or is off.
- **Skills** are instructions for a kind of work, from a folder, a zip file, GitHub or your own words. You read a skill before it is added.

Members, Groups and Memory are under Team; Services and Skills are under Tools. Under **Settings** you find:

- **Accounts**, which show your limits, and hold more logins if you have them, also [Claude through AWS Bedrock](docs/ACCOUNTS.md#claude-through-aws-bedrock) (not yet tried against AWS).
- **Projects**, the folders the team may use, each with its checks.
- **Phone and chat apps**, and **General** (colours, notices, keys).

The page also works [on your phone](docs/PHONE.md), over your own private network.

In the [Mac app](docs/MAC-APP.md) it is always signed in, and you hear when something waits for you, also with the window closed.

## From an agent

OpenTeam is also an MCP server, so that Claude Code, Codex or Antigravity can call other agents while you work in them. Restart your agent so that it sees the new tools, then ask in your own words:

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
- `deliberation`: an independent first round, then one checking round in which each seat checks the others' claims and answers again. Its answer ends with what it confirmed and what is still disputed. Twice the turns, for when a wrong answer is costly. [A shortened real session](examples/deliberation.md) shows what comes out.

The agents work in your agent's folder and is read-only unless a seat is given `write`. They see nothing of your conversation, so the task must stand alone; your agent is told this too. Every such room is saved under an id such as `r-1a2b3c4d`: "ask that room whether the fix also covers logout" continues it, and each seat still knows what it did.

Because a seat may be given `write`, some agents ask you before they start or continue a room. In Codex you can approve this for good, which `codex exec` needs because it cannot ask: put `default_tools_approval_mode = "approve"` under `[mcp_servers.openteam]` in its `config.toml`.

**Other agents can join too.** On this computer: OpenCode, Gemini CLI (not with a personal Google plan: since June 2026 those [use Antigravity](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)), GitHub Copilot, Cursor, goose, Pi, Deep Agents, Qwen Code, Kimi Code, Grok, Droid, Mistral Vibe, or any command that speaks the [Agent Client Protocol](https://agentclientprotocol.com). Somewhere else: an agent of LangSmith or LangGraph, or any other that speaks [A2A](https://a2a-protocol.org), by its address. Those on this computer run in a sandbox. Only OpenCode and a LangGraph server were tried in real work so far; [the list](docs/ADAPTERS.md#agents-that-a-person-adds) says what was seen of the others, and [SECURITY.md](SECURITY.md#agents-that-you-add) what the sandbox does not protect.

### As a plugin

With OpenTeam installed, the repository is also a plugin that brings the tools and a short skill that says when to call the team. `openteam install` has registered the tools already, so this is for an agent that was set up without it, or for the skill.

```sh
claude plugin marketplace add pankajrajdeo/OpenTeam && claude plugin install openteam@openteam
codex plugin marketplace add pankajrajdeo/OpenTeam && codex plugin add openteam@openteam
git clone https://github.com/pankajrajdeo/OpenTeam && agy plugin install ./OpenTeam/plugin
```

<!-- mcp-name: io.github.pankajrajdeo/openteam -->

## Slack, Microsoft Teams and Telegram

The team can also be reached from a chat app. Your computer connects out to it, so no public address is needed; it must be on, awake and online. You can set each one up on the page, under Settings > Phone and chat apps.

### Slack

Write to the bot, and the thread becomes a conversation with your team. `@codex` or `@claude` goes straight to that member, `@team` or no name goes to the lead, and members answer under their own names. In a private channel for a project, people and agents share the room: the team answers only when it is named. It works from any device.

```sh
openteam slack setup
openteam slack on
```

The [setup guide](docs/SLACK.md) takes about five minutes. A room that you started at your desk gets its own thread with `openteam share ROOM`; other rooms stay invisible to Slack.

### Telegram

The same team in a private chat with your own bot: `openteam telegram setup`, then `openteam telegram on`. It needs no extra package, and answers what you sent while the computer slept, up to 24 hours later. Bot chats are not end-to-end encrypted. The [Telegram guide](docs/TELEGRAM.md) has five steps.

### Microsoft Teams (preview)

The same team in a one-to-one chat with a bot: `openteam teams setup`, then `openteam teams on`. Microsoft calls the connection it uses a preview for development and testing. What you send while the computer is asleep or offline is not delivered later. [Channel agents](docs/CHANNEL-AGENT.md) can answer in the channels of a team in Microsoft Teams and in group chats too; that has not been tried in a real organisation yet. You need a work or school account that may upload custom apps. The [Microsoft Teams guide](docs/TEAMS.md) has the steps and a text for your administrator.

## Safety

[SECURITY.md](SECURITY.md) says what each agent can read, write and run, with the exact options.

- **"Read only" is the default.** One member at a time may change files in a folder, and only in a folder that you named. Two never change the same one at once, whichever conversations they belong to. The home folder itself and hidden folders in it are refused.
- **You choose how far they go.** With "Ask before changes", every change waits for your yes, and so does every command that does more than look. "Work without asking" needs a grant, made on the computer itself and for a limited time: the switch on the page, or `openteam grant --project my-app --write --door slack --expires 8h` (or `--door teams` for Microsoft Teams, `--door telegram`, `--door web`). No message can give one. Codex then works in its sandbox, and on macOS the commands of Claude Code run in its own, so both can run your tests without a question; Antigravity changes files by itself and still asks before each command; GitHub Copilot stays read-only. When the grant ends, so does the right, also in work that began earlier.
- **Chat apps cannot say yes until you allow it**, under Settings > Phone and chat apps. A command that would send out a file with keys can be allowed only on the computer, and only once.
- **Members do not see your other MCP servers**, only the tools you gave them. Each has a token that works only during its turn.
- **Every run is bounded**: 6 seats, 24 turns and 30 minutes by default. In a separate copy and for shared work it is 4 hours without a word of yours, and you can choose 1 to 24 for a conversation. Reaching a limit is reported, never hidden.
- **The daemon listens on 127.0.0.1 only**, and nothing about your rooms is served without a token.
- **After a crash or a restart**, work goes on. In a separate copy a member that was changing files looks at what is there and goes on by itself, at most twice. In your own folder, or when something may have been sent out already, OpenTeam shows what changed and asks you: "Go on" or "Stop".
- **While somebody works, your Mac does not fall asleep by itself.** You can switch that off. A closed lid still means sleep; the work goes on afterwards.

What it does not protect against:

- Read-only is not equally strict everywhere. Codex runs in an operating system sandbox, but its shell can read any file you can read. The others are kept in the folder by tool and permission rules; only the commands of Claude Code run in a sandbox. Antigravity cannot list or search folders when read-only, and a turn in which it tries to read elsewhere ends without an answer.
- Antigravity runs the hooks and MCP servers that a project brings along (`.agents/hooks.json`, `mcp_config.json`, plugins and agents), even for a read-only seat, and has no switch against it. So OpenTeam does not start Antigravity in such a project and says which files are the reason.
- A command that you allow runs with all your rights, also outside the sandbox of Claude Code, except with Codex, which keeps its workspace sandbox. So does every command of a seat that an agent on this computer started with `write`.
- A seat with `web` can send out what it has read, inside the address of a page. The web is on for what you begin yourself (on the page, in a routine, from your own coding agent), and you can switch it off for a conversation below the message box. It is off for work from a chat app and for a request from GitHub.
- Text in your files can mislead an agent. Answers from seats are marked as untrusted, but judge them yourself.
- Known forms of secrets are removed before anything is stored or posted. Other secrets are not recognised.
- What is said in Slack, Microsoft Teams or Telegram is stored there, and administrators of Slack or Microsoft Teams may be able to read it.
- Programs that run as you can read the token in `~/.openteam`.

## Commands

`openteam --help` shows the few that a person needs, `openteam --help-all` every one.

| Command | What it does |
|---|---|
| `openteam install`, `uninstall` | Set up or remove the daemon and the registration. `--claude-profile DIR` and `--codex-home DIR` add more logins. |
| `openteam` | Set it up, bring it up to date, or open the page |
| `openteam doctor` | Check everything and say how to fix it |
| `openteam start` | Start it again when it was stopped |
| `openteam status` | The daemon and recent rooms |
| `openteam open` | The web page, signed in |
| `openteam app install`, `remove` | The [Mac app](docs/MAC-APP.md), built on your computer |
| `openteam watch [ROOM]` | See a conversation at work: each member, its sub-agents and what they do now (`--once`) |
| `openteam tail [ROOM]` | Follow one room, or everything new |
| `openteam group list`, `group run NAME "TASK"` | Your groups; give one a task (`--project NAME`, `--access read\|ask\|write`, read only unless you say more) |
| `openteam routine list`, `run NAME`, `pause NAME` | Tasks that run by themselves; `pause NAME --off` lets one run again |
| `openteam export ROOM` | A room as Markdown, or `--json` |
| `openteam grant` | List write grants; with `--project NAME --write` make one, with `--revoke` take it back |
| `openteam share ROOM` | Show a room in Slack, Microsoft Teams or Telegram (`--door telegram`), in a thread of its own; `--off` hides it again |
| `openteam slack setup`, `on`, `off`, `status` | The Slack connection |
| `openteam teams setup`, `on`, `off`, `status` | The Microsoft Teams connection (preview) |
| `openteam telegram setup`, `on`, `off`, `status` | The Telegram connection |
| `openteam remote on`, `off`, `status` | The page on your [phone](docs/PHONE.md), over Tailscale |
| `openteam desk list`, `on`, `off`, `check` | [Channel agents](docs/CHANNEL-AGENT.md), by name |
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
- [OpenBot](https://github.com/CopilotKit/OpenBot): a shared workspace of agents for a whole organisation. Some rules of OpenTeam, such as limits on hand-offs and answers passed on word for word, were learned from its documentation.

OpenTeam is for one person and one computer: the CLIs already installed there, with their own logins, in rooms that last, reached from an agent, a page or a phone. Agents are read-only by default, and a run always ends.

## Cite

If you use OpenTeam in your research, "Cite this repository" on the page of the repository gives you the reference. It comes from [CITATION.cff](CITATION.cff).

## More

[Project tracker](docs/TRACKER.md) · [Design](docs/DESIGN.md) · [Internals](docs/INTERNALS.md) · [Slack setup](docs/SLACK.md) · [Channel agents](docs/CHANNEL-AGENT.md) · [Microsoft Teams setup](docs/TEAMS.md) · [Telegram setup](docs/TELEGRAM.md) · [Add a coding agent](docs/ADAPTERS.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [For coding agents](AGENTS.md) · [Apache 2.0 licence](LICENSE)

The names and marks of other products belong to their owners and only say what OpenTeam works with. [Where the marks come from](src/openteam/web/assets/brands/SOURCES.md).
