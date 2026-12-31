# Project tracker

State on 2026-12-30, evening. Update this file whenever a part is joined.

## 1. What OpenTeam is

In OpenTeam, people and coding agents work together as a team on a project. The agents are Claude Code, Codex and Antigravity, which are already installed on the computer and use your own logins. It is a local program with a web page and an MCP server (the way agents reach it), and Slack, Microsoft Teams and Telegram are optional.

## 2. Where it stands

| Part | State | What was tested | What was not tested |
|---|---|---|---|
| Core: conversations, teams, approvals, files, projects, memory, search, routines, pull requests, channel agents, tools and skills | Done on `main` | The automated test suite, with stand-ins for the coding agents | See section 8 |
| New page: list, conversation, message box, side panel | Done on `main` | The automated test suite | Safari, Firefox, a screen reader, a real phone |
| Name OpenTeam | Done on `main` | The automated test suite | Moving an installed copy from the old name |
| Project page and shared work | Done on `main` | The test suite; in a browser at 1440, 1024, 390 and 320 px | A copy from GitHub, the folder window of macOS, real agents |
| Settings in four groups, find with Cmd K | Done on `main` | The test suite; 22 pages with axe | Real sign-ins |
| Going back, editing a message, trying again | Done on `main` | The test suite; Claude Code, Codex and Antigravity went back for real | Files only, conversation only and Undo with real agents |
| New look and mark | Done on `main` | The test suite; every pair of colours measured in light and dark | Safari, Firefox, a real phone |
| Background projects that last | Done on `main` | The test suite, with a hard stop in three projects at once; Codex and Claude Code stopped hard for real, both finished | Sleep, a closed lid, a power cut, a service that is really overloaded, Antigravity |
| "Asks first" without gaps, questions of tool servers, clear errors, an end for turns that hang | Done on `main` | The test suite; Claude Code and Codex for real (Codex often with a scripted model) | A limit that is really used up, a program that is really too old, the question card in a browser |
| Mac app and one-line install | Done on `main` | The test suite; the app ran on an Intel Mac with made-up data: sign-in, pages, downloads, the number in the Dock | Menu bar by hand, allowing notices, dictation, login start, Apple silicon, the install line from GitHub |
| Integrations: chats, tool servers, GitHub as a way in | Being built on `reach` | Not yet | |
| Slack, Teams, Telegram | Done on `main`, Teams as a preview | Stand-ins for the services | A real workspace |

## 3. Done on main

- Conversations that last and can be continued. Archive, pin and export.
- Approvals (the agent asks before an action), steps, and sub-agents (helpers that an agent starts).
- Images and files in both directions.
- Projects, and separate copies of a project so that work does not disturb your own files. Channels that belong to a project.
- Memory, shared work (several members on one plan), pull requests and review findings.
- Search over titles and everything said (word ranking called BM25), which also finds words with typing errors.
- Routines and goals.
- A channel agent: it answers questions from your documents and code, and asks the core team when it is not sure.
- Connectors (tool servers) and skills.
- Microsoft Teams channels and group chats.
- Named members on any of the three agents, also with AWS Bedrock logins.
- The new page. The message box has one button: it sends, or it stops the work while somebody works and the box is empty. The side panel has Changes, Files and Crew.
- The code is split into packages (see [AGENTS.md](../AGENTS.md)).
- The name OpenTeam.
- A page for each project (Work, Remembered, Set-up) and "At work" for all of them.
- Settings in four groups with a search.
- Going back to an earlier point: conversation, files or both, with Undo. Editing a message and trying again.
- A new look: grey without a tint, blue for work, gold for "waits for you"; one message box with the crew in it.
- Work in a separate copy and shared work goes on for hours without you (4, or 1 to 24 as you choose), also after the program was stopped hard. Several projects at once share the places fairly. It ends when nothing moves any more, and asks when something may have left the computer already.
- While somebody works, the Mac does not fall asleep by itself (a switch in the settings).
- A command that would send out a file with keys can be allowed only once and only on this computer.

## 4. Being built

Decided on 2026-12-30: "crew" becomes "team" everywhere a person reads it, and saved teams become "groups", in one go after the branches below are joined. The Mac app is the way in for most people; a signed download comes later.

Each branch may have work that is not yet committed in its working copy. Look with `git status` there before you do anything.

| Branch | What it does |
|---|---|
| `team` | A finished member answers questions, one line of progress for each task, proposed routines and skills, a yes for every time of one routine, what a task used, your own terminal session takes a task |
| `reach` | What waits is told in the chat apps, results of routines, a longer list of tool servers, a colleague's message waits for "Run" or "Ignore", GitHub as a way in |

What was learned from OpenWorker and OpenMausBot is in the private hand-over. Decided: this product is finished, not replaced by one of them. In OpenMausBot, Slack, Teams and the shared board run only with its cloud; separate copies of a project and a channel agent were not found in it.

## 5. Next steps, in this order

1. Join `reach`, `team` and `backs` (branch from a step, compare, steps inside an answer) into `main`, each with the whole test suite.
   - Then small things for the team: a question to a member that has finished gets an answer, one line of progress for each task, routines and skills that a member proposes, "Allow this every time" for one routine, use per task, tasks taken from a terminal.
2. Going back, further steps: start a new branch of the conversation from a step; compare two and keep one; steps inside an answer.
3. Apply all 30 design skills again, by name, to the finished page. Then write the inspection report.
4. Check the page with real agents.
5. Documentation: the picture in the README (`docs/page.png`), `docs/DESIGN.md`, `docs/INTERNALS.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/SLACK.md`, `docs/TEAMS.md`, `docs/PHONE.md`, `docs/ACCOUNTS.md`.
6. Move the installed copy from the old name to OpenTeam, with a backup first.
7. Publish the package on PyPI (the Python package store), so that `uv tool install openteam` and then `openteam install` work.
8. A two week trial of the channel agent. No new features before it is over.

## 6. Decisions and why

| Decision | Why |
|---|---|
| SQLite as the only database | One file, nothing to set up |
| No Docker | A container cannot start the agents and logins that are on the computer. The finished work is kept on branch `docker` |
| The name is OpenTeam | Chosen by the owner |
| Install with uv first; pipx works too | One command |
| No voice calls, only dictation | Decided for now |
| Few tests | Each test must be worth its time |
| Plain HTML, CSS and JavaScript | No build step |
| WhatsApp is not built | Meta's terms |
| A channel agent for other people needs an API key, Bedrock or a team plan | Personal subscriptions may not answer other people's questions |
| A step that writes is never repeated blindly | It could do the same thing twice |

## 7. Only the owner can do

- Create the Slack app and the Teams app.
- Publish to GitHub and PyPI.
- Replace the `OWNER` placeholders (for example in `README.md`).
- Press Allow once in macOS after the move to the new name.
- Install Tailscale to use the page on the phone.
- Try one spoken message.

## 8. Not tested yet

Real Slack, Teams and Telegram workspaces; a real phone; Safari; Firefox; a screen reader; AWS Bedrock; a real usage limit; connectors that sign in with OAuth; real GitHub pull requests; shared work with real agents; the computer going to sleep and waking.

## 9. Known limits

- Files that a set-up command creates, and that git does not ignore, count as the work of the crew.
- A memory over 6,000 characters is not tidied by itself.
- Going back: after Claude has shortened its own memory, it cannot go back to a point before that and starts fresh there. Codex can. Check this with the real programs; no code or test on `backs` names this case.
- Teams loses messages while the computer sleeps. Channel agents read them again only if the app has two permissions (see [TEAMS.md](TEAMS.md#every-message)).

## 10. How to go on after a pause

1. Read [AGENTS.md](../AGENTS.md) and this file.
2. Run `git branch -v` and `git worktree list`, then `git status` in the working copy of the branch you continue.
3. Set up and run the tests:
   ```sh
   python3 -m venv .venv && .venv/bin/pip install -e '.[test,slack,teams]'
   .venv/bin/python -m pytest -q
   ```
4. Update this file whenever a part is joined.
