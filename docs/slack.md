# Talk to OpenTeam from Slack

Write to a bot in Slack, on any device. The bot runs on your own computer, so it answers while that computer is on, awake and online. Setup takes about five minutes and needs no public address.

## Set it up

You need a Slack workspace where you may add an app. A company workspace may need an administrator's approval.

**On the page** (easiest): on the computer, open Settings > Phone and chat apps > Slack. Follow the three steps: create the Slack app, paste two tokens (see steps 3 and 4 below), and send OpenTeam a code. **Disconnect** forgets the tokens.

**In a terminal:**

1. Run `openteam slack setup`. It prints a link and waits.
2. Open the link, choose the workspace, press **Next** and **Create**. This makes a private app called OpenTeam.
3. Under **Basic Information > App-Level Tokens**, press **Generate Token and Scopes**, add the scope `connections:write`, press **Generate** and copy the token (`xapp-`).
4. Under **Install App**, press **Install to Workspace**, allow it, and copy the **Bot User OAuth Token** (`xoxb-`).
5. Paste both into the terminal (they stay hidden). OpenTeam checks them and shows a code.
6. Run `openteam slack on`. In Slack, find **OpenTeam** under **Apps** and send `link` and the code within ten minutes.

The bot answers "Linked". From now on it listens only to you.

## Use it

| You write | What happens |
|---|---|
| any message | Starts a conversation in its thread. The lead answers, and asks others if that helps |
| `my-app: why does the login test fail?` | The same, in the project `my-app` |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several |
| `@team ...` | Goes to the lead |
| a reply in the thread | Goes on with that conversation, or answers its question |
| `stop` in the thread | Stops the work |
| `status`, `conversations`, `projects`, `help` | What is running, recent conversations, projects, this list |

Eyes on your message mean that it was received. Members answer under their own names.

Attach files to your message and the team reads them (up to 10 files of 50 MB each). Pictures and files that members show are posted in the thread.

To continue a conversation that you started on the computer, run `openteam share ID` there. It gets its own thread, and your replies continue it if its folder is one of your projects. Other conversations stay invisible to Slack. A conversation can be in one chat app at a time (`--door slack` if you also use [Microsoft Teams](teams.md)).

### A channel for a project

1. Make a **private** channel and invite the bot: `/invite @OpenTeam`.
2. Under Settings > Phone and chat apps > Slack, choose the channel's project. Or send `project my-app` in the channel.

Now write `@team ...` or `@codex ...` there. The team ignores everything else, which is talk between people. Everyone in the channel can read the answers; only you can give work. A channel is **Read only** unless you choose **Ask before changes** for it on the page, which needs **Say yes from Slack**.

When a colleague writes `@team` or a member's name there, nothing starts. They see that it waits, and you get a card with **Run** and **Ignore**, here and on the page. **Run** makes it your request, with your rights in that channel. At most 20 wait per channel, for 7 days. When your work starts from a reply in a thread, up to six earlier lines go along as quoted text.

For channels where other people ask questions, see [Channel agents](channel-agents.md).

## Progress, approvals and permissions

[In every chat app](guide.md#in-every-chat-app) says what you see while they work, how to say yes, how to let them change files, and what is private. For Slack, turn on **Say yes from Slack** under Settings > Phone and chat apps > Slack. Slack stores replies, and workspace administrators may be able to read them.

`openteam slack off` disconnects at once. Messages sent while it is off are never run.

## If something is wrong

- `openteam slack status` shows whether it is on, linked and running. `openteam doctor` checks the rest.
- **No eyes on your message**: the computer is asleep or offline, or a channel message named nobody. The bot reads what it missed when it is back (up to 100 messages and their threads).
- **No buttons or files, or missing permissions**: at api.slack.com/apps open the app, replace its **App Manifest** with the one shown under Settings > Phone and chat apps > Slack, save, reinstall the app, and connect again.
- **The code has expired, or you want to link another person**: run `openteam slack setup` again and press Enter twice to keep the tokens.
- **"Sending messages to this app has been turned off"**: in the app's **App Home**, allow messages from the Messages tab, then restart Slack.
- **Remove it**: `openteam slack off`, then delete the app at api.slack.com/apps. That also makes the tokens useless.
