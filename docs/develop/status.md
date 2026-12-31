# Where OpenTeam stands

State on 2026-12-31. The first version, 0.1.0, was released on this day. See the [changelog](../../CHANGELOG.md) for what an update changes and [the design](design.md) for what OpenTeam does and why.

## What works

The automated tests cover these, with stand-ins for the coding agents and chat services.

- Conversations: continue, archive, pin, export, search (also with typing errors).
- Claude Code, Codex and Antigravity together: in parallel, with a checking round, or with a lead. Named members, groups, sub-agents, model and effort changeable mid-conversation.
- Approvals, the steps of each answer, images and files both ways.
- Projects, separate copies, setup commands and checks, pull requests.
- Shared work on one task list; work that goes on for hours, also after a restart.
- Going back (conversation, files or both, with undo), editing, retrying, branching.
- Memory, routines and goals, channel agents, tool servers and skills.
- Files beside the conversation: previews, editing by hand with conflicts, undo and earlier versions, quoting a part, printing.
- Dictation: tried with recorded speech in Chrome and in Apple's WebKit, which the Mac app uses, not with a real microphone.
- Web page, MCP server, Mac app, phone over Tailscale, Slack, Telegram, Microsoft Teams (preview).

Tried with real programs: going back (all three), lasting work after a hard stop, approvals and tool-server questions (Claude Code, Codex), and the Mac app on an Intel Mac with made-up data. On 31 December 2026, on one Mac with all three: a second opinion of two makers, shared work in six parts, approvals, memory across members, a page made and opened beside the conversation, and Claude Code's commands in its own sandbox.

## Not tested yet

- The first minute was measured with stand-in programs (answering at once, and after 5 s or 20 s), not with the real CLIs, and not on a real phone. A real program that is slow to start was not tried.
- Slack, Microsoft Teams and Telegram in a real workspace.
- OAuth sign-ins of connected services, real GitHub pull requests, copying a project from GitHub.
- Have it checked with real agents was tried once on this Mac: Codex found a planted fault in Claude Code's change, Claude Code one in Codex's, Antigravity settled the repair. Not tried: the automatic check of shared work, a check that runs into a used-up limit, paid API logins. Codex's read-only sandbox could not start pytest (no temporary folder), so its checks rest on what it reads and on `python -c`.
- AWS Bedrock, a really used-up limit, an overloaded service.
- Stopping a member that goes round in circles, the memory gate and the 8 GB limit with real programs: only stand-ins and `ps` of this Mac were used. The reading of free memory on Linux (`MemAvailable`) was not run on a real Linux. The note that a member is given when it goes on was not tried with a real model.
- Asking less, tried with the real programs on 31 December 2026 (Claude Code 2.1.311, Codex 0.180.0, Antigravity 1.6.7), one turn each: "Auto-accept edits" in all three (the change went through, the command asked); "Auto" in Claude Code and Codex: a routine change and command went through, and deleting a folder outside the project failed in both (sandbox, and for Claude Code the hook). Their own reviewers are not used for that: Claude Code's classifier approved such a deletion when nothing held it, Codex's reviewer too. **Not seen:** a question that Claude Code's classifier passes on to OpenTeam. Antigravity's own "auto" is not offered (it reads outside the folder unasked).
- Going back with real agents for files only, conversation only, and undo (both together was tried with Claude Code).
- Pausing with real programs in the middle of a turn, the wake-up of a stalled lead with a real model, the pause in the Mac menu bar (only compiled), and "pause" from a real chat app.
- A real phone, Safari, Firefox, a screen reader, a printed page.
- The list "Waits for you" on a real paired phone: tried only as a narrow window that is told it is one.
- Organizations and group memory with real agents: only with stand-ins. Saying "remember for …" in a chat app is not built.
- Opening a file in a real text editor or in the Finder from the page. The editors of the file explorer (Visual Studio Code, Cursor, Zed, JetBrains, Xcode and the rest) were found by the table only for Visual Studio Code on one Mac and started only with stand-ins: the command lines of the others, and a line number in each, are written from their documentation.
- The file explorer: tree, search and Quick Open were tried in Chrome with stand-in agents, a folder of 1,500 files and a trial repository, in light and dark, at 1440 and 390 px, and with axe; not tried on a folder of hundreds of thousands of files, a network disk, a real phone, Safari or a screen reader. Search with ripgrep was tried with the one built into Claude Code, put on the PATH under the name `rg`, and not with a ripgrep from a package manager; the reader without it is slower on a very large repository and is the one that the tests use. Live updates are a look every 3.5 s, not a file watcher. A formatter was tried with `sed`, not with Prettier, Black or the like. 
- EPUB: read with a small book made for the test, not with real books: no pictures, no footnote links, the table of contents from the `nav` file or the NCX only.
- The terminal was tried in Chromium (Playwright) at 1440 and 390 px, light and dark, with zsh and `/bin/sh`: typing, colours, reload, split, find, saved commands, quoting, the floating one, and that closing, archiving and a page that went away stop the whole tree. 200,000 lines at once came through. In Apple's WebKit, which the Mac app uses, it opened, took single keys and showed the output, without an error. Not tried: the Mac app itself, Firefox, a screen reader with xterm.js's reading mode, fish and other shells, programs that draw the whole screen for a long time (vim, htop).
- Sleep, a closed lid, a power cut.
- The Mac app on Apple silicon, its menu bar, notices, dictation and start at login, and the one-line install from GitHub.
- A new Mac: the install line with no coding program, the installers of Anthropic, OpenAI and Google (by it or from the page), a first sign-in from the page, the macOS folder question's name, "Open System Settings". Tried with stand-ins only.
- Linux and WSL 2: the unit file, `xdg-open`, `systemd-inhibit`, `zenity`/`kdialog` and `wslview` are written from the documentation and tried with stand-in programs only; CI checks the unit with `systemd-analyze verify`. Not tried on a real Linux desktop, a server over SSH, or Windows. Native Windows: only `openteam --version` and the refusal in `install` run there (a CI job).
- Added agents: all but OpenCode (no accounts), LangSmith's cloud with a key, the Linux sandbox (`bwrap`), a sandboxed agent on Apple silicon.

- Installing from the maker's download: Claude Code, Codex and Antigravity were downloaded, checked and installed into a temporary home on an Intel Mac (checksum and `codesign`); not tried on Apple silicon or Linux (there is no signature check there). The Secret Service (`secret-tool`) and the 1Password and AWS commands were tried only with stand-in programs; the Keychain only with an item of its own that was deleted.
- Backups, "Put a backup back", `uninstall --delete-data`, "Free room", the disk warning and the removal of a separate copy were tried with stand-ins and trial folders only, on one Mac. Not tried: a database of several GB (the backup, `VACUUM` and the time they take), a backup folder on a network or cloud disk, a disk that really fills up, a restore while a real agent is at work, the budget for the states of a very large repository, a copy with a submodule or a repository of its own.
- Earlier sessions: on 31 December 2026 one short session each of Claude Code 2.1.311, Codex 0.180.0 and Antigravity 1.6.7 was listed, read and continued with the real programs on one Mac. Not tried: long sessions, sessions of older versions or with sub-agents, a login folder other than the usual one, a folder reached through a link.

## Known limits

- One person, one computer. It runs on macOS; Linux and WSL 2 are a beta.
- Files that a setup command creates and git does not ignore count as the team's work.
- A memory over 6,000 characters is not tidied by itself.
- A backup holds no attachments, no saved states of files and no keys. Removing a copy keeps nothing of files that git ignores, and refuses when a repository inside it has changes.
- Undo in a folder without git needs `git`, which a Mac without Apple's command line tools lacks (the page says how to get it). Empty folders do not come back, and a restored file has lost its Finder tags. Not tried with a real iCloud, OneDrive or Dropbox folder.
- After Claude Code has shortened its own memory, it may be unable to go back before that point, and then starts fresh. Not checked with the real program.
- Microsoft Teams loses messages while the computer sleeps. Channel agents read them again only if the app has two permissions ([Microsoft Teams](../teams.md#every-message)).

## What comes next

1. The install line in a fresh macOS account, and a few non-programmers using it for ten minutes.
2. Slack, a phone and Safari with real accounts and devices.
3. A two-week trial of the channel agent. No new features before it is over.
