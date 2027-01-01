# Guide

How to install OpenTeam, what you can do with it, and where each setting is.

## Install, update, uninstall

You need a Mac and a Claude, ChatGPT or Google AI subscription. One is enough. With two different ones, they can check each other. In Terminal, paste:

```sh
curl -LsSf https://raw.githubusercontent.com/pankajrajdeo/OpenTeam/main/install.sh | sh
```

The installer needs no administrator password. It:

- asks which subscription you have if Claude Code, Codex and Antigravity are all missing, and after your yes runs that maker's own installer
- offers Apple's command line tools if they are missing (needed to show and undo changes, and to build the Mac app)
- installs [uv](https://docs.astral.sh/uv/) if missing, and OpenTeam with it
- sets OpenTeam up in `~/.openteam`, makes it start at every login, and connects it to Claude Code, Codex and Antigravity through their own `mcp add` command
- builds the [Mac app](mac-app.md) and opens it

To see what it would do first, add `-s -- --dry-run` after `sh`. `--verbose` shows every step.

**With uv or pipx instead** (pipx needs Python 3.11 or later):

```sh
uv tool install openteam      # or: pipx install openteam
openteam                      # asks once, sets everything up and opens the page
openteam app install          # the Mac app, if you want it
```

`openteam install --dry-run` shows each setup step without doing it. If uv says `invalid peer certificate`, your network uses a certificate of its own: add `--native-tls` after `uv`.

**Folder permission on a Mac.** The first time OpenTeam needs a folder such as Desktop, Documents or Downloads, macOS asks whether OpenTeam may read it. Click **Allow**. Until then nothing can work there. The page says so at the project and has a button that opens the right place in System Settings (Privacy & Security, Files and Folders).

**Update.** Run the install line again. With `uv tool upgrade openteam` or `pipx upgrade openteam`, then run `openteam install`, which refuses while an agent is at work.

**Uninstall.**

```sh
openteam uninstall                       # stops it and removes the app and the connections
openteam uninstall --delete-data         # also deletes conversations, settings and logs, after a backup
uv tool uninstall openteam               # or: pipx uninstall openteam
```

`--delete-data` asks first, saves a backup of your conversations, settings and memory beside the folder `~/.openteam` (keys and sign-ins are not in it), and deletes nothing if that fails. `openteam restore FILE` brings it back on any computer.

The sessions that Claude Code, Codex and Antigravity saved in their own folders stay there.

**On Linux** (beta: not yet tried on a real machine). The install line is the same. OpenTeam becomes a systemd user service (`~/.config/systemd/user/openteam.service`): it starts when you log in and again after a crash, not after you stopped it. `systemctl --user status openteam` shows it. On a machine without a desktop session, such as a server, it stops when you log out; `loginctl enable-linger` would keep it running after that, and OpenTeam never runs that for you. Without systemd, `openteam install` says so and prints the command to keep running, `openteam serve`. Files open with `xdg-open` (not in the text editor), the computer is kept awake with `systemd-inhibit`, and the folder dialog is `zenity` or `kdialog` where one is installed, else you type the path. There is no Linux app, and the sandbox for added agents has not been tried.

**On Windows** (beta: not yet tried on a real machine). OpenTeam runs inside WSL 2: run `wsl --install` in PowerShell, then paste the install line in the Linux window, and install the coding programs there too. `openteam open` shows the page in your Windows browser. Known not to work: WSL stops some time after its last window is closed, and OpenTeam with it, so keep one open; the computer is not kept awake from inside WSL; projects under `/mnt/c` are slow, so keep them in the Linux home folder. For the service, turn on systemd in WSL (`systemd=true` under `[boot]` in `/etc/wsl.conf`, then `wsl.exe --shutdown`); without it you start `openteam serve` yourself. Directly in Windows, `openteam --version` works and `openteam install` points you to WSL 2.

**If something does not work**, press **Check everything** under Settings > General, or run `openteam doctor`. It checks the agents, whether the Mac says each program was signed by its maker, their sign-in, git, the programs that your projects' setup and checks start, OpenTeam and the connections, and says how to fix what is wrong.

**A program that is missing** (Claude Code, Codex, Antigravity) is installed from Team > Agents, after your yes. OpenTeam downloads it from the maker, compares the file with the checksum that the maker published and, on a Mac, asks whether the maker signed it. A file that fails is deleted and nothing is installed; the page says which check failed. Programs that OpenTeam starts find what your Terminal finds (your `PATH`, proxy, SSH agent), also when the Mac started OpenTeam at login.

## The page

`openteam open` opens `http://127.0.0.1:8790`, signed in by a link that works once. The same page works [on your phone](phone.md).

- **The first minute.** The page opens at once and you can write while OpenTeam asks each agent program whether it is there. Each shows "Looking…", then "Ready", "Not signed in" or why it does not work. A message you send before they have answered is kept in the box and goes as soon as it is known who can take it, or you are told what is missing. After a restart the last answer shows with its age until the new one is in. `openteam doctor` says how long the page took.
- **The first time.** Where the list of conversations will be, three steps stand: sign in to an agent, choose a folder, say what your team should do. Each is ticked when it is done. They go away with your first conversation. After an update a line at the foot of the list links to what is new.
- **Ask the team, or one member.** Without a name, or with `@team`, your message goes to the lead, who answers it or calls others. `@ada` or `@codex` goes straight to that member.
- **Get a second opinion.** Press "Second opinion" under the message box. Two members with different programs answer on their own, then check each other. You see both answers and where they agree and differ. It uses about twice as much of each limit, and both can still be wrong.
- **Have it checked.** When a member changed files, the Changes panel says who would check them ("Grace, on Codex, checks it") and that it uses about as much of that member's plan as reading the changes. One press: an agent of another maker reads the change and what was really run, changes nothing, and puts what it found at the lines, where you ask the author to repair it, leave it, or ask about it. A repair can be checked once more; after two checks you decide. With only one program signed in, a fresh session of the same one checks it, and the line says so. Under it: how many checks this project had, and how many found something.
- **Share the work.** For something larger the team makes a plan. A board shows who does what and what waits for you. You can add a task, take one yourself, or stop one member. When two makers' agents are signed in, the whole result is checked by a second agent before the lead reports it; the board has the switch "Check the result with a second agent". If that check cannot run, the result says "Not checked by a second agent, because …" and the work goes on.
- **Choose where they work.** Pick the project, and whether they look only, ask first, or change files. A separate copy of the project leaves your files alone until you take the changes over.
- **See everything they do:** each step and each changed file. PDF, Word, Excel, CSV and images open beside the conversation; drag the edge of that panel to change its width. An open file updates when a member saves it.
- **Look at a web page they made.** It shows as it was written, with libraries from a few known hosts and the files beside it. A line above it names what was not loaded.
- **Ask for a change to a part.** Select words in an open file or an answer and press "Ask for a change". They stand as a small tag above the message box and go with your next message. The cross takes the tag away.
- **Change a file yourself.** Text files have an "Edit" button; Cmd S (Ctrl S) saves, and you can undo it. If a member changed the file meanwhile, you choose what to keep. "Earlier versions" in the file's menu shows what it was before and puts it back. The same menu opens the file in your text editor. "Save automatically", a switch under the text, saves after two seconds without typing, when you leave the field or the window, and when you go to another file; it stops while somebody else changed the file, until you decide. Drop a file from the tree or from your computer into the text to put in its path (in a Markdown file a link, for a picture a picture); a file from your computer is copied beside the one you write. All of this works on the computer that OpenTeam runs on, not on a phone.
- **The whole project in the Files tab.** Under "Project" every file of the folder stands in a tree: hidden files too (never `.git`), folders in the order a person counts (file2 before file10), a folder that holds only one folder in one line, and big folders a page at a time. A letter at the right says what git says (M changed, U new, A added, C in conflict), a dot that something inside a folder has changed, and grey names are ignored by git. Files that look like keys carry a lock: they open only after you press "Show the file", and then with the values hidden. What happens outside, a member's change or your editor, shows within a few seconds. On the computer you can make a file or folder (the plus and folder buttons, or the menu of a row; it goes into the folder of the row you chose last, or at the top of the project if you chose none), rename (F2), delete (Delete) and move by dragging or with "Move to…" in the menu of the row; a file dropped from your computer into the tree is copied in. After each of these a note offers Undo, and says first, when you delete, how many files go and whether a copy is kept (what git ignores is not kept). Arrow keys, Home, End, Enter, F2, Delete and the first letters of a name work in the tree.
- **Search in the files.** "Search" in the Files tab (Cmd Shift F, Ctrl Shift F) looks for words or a pattern in the text of the project's files, with options for capitals, whole words, a pattern, and which files. A hit opens its file at the line. Files that git ignores and files that look like keys are not read; a line that holds a password is shown with it hidden. It stops after 500 hits or 12 seconds and says so. With [ripgrep](https://github.com/BurntSushi/ripgrep) on the computer it is faster on a big repository.
- **Open a file by name.** Cmd P (Ctrl P), in a conversation of a project, finds any file of the project by a part of its name or path; `price.py:40` opens at line 40. Files opened lately come first; with nothing typed you see them and the files with changes.
- **Open it in your editor.** The menu of a file, and of a row in the tree, offers the editors found on this computer (Visual Studio Code, Cursor, Windsurf, Zed, Sublime Text, Xcode and the JetBrains editors) and opens the file at its line. The one you used last for the project comes first, and Cmd Option O (Ctrl Alt O) opens the file in view in it.
- **What happens when you save.** Project > Set-up > "When you save a file" can name a formatter (a command such as `prettier --stdin-filepath {file}`), a final newline and one kind of line ending. They apply when you press Save, not while a file saves itself. If the formatter fails, the file is saved as you wrote it and the page says why.
- **Books.** An EPUB file opens as text, a chapter at a time, with a list of chapters. A PDF is read in the browser's own viewer, which has its page navigation.
- **A terminal beside the conversation.** In the panel, the plus offers **Terminal**: your own shell in the folder the conversation works in (its separate copy, if it has one), on the computer that OpenTeam runs on, never from a phone. Open more with the plus, put up to four side by side with the split button, find in the output (⌘ F, Ctrl F), click a web address or a file name such as `src/app.py:12` to open it, select output and press "Add to message" to quote it. After a reload the terminals are still there with what they printed. **Save a command** (one to four lines) to run it with one press or ⌃1 to ⌃9 (Alt 1 to 9 outside a Mac): in a new tab one after another, side by side, or in the terminal in front; for every project or only this one. Closing a terminal's tab stops it and all it started, and asks first while a program runs. Archiving the conversation or closing the browser tab stops them too. **Control `** (or "Terminal" on a project's page, or ⌘ K "Open a terminal") opens a terminal as a sheet along the bottom, in the folder of a project you choose; the view above is made shorter, so the message box stays in reach. Each project has its own tabs there: choosing another project goes to them, and the others keep running. Drag its top edge, or press the arrow keys on it, to change the height; this browser keeps it. F6 leaves a terminal for its tabs.
- **Print, or save as PDF.** "Print…" is in the menu of a conversation and of a file. "Save as PDF" is in the print window.
- **See how full a conversation is.** From half full, a ring stands beside the model under the message box. A new conversation starts with an empty context.
- **Name a file.** Type `@` and the first letters. Under the members stand the files of the project that match. Choose one to put its path into your message.
- **Search.** The field over the list finds conversations by their names and by what was said in them, and settings that match stand below.
- **Keys.** Alt Shift N (⌥⇧N on a Mac) goes to the next conversation that waits for you, and / to the message box. A number and Enter answer a question, A and Enter allow something once. ? lists all keys. Enter sends a message and Shift Enter makes a new line. In Settings you can choose ⌘ Enter (Ctrl Enter outside a Mac) to send, and then Enter makes the new line.
- **Read it your way.** Settings > General has colours, text size, width of text and an easier font, kept for that browser. The system's "Increase contrast" is followed.
- **Why a member shows what it shows.** A member's page (Team, then “All work of …”) says how long nothing new has come from it, how many sub-agents are at work, how many messages wait for its next turn, and what waits for you. A failure has a name and says what to do: not signed in, limit used up, service busy, no connection, refused, model not available, conversation too long, program missing, out of time, or nothing new for a long time. The program's own words stay under "What the program said". A reason that comes back is listed with how often.
- **Answer what waits in one place.** "Waits for you", in the list and at the top of At work, has one card for each thing that wants you, the oldest first: something to allow, a question, a task for you, a tool a member asks for, a used-up limit that another program could take over, work that failed, and what your team or others propose. You answer it there, and the next one moves up. The project and the conversation stand in one quiet line in the card, with "Open the conversation" at its end; only the oldest card has the filled button. The number beside "Waits for you", at the left, on the Dock and on a phone counts these cards, and a conversation at the left says how many wait in it. A phone opens here when something waits; what only the computer may decide says so.
- **Notices.** Under Settings > General choose to be told when something waits for you, when long work has ended, or both, with a sound if you like, and send a test.
- **Go back.** Return to an earlier answer, edit your message and send it again, or try an answer again: the conversation, the files, or both, with Undo. It works in any folder. Files that are not kept, such as very large ones, are named.
- **Go on with a session from a terminal.** "Continue a session you began in a terminal" under a new conversation, Earlier sessions in the list's menu, or Cmd K. The first time you choose whose sessions to show: Claude Code, Codex, Antigravity. OpenTeam reads their own files on this computer only to list them, changes nothing in them and sends nothing anywhere; a program you untick is forgotten again. Search by words, or with `agent:codex`, `since:7d`, `folder:shop`, `branch:main`. Open one to read its first request and latest messages, then **Continue here**: it becomes a conversation in its folder that goes on in the same session, under the same login, with its first request and up to 200 of its latest messages shown and secrets removed. One that is a conversation here already opens instead. "Continue it in a terminal instead" has the command, the session id and the file. Not from a phone. A session open in a terminal right now is marked and cannot be brought in until you close it there.
- **Find it again.** Conversations last. Search also finds words with typing errors. A project's page has a tab **Files** with what its conversations made or brought, and Cmd K finds those files by name.
- **Dictate.** The microphone turns speech into text on your computer with [TinyASR](https://github.com/dkaraush/tinyasr). The first time it downloads about 38 MB. Your voice is not sent anywhere. While you speak, a waveform shows that you are heard and the words appear as you say them. ✓ or Enter ends it, ✕ or Escape discards it. A pause does not end it; after 2 minutes without speech it ends by itself and keeps your words. After the first download it works without the internet. If the connection to OpenTeam breaks while you speak, keep talking: the sound is kept in memory until its words are written, and never stored. Settings > General > Dictation changes the language and removes models you no longer need. Names may come out wrong, so read the text before you send it.

The list on the left has:

- **Team**: **Members** (name, agent, model, effort, what they are good at), **Agents**, **Groups** (members who work together the same way each time; `@build` then works like a name) and **Memory** (what the team remembers about each project).
- **Routines**: work at a fixed time, or a goal that is followed until it is reached.
- **Saved keys.** Keys and chat tokens that you type in are kept in the Keychain of the Mac (on Linux in the keyring), not in files; Settings > Accounts says where. In a field for a key you can write a reference instead, such as `op://vault/item/field` for 1Password or `aws-sm://secret-id?region=us-east-1&field=key` for AWS Secrets Manager. "Check it" says whether it can be read, and never shows the value. It is read when a program starts and is not stored.
- **Tools**: **Services** (tool servers, MCP, such as an issue tracker; for each tool you say whether it asks first, only looks things up, or is off) and **Skills** (instructions for a kind of work, which you read before adding).
- **Settings**: **General** (it also checks everything, looks for a newer version and says where everything is kept), [Accounts](accounts.md) and limits, **Projects** (the folders the team may use, each with its checks), **Organizations** and **Phone and chat apps**.

**Organizations.** Projects that work toward one goal, such as the projects of a lab, and what the team remembers for all of them. Under Settings > Organizations, "New organization" asks for a name, the goal in a sentence or two, and which projects belong to it; a project also joins from its Set-up tab. Every member in one of its projects reads the goal and what is remembered for all of it, then what its group remembers, then the project's own lines; where two contradict each other, the project wins. A member saves for the project by itself, but what it wants to keep for the whole organization or for a group waits for your yes under "Waits for you", because it reaches every project. On a line of a project, "Applies to all of …" moves it up, with Undo. A group can belong to an organization (Team > Groups): then it is started only in its projects, and what it learns about working together goes with it from project to project. Two organizations never see anything of each other: not in what members are given, not in `recall`, not in a list on the page. Projects in no organization work as before, and nothing changes until you make one.

## From an agent

Claude Code, Codex or Antigravity can call the team while you work in them. Restart your agent so that it sees the new tools, then ask in your own words:

> Use openteam: let Claude, Codex and Antigravity independently find out why the login test is flaky, then have them check each other's explanations. Tell me where they disagree.

The agent calls `start_team`, goes on working, and collects the answers with `team_result`:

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

- `parallel` (the default): every member answers alone.
- `deliberation`: each answers alone, then one round in which each checks the others' claims. The answer ends with what was confirmed and what is still disputed. It takes twice as many steps. [A real example](second-opinion-example.md).

The agents work in your agent's folder and are read-only unless a member is given `write`. They see nothing of your conversation, so the task must say everything. Each task is saved as a conversation with an id such as `r-1a2b3c4d`. Ask your agent to continue that conversation, and each member still knows what it did.

Some agents ask you before they start a conversation. In Codex you can approve it for good (`codex exec` needs this, as it cannot ask): put `default_tools_approval_mode = "approve"` under `[mcp_servers.openteam]` in its `config.toml`.

The other tools are `list_models`, `continue_team`, `team_status`, `read_transcript`, `team_cancel`, `list_teams`, `project_overview`, `recall`, `remember`, `take_task` and `finish_task`.

### Other agents

You can add OpenCode, Gemini CLI (not with a personal Google plan; use Antigravity), GitHub Copilot, Cursor and others, any command that speaks the [Agent Client Protocol](https://agentclientprotocol.com), or an agent at an address that speaks [A2A](https://a2a-protocol.org), such as one on LangSmith. Those on this computer run in a sandbox. Only OpenCode and a LangGraph server have been tried in real work. See [the list](develop/adapters.md#agents-that-a-person-adds) and [what the sandbox does not protect](../SECURITY.md#agents-that-you-add).

### As a plugin

`openteam install` has already registered the tools. The plugin also adds a short skill that says when to call the team.

```sh
claude plugin marketplace add pankajrajdeo/OpenTeam && claude plugin install openteam@openteam
codex plugin marketplace add pankajrajdeo/OpenTeam && codex plugin add openteam@openteam
git clone https://github.com/pankajrajdeo/OpenTeam && agy plugin install ./OpenTeam/plugin
```

## Slack, Telegram and Microsoft Teams

The team can also be reached from a chat app. Your computer connects out to it, so you need no public address. The computer must be on, awake and online. Set each up on the page under Settings > Phone and chat apps, or follow [Slack](slack.md), [Telegram](telegram.md) or [Microsoft Teams](teams.md) (preview).

### In every chat app

- **While they work**, one message shows who is working, the plan as a checklist and the last three steps. The answer comes as a new message. When a member asks you something and offers choices, they are buttons; you can also reply in words.
- **When something waits elsewhere.** Turn on **Also tell me in ... when something waits** to get questions, things to allow and finished work that took five minutes or more, also from conversations on the page. Your first answer counts, wherever you give it. Only one chat app at a time. A routine can also post its result to your chat or a project's channel.
- **Saying yes from a chat app** is off until you turn on **Say yes from ...** on the computer. With it on, each change or command comes as a card: what will be done, the whole command, who asks and the project, with **Allow once** and **Don't allow**. Only you can press them. A command that is too long to show whole (over 2,500 characters or 40 lines), or that seems to hold a password, can only be allowed on the page. With it off, you are only told that something waits.
- **Changing files.** Agents only read, unless you turned on Say yes, or gave a grant on the computer, such as `openteam grant --project my-app --write --door slack --expires 8h` (`--door teams` or `telegram` for the others). Nothing sent in a chat app can give a grant. Without Say yes, of Claude Code, Codex and Antigravity only Codex can then make changes, because a sandbox keeps it in the folder.
- **No web.** Members do not read the web for work from a chat app.
- **Limits.** `runs_per_day` under `[slack]`, `[teams]` or `[telegram]` in the config (40 by default).
- **Privacy.** Passwords and keys of many kinds, chat webhook addresses, and every key you gave OpenTeam (a login, a tool server, `[env]`) are removed from replies, and a post that still seems to hold one is held back. Other secrets are not recognised. Replies can quote your project files, and the chat service stores them.

## Away, or keeping your plan

- **Pause everything.** At the foot of "At work" (or `openteam pause`, "pause" in your own chat with the bot, or the menu bar of the Mac app) nothing runs any more: work under way stops, and routines, goals and channel agents wait, also after a restart. A line on the page says since when. **Go on** (`openteam go-on`, or "go on") takes everything up from where it was; nothing is lost. If something may already have been sent out, you are asked first.
- **Keep a fifth of my plan for me** (Settings > Accounts, on at first). What OpenTeam starts by itself, such as routines, goals and waking a lead, waits while more than 80% of a limit is used, and says until when. What you start goes on. For Antigravity the limit of the member's own models counts (Gemini, or Claude and GPT). A program that does not tell how much is used is named there.
- **A routine that fails** is tried again after 30 minutes, then after twice as long, at most every 6 hours. It pauses after three failures that will not pass by themselves; a used-up limit or no network never pauses it. Its page shows why and when the next try is.
- **Shared work that stands still** (nobody works, nothing waits for you, nothing is set for later): the lead is woken once. If it still stands, you are asked once: **Go on** or **Stop it**.
- **A member that goes round in circles** is stopped and you are asked. It happens when a step is done three times with the same result among its last ten, when five steps in a row fail, when the members of one piece of work have made 500 calls since you last wrote in it (`tool_calls` under `[limits]`), or when a member with everything it started takes more than 8 GB of memory. **Go on** continues the same session; **Stop** ends it. Nothing is lost.
- **Little memory.** While the computer has less than 1 GB free, a second member waits for a place, and the line over the message box says "Starts when there is more free memory". One member always begins.

## Backups and room

- **A backup a day**, once there is something to keep and something changed. A day each for two weeks, then a week each for two months, in `~/.openteam/backups`, or in the folder that `[backup] folder` of `config.toml` names (a folder on another disk or in a cloud folder is safer than the same disk). Settings > General > Your data says when the last one was made, makes one now, and says when one failed and why.
- **A backup holds** conversations, memory, projects, tools and settings. It does not hold keys, sign-ins, the files attached to messages, the saved earlier states of your files or logs.
- **Put a backup back** (Settings > General, or `openteam restore`): conversations and settings go back to how they were. It waits while anybody is at work, makes a backup of now first, and keeps who may sign in and write as it is. The page offers Undo for a moment; the backup of now stays in the list.
- **Room.** Old output of commands and reads in conversations that were quiet for 30 days is taken out by itself when the database is over 1 GB. "Free room" shows first how much it would free, then does it and makes the file smaller. Answers, changes and failed steps stay.
- **The disk.** The page says when the disk of OpenTeam, its copies or a project is getting low (less than a tenth, or 20 GB) and when almost nothing is left (3 %, or 5 GB).
- **Removing a separate copy** keeps what was not saved on its branch for 14 days, says first which files that are, and stops what runs in it. Undo for a minute, or "Bring the copy back" in the menu below the message box. A copy with changes inside a repository of its own is not removed.

## Safety

[SECURITY.md](../SECURITY.md) says what each agent can read, write and run, and what OpenTeam does not protect against. In short:

- **Read only is the default.** One member at a time may change files in a folder, and only in a folder that you named. The home folder itself and hidden folders in it are refused.
- **You choose how far they go.** "Ask before changes" waits for your yes at every change and every command that does more than look; a conversation in a project begins with it until you choose otherwise. Two ways ask less. You choose them again for each conversation, and only on the page of the computer that runs OpenTeam, with a note that says what they let through: "Auto-accept edits" lets changes to the project's files through and still asks about every command; "Auto" lets Claude Code and Codex work on their own inside a fence: nothing outside the project can be changed, and commands have no network (macOS). Neither is offered on a phone or in a chat app, and a conversation that a phone or chat app takes part in asks about everything again from then on. "Work without asking" needs a grant made on the computer for a limited time: the switch on the page, or `openteam grant --project my-app --write --door web`. No message can give one.
- **"Always allow"** is offered under "More choices" of a question about a plain command of an everyday program (`git commit`, `pytest`, `npm run test` and the like) or about a tool of a tool server: for the rest of the conversation or for the project. Settings, Projects, "Always allowed…" lists them with "Take back". Commands that send something out, name a file with keys, delete outside the project, force a push or start the repository's own programs (a push that would run a `pre-push` hook names the branch and the hook) always ask. Under "Don't allow, and say why…" your reply goes to the agent.
- **A command that you allow runs with all your rights**, except with Codex, which keeps its sandbox. So does every command of a member that an agent on this computer started with `write`.
- **Read only is not equally strict.** Codex can read any file that you can read.
- **The web** is on for work you begin on the page, in a routine or from your own agent. Switch it off below the message box. An address can carry out what an agent has read.
- **Text in your files can mislead an agent.** Judge answers yourself. Text that others wrote (an issue, a comment, a colleague's message, a skill from the internet) is cleaned first: hidden and direction-changing characters are taken out, `$name`, `@file` and `/command` in it call nothing, and a card or skill that tries to give an agent orders says so in a line above it.
- **Every task has limits**: 6 members, 24 steps and 30 minutes by default. In a separate copy and for shared work it goes on for 4 hours without a word from you; you can choose 1 to 24. Reaching a limit is reported.
- **After a crash or restart** work goes on. In your own folder, or when something may already have been sent out, OpenTeam shows what changed and asks you.
- **Your Mac stays awake while somebody works** (you can switch that off). A closed lid still means sleep, and the work goes on afterwards.

## Commands

`openteam --help` shows the few you need, `openteam --help-all` all of them.

| Command | What it does |
|---|---|
| `openteam` | Set it up, bring it up to date, or open the page |
| `openteam install`, `uninstall` | Set up or remove it. `--claude-profile DIR` and `--codex-home DIR` add more logins |
| `openteam doctor` | Check everything and say how to fix it |
| `openteam start`, `status` | Start it again; show recent conversations |
| `openteam open` | The web page, signed in |
| `openteam app install`, `remove` | The [Mac app](mac-app.md) |
| `openteam watch [ID]`, `tail [ID]` | See a conversation at work, or follow it |
| `openteam pause`, `go-on` | Pause everything, and let it go on |
| `openteam export ID` | A conversation as Markdown, or `--json` |
| `openteam share ID` | Show a conversation in a chat app (`--door slack`, `teams` or `telegram`); `--off` hides it |
| `openteam grant` | List write grants. `--project NAME --write --door web` makes one (8 hours, or `--expires`); `--revoke` takes it back. Without `--door` it is for Slack |
| `openteam group list`, `group run NAME "TASK"` | Your groups (`--project NAME`, `--access read\|ask\|write`) |
| `openteam routine list`, `run NAME`, `pause NAME` | Routines; `pause NAME --off` lets one run again |
| `openteam slack`, `teams`, `telegram` with `setup`, `on`, `off`, `status` | Chat apps |
| `openteam remote on`, `off`, `status` | The page on your [phone](phone.md) |
| `openteam desk list`, `on`, `off`, `check` | [Channel agents](channel-agents.md), by name |
| `openteam prune --days 30`, `delete ID` | Remove old conversations |
| `openteam backup`, `restore [BACKUP]` | Save a backup now; put one back, or list them |
| `openteam reclaim [--dry-run]` | Take old output out of the database and make it smaller; says first what it would free |
| `openteam serve`, `stdio` | What the system and the agents start |

## Configuration

Settings are in `~/.openteam/config.toml`. None is required, but work from the page or a chat app can use only folders named as projects, on the page or here. Without a project the lead can talk but reads no files.

```toml
[projects]
my-app = "~/code/my-app"
```

[config.example.toml](../config.example.toml) lists every setting. `OPENTEAM_HOME` moves the whole folder and `OPENTEAM_PORT` changes the port; set them when you run `openteam install`.
