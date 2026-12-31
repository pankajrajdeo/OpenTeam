# Changelog

What changes for somebody who updates. Versions before 1.0 may change anything, and say so here.

## 0.1.0 (not released yet)

The first public version.

- On macOS Claude Code runs commands in its own sandbox: a member that works without asking runs the tests without a question, and one that only reads can run them to check the work of others.
- "Repeat on a schedule…", in the menu of a finished answer, opens a new routine filled in from it, never with more access than it had. An empty Routines page offers ready ones. A routine now says whether it may read the web (Advanced in its form).
- "Your phone" is four steps with a tick each, which check themselves again; the one that does not hold says what to do.
- On a Mac without Apple's command line tools, the page and the install line offer to install them, and the page notices when they are there.
- Second opinion: with one press two members of different programs answer the same question on their own and check each other. Both answers stand side by side, with what they agree on and where they differ below them, also on the phone and in the exported file. When a check cannot be read as a list, it is shown as text.
- The first screen asks for one thing: an AI to connect where none is ready, otherwise a first task in plain words. The first task makes the team from the programs you have, and "Undo" takes that back. "Getting started" is gone.
- What the team learns about a project is remembered by itself, for members of every program, and you can undo each piece. It waits for your yes where words of others were involved, such as a web page or a colleague's message. Longer notes are plain Markdown files that you can read and edit.
- Everybody has a face: 103 ready-made pictures to choose from, or one of your own, for each member, the Team lead and yourself.
- Other agents can join the team: OpenCode, Gemini CLI, Pi and more from a list, any program that speaks ACP, and any agent behind an address that speaks A2A, such as one on LangSmith. OpenCode and a local LangGraph server were tried with real turns, the others were not yet.
- A card that waits for your yes says in plain words what the action touches, with two buttons: "Don’t allow" and "Allow once". Access has the same words everywhere: "Only talks", "Read only", "Ask before changes", "Work without asking". What was never tried in real work says "Beta", and rarely needed settings are under "Advanced".
- When a limit is used up in the middle of work, the conversation pauses and says until when. It goes on by itself then, once, also after a restart, and earlier when the program says that there is room again. You can let another program go on instead, or end it. OpenTeam never changes to another login of the same maker by itself.
- Under finished work stands what was done, from OpenTeam's own record: the files made and changed, "Open" for the result, and which checks ran, or that nothing was checked. Where it is known, also how much of the five hours it took.
- "Waits for you" also holds work that failed and that you have not looked at yet; finished work has a dot until you open it. The number is the same in the list, on the Dock and on the phone. At work has "Stop everything".
- "Ignore" on a request of others and "Do not keep it" have "Undo". A message written in a conversation that was deleted elsewhere is refused, and what you typed stays.
- On a phone and on a short screen the folder and what the team may do stay in words, a card that waits for you shows its answers, and says "More below" where there is more to read.
- The page keeps its own files in the browser until one changes, so it opens faster on a phone.
- `openteam` alone sets everything up after one yes, or opens the page.
- Nobody needs a coding program beforehand: the install line and the page ask which subscription you have and run the installer of its maker after your yes. "Sign in" on the page starts the program's own sign-in.
- macOS now asks for folders in the name of OpenTeam instead of `openteamd`. After the update it asks once more.
- A folder that macOS keeps back has "Open System Settings" and "Check again" on the page, and the Mac app can start OpenTeam when it is not running. `openteam start` does the same in Terminal, and `openteam --help` is short; `--help-all` lists every command.
- MCP clients of the revision 2026-07-28 work too, beside the older ones. The repository is also a plugin for Claude Code and Codex, and `plugin/` one for Antigravity.
- When a turn cannot use the sign-in of a plan, the page and `openteam doctor` say so, also after an update of the program.
- Members read the web in what you begin yourself. You switch it off for a conversation below the message box.
- You write to your team in one conversation; `@team` goes to the lead. Members who work the same way each time make a group.
- Claude Code, Codex and Antigravity together in a saved room, in parallel or with one checking round. Rooms can be continued days later.
- Channel agents answer questions in a Slack channel, a Telegram group, or a channel or group chat of Microsoft Teams (a preview, not yet tried in a real organisation) from sources you name, and ask your core team when they are not sure. Slack apps made before this need more permissions.
- What waits can also reach you in Slack, Microsoft Teams or Telegram, and a routine can post its result there. A colleague's message in a project channel, and (off until you switch it on) a comment or label on GitHub, wait for your "Run". A member can ask you for a tool.
- About thirty services to connect from a list with search, each with how one signs in. GitHub tools can use the sign-in of `gh`.
- Tool servers (MCP) of your own, such as Linear or Notion: connect them under Tools > Services, sign in in the browser once, and give them to members of any coding agent.
- A project can have a setup command and up to six checks. Members run the checks before they hand in changes, and you can run them beside the changed files.
- Shared work: each task says how anybody can see that it is finished; with your consent the checks run after each join, and work that breaks one goes back to its member; a used-up limit is a pause and no failure; at the end you get the facts beside what the lead says.
- A question to a member that has finished its task is answered: in one short turn that only reads, once for each asker and task. Question and answer stand in the conversation
- Each task shows one line on how far it is, written by the member that does it. It gets the line back after a break or a used-up limit
- Members can propose a routine or a skill. You see all of it and press "Add" or "No"; nothing of it counts before
- For a routine you can allow one command every time. It is listed at the routine, where you take it back
- What a task and the whole work used: tokens and time. Where a program does not tell it, that is said. No money is guessed
- Your own Claude Code or Codex in a terminal can take an open task of a project with `take_task` and hand it in with `finish_task`. The page shows "You, in the terminal", and there you can give the task back
- The plan says what will leave this computer, before you say yes
- At the end of a piece of work one line says how many commands ran, how many files changed and how often you were asked. It opens the list
- The list after "/" names the skills of the team. Files can be shown in the Finder, and documents opened, from the page on the Mac it runs on
- Work that lasts: in a separate copy and for shared work the team goes on for hours without you (4, or what you choose for the conversation), also after the computer or OpenTeam was stopped, and ends when it stands still. More work than there are places waits in line, and each project gets its turn. A lost connection is a pause. One member can be stopped alone. The limit `active_runs` is gone; `hours` is new.
- When a tool server needs to know one simple thing in the middle of its work, it is shown as a question, and your answer goes back into the same step (Claude Code and Codex). Passwords, long forms and links are refused.
- A command that hangs is named. A limit, a model that your account cannot use and a program that is too old each say what to do. An API key that happens to be in the environment does not make Codex or Antigravity bill it.
- Go back to an earlier answer, edit a message of yours and send it again, or try an answer again: the conversation, the files, or both. Each member that worked since goes back in its own memory, the others stay as they are, and one click undoes it. Works for what was said from this version on.
- Inside the steps of an answer you can put the files back to how one step left them. The member keeps what it knows and is told.
- Branch from any answer or message of yours: a new conversation with the same members, who remember everything up to there, and a copy of the files as they were then. The original goes on untouched. Compare the two side by side and keep one: the files of the branch take the place of what the original changed since, all of it or nothing, and that can be undone.
- "Undo these changes" also works when a file was changed again since: only the changes of that answer go, and yours stay. When both are at the same place, nothing is undone and the file is named.
- Changes, "Undo these changes" and going back work in every folder, not only in git repositories: Word, Excel and PDF files come back exactly as they were. OpenTeam keeps the copies in its own folder for 60 days and adds nothing to yours. Files that look like secrets, hidden files, files above 50 MB and files that are only in the cloud are not copied, and are named. It needs the program `git` on the computer.
- "Open a pull request…" beside the changes of a separate copy. It shows everything that would be sent, and sends it with `gh` only when you press the button. A member can write the title and the text for you.
- A conversation shows what became of its pull request: checks, comments, conflicts, and the one next step. You can ask for a repair there, or let the team go on by itself when a check fails or somebody comments.
- Paste the address of a GitHub issue or pull request into a new conversation, and what stands there goes along. A pull request opens in a separate copy, where nothing is changed without your yes, and you can send what the team found as one review.
- A question about a command says when it sends something out of this computer. If the command also names a file that looks like it holds keys or passwords, it can be allowed only once and only on this computer.
- Groups: members, a way of working (build and review, one after another, check each other, each alone), where it asks you, and limits. Started with `@name`, by the lead, or with `openteam group run`.
- Slack, Microsoft Teams and Telegram are connected on the page. In them: live progress with the plan and the last steps, choices and (if you switch it on) approvals as buttons, files both ways.
- `openteam app install` builds a small Mac app on your computer: the page in a window of its own, always signed in, a menu bar item and notices. The browser’s sign-in now counts its 30 days from the last use.
- Reached from any MCP client, from a local web page, and from Slack or Telegram (Microsoft Teams as a preview).
- Agents are read-only unless one is given write access. Work from Slack and the web page needs a grant made on the computer, and there an agent without an operating system sandbox (Claude Code, Antigravity) asks before each command.
- Antigravity can ask you before each change and command, like Claude Code and Codex, so its members can change files when work starts from the page. Members on Antigravity begin a new session once after this update, and get the conversation again.
- Any agent can be a member. On the page you add OpenCode, Gemini CLI, GitHub Copilot and others that speak the Agent Client Protocol, a command of your own, or an agent behind an address that speaks A2A, such as one of LangGraph. Those on this computer run in a sandbox of the operating system and do not start without one. Tried in real work: OpenCode and a LangGraph server.
- GitHub Copilot is one of those now, and no longer has its own way of starting. Who has a member with it keeps it. Its sign-in in the keychain does not reach it any more: give it `COPILOT_GITHUB_TOKEN`.
- `openteam doctor` says when an installed CLI is newer than the version that was tried: claude 2.1.311, codex 0.180.0, antigravity 1.6.7.
- Needs Python 3.11 or later, and macOS. On Linux the tests pass, but you start the daemon yourself.
