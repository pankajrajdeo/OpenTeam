# Security

## What OpenTeam protects

- **Agents only read by default.** They change files only when you asked for it, one at a time in a folder, and only in a folder that was named.
- **From a chat app or the page, changing files needs your yes** for each change, or a grant made on the computer. No message can give one.
- **Your sign-ins stay yours.** OpenTeam starts the makers' own unchanged programs, signed in by you, and never reads, stores or passes on the sign-in of your Claude, ChatGPT or Google plan. If a sign-in page shows a code, you give it to the program itself, in a Terminal window. Keys you give it for a company cloud or an added agent, and sign-ins to tool servers, are kept (see [Keys](#keys-network-and-storage)).
- **The page is served to this computer only** (127.0.0.1), and every request about your conversations needs a token.

## What it does not protect against

- **Read only is not equally strict.** Codex's shell can read every file that you can read.
- **A command that you allow runs with your rights**, and so does what it starts.
- **Text in a file or on a web page can mislead an agent.** Answers of agents are marked as untrusted, but judge them yourself. Text from GitHub, chat colleagues and skill sources is cleaned of hidden characters, its calls (`$name`, `@file`, `/command`) are broken, and phrases aimed at the agent are named to you and to it. That lowers the risk; it does not remove it.
- **A web address can carry out what an agent has read.** See [The web](#the-web).
- **Programs that run as you** can read the tokens in `~/.openteam`.
- **Secrets are recognised only in known forms**, and as exact values only where OpenTeam holds them (logins, tool servers, `[env]`). Others are stored and shown like any text.
- **What an agent reads goes to its vendor**, under the terms of your own account.

## Report a problem

Report in private: [open a security advisory](https://github.com/pankajrajdeo/OpenTeam/security/advisories/new). Say which version you use, what you did and what could happen. Please do not open a public issue before there is a fix. Only the latest version gets fixes.

These count above all: a read-only agent that writes, runs a command or reads outside its folder in a way that this page does not name; a message from a chat app or the web page that gets write access without a grant; a token or a prompt that others can read; a page or a program without a token that reaches OpenTeam.

## What each agent can read, write and run

The options are set in [`agents/adapters/`](src/openteam/agents/adapters/) and the tests check them on every turn, also when a session is resumed. A turn is one go of one agent: it starts, works and answers.

### Read only (the default)

| Agent | Can read | Can write | Can run | Options and enforcement |
|---|---|---|---|---|
| Claude Code | The working folder | Nothing | On macOS, in a project: commands that change nothing, without network. Else nothing | `--tools Read,Glob,Grep` (plus `Bash` with the sandbox) `--permission-mode dontAsk --allowedTools mcp__room --strict-mcp-config --setting-sources ""`. `Read` is left out of `--allowedTools`, which would let it read any path. See [the sandbox](#the-sandbox-of-claude-code) |
| Codex | **Every file that you can read** | Nothing | Commands without write access or network | `--sandbox read-only --ignore-user-config --ignore-rules --web-search disabled -c approval_policy="never"`, apps, plugins and sub-agents off. The operating system's sandbox |
| Antigravity | The working folder. It cannot list or search | Nothing | Nothing | `--mode accept-edits --agent openteam-member`, `--settings` with `deny: write_file(*), command(*), execute_url(*), read_url(*)` and `allow: read_file(FOLDER)` |
| Added agent, on this computer | The project, and programs and settings on this computer. Not your other documents or other programs' logins | Its own folders and a temporary one | **Commands, with network** | The operating system's sandbox, see [Agents that you add](#agents-that-you-add) |
| Added agent, by address | **Nothing here.** What is written to it leaves this computer | Nothing | Nothing | It gets only text |

For Antigravity the deny rules win over the mode, and a hook of OpenTeam refuses every tool but `read_file` and the member's own tools. The default mode is not used, because it reads files anywhere. Antigravity runs with its own settings folder. It is not started in a project that brings its own hooks, MCP servers, plugins or agents, because it would run them without asking.

### An agent that may write

Where a team shares a list of tasks, each member that writes has a separate copy of the project.

| Agent | Can write and run | Options |
|---|---|---|
| Claude Code, started with `write` by an agent on this computer | **Anything that you can**: a shell without a sandbox | `--permission-mode bypassPermissions --tools Bash,Read,Edit,Write,Glob,Grep,NotebookEdit` |
| Codex | The working folder and temporary folders; no network from its shell, also where your own Codex settings open more | `--sandbox workspace-write` |
| Antigravity, started with `write` by an agent on this computer | **Anything that you can** | `--mode accept-edits`, `allow: command(*)` |
| Added agent, on this computer | The working folder, but no hidden file and none that steers agents or runs by itself later | [The sandbox](#agents-that-you-add) |

**From a chat app or the page**, changes without a question need a grant made on the computer: the switch on the page, or `openteam grant --project NAME --write --door web` (`slack`, `teams` or `telegram` for a chat app; without `--door` it is for Slack).

- Codex works in its sandbox.
- Claude Code changes the project's files by itself, runs commands in [its sandbox](#the-sandbox-of-claude-code), and asks before one that has to leave it and before anything else.
- Antigravity has no sandbox that keeps it in the folder. It changes the project's files by itself and asks before each command and anything else. So does Claude Code where its sandbox is not used. From a chat app they do this only where you can decide from there.
- An added agent works in its sandbox on macOS. On Linux it stays read-only unless it can ask you.
- With **Ask before changes**, every change and command waits for your yes, and a member that cannot ask stays read-only. Claude Code then runs with `--permission-mode default --permission-prompt-tool stdio`, Codex as `codex app-server` with a read-only sandbox, Antigravity as below.

### What runs without a yes

When members ask before changes, only commands that look run without asking:

- **Claude Code**: `ls`, `pwd`, `cat`, `head`, `tail`, `wc`, and `git status`, `diff`, `log` and `show`, each alone, with a few known options, without any sign that means something to a shell, and only with paths inside the folder after links are followed. Git only where the repository's settings and hooks start no program, no other repository lies inside it, and the folder is the whole repository. Everything else asks (`--settings` with `ask: Bash`). By itself Claude Code would run more: `echo ../x | xargs head` read a file outside the folder.
- **Antigravity**: the same commands, and nothing else.
- **Codex**: commands in its read-only sandbox. **They can read every file that you can read.**
- All three can read without a question what stands in the folder, also a file with keys.

**How Antigravity asks** (tried with 1.6.7 on macOS):

- These turns run `agy acp` with `toolPermission: strict` and a rule to ask for every command, file, tool server and address. A rule to ask wins over a rule that allows. Your settings in `~/.gemini` are not read, because OpenTeam gives it another folder.
- Antigravity has no rule for some tools, and without more it typed into a running command unasked. OpenTeam's hook makes it ask there too, and refuses sub-agents, the browser and every tool that it does not know.
- OpenTeam says no to each request that it does not understand. If a tool ran without a question where one was due, the turn is ended and says so. **Not protected:** this is noticed only after the tool has run, and Antigravity updates itself, also between two turns.
- Its own `--sandbox` is not used: with it, commands and the file tool still wrote outside the project.

### Asking less

A new conversation in a project begins with "Ask before changes" until you choose otherwise. "Read only" and "Work without asking" stay chosen for the next one, and the second works only while its grant lasts. The two ways here ask less, and are chosen again for each conversation. You choose them only on the page of the computer that OpenTeam runs on, after a note that says what they let through. A phone, a chat app, an agent, a script and the owner's token of a coding agent that is connected as a client are refused (`POST /api/conversations/ID/access`). Nobody else can change them: an agent has no tool that changes rights.

They count only while the whole work is yours, typed on the page. After a message from a phone or a chat app, a colleague's text, or in the code of somebody else's pull request, the rest of that run asks about everything again and says so. A routine and work that a lead hands to a team never get more than the conversation had.

| Way | Claude Code | Codex | Antigravity |
|---|---|---|---|
| **Auto-accept edits** | Changes of files in the folder go through, except hidden files, those that steer agents or run later, and anything outside the folder. Every command asks (OpenTeam's sandbox is not used) | `apply_patch` inside the folder goes through. A command that needs more than its read-only sandbox asks | The same as Claude Code |
| **Auto** | Only where its sandbox holds (macOS, 2.1.311 or newer). Its own classifier decides what runs. Commands run in the sandbox and cannot leave it: no write outside the folder, no network. A hook refuses its file tools for any file outside the folder, and every dangerous command | Its workspace-write sandbox, asking for nothing: a command the sandbox does not allow is not done. No reviewer is used, so nothing can be approved past the sandbox | Not offered: its own auto mode reads outside the folder unasked |

**In Auto nothing outside the project can be changed**, by the sandbox of the operating system and, for Claude Code's file tools, the hook; where a program cannot be held like that, Auto is not offered for it and it asks about everything (so with every added agent). Temporary folders stay writable in Codex's sandbox. Tried with the real programs on 31 December 2026: a command that deleted a folder outside the project failed in both with "Operation not permitted", and Claude Code's hook refused both the `rm` and a file written there.

- **Dangerous commands ask in every mode**, never "for this task" and never "always": deleting everything below a place outside the project or all of the project, a forced push, `sudo`, wiping a disk, a program fetched and run at once. Where OpenTeam asks, the card says why. Where Claude Code decides (Work without asking, Auto), a hook refuses them; Antigravity (Work without asking) has a list of refused starts. **Not protected:** that list does not know every spelling, and in Work without asking a command that the hook does not know still runs with your rights.
- **Not protected in Auto:** what runs inside the project is the project's own business: a script in it can delete the project. Claude Code's sandbox has no network, so commands that need it are not done. The step that runs when you change the way ends with the rights it began with.

### The sandbox of Claude Code

Claude Code can run commands in a sandbox of the operating system. OpenTeam switches it on, on macOS from version 2.1.311, for a member that only reads in a project (so that it can run tests it checks) and for one that works without asking. It is off for a read-only request from a chat app, for channel agents and for the code of somebody else's pull request; there a reading member has no commands.

- The options: `sandbox` in `--settings` with `enabled`, `failIfUnavailable`, `network.strictAllowlist` without any host, and `filesystem.denyRead` for your logins, OpenTeam's folder and what lies openly in your home folder. A reading member has the working folder in `denyWrite` and may not leave the sandbox (`allowUnsandboxedCommands: false`). One that works without asking may ask you to run a command outside it.
- Tried with 2.1.311 on macOS: commands could not write outside the folder, reach a web page, a server on this computer (OpenTeam too) or a socket file, start an app, steer Finder, or change git's hooks and settings, `.claude` or `.mcp.json`. In a read-only folder they could write nothing.
- **Not protected:** its makers say it is no complete border. Commands can read other files, such as `/etc` and the settings of programs, and can look into the keychain with `security` as far as it opens without a question. Files that steer agents or run later are closed only at the top of the project, not in folders below. On Linux it was not tried, so it is not used there.

### The web

With `web`, an agent can read web pages: `WebFetch,WebSearch` for Claude Code (only `WebFetch` on Bedrock), `--web-search live` for Codex, nothing for a read-only Antigravity. An added agent has the network in every turn. **The address of a page can carry out what the agent has read.**

- The web is on for what you begin yourself: on the page, in a routine and from your own coding agent. Switch it off for a conversation in the menu below the message box.
- It is off for work from a chat app and for a request from GitHub, because strangers write there. A lead cannot open it: what it starts or continues reads the web only if its own conversation may.
- **Not protected:** a page that an agent reads in your own conversation can also mislead it. Switch the web off where files must not get out.

### Rights only shrink while work is under way

A lead never gives a conversation or task that it starts more than its own work has: not to write, not to skip the question, not to read the web. Every door that takes part counts: after a message from a chat app without a grant the rest of that work is read-only, and after a message from a phone every further change waits for a yes. **Not protected:** the step running at that moment ends with the rights it began with. Stop it if that matters.

## Agents that you add

You can add other coding agents, a command of your own, and agents behind an address, only on the page on this computer. OpenTeam downloads and installs none of them.

### On this computer

OpenTeam does not know these programs well enough to trust what they say of themselves, and their protocol does not make them ask. So the operating system draws the line around the agent and all it starts: `sandbox-exec` on macOS, `bwrap` on Linux. **Without such a sandbox the agent is not started.**

- It writes only into its own folders, a private temporary folder, and, when it may write, the working folder.
- In the working folder it never writes a hidden file or folder (`.git`, `.github`, `.vscode`), one that steers agents (`AGENTS.md`), or one that other programs run by themselves (`conftest.py`, `setup.py`). In its own folders it never writes settings, hooks, plugins, skills or programs.
- It cannot read OpenTeam's folder, the logins of other programs and coding agents, browser data, or what lies openly in your home folder (Desktop, Documents, other projects). Folders of programs on your PATH stay open.
- On macOS it reaches no other program (keychain, Finder, `launchd`, a terminal, Docker, the ssh agent), and no server that was running when the turn began, except OpenTeam, Ollama and LM Studio at their usual ports, and those named in its variables.
- Its environment is a short list, `[env]` of your config, and the variables you gave it.

Tried on macOS 26.6 with a script that does its best to get out, and with OpenCode.

**Not protected, on macOS:**

- **It always has the network**, so it can send out what it can read: the project, and settings that OpenTeam does not know as a login. "No web" does not stop such an agent. Do not give it a project that must not leave the computer. Where other people wrote in or read the conversation (a channel, a colleague's request, GitHub, somebody else's pull request), it is not started.
- It can read the environment of your other running programs, such as a key exported in a terminal, and see what `launchd` runs.
- A guarded file can arrive inside a new folder made elsewhere and moved into the project. OpenTeam compares guarded files before and after each writing turn; if one changed, the turn fails and names it. The file is still there, so look first.
- What it writes into the project, such as a test or script, is run by you later. That is so for every agent.
- A server that starts during the turn can be reached.
- A program that it starts in a session of its own can outlive the turn. It stays inside the sandbox.
- It can read and send its own sign-in.

**On Linux** the `bwrap` rules were written from its manual and tried only with stand-in agents. A new guarded file, such as a first `AGENTS.md`, can be made there; OpenTeam notices it after the turn. So such an agent does not count as confined: for a chat app or the page it changes nothing without asking. Servers on this computer stay in reach, also those without a password.

### Behind an address (A2A)

It gets the text of the request, what was said in the conversation since, and the names and roles of teammates. It gets no file, folder, rule, memory or tool. **All of that text leaves this computer, and whoever runs the agent can keep it**, including teammates' answers that quote your files. Its answer is data for the others, not an instruction.

- Only `https://` or an address on this computer. Redirects are not followed, and a card naming another computer does not get your key.
- The key is in `~/.openteam/agents.json`, readable only by your user. It goes to the program that makes the request over its input, never in arguments or environment, and never back to the page.
- Answers over 4 MB are refused. Stopping a turn asks the other side to stop; nobody can check that it does.

## Your yes

- An approval shows what OpenTeam itself knows the action touches, never what the agent says about it; an agent's reason is shown as its words. Only a short, plain command that tests, builds or saves (`pytest`, `make test`, `git commit`) waits behind "Show the command". **Not protected:** such a command runs the project's code, and these hints can be fooled by a script.
- Known forms of secrets are removed before an approval is stored, and very long texts are cut. Then the card says so, and the action can be allowed only on the page on this computer, where all of it is shown and the secret marked. That text is held in memory, never stored. A phone and a chat app can then only refuse.
- "Allow it for this task" keeps a fingerprint of the command, not the command.
- "Always allow" (for the rest of a conversation, or in a project) exists only on the page of this computer, only for a plain command of an everyday program (`git commit`, `pytest`, `npm run test` and the like, [`acts.AMONG`](src/openteam/system/acts.py)) as its first words, or for one tool of a tool server, and only while the whole work is yours. It is not offered for a command that sends something out, names a file with keys, is dangerous, has a second command, a redirection, a variable, `~` or `..`, or names a guarded file. They are listed in the project's settings with "Take back". **Not protected:** `git commit` runs the repository's hooks, and what `pytest` runs is up to the project.
- A `git push` that would start a program of the repository (a `pre-push` or `reference-transaction` hook, a `hook.NAME.command`) asks every time and names the branch and the hooks. OpenTeam's own push of a pull request starts none (`core.hooksPath=/dev/null`).
- "Allow this command every time" exists only for a routine, only for exactly that text in the same folder, and only from the page on this computer. It is not offered for a command known to send something out, that names a file with keys, that has a variable, `~` or `..`, or that names a file outside the project, a hidden one, or one that steers agents or runs later. The routine lists each with "Remove", and all go when the routine gets another project or place. **Not protected:** what the text runs can change: if you allow `make test`, the Makefile and tests decide what happens, and an agent may change those.
- A plan can say what leaves the computer. That is the lead's word: it allows nothing, and nobody checks that it is complete.
- A question on a command that is known to send something out says so. A script can hide it, so no hint does not mean nothing leaves.
- **Not protected:** a secret in an unknown form is stored and shown, also to a phone or chat app that shows the conversation; so is a command you change before allowing it. A database copy from before an update (`openteam.before-N.db`) can hold commands stored whole.
- **Say yes from a chat app** (off by default, switched on on the computer) lets the linked person allow single actions with a button, offered only when the whole action is shown. Whoever takes over that chat account can do the same.

## Git

An agent, or whoever made a repository, can write programs into its `.git/config`. When OpenTeam itself runs git, none of them is started: no filter, merge driver, hook, external comparison, text conversion, file monitor, signing program, pager or submodule command.

- Filters from your own git settings keep working, and so does Git LFS, also when set up only in the repository with its usual commands. If the repository tells LFS to start programs of its own, LFS stays off there, and a separate copy has the small pointer files.
- Where a filter is off (git-crypt, or nbstripout set up in the repository), files that need it are shown as stored, and OpenTeam refuses to save or undo changes to them. Save those with git yourself.
- OpenTeam's commits are not signed. Uncommitted changes inside a submodule are not shown.
- **Not protected:** git that an agent runs itself, or that you run in the folder afterwards, does start those programs. Look at the `.git/config` of a repository you do not trust.

## Tool servers

- A key belongs to one address, or one program with exactly its arguments. When either changes, the page asks again.
- You decide for each tool: ask first, only looks things up (used without asking, also by a reading member), or off. What the server says about its tools changes nothing. A tool added later asks first.
- The page shows the names of keys, never their values, and cuts what looks like a key out of an address or command. Keys taken over from another program are read only when you ask, and that program's files are never changed.
- A server that needs to know one simple thing during a call (yes or no, a choice, one field; Claude Code and Codex, not Antigravity) asks as a question of the member. Longer forms, passwords, keys and links are refused. **Not protected:** the words come from the server, and a password is recognised by its name, so a server that calls it something else can still ask for it.
- Started by launchd or systemd, OpenTeam asks your login shell once what it sets (8 seconds at most, kept for a minute), so that programs find your `PATH`, proxies and SSH agent as in a Terminal. Every program that OpenTeam starts is spared the variables of OpenTeam's own start: `npm_*`, `ELECTRON_*`, `NODE_OPTIONS`, anything ending in `REFRESH_TOKEN`, and `OPENTEAM_*`; only `[env]` of `config.toml` gives them back.
- A program gets the keys you gave it and a few system variables (home folder, search path, user, language, time zone, temporary folder, certificates, proxy), neither the agent's login nor its turn's token.
- **Not protected:** it runs as you and can read your files, OpenTeam's included. Whoever may write its file can replace it without a new question. A key in the arguments is visible to every program on the computer and to clients of OpenTeam: use the key field.
- **GitHub with the sign-in of `gh`:** members with that server act with all rights of your sign-in. The token is read with `gh auth token`, held in memory by a small program that sends it only to `api.githubcopilot.com`, and is in no file, command line or log of OpenTeam. Tools that write ask first.
- A member can ask for a tool server. That is a card for you and changes nothing until you press.

## Skills

- A skill is text a member follows, and may hold programs that a member can run where it may run commands. The page shows its text and files before it is added. OpenTeam runs nothing in it.
- A skill from a folder, zip file or GitHub is copied within limits (300 files and 10 MB; 60 MB for a download). Links are left out, a path leading out of the folder stops everything, and only `github.com` and `codeload.github.com` are asked, without a sign-in or redirects to other hosts.
- A newer GitHub version is not taken over by itself: you see the difference first. Remove deletes only what is in `~/.openteam/skills`.
- **Not protected:** the page does not judge the text. A coding agent's own skills can be changed by whoever may write their folders, without a new question.

## Memory, routines and your own agent

- **Memory** reaches every later member of the project, so planted text would last. A member's save counts at once only where the conversation holds your words and the project's files. It waits for your yes where others had a part, the web or another service was used, or your own coding agent had a part. Code decides this; no agent can say yes or change the setting. You can have every save wait, or none made. **Not protected:** a shell command that fetches a page is not seen as web use; text found in another conversation with `recall` is not followed; a project file can carry planted text. The file `token` is the owner's: a client connected with it can write to memory directly and get a sign-in for the page. "Delete for good" leaves a short notice in the conversation.
- **A routine or skill that an agent proposes** does nothing before you add it on the page on this computer. You see all of it, who proposed it, and whether that member had read the web or used other services. A proposed routine never gets more rights than the conversation has at your yes, and the owner's token cannot add it.
- **Your own coding agent**, connected as a client, can take an open task and hand in the result. It gets no other right.

## Channel agents

A [channel agent](docs/channel-agents.md) lets people who are not you put text in front of an agent. It runs Claude Code read-only (as above, with no web) in a private copy of the named sources, with one tool, `submit_answer`. Code checks each quoted passage, and a second pass without file access checks each sentence against them before an answer goes out without a person (you can switch this off). Answering without a person happens only if you chose it, and then sees only sources marked public. An answer is held back when it names a link, a web or mail address or an @name that is not in its cited sources. After `fix: …` the new draft always comes back to you, and your words are not in any later prompt for the asker.

**Not protected:** the check proves that a quoted passage exists, not that the answer follows from it. A wrong answer with a true quote can be posted, even with a telephone number that is in no source. A draft made with internal sources can repeat them in other words: read it. Secrets of unknown forms are not removed from the copy. Questions and answers are kept in the database for the days you set.

## Other people's messages

A colleague's message in a project channel, and (if you switch it on for a project) a GitHub comment beginning `/openteam` or the label `openteam` from the owner, a member or a collaborator, are **kept, not run**. They start work only on your press, with your rights in that place and never more, and reach the team as somebody else's words, which can change no rule and allow nothing. A GitHub request runs read-only, or in a separate copy that asks before each change if you allowed changes on the computer. An answer goes to GitHub only when you send it, as shown. Agents can still be misled by such words.

## Commands that run with your rights

- **Installing a program:** the page offers the programs of Anthropic, OpenAI and Google and installs one only after your yes, on this computer, never from a phone. It runs no script: it downloads the program from an address of the maker's that stands in the code (nothing from another address, also after a redirect), compares its SHA-256 (Antigravity: SHA-512) with the one the maker published, and on a Mac asks `codesign` whether the maker signed it (by the Team ID). A file that fails is deleted and nothing is installed. Then the program's own setup runs with your rights. **Not protected:** the checksum comes from the maker's own server, so whoever controls it controls both. On Linux there is no signature check. `install.sh`, which sets OpenTeam up, still runs the makers' own install lines.
- **"Run checks" and "Set up this copy"** run commands you saved for a project, in no sandbox, possibly on code an agent just changed, only when you press the button on this computer. One switch per project, off at first ("Run these checks by themselves when the team joins its work"), runs a member's new code with your rights without a question, also in a conversation begun from a chat app. It never does so in a copy of somebody else's pull request.
- **The terminal** in the page is your login shell, with your rights and in no sandbox, like a Terminal window. It opens only from the page on this computer: a phone, a chat app, the command line's token and every agent are refused, and no agent has a tool for it. It starts only in a project's folder or one of its copies, behind the page's sign-in and its checks of `Host` and `Origin`. Its output comes over a stream that the page opens with a key of its own (a reload keeps it, another tab makes another). A request from another site, and so from the sandboxed preview frame, which has no origin of its own, is refused by its `Origin` and `Sec-Fetch-Site`, and the frame knows neither that key nor a terminal's id. The shell gets a short environment (home, user, shell, path, language, the ssh agent), not the daemon's. Closing a terminal, archiving or deleting its conversation, stopping OpenTeam, or a page that does not come back within about 25 seconds stops the shell and every process that descends from it. Saved commands are yours, typed on this computer, and run as if typed. **Not protected:** a program that leaves the shell's process tree (a new session whose parent has ended) keeps running, as after any terminal. What you select and add to a message goes to the agents like anything you write.
- **A routine that looks first** runs a command you saved for it (only the page on this computer can), in no sandbox, with nobody at the computer. It may run project files an agent can change, so keep it to something that only reads. Its output is given to the member as a quotation.

## Pull requests and GitHub

- A pull request leaves this computer only when you press the last button of its dialog, here. What is sent is the commit and text the dialog showed; if a file changed meanwhile, nothing is sent. OpenTeam never force-pushes, never sends to the branch others work from, and gives no member a tool for it. It uses `gh` with your sign-in and never reads the token.
- It first looks for keys in the change, every commit, the title and the text, and stops at the first. It knows common forms only, so read what you send. It also stops when the repository's `.git/config` could start a program or lead the branch elsewhere. Settings in your `~/.gitconfig` count as yours. Git hooks do not run.
- Afterwards it reads the pull request's checks and comments every few minutes; they reach agents as quotations. "Go on by itself" is off until you switch it on. Then a failed check, or a comment by somebody with rights in the repository, starts the member that did the work, with its rights. Other comments and bots start nothing. New work is sent only when you press.
- When you begin from the address of an issue or pull request, `gh` reads it as soon as the address is in the message box. A pull request opens in a separate copy: every change needs your yes, your saved setup and checks do not run, none of your files are copied in, and only a review that you send goes out. Codex can still run commands of its choice there in its read-only sandbox, which has no network but can read your files. What you allow runs with your rights.
- A review is posted only when you press its button on this computer, once, for the commit that was read.

## Keys, network and storage

- **Saved keys and tokens** (company cloud keys, keys of tool servers and added agents, the tokens of chat apps) go into the Keychain of the Mac, or the Secret Service on Linux (`secret-tool`), and the files in `~/.openteam` hold only a pointer, `openteam-key://NAME`. The value goes to the keychain through the input of `security -i` or `secret-tool`, never in an argument. Where there is no keychain, it stays in the file as before, and Settings > Accounts says so. **Not protected:** a program that runs as you can ask the keychain for them with the same command, and Claude Code's commands in its sandbox can too (see above); the keychain keeps the keys out of files, backups and a copy of the folder. A key can also be a reference, `op://vault/item/field` (1Password) or `aws-sm://SECRET_ID?region=…&field=…` (AWS Secrets Manager): it is read when a program starts, with `op` or `aws` and your own sign-in, and is not stored.
- **Company cloud keys** are in `~/.openteam/logins/claude/NAME/keys.json` where there is no keychain, readable only by you. Claude Code gets them in the environment of its turns, so an agent that may run commands can read them, and read-only Codex can read the file. A single sign-on profile leaves no key. `ANTHROPIC_*`, `AWS_*`, `CLAUDE_CODE_USE_*` and the API keys `OPENAI_API_KEY`, `CODEX_API_KEY`, `GEMINI_API_KEY` and `GOOGLE_API_KEY` are not passed on from OpenTeam's environment, unless the login or `[env]` in `config.toml` asks.
- **Tokens** of agents and the page are in `~/.openteam`. **Every program that runs as you can read them.** An agent's token works only during its turn and for its member. It is in the environment, sent over input, or (Antigravity) in a private file removed after the turn; never in arguments, and neither is the prompt. Agents do not see your own MCP servers and cannot start conversations; only a lead can, within its limits.
- **The page's cookie** lasts 30 days after its last use. Cookies do not know ports, so your browser also sends it to other servers on 127.0.0.1.
- **The Mac app** is built from source on your computer and signed ad hoc. It has the rights of the page, gets a one-time link from `openteam open`, keeps no token of its own and never logs the link. Its window keeps the sign-in cookie until you quit (after a crash, until it ends). Only OpenTeam's addresses load in it. Another program running as you could change the app.
- **Phone access** is off until you switch it on. It adds a listener on 127.0.0.1:8791 meant to be reached only through `tailscale serve`; see [docs/phone.md](docs/phone.md). A program running as you can imitate Tailscale there, and can read your token files anyway.
- **Chat apps** connect out from your computer, and only the linked person can give work. Replies are stored by Slack, Microsoft or Telegram, and files agents share are posted and stored there; files you send are fetched only from the app's own hosts. In Microsoft Teams channels your team only reads; people are known by Entra object id, never by name, and people of another organisation are never taken for yours. Names and ids of up to 500 people are kept in `~/.openteam/teams.json`. With permission for every message, whoever has the bot's secret can read the teams and chats where it is. Telegram bot chats are not end-to-end encrypted.
- **Earlier sessions** of Claude Code, Codex and Antigravity are read only after you choose which programs to show, only on this computer and only from the page there (never from a phone), from their own folders and the login folders you gave OpenTeam. Nothing in them is written, moved or sent. Titles and up to 24,000 characters of each, with hidden characters and known forms of secrets removed, are kept in `~/.openteam/earlier.db` (readable only by you, not encrypted) to search them; unticking a program removes its part. A session you bring in is copied into the conversation the same way, and its program goes on in the same session with your own login. Antigravity runs in a folder of OpenTeam's own, so its session is copied there first. **Not protected:** a secret of a form OpenTeam does not know stays in that copy.
- **Conversations** are kept in an unencrypted database until you run `openteam prune` or `delete`. Known forms of secrets are removed first.
- **Going back** sets aside, it does not delete. Set-aside text stays in the database, reaches no agent of the conversation and goes when you delete the conversation. **Not protected:** a file attached to a set-aside message stays in the attachments folder, which members of the conversation may read. The coding agents keep their old session in their own folders.
- **Backups** of the database and settings are in `~/.openteam/backups` (or the folder that `[backup] folder` names), readable only by you, not encrypted: they hold your conversations, memory and settings. They never hold keys, tokens or sign-ins; a restore keeps who may sign in and write as it is now, so a file cannot grant anything. `openteam uninstall --delete-data` writes one beside the folder first. A copy in a cloud folder is as safe as that folder.
- **A removed separate copy** keeps what was not saved in the project's own git store for 14 days, and can be brought back.
- **Copies of your files** for undo: in a git repository they are in its own git store, never pushed by OpenTeam, for 60 days or until you delete the conversation. In other folders they are in `~/.openteam/records`, readable only by you, not encrypted, for 60 days, also of files you deleted meanwhile; they go when you delete the last conversation in that folder, and what only one deleted conversation needed goes after some hours. Removing a project keeps them, and backups of your home folder hold them.
  - Not copied: hidden files, names that look like keys or passwords (`.env`, `*.pem`, `passwords.xlsx`), files over 50 MB, cloud-only files and repositories inside the folder. No link is followed out of the folder. **Not protected:** a key in a file with an ordinary name is copied. Your git settings and hooks have no effect on the copies.
  - **Not protected:** an agent with a shell without a sandbox can read and change these copies, and read-only Codex can read them. The sandbox of added agents keeps them out.
- **HTML previews** run in a frame without access to the page or to OpenTeam. Their scripts cannot call a server (no `fetch`, no WebSocket) or send a form, open frames or windows, leave the frame, or load pictures from the web. So that a page shows as it was written, it may load scripts and style sheets from `cdn.jsdelivr.net`, `cdnjs.cloudflare.com`, `unpkg.com` and `cdn.tailwindcss.com`, style sheets also from `fonts.googleapis.com`, and fonts from `fonts.gstatic.com` and `cdn.jsdelivr.net`. Such a host sees the address of this computer and what the page asks for. In Safari and the Mac app, Tailwind comes from `cdn.jsdelivr.net` in version 4. For a page in the folder, the viewer also reads the style sheets, scripts and pictures that the page names beside it (by their ending, inside the folder, no hidden file and none with a password or key) and puts them into the frame. **Not protected:** a script in a preview can write what the preview holds, those files included, into an address on a library host, where anybody can publish files. It can also send it out through a video call connection (WebRTC) from an inner frame; Chrome offers no way to forbid that.
- **"Open" and "Show in Finder"** work only from the page on this computer, for files inside the conversation's folder or OpenTeam's results folder. "Open" takes documents, tables without macros and pictures. "Open in your text editor" takes any plain text and always starts the editor, never the file; web pages, RTF and Word files are refused there, because TextEdit would load pictures from the web. **Not protected:** the program that opens such a file reads what an agent wrote.
- **Changing a file by hand**, putting an earlier version back and undoing either work only from the page on this computer: not from a phone or chat app, and no agent has a tool for it. Only text of up to 1 MB inside the conversation's folder can be edited, no file in `.git`, none that seems to hold a password or key, and none named like a key unless you asked to see it (see the tree below). No link is followed out of the folder. It is refused while a member writes there, and a file that somebody changed meanwhile is never replaced before you have seen it. **Not protected:** another program that writes the same file in the very moment of saving; and a program that runs as you with the owner's `token` can get a sign-in for the page, and so these rights.
- **The tree of the project, search and Quick Open** (Files tab, Cmd Shift F, Cmd P) list hidden files too, never `.git`, and show a file that git ignores and one named like a key with a mark (grey, a lock). A link is listed and not followed. **A key file** (`.env`, `*.pem`, `credentials.json` and the like) is not read, not searched and not offered by Quick Open; it opens only when you press "Show the file", and then with passwords and keys hidden. Files that git ignores are not searched or offered by Quick Open, but open when you press them. Making, renaming, moving, deleting and copying into the folder work only from the page on this computer, not from a phone or chat app, are refused while a member writes in the folder, and each is a change by you that can be undone as far as a state is kept: the dialog says first how many files a deletion takes and whether a copy is kept (what git ignores is not). Search runs `rg` where it is installed, with the text on its standard input; hits that hold a password are shown with it hidden.
- **A formatter** that you name for a project (Project > Set-up) is a command that runs with your rights, without a sandbox and without a shell, in the project's folder, when you press Save on a text, with that text on its input; never while a file saves itself, and never named by an agent or from a phone. **Not protected:** a formatter that is a script of the project runs what the project holds, which a member may have changed.
- **Editors** (Open in …) start a program from a fixed table of known editors, with the full path of the file, only from the page on this computer.
- **"Check everything"** runs what `openteam doctor` runs. **Asking for a newer version** sends one request to `api.github.com`, only when you press the button: no sign-in and nothing about you. GitHub sees the address of your connection, as every website does.
