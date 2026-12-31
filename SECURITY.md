# Security

OpenTeam starts the makers' own unchanged programs, signed in by you, and never reads, stores or passes on the sign-in of your Claude, ChatGPT or Google plan. A code that you paste on the page while you sign in goes straight to the program that asked for it. Keys that you give it, or ask it to take over, for a company cloud or an added agent, and sign-ins to tool servers, are another matter: [below](#the-rest-of-the-program).

This page says what each agent can read, write and run, and with which options it is started. The options are in [`agents/adapters/`](src/openteam/agents/adapters/), and the tests check that they are set on every turn, also when a session is resumed.

## Report a problem

Please report in private: [open a security advisory](https://github.com/pankajrajdeo/OpenTeam/security/advisories/new). Say which version you use, what you did and what could happen. Please do not open a public issue before there is a fix. Only the latest version gets fixes.

These count above all: a read-only agent that writes, runs a command or reads outside its folder in a way that this page does not name; a message from Slack or the web page that gets write access without a grant; a token or a prompt that others can read; a page or a program without a token that reaches the daemon.

## A read-only agent (the default)

| | Can read | Can write | Can run | What enforces it |
|---|---|---|---|---|
| Claude Code | The working folder | Nothing | On macOS, in a project: commands that change nothing, without network. Elsewhere nothing | Its tools are removed; the commands run in its own sandbox, see [The sandbox of Claude Code](#the-sandbox-of-claude-code) |
| Codex | **Every file that you can read** | Nothing | Commands without write access and network | The operating system's sandbox |
| Antigravity | The working folder. It cannot list or search | Nothing | Nothing | Its permission rules, and a hook that refuses every tool but reading and the seat tools |
| An agent that you added, on this computer | The project, and the programs and settings on this computer. Not your other documents, not the logins of other programs | Only its own folders and a temporary one | **Commands, with network** | The operating system's sandbox, see [Agents that you add](#agents-that-you-add) |
| An agent that you added, by its address | **Nothing here.** What is written to it leaves this computer | Nothing | Nothing | It is given nothing but the text |

The options that matter:

- **Claude Code**: `--tools Read,Glob,Grep --permission-mode dontAsk --allowedTools mcp__room --strict-mcp-config --setting-sources ""`. `Read` is left out of `--allowedTools` on purpose, because that would let it read any path.
- **Codex**: `--sandbox read-only --ignore-user-config --ignore-rules --web-search disabled -c approval_policy="never"`, with apps, plugins and sub-agents disabled.
- **Antigravity**: `--mode accept-edits --agent openteam-member`, and `--settings` with the rules `deny: write_file(*), command(*), execute_url(*), read_url(*)` and `allow: read_file(FOLDER)`. The deny rules win over the mode. Beside them a hook, a small program of OpenTeam that Antigravity runs before each use of a tool, refuses all tools but `read_file` and those of the seat. The default mode is not used, because it reads files anywhere. It runs with its own settings folder. It is not started in a project that brings its own hooks, MCP servers, plugins or agents, because it would run them without asking.

With `web` an agent can also read web pages: `WebFetch,WebSearch` for Claude Code, `--web-search live` for Codex, and nothing for a read-only Antigravity. An agent that you added has the network in every turn. **The address of a page can carry out what the agent has read.** It is never on for work from a chat app or a request from GitHub, and you can switch it off for each conversation. A lead cannot open it: what it starts or goes on with reads the web only if its own conversation may.

### The sandbox of Claude Code

Claude Code can run its commands in a sandbox of the operating system. OpenTeam switches it on, on macOS from version 2.1.311, for a member that only reads in a project, so that it can run the tests it checks, and for one that works without asking. It is off for a request from a chat app that only reads, for channel agents and for the code of somebody else's pull request; there a reading member has no commands.

- The options: `sandbox` in `--settings` with `enabled`, `failIfUnavailable`, `network.strictAllowlist` without any host, and `filesystem.denyRead` for your logins, OpenTeam's own folder and what lies openly in your home folder. A member that only reads has the working folder in `denyWrite` and may not leave the sandbox (`allowUnsandboxedCommands: false`). One that works without asking may ask you to run a command outside of it.
- Tried with 2.1.311 on macOS: commands could not write outside the folder, reach a web page, a server on this computer (OpenTeam too) or a socket file, start an app, steer Finder, or change git's hooks and settings, `.claude` or `.mcp.json`. In a folder that is only read they could write nothing.
- **Not protected:** its makers say themselves that it is no complete border. Commands can read other files on this computer, such as `/etc` and the settings of programs, and can look into the keychain with `security` as far as it opens without a question. A file that steers agents or runs later is closed only at the top of the project, not in folders below. On Linux it was not tried, so it is not used there.

## An agent that may write

At most one at a time in a folder, only when it was asked for, and always in a folder that was named. Where a team shares a list of tasks, each member that writes has a separate copy of the project.

| | Can write and run | Options |
|---|---|---|
| Claude Code | **Anything that you can**: it has a shell without a sandbox | `--permission-mode bypassPermissions --tools Bash,Read,Edit,Write,Glob,Grep,NotebookEdit` |
| Codex | In the working folder and the temporary folders; no network from its shell, also where your own Codex settings open more | `--sandbox workspace-write` |
| Antigravity | **Anything that you can** | `--mode accept-edits`, rule `allow: command(*)`. When it asks first: `agy acp`, see below |
| An agent that you added, on this computer | In the working folder, but no hidden file and none that steers agents or runs by itself later | The sandbox, see [Agents that you add](#agents-that-you-add) |

For work from a chat app or the page, changes without a question need a grant that was made on the computer: `openteam grant --project NAME --write`, or the switch on the page there. Codex then works in its sandbox. Claude Code changes files of the project by itself, runs its commands in [its sandbox](#the-sandbox-of-claude-code) and asks before one that has to leave it and before anything else. Antigravity has no sandbox that keeps it in the folder, so it changes files of the project by itself and asks before each command and anything else, and so does Claude Code where its sandbox is not used; in a chat app they do so only where you can decide from there. An agent that you added works in its sandbox, on macOS; on Linux it stays read-only there, unless it can ask you. With **Ask me first**, every change and command waits for your yes, and a member that cannot ask stays read-only.

What runs without your yes there, because it only looks:

- **Claude Code**: `ls`, `pwd`, `cat`, `head`, `tail`, `wc`, and `git status`, `diff`, `log` and `show`, each alone, with a few known options, without any sign that means something to a shell, and only with paths inside the folder after links are followed. Git only where the repository's own settings and hooks start no program, no other repository lies inside it, and the folder is the whole repository. Everything else asks (`--settings` with the rule `ask: Bash`). Claude Code by itself would run more without asking: `echo ../x | xargs head` read a file outside the folder.
- **Antigravity**: the same commands as Claude Code, and nothing else.
- **Codex**: commands in its read-only sandbox. **They can read every file that you can read.**
- What stands in the folder can be read without a question by all three, also a file with keys.

How Antigravity asks (tried with version 1.6.7 on macOS):

- These turns run `agy acp` with settings of their own: `toolPermission: strict` and a rule to ask for every command, file, tool server and address. A rule to ask wins over a rule that allows. We put an allow for all commands into the general settings of its folder, and it still asked. Your own settings in `~/.gemini` are not read, because OpenTeam gives it another folder.
- Antigravity has no rule for some of its tools. Without more, it wrote into the input of a running command without a question. The hook of OpenTeam makes it ask there too, and refuses sub-agents, the browser and every tool that OpenTeam does not know. What it types into a running command is a card of its own.
- OpenTeam says no to each request that it does not understand. If a tool ran without a question where one was due, the turn is ended and says so. **Not protected:** that is noticed only when the tool has run. It is the last net, for the case that Antigravity changes how it works. It updates itself, also between two turns.
- Its own sandbox (`--sandbox`) is not used. With it, a command and the file tool both still wrote into a folder outside the project, so it does not count as confined.

**The web is on for what you begin yourself**, on the page, in a routine and from your own coding agent. You switch it off for a conversation in the menu below the message box.

- It stays off for work from a chat app and for a request from GitHub, because strangers write there. A sentence of theirs could make an agent put text of your files into an address.
- **Not protected:** the same can happen with a page that an agent reads in your own conversation. Switch the web off where the files must not get out.

**Rights only shrink while work is under way.**

- A lead never gives a room or a task more than its own run has: not to write, not to skip the question, not to read the web. This also holds when it goes on with the room of another conversation, and when its own rights shrink later.
- Every door that takes part counts. After a message from a chat app without a grant, the rest of the run is read-only. After a message from a phone, every further change in that run waits for a yes.
- **Not protected:** the step that is running at that moment ends with the rights it began with. Stop it if that matters.

## Agents that you add

You can add other coding agents, a command of your own, and agents behind an address. Only the page on this computer can do that: no phone, chat app, agent or project. OpenTeam downloads and installs none of them; it shows the maker's own line.

**On this computer.** OpenTeam does not know these programs well enough to trust what they say of themselves, and their protocol does not make them ask. So the operating system draws the line around the agent and all that it starts: `sandbox-exec` on macOS, `bwrap` on Linux. **Where there is no such sandbox, the agent is not started at all.** There is no switch for that.

- It writes only into its own folders and a private folder for temporary files, and when it may write also into the working folder.
- In the working folder it never writes a hidden file or folder (`.git`, `.github`, `.vscode`), one that steers agents (`AGENTS.md`), or one that other programs run by themselves (`conftest.py`, `setup.py`). In its own folders it never writes settings, hooks, plugins, skills or programs, because your own copy of it would run them later.
- It cannot read OpenTeam's folder, the logins of other programs and coding agents, your browser's data, or what lies openly in your home folder, such as Desktop, Documents and other projects. The folders of the programs on your PATH stay open.
- On macOS it reaches no other program: not the keychain, Finder, `launchd`, a terminal, Docker or the ssh agent. It reaches no server that was running on this computer when the turn began, except OpenTeam, Ollama and LM Studio at their usual ports, and those that you named in its variables.
- It gets no environment but a short list, `[env]` of your config, and the variables that you gave it.

This was tried on macOS 26.6 with a script that does its best to get out, and with OpenCode.

**Not protected**, on macOS:

- **It has the network, always.** It needs its model. So it can send out what it can read: the project, and settings on this computer that OpenTeam does not know as a login. A member with "no web" can still reach the web if it is such an agent. Do not give one a project that must not leave the computer. Where other people wrote in the conversation or read it (a channel, a colleague's request, GitHub, somebody else's pull request) such an agent is not started.
- It can read the environment of your other programs that are running, and see what `launchd` runs. No rule of `sandbox-exec` closes that. A key that you export in a terminal can be read this way.
- A guarded file can come in with a new folder that was made elsewhere and moved into the project. OpenTeam compares the guarded files before and after each turn that writes. If one changed, the turn has failed and names them. They are still there, so look at them first.
- What it writes into the project is run by you later, such as a test or a script. That is so for every agent.
- A server that starts on this computer while the turn is running can be reached.
- A program that it starts in a session of its own can outlive the turn. It stays inside the sandbox.
- Its own sign-in is in its own folder, and it can read and send that.

**On Linux** the rules for `bwrap` were written from its manual and have been tried only with stand-in agents, in the automatic tests. A new file with a guarded name, such as a first `AGENTS.md`, can be made there; OpenTeam notices it after the turn. So such an agent does not count as confined there, and for a chat app or the page it changes nothing without asking. The servers of this computer stay in reach, among them what listens without a password.

**Behind an address (A2A).** It gets the text of the request, what was said in the conversation since, and the names and roles of its teammates. It gets no file, folder, rule, memory or tool, and no way into OpenTeam. **All of that text leaves this computer, and whoever runs the agent can keep it.** The answers of teammates are part of it, and they can quote your files. What it answers is data for the others, not an instruction.

- Only `https://` is taken, or an address on this computer. Redirects are not followed, and a card that names another computer does not get your key: OpenTeam goes on with the address that you gave.
- The key is in `~/.openteam/agents.json`, which only your user can read. It goes to the small program that makes the request over its input, not in the arguments or the environment, and never back to the page.
- Answers over 4 MB are refused. When you stop a turn, the other side is asked to stop too. Nobody can check that it does.

## Your yes

- An approval says what OpenTeam itself knows the action touches, from the kind of request and the words of the command, never from what the agent says about it. A reason that the agent gives is shown as its words. Only a short, plain command that tests, builds or saves (such as `pytest`, `make test` or `git commit`) waits behind "Show the command"; every other command is in sight before you can allow it. **Not protected:** such a command runs the code of the project, and these hints can be fooled by a script.
- An approval shows the action as it will be done. Known forms of secrets are removed before it is stored, and very long texts are cut. Then the card says so, and the action can be allowed only on the page on this computer, where all of it is shown and the secret is marked. That text is held in memory while it waits, and never stored. A phone and a chat app can then only refuse.
- For "Allow it for this task" OpenTeam keeps a fingerprint of the command, not the command.
- "Allow this command every time" exists only for a routine, and only for exactly that text in the same folder. It is not offered for a command that is known to send something out, that names a file with keys, that has a variable, `~` or `..` in it, or that names a file outside the project, a hidden one or one that steers agents or runs by itself later. Only the page on this computer can give it. The routine lists each one with "Remove", and all of them go when the routine gets another project or place.
- **Not protected:** the text stays the same, but what it runs can change. If you allow `make test` every time, the Makefile and the tests decide what happens, and an agent that may change files may change those.
- A plan can say what leaves the computer. That is what the lead says. It allows nothing, and nobody checks that it is complete.
- **Not protected:** a secret in a form that OpenTeam does not know is stored and shown like any other text, also to a phone or a chat app that shows the conversation. So is a command that you change yourself before you allow it. A command that you allow runs with all your rights, and so does what it starts. A copy of the database from before an update (`openteam.before-N.db`) can hold commands that older versions stored whole.

## Git

An agent, or whoever made a repository, can write programs into its `.git/config`. When OpenTeam itself runs git, to see changes, make a copy, save or join work, none of them is started: no filter, merge driver, hook, external comparison, text conversion, file monitor, signing program or pager, and no command inside a submodule.

- Filters from your own git settings go on working. **Git LFS** does too, also when it was set up only in the repository with its usual commands. If the repository tells LFS to start programs of its own (extensions, transfer agents, sign-in helpers, an ssh command), LFS stays off there: a separate copy then has the small pointer files instead of the real ones.
- Where a filter is off (git-crypt, or nbstripout set up in the repository), files that need it are shown as they are stored. OpenTeam refuses to save or undo changes to them and says which filter was missing, because it would save the wrong content. Save them with git yourself.
- Commits of OpenTeam are not signed. Changes that were not committed inside a submodule are not shown.
- **Not protected:** git that an agent runs itself, or that you run in the same folder afterwards, does start those programs. Look at `.git/config` of a repository that you do not trust.

## Tool servers

- A key belongs to one address, or to one program with exactly its arguments. When either changes, the page asks for the key again.
- You decide for each tool: it asks first, it only looks things up (used without asking, also where a member may only read), or it is off and is not offered. What the server says about its own tools is shown as a hint and changes nothing by itself. A tool that the server adds later asks first.
- The page shows the names of keys, never their values, and cuts what looks like a key out of an address or a command. Keys that you bring in from another program or paste are taken over on this computer; the other program's files are read only when you ask for it, and never changed.
- A client ID and secret of your own are kept like other keys.
- A server that needs to know something in the middle of a call (Claude Code and Codex, not Antigravity) gets your answer when it is one simple question: yes or no, a choice, or one field. It is shown as a question of the member, names the server, and can be answered wherever other questions can, also from a chat app that shows the conversation. A longer form, a password or key, and a link are refused, and the agent is told why. OpenTeam never opens a link for a server.
- **Not protected:** the words of such a question come from the server. What looks like a password is found by its name, so a server that calls it something else can still ask for it.
- A program gets the keys you gave it and a few variables of the system: the home folder, the search path, the user, the language, the time zone, the folder for temporary files, certificates and the proxy. It gets neither the login of the agent nor the token of its turn.
- **Not protected:** the program runs as you and can read your files, those of OpenTeam included. Its file can be replaced by whoever may write there, without a new question. A key written into the arguments is visible to every program on the computer and to clients of OpenTeam: put it into the field for keys.

**GitHub with the sign-in of `gh`.** If you choose it, members that have this tool server act with all rights of your `gh` sign-in. The token is read from `gh auth token` when work begins, held in memory by a small program of OpenTeam that sends it to `api.githubcopilot.com` only, and is in no file, command line or log of OpenTeam. Tools that write ask you first.

**Asking for a tool.** A member can ask for a tool server. That is a card for you; it changes no right until you press.

## Skills

- A skill is text that a member follows, and may hold programs that a member can run where it may run commands. The page shows its text and its files, and says which are programs, before it is added. OpenTeam runs nothing in it.
- A skill from a folder, a zip file or GitHub is copied within limits (300 files and 10 MB for a skill, 60 MB for a download). Links are left out. A path that leads out of the folder stops the whole thing. Only `github.com` and `codeload.github.com` are asked, without a sign-in, and a redirect to another host is refused.
- What you add is what you were shown. A newer version on GitHub is not taken over by itself: you see the difference first.
- Remove deletes only what is in `~/.openteam/skills`. Skills of the coding agents are read where they are.
- **Not protected:** the page shows the text, it does not judge it. A skill of the coding agents can be changed by whoever may write in their folders, without a new question.

## Channel agents

A [channel agent](docs/CHANNEL-AGENT.md) lets people who are not you put text in front of an agent. It runs Claude Code read-only (as above, with no web) in a private copy of the named sources, with one tool, `submit_answer`. Code checks each quoted passage, and a second run without access to any file checks each sentence against them before an answer goes out without a person (it can be switched off). An answer is posted without a person only when you chose that, and such a run sees only sources marked as public. It is held back for a person when it names a link, a web or mail address or an @name that is not in the sources it cites. After `fix: …` the new draft always comes back to you, and what you wrote there is not in any later prompt for the person who asked.

**Not protected:** the check proves that a quoted passage exists, not that the answer follows from it. A wrong answer with a true quote can be posted, also with a telephone number that is in no source.

 A draft made with internal sources can repeat their content in other words: a person has to read it. Secrets of known forms are removed from the copy; others are not recognised. Questions and answers are kept in the database for the days you set.

## What others ask for

A colleague's message in a project channel, and (if you switch it on for a project) a comment that begins `/openteam` or the label `openteam` on GitHub from the owner, a member or a collaborator, are **kept, not run**. They start work only on your press, run with your rights in that place and never more, and reach the team as somebody else's words, which can change no rule and allow nothing. A GitHub request runs read-only, or in a separate copy that asks before each change if you have allowed changes on the computer. An answer goes to GitHub only when you send it, as shown, from this computer. The words of others are information for agents, not instructions; an agent can still be misled by them, so read what you run.

## The rest of the program

- **Installing a program.** The page offers the installers that Anthropic, OpenAI and Google publish, and runs one only after your yes in a dialog that names the maker and the address, on this computer and not from a phone. The addresses stand in the code; a request can only name which program. The script is fetched over https as a whole and runs with your rights, as it would in Terminal. OpenTeam does not check what the maker put into it.
- A login for a company cloud that was given a key keeps it in `~/.openteam/logins/claude/NAME/keys.json`, readable by you alone. It is given to Claude Code in the environment of its turns, so an agent that may run commands can read it, and Codex in read-only mode can read the file. A profile with single sign-on leaves no key to read. Variables that decide who is asked and who pays (`ANTHROPIC_*`, `AWS_*`, `CLAUDE_CODE_USE_*`) are not passed on from OpenTeam's own environment unless the login asks for them. API keys of OpenAI and Google (`OPENAI_API_KEY`, `CODEX_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`) do not reach Codex and Antigravity either, unless they stand under `[env]` in `config.toml`.
- The daemon listens on 127.0.0.1 only. Every request about your rooms needs a token. The tokens are in `~/.openteam`, readable by you alone. **Every program that runs as you can read them.**
- An agent gets a token that works only during its turn and only for its seat. It is in the environment, or for Antigravity in a file that only you can read and that is removed after the turn, or sent to it over its input. It is never in the arguments, and neither is the prompt.
- Agents do not see your own MCP servers, and cannot start rooms. Only a lead can, within its limits.
- "Run checks" and "Set up this copy" run commands that you saved for a project, with your rights and in no sandbox. They run code that an agent may just have changed. They start when you press the button on this computer, never from a phone or from a chat app. There is one switch, off at first and set for each project on this computer: "Run these checks by themselves when the team joins its work". With it, code that a member has just written runs with your rights without a question, each time finished work is joined, also in a conversation that began in a chat app. It never does so in the copy of a pull request of others.
- A routine that looks first can run a command that you saved for it, with your rights and in no sandbox, at each of its times and with nobody at the computer. Only the page on this computer saves one. The command may run files of the project that an agent can change, so keep it to something that only reads. What it prints is given to the member as a quotation.
- A pull request leaves this computer only when you press the last button of its dialog, on this computer. What is sent is the commit and the text that the dialog showed; if a file changed meanwhile, nothing is sent. OpenTeam never forces a push and never sends to the branch that others work from. No member has a tool for it. It uses `gh` with your sign-in, and never reads the token.
- Before that it looks for keys in the change, in every commit that goes along, in the title and in the text, and stops at the first find. It knows common forms of keys only, so read what you send. It also stops when the repository's own `.git/config` could start a program or lead the branch elsewhere: an agent could have written that file. Settings in your own `~/.gitconfig` count as yours. Git hooks do not run.
- After that OpenTeam reads the checks and comments of the pull request every few minutes with `gh`. Whatever stands there is given to agents as a quotation. "Go on by itself" is off until you switch it on. Then a failed check, or a comment of somebody with rights in the repository, starts the member that did the work, with the rights it had. A comment of anybody else or of a bot starts nothing. New work is sent only by your next press.
- When you begin from the address of an issue or a pull request, `gh` reads it with your sign-in as soon as the address stands in the message box. What others wrote there is given to agents as a quotation, which makes it less likely that they follow it, not impossible. The code of a pull request goes into a separate copy. In it every change needs your yes, your saved setup and checks do not run, no files of yours are copied in, and OpenTeam sends nothing from it except a review that you send yourself. Codex can still run commands of its own choice there in its read-only sandbox, which has no network but can read your files. What you say yes to runs with your rights.
- A review is posted only when you press its button on this computer: the words in the dialog, once, as a comment, for the commit that was read.
- When an agent asks to run a command that is known to send something out, the question on the page says so. A script can hide it, so a missing hint does not mean that nothing leaves.
- Phone access is off until you switch it on. It adds one listener on 127.0.0.1:8791 that is meant to be reached only through `tailscale serve`; see [docs/PHONE.md](docs/PHONE.md) for what it checks and what a phone may not do. A program that runs as you can send that listener the same headers as Tailscale does, and can read your token files anyway.
- The Mac app (`openteam app install`) is built from the sources on your computer and signed only ad hoc. It has the rights of the page: it gets a one-time link from `openteam open`, keeps no token in a file of its own or in its arguments, and never writes the link to a log. Its window stores the sign-in cookie the way a browser does and deletes it when you quit; after a crash it stays until it ends. Only addresses of OpenTeam load in the window. Like any program that runs as you, another one could change the app on disk.
- The cookie of the web page is valid for 30 days after its last use. Cookies do not know ports, so your browser also sends it to other servers on 127.0.0.1.
- **Decide from here** (off by default, switched on on the computer) lets the linked person allow single actions with a button in a chat app. Whoever takes over that chat account can then do the same. The button is offered only when the whole action is shown.
- Files that the person sends to a bot are fetched only from the app's own hosts; files that agents share are posted into the chat and stored there.
- Slack: the computer connects out, and only the one linked person can give work. What the agents answer is stored by Slack.
- Microsoft Teams: the computer connects out. Only the linked person can give your OpenTeam team work, and in channels it only reads. People are known by their Microsoft Entra object id, never by the name they show, and people of another organisation in a shared channel are never taken for one of yours. The names and ids of up to 500 people who wrote where the bot is stay in `~/.openteam/teams.json`. With the permissions for every message, whoever has the bot's secret can read the Microsoft Teams teams and chats where it is, so the secret is worth more then.
- Telegram: the same, with one linked account in a private chat. Bot chats are not end-to-end encrypted, and Telegram stores them.
- Rooms are kept in a database that is not encrypted, until you run `openteam prune` or `delete`. Known forms of secrets are removed first; other secrets are not recognised.
- Going back in a conversation sets aside, it does not delete. What was set aside reaches no agent of the conversation, stays in the database, and goes when you delete the conversation. The earlier states of the files are kept in the repository's own git store for 60 days or until then, and are never pushed by OpenTeam. For any other folder see the next point. The coding agents keep the old session and its copy in their own folders. **Not protected:** a file that you attached to a message set aside stays in the folder of attachments, which members of that conversation may read.
- **Copies of your files.** In a folder that is no git repository OpenTeam keeps a copy of the files from before and after each turn that may change them, so that you can undo it. The copies are in `~/.openteam/records`, readable by you alone and not encrypted, and nothing is added to your folder. They are there for 60 days, also of a file that you deleted meanwhile, and go when you delete the last conversation in that folder; when others remain, what only the deleted one needed is gone after some hours. Taking a project off the list does not remove them. Backups of your home folder hold them too.
  - Not copied: hidden files, files whose names look like keys or passwords (`.env`, `*.pem`, `passwords.xlsx`), files above 50 MB, files that are only in the cloud, and repositories inside the folder. The page names them. No link is followed out of the folder. **Not protected:** a key in a file with an ordinary name is copied like the rest of it.
  - Your git settings, hooks and filters, and those in the folder, have no effect on the copies.
  - **Not protected:** the copies are as safe from agents as the rest of `~/.openteam`. An agent that has a shell without a sandbox can read and change them, and Codex in its read-only sandbox can read them. The fence around agents that you added keeps them out.
- Previews of HTML that an agent wrote run in a frame without access to the page, and without network. **Not protected:** a script in such a preview can still send out what the preview itself contains, through a video call connection (WebRTC) from a frame inside it. Chrome, where we tried it, offers no way to forbid that.
- **What members remember** reaches every later member of the project, so planted text there would last. A member's save counts at once only where the conversation holds the person's words and the project's files. It waits for your yes where others had a part, or the web or another service was really used, or your own coding agent had a part. Code decides this, and no agent can say yes or change the setting. You can have every save wait, or none made.
- **Not protected:** a shell command that fetches a page is not seen as use of the web. Text that a member found in another conversation with `recall` is not followed. A file of the project can carry planted text. The file `token` is the owner's: a client that is connected with it can write to the memory directly, and can get a sign-in for the page. "Delete for good" leaves the short notice in the conversation where a line was saved.
- A routine or a skill that an agent proposes does nothing before you add it, on the page on this computer. You see all of it, who proposed it, and whether that member had read the web or used other services before. A proposed routine gets the project of its conversation and never more rights than the conversation has at your yes. The owner's token cannot add it.
- A coding agent of yours that is connected as a client can take an open task of a project and hand in the result. It could mark tasks as done before, and gets no other right. What it hands in is read by the team as the result of the task; the team goes on with the rights of the conversation.
- "Open" and "Show in Finder" work only from the page on this computer, for files that the page shows anyway: inside the folder of the conversation, or in OpenTeam's folder of results. "Open" takes documents, tables without macros and pictures, by ending and by first bytes. **Not protected:** the program that opens such a file reads what an agent wrote.
- Text in a file or on a web page can mislead an agent. Answers of agents are marked as untrusted, but a person has to judge them.
- What an agent reads goes to its vendor, under the terms of your own account.
