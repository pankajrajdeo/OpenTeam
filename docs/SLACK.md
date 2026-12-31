# Talk to OpenTeam from Slack

You write to a bot in Slack, on any device. The bot runs on your own computer, so it answers while that computer is on, awake and online. The setup takes about five minutes and needs no public address.

## Set it up

You need a Slack workspace where you may add an app. In a company workspace an administrator may have to approve it.

**On the page** (easiest): on the computer, open Settings, **Phone and chat apps**, Slack. There are three steps: **Create the Slack app** (a link with everything filled in), two fields for the tokens (steps 3 and 4 below say where they are), and a code to send to OpenTeam in Slack. If the Slack package is missing, the page offers to install it. **Disconnect** forgets the tokens.

**In a terminal**, the same:

1. On your computer, run `openteam slack setup`. It prints a link and waits.
2. Open the link, choose the workspace, and press **Next** and **Create**. This makes a private app called OpenTeam with only the permissions it needs.
3. On the app's page, open **Basic Information**, scroll to **App-Level Tokens** and press **Generate Token and Scopes**. Give it any name, add the scope `connections:write`, press **Generate**, and copy the token that starts with `xapp-`.
4. Open **Install App**, press **Install to Workspace**, allow it, and copy the **Bot User OAuth Token** that starts with `xoxb-`.
5. Paste both into the terminal. They stay hidden while you paste. OpenTeam checks them and shows a code.
6. Run `openteam slack on`. In Slack, find **OpenTeam** under **Apps** and send it `link` and the code, within ten minutes.

The bot answers "Linked". From now on it listens only to you.

Slack channels of a [channel agent](CHANNEL-AGENT.md) need `channels:history` and `channels:read` (public), `groups:history` and `groups:read` (private), and the events `message.channels` and `message.groups`. A new app has them.

## Use it

| You write | What happens |
|---|---|
| any message | Starts a conversation in its thread. The lead of the team answers, and asks other members when that helps. |
| `my-app: why does the login test fail?` | The same, in the project `my-app`. |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several at once. |
| `@team ...` | Goes to the lead. |
| a reply in the thread | Goes on with that conversation, or answers its question. |
| `stop` in the thread | Stops the work. |
| `status`, `rooms`, `projects`, `help` | What is running, recent rooms, the projects you can name, and this list. |

Members answer under their own names, and you see what they ask each other.

### Files and tables

Attach a file to your message and the team reads it (up to 50 MB, 10 per message). Pictures and files that members show are posted in the thread. Tables in answers are Slack tables.

### A channel for a project

1. Make a **private** channel and invite the bot: `/invite @OpenTeam`.
2. On the page, Settings, **Phone and chat apps**, Slack, choose the channel's project. Or send `project my-app` in the channel.

A channel is **Read only** unless you choose **Ask before changes** for it on the page, which needs **Say yes from Slack**.

Now write `@team ...` or `@codex ...` there. Everything else in the channel is talk between people, and the team stays out of it. Everyone in the channel can read what is posted; only you can give work.

To carry on with a room that you started on the computer, run `openteam share ROOM` there. It gets its own thread in Slack, and your replies continue it if its folder is one of the projects below. Other rooms stay invisible to Slack. If you use [Microsoft Teams](TEAMS.md) too, add `--door slack`; a room can be in one of them only.

Eyes on your message mean that it was received.

Projects are folders that you name in `~/.openteam/config.toml`:

```toml
[projects]
my-app = "/path/to/my-app"
```

## What you see while they work

One message shows who is working, the plan as a checklist (☐ to do, ☑ done) and the last three steps in plain words, with a count of the earlier ones. It is changed in place, at most every 3 seconds. At the end it becomes one line such as "12 steps · 2 files changed · 1 min 20 s". The answer comes as a new message, so your phone notifies you.

When a member asks you something and offers choices, they are buttons. You can also reply in your own words.

## When something waits elsewhere

Settings, **Phone and chat apps**, Slack, **Also tell me in Slack when something waits** sends you questions, things to allow and finished work that took five minutes or more, also of conversations begun on the page. Your first answer counts, wherever you give it, under the same rules as below: allowing from here needs **Say yes from Slack**, and what may be allowed only on the computer stays so. One chat app at a time. A routine can also post its result to your chat or a project's channel (the field **Also post the result in**). When a colleague writes `@team` or a member's name in a project channel, nothing starts: they see one line that it waits, and you get a card here and on the page with **Run** and **Ignore**. Run is your request, with your rights in that channel. At most 20 wait per channel, for 7 days. When your work starts from a reply in a thread, up to six earlier lines go along, with names, marked as quoted text. An app made earlier needs the scope `users:read` for names (else a colleague is shown as "a colleague"): replace its manifest and reinstall.

## Saying yes from here

On the computer, open the page, Settings, **Phone and chat apps**, Slack, and turn on **Say yes from Slack**. It is off until you do. With it on, the team may ask to change files or run commands, and each such action comes to you as a card: what will be done, the whole command, who asks, the project, and **Allow once** and **Deny**. Only you can press them. After you decide, on either side, or when it expires, the card shows the result and loses its buttons.

A command that is too long to show whole (more than 2,500 characters or 40 lines), or that holds something that looks like a password, has no **Allow once** button: open the page to read all of it. Characters that hide or reorder text are written out, for example ⟨U+202E⟩.

With it off, you are only told that something waits, with the page's address.

## What it may do

- Agents only read, unless you turned on **Say yes from Slack** (above). To let them change files in one project for a while, run this on the computer: `openteam grant --project my-app --write --door slack --expires 8h`. Nothing sent in Slack can do that. Only `@codex` can then make changes, because it works in a sandbox.
- `[slack] runs_per_day` in the config limits the runs per day.
- Passwords and keys are removed from replies, and a post that still seems to contain one is held back. This finds common kinds of secret, not all of them.
- Replies are stored in Slack, where workspace administrators may be able to read them. They can quote your project files.
- `openteam slack off` disconnects at once. Messages sent while it is off are never run.

## If something is wrong

- **An app made with an earlier version** has no buttons and no files. At api.slack.com/apps open it, choose **App Manifest**, replace it with the one shown under Settings, **Phone and chat apps**, Slack, save, reinstall the app, and connect again.
- `openteam slack status` shows whether it is on, linked and running. `openteam doctor` checks the rest.
- **No eyes on your message**: the computer is asleep or offline, or a channel message named nobody. The bot reads what it missed when it is back (up to the last 100 messages and their threads).
- **The code has expired, or you want to link another person**: run `openteam slack setup` again and press Enter twice to keep the tokens.
- **"Sending messages to this app has been turned off"**: on the app's page, open **App Home** and allow messages from the Messages tab, then restart Slack.
- **Remove it**: `openteam slack off`, then delete the app at api.slack.com/apps. That also makes the tokens useless.
