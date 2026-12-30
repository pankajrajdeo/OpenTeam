# Channel agents

A channel agent answers questions that people post in a channel, from sources that you name. When it is not sure, it asks your core team in their own channel, and it remembers what they say. It runs on your computer, so it answers while that computer is on.

Typical use: an open channel where many people post questions, and a private channel of the people who know the answers.

## Set it up

1. Connect Slack, Teams or Telegram under Settings, **Chat apps** ([Slack](SLACK.md), [Teams](TEAMS.md), [Telegram](TELEGRAM.md)).
2. Add the bot to both channels.
   - Slack: send `/invite @Crewroom` in each. An app made before channel agents existed lacks some permissions: the page names them. Add them at api.slack.com/apps (OAuth and Permissions: `channels:history`, `channels:read`, `groups:history`, `groups:read`; Event Subscriptions: `message.channels`, `message.groups`), install the app again and reconnect it.
   - Teams (a preview, not yet tried in a real organisation): [add the app to the team or group chat](TEAMS.md#in-a-channel-or-a-group-chat). It gets only messages that mention `@Crewroom`, until the app has a [permission](TEAMS.md#every-message) for all. Do not count on private channels.
   - Telegram: in @BotFather send `/setprivacy` and choose **Disable** (or make the bot an administrator), add it to both groups, and write one message in each.
3. Open Settings, **Channel agents**, press **New channel agent**, fill in the form and press **Save**.
4. Try a question on its card. Nothing is posted.
5. Switch it on. From a terminal: `crewroom desk check NAME`, then `crewroom desk on NAME`.

## Which login it may use

The terms of personal subscriptions (Claude Pro and Max) do not allow answering for other people. A channel agent takes an API key, Bedrock or Vertex login ([Logins](ACCOUNTS.md)), or a Team or Enterprise login after you confirm that your organisation allows it. Only Claude Code can be chosen: it can be kept to the folders you name.

## What it may read

Choose folders of your projects and single files. Mark each one **May be quoted in public** or leave it internal. The agent reads a private copy: hidden files and folders, links and password files are left out, and known forms of secrets are removed. Other secrets are not recognised, so choose folders with care.

- Every answer must quote its source word for word. A program checks each quote; a wrong one means "not sure".
- **Answer alone when it is sure** reads only the sources that may be quoted. If that is not enough, it writes a draft for the core team, with the internal ones too.
- A draft that was written with internal sources in reach can repeat what they say in other words. The card says so. Read it before you send it.

## For the core team

A draft arrives in your channel with **Send**, **Change** and **Drop**. In its thread you can also write:

| Write | What happens |
|---|---|
| `ok` | The draft is posted. |
| `say: your words` | Your words are posted, and saved for next time. |
| `fix: what to change` | It writes a new draft. When you send that, it is saved. |
| `drop` | Nothing is posted. |
| `forget` | The answer saved from this question is deleted. |

Only the people you chose for the agent can decide. Silence never posts anything: one reminder after 4 hours, and after 24 hours it gives up and says so. Without a core channel, you decide on the page, under **Needs you**.

## For people who ask

They get the answer in a thread (in Telegram and in group chats of Teams, as a reply), with the source names and a note that an AI answered. A reply `human` sends the question to the core team. Nothing anyone writes there can start other work of your crew, change a file or show an internal one.
