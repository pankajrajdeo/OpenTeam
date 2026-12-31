# Changelog

Versions before 1.0 may change anything, and say so here.

## 0.1.0

The first version.

**Your team**

- Claude Code, Codex and Antigravity work together as members with names, roles and faces, in saved conversations you can continue days later.
- Add other agents: OpenCode, Gemini CLI, GitHub Copilot and more, any that speaks ACP, or one behind an A2A address.
- Second opinion: two members answer on their own and check each other, side by side.
- Have it checked: an agent of another maker checks a change, read-only and with what was really run, before it counts as done; you decide.
- Design pass over the newest screens: a failed or paused item says in full why and what to do (wrapping, "Open Accounts" after a sign-in failure), "Do not add" instead of "No", a question that says what stands still, and a first-minute list that holds at 320 px.
- Shared work with a plan and a board; groups; routines; memory of each project; skills and tool servers (MCP).
- Organizations: projects with one goal, and what the team remembers for all of them and for each group; nothing crosses between two of them.
- The first minute: the page opens at once and you can write while the agents are still being asked; a message waits and goes when it is known who can take it. `openteam doctor` says how long the page took.
- "Waits for you": everything that wants an answer as cards in one list, on the computer and on the phone.
- Secrets: chat webhook addresses and the keys of more services are removed, and so is every key you gave OpenTeam by its exact value. Text from GitHub, chat colleagues and skill sources loses hidden characters, calls nothing, and says when it tries to give an agent orders. A failed program no longer shows its command line.
- Runaway work: a member that repeats itself, fails five times in a row, makes very many calls or takes very much memory is stopped and you are asked; a second member waits while memory is short; a failure has a name and says what to do; a member's page says why it shows what it shows; every process a turn started is stopped with it.
- Earlier sessions: list and search what Claude Code, Codex and Antigravity saved on this computer (after you choose them), and continue one here in the same session; read only, nothing sent.
- A terminal in the page: shells in the conversation's folder, beside the conversation or as a sheet along the bottom over every view (Control `), with tabs, side by side, find, links, quoting into a message, saved commands with keys, and a reload that keeps them; only on this computer, and closing stops all a shell started.

**Files**

- Files tab, after a review against all 30 design skills: a new file goes to the top of the project unless you chose a row, long names are cut in the middle so the ending stays, "Conversation" says what it will show, the save rules use a tick box, the terminal on Control ` is a sheet that never covers the message box, "Move to…" moves a file without dragging, and the list beside an open file is 240 px wide below 1600 px.
- The Files tab shows the whole project as a tree: hidden files, git's word on each (changed, new, added, conflict, ignored), natural order, big folders a page at a time, changes from outside within seconds. Make, rename, move (drag), delete and copy in (drop), each with Undo as far as a copy is kept.
- Search in files (Cmd Shift F): words or a pattern, capitals, whole words, which files; a hit opens at its line. Key files and what git ignores are not read.
- Open a file by name (Cmd P), also `name:12` at a line, files opened lately first.
- Open in an editor found on the computer (Visual Studio Code, Cursor, Windsurf, Zed, Sublime Text, Xcode, JetBrains), the last one remembered for the project, Cmd Option O.
- Save automatically (after a pause, on leaving the field or the file, paused while somebody changed the file), drop a file into the text to put its path in, and a formatter, a final newline and one kind of line ending per project.
- EPUB books open chapter by chapter.

**Data safety**

- Backups: one a day, kept for two weeks and then one a week, and one when you press the button (`openteam backup`); Settings > General shows the last one. A backup holds conversations, settings and memory, never keys or sign-ins. `openteam restore` and "Put a backup back" bring one back: it waits while anybody is at work and keeps a backup of the present first.
- `openteam uninstall --delete-data` makes a backup beside the folder, and deletes nothing if that fails.
- Old output of commands and reads in conversations that were quiet for a month is taken out when the database passes 1 GB; "Free room" and `openteam reclaim` show first what they would free, then do it and make the file smaller.
- The page says when the disk is getting low, and when almost nothing is left.
- Removing a separate copy keeps what was not saved on its branch for two weeks, says what that is before, stops the checks running there, offers Undo for a minute, and the copy can be brought back later.
- The saved states of files in a git repository stay within 5 GB, the oldest going first, as in a folder without git.

**Files and pages**

- PDF, Word, Excel, slides, CSV, Markdown, images, diagrams, code and web pages open beside the conversation and follow the work.
- Select a part of a file or an answer and ask for a change. Edit text files yourself, with undo and earlier versions.
- Name a file with `@`, find the files of a project in one place, print a file or a conversation.

**Control**

- Programs are installed from the maker's own download, only when its checksum and (on a Mac) its code signature are the maker's; `openteam doctor` also says who signed the programs found, whether git and the tools of your projects are there, and whether macOS can check certificates.
- Saved keys and chat tokens go into the Keychain (Secret Service on Linux); a key can be a reference to 1Password or AWS Secrets Manager, with a Check button. Programs get your shell's `PATH` and proxies when a service started OpenTeam, and none of OpenTeam's own build variables.

- Agents are read-only unless you allow more: ask before changes, or work without asking for a limited time.
- A card shows each action before you allow it.
- Ask less, only on the page of this computer: "Auto-accept edits" (changes go through, every command asks) and "Auto" (Claude Code and Codex work on their own in a fence: nothing outside the project can be changed). Asking about everything stays the default; a phone or chat app in the work brings it back.
- "Always allow" a kind of command or a tool for a conversation or a project, with a list in the project settings to take it back. The worst commands and a push that would start the repository's own programs always ask.
- See every change, undo it, go back to an earlier answer, or branch from one. This works in any folder, not only in git.
- Agents on this computer that you add run in an operating system sandbox.

**Work that lasts**

- Work goes on for hours, survives a restart, pauses at a used-up limit and continues by itself.
- Nothing stalls in silence: a failing routine waits longer each time, stopped shared work wakes the lead and then asks you, a fifth of your plan can be kept for you, and "Pause everything" stops it all until you go on.
- Run a project's checks; open a pull request; work from a GitHub issue or pull request.
- Your own Claude Code or Codex can call the team over MCP, and take tasks from its list. The repository is also a plugin.

**Where you reach it**

- A web page on your computer, and on your phone over Tailscale.
- A small Mac app with a menu bar item and notices.
- Slack and Telegram, and Microsoft Teams as a preview (not tried in a real organisation).
- Channel agents answer other people's questions from sources you name, and ask your team when unsure.

**Made to be used all day**

- Light and dark, text size, width, an easier font, more contrast; notices with a sound; Enter or Cmd Enter to send; keys for everything.
- Dictation on your own computer, with a waveform while you speak. It works without the internet and loses nothing when a connection breaks. Settings show the language and the speech models, and remove them.
- One button checks the whole setup and says what to repair.
- A check of the new screens against all 30 design skills: headings that wrap at 320 px, goals of organizations in two lines, folders of earlier sessions by name, the place of the memory in the address, a settings search that finds organizations, saved keys and earlier sessions, a removed separate copy that says so, and focus that returns after an install.

**Accounts and setup**

- Uses your own subscriptions, with no API key; more than one login per program; AWS Bedrock (not tried against AWS), Google Vertex and the Anthropic Console.
- One install line, `openteam doctor`, and `openteam uninstall`.

Needs macOS and Python 3.11 or later. Linux (a systemd user service, `xdg-open`, `systemd-inhibit`, `zenity` or `kdialog`) and Windows through WSL 2 are a beta, not yet tried on a real machine.
Versions of the programs that were tried: claude 2.1.311, codex 0.180.0, antigravity 1.6.7.
