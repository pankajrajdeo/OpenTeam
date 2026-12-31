# Project tracker

State on 2026-12-30. "main" below means the branch `main` at commit d18d0b9, before this file was added. Update this file whenever a part is joined.

## 1. What OpenTeam is

In OpenTeam, people and coding agents work together as a team on a project. The agents are Claude Code, Codex and Antigravity, which are already installed on the computer and use your own logins. It is a local program with a web page and an MCP server (the way agents reach it), and Slack, Microsoft Teams and Telegram are optional.

## 2. Where it stands

| Part | State | What was tested | What was not tested |
|---|---|---|---|
| Core: conversations, teams, approvals, files, projects, memory, search, routines, pull requests, channel agents, tools and skills | Done on `main` | The automated test suite, with stand-ins for the coding agents | See section 8 |
| New page: list, conversation, message box, side panel | Done on `main` | The automated test suite | Safari, Firefox, a screen reader, a real phone |
| Name OpenTeam | Done on `main` | The automated test suite | Moving an installed copy from the old name |
| Project page and shared work | Being built on `work` | Not recorded | Last checks (section 4) |
| Settings | Being built on `settings` | Not recorded | Last checks |
| Going back to an earlier step | Being built on `backs` | The engine is done | Buttons, real agents, whole test suite |
| Background projects that last | Being built on `durable` | Not yet | Everything |
| Slack, Teams, Telegram | Done on `main`, Teams as a preview | Stand-ins for the services | A real workspace |

The last run of the whole test suite on `main` had 752 tests, 1 of them skipped.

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

## 4. Being built

Each branch may have work that is not yet committed in its working copy. Look with `git status` there before you do anything.

| Branch | What it does | What is left |
|---|---|---|
| `work` | A page for each project (Work, Remembered, Set-up), shared work shown in the conversation, "At work" for all projects | Last checks: dark colours, widths of 1024 and 320 pixels, keyboard, axe (an automatic accessibility check), without network, whole test suite |
| `settings` | Settings in four groups, find anything with Cmd K, keys, a refused entry names its field, the chart of use when empty | Last repairs and checks |
| `backs` | Go back to an earlier step: the conversation only, the files only, or both, with Undo. Only members that did something after that point go back | Buttons on the page, "Try again" on finished answers, a check with the real agents, whole test suite. The engine is in `src/openteam/engine/backs.py` |
| `durable` (started from `backs`) | Background projects that last: work goes on after the program is stopped hard, longer time with a limit, fair places between projects, waiting in line instead of a refusal at the limit of 8, stopping one member only | All of it, and a proof by stopping the program while three projects are at work. New code is in `src/openteam/engine/lasting.py` |

## 5. Next steps, in this order

1. Join `work`, `settings`, `backs` and `durable` into `main`.
   - `settings` already contains a recent `main`. A normal `git merge` should do.
   - `work` and `backs` each made their own commit for the new name. So the first of them is merged with commit a71820e as the common starting point: `git merge-recursive a71820e -- HEAD BRANCH`, solve conflicts, `git add` the files, then `git commit-tree $(git write-tree) -p HEAD -p BRANCH -m "Merge BRANCH"` and `git merge --ff-only` to the commit it prints. `durable` comes after `backs`.
   - Run the whole test suite after each.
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
