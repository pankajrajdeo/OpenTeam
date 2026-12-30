# Talk to Crewroom from Slack

You write to a bot in Slack, on any device. The bot runs on your own computer, so it answers while that computer is on, awake and online. The setup takes about five minutes and needs no public address.

## Set it up

You need a Slack workspace where you may add an app. In a company workspace an administrator may have to approve it.

1. On your computer, run `crewroom slack setup`. It prints a link and waits.
2. Open the link, choose the workspace, and press **Next** and **Create**. This makes a private app called Crewroom with only the permissions it needs.
3. On the app's page, open **Basic Information**, scroll to **App-Level Tokens** and press **Generate Token and Scopes**. Give it any name, add the scope `connections:write`, press **Generate**, and copy the token that starts with `xapp-`.
4. Open **Install App**, press **Install to Workspace**, allow it, and copy the **Bot User OAuth Token** that starts with `xoxb-`.
5. Paste both into the terminal. They stay hidden while you paste. Crewroom checks them and shows a code.
6. Run `crewroom slack on`. In Slack, find **Crewroom** under **Apps** and send it `link` and the code, within ten minutes.

The bot answers "Linked". From now on it listens only to you.

## Use it

| You write | What happens |
|---|---|
| any message | Starts a conversation in its thread. The lead of the crew answers, and asks other members when that helps. |
| `my-app: why does the login test fail?` | The same, in the project `my-app`. |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several at once. |
| `@crew ...` | Goes to the lead. |
| a reply in the thread | Goes on with that conversation, or answers its question. |
| `stop` in the thread | Stops the work. |
| `status`, `rooms`, `projects`, `help` | What is running, recent rooms, the projects you can name, and this list. |

Members answer under their own names, and you see what they ask each other.

### A channel for a project

1. Make a **private** channel and invite the bot: `/invite @Crewroom`.
2. Send `project my-app` in it.

Now write `@crew ...` or `@codex ...` there. Everything else in the channel is talk between people, and the crew stays out of it. Everyone in the channel can read what is posted; only you can give work.

To carry on with a room that you started on the computer, run `crewroom share ROOM` there. It gets its own thread in Slack, and your replies continue it if its folder is one of the projects below. Other rooms stay invisible to Slack. If you use [Teams](TEAMS.md) too, add `--door slack`; a room can be in one of them only.

Eyes on your message mean that it was received. One message shows who is working and is updated in place. The answer comes as a new message, so your phone notifies you.

Projects are folders that you name in `~/.crewroom/config.toml`:

```toml
[projects]
my-app = "/path/to/my-app"
```

## What it may do

- Agents only read. To let them change files in one project for a while, run this on the computer: `crewroom grant --project my-app --write --door slack --expires 8h`. Nothing sent in Slack can do that. Only `@codex` can then make changes, because it works in a sandbox.
- `[slack] runs_per_day` in the config limits the runs per day.
- Passwords and keys are removed from replies, and a post that still seems to contain one is held back. This finds common kinds of secret, not all of them.
- Replies are stored in Slack, where workspace administrators may be able to read them. They can quote your project files.
- `crewroom slack off` disconnects at once. Messages sent while it is off are never run.

## If something is wrong

- `crewroom slack status` shows whether it is on, linked and running. `crewroom doctor` checks the rest.
- **No eyes on your message**: the computer is asleep or offline, or a channel message named nobody. The bot reads what it missed when it is back (up to the last 100 messages and their threads).
- **The code has expired, or you want to link another person**: run `crewroom slack setup` again and press Enter twice to keep the tokens.
- **"Sending messages to this app has been turned off"**: on the app's page, open **App Home** and allow messages from the Messages tab, then restart Slack.
- **Remove it**: `crewroom slack off`, then delete the app at api.slack.com/apps. That also makes the tokens useless.
