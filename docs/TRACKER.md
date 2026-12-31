# Where OpenTeam stands

State on 2026-12-31. The first version, 0.1.0, is about to be released. What changes for somebody who updates is in the [changelog](../CHANGELOG.md); what OpenTeam does and why is in [DESIGN.md](DESIGN.md).

## What works

The automated tests cover these, with stand-ins for the coding agents and for the chat services.

- Conversations that last and can be continued, archived, pinned and exported. Search over titles and everything said, also with typing errors.
- Claude Code, Codex and Antigravity together, in parallel, with a checking round, or with a lead. Named members, groups and sub-agents.
- Approvals before an action, the steps of each answer, images and files in both directions.
- Projects, separate copies so that your own files stay as they are, setup commands and checks, pull requests.
- Shared work on one list of tasks, and work that goes on for hours, also after the program was stopped.
- Going back to an earlier point (conversation, files or both, with undo), editing a message, trying again, and a branch from any answer that is compared with the original and kept or not.
- The model and effort of each member, also changed in the middle of a conversation.
- Memory, routines and goals, channel agents, tool servers and skills.
- A web page, an MCP server, a small Mac app, a phone over Tailscale, and Slack, Telegram and Microsoft Teams (a preview).

Tried with the real programs: going back (Claude Code, Codex and Antigravity), lasting work after a hard stop, approvals and questions of tool servers (Claude Code and Codex), and the Mac app on an Intel Mac with made-up data.

## Not tested with real services yet

- Slack, Microsoft Teams and Telegram in a real workspace.
- Sign-ins of connected services (OAuth), real GitHub pull requests, copying a project from GitHub.
- AWS Bedrock, a usage limit that is really used up, a service that is overloaded.
- Going back with real agents for files only, conversation only and undo. Going back with both was tried with Claude Code.
- A real phone, Safari, Firefox, a screen reader.
- Sleep, a closed lid, a power cut.
- The Mac app on Apple silicon, its menu bar, notices, dictation and start at login, and the one-line install from GitHub.
- The way in on a new Mac: the install line where no coding program is there, the installers of Anthropic, OpenAI and Google started by it or by the page, a first sign-in from the page, the name in the macOS question for a folder, and "Open System Settings". All of it was tried with stand-ins only.
- Added agents: all but OpenCode (no accounts), LangSmith's cloud with a key, the sandbox on Linux (`bwrap`), a sandboxed agent on Apple silicon.

Tried on 31 December 2026 on one Mac with the real Claude Code, Codex and Antigravity: a second opinion of two makers, shared work in six parts, approvals, a member that remembers what another was told, a page made and opened beside the conversation, and the commands of Claude Code in its own sandbox.

## Known limits

- One person and one computer. It runs on macOS; on Linux the tests pass, but you start the daemon yourself.
- Files that a setup command creates, and that git does not ignore, count as the work of the team.
- A memory over 6,000 characters is not tidied by itself.
- Undo in a folder that is no git repository: it needs `git`, which a Mac without Apple's command line tools does not have; the page then says how to get them. Empty folders do not come back, and a file that comes back has lost its Finder tags. Not tried yet with a real iCloud, OneDrive or Dropbox folder.
- Going back: after Claude Code has shortened its own memory, it may not be able to go back to a point before that, and then starts fresh there. This is not checked with the real program.
- Microsoft Teams loses messages while the computer sleeps. Channel agents read them again only if the app has two permissions (see [TEAMS.md](TEAMS.md#every-message)).

## What comes next

1. The install line in a fresh account of macOS, and a few people who do not program using it for ten minutes.
2. Slack, a phone and Safari with real accounts and devices.
3. A trial of two weeks of the channel agent. No new features before it is over.

## Decisions and why

| Decision | Why |
|---|---|
| SQLite as the only database | One file, nothing to set up |
| No Docker | A container cannot use the agents and logins that are on the computer |
| Plain HTML, CSS and JavaScript | No build step |
| Python standard library only | Nothing to install beside it; the SDKs of the chat apps are optional |
| Install with uv first; pipx works too | One command |
| Dictation, but no voice calls | Decided for now |
| Few tests | Each test must be worth its time |
| A step that writes is never repeated blindly | It could do the same thing twice |
| A channel agent for other people needs an API key, Bedrock or a team plan | Personal subscriptions may not answer other people's questions |
| WhatsApp is not built | The terms of Meta |
