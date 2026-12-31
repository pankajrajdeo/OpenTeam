# Channel agents

A channel agent answers questions that people post in a channel, from sources that you name. When it is not sure, it asks your team in a channel of their own, and it remembers what they say. It runs on your computer, so it answers while that computer is on.

Typical use: an open channel where many people post questions, and a private channel of the people who know the answers.

## Set it up

1. Connect Slack, Microsoft Teams or Telegram under Settings, **Phone and chat apps** ([Slack](SLACK.md), [Microsoft Teams](TEAMS.md), [Telegram](TELEGRAM.md)).
2. Add the bot to both channels.
   - Slack: send `/invite @OpenTeam` in each. An app made before channel agents existed lacks some permissions: the page names them. Add them at api.slack.com/apps (OAuth and Permissions: `channels:history`, `channels:read`, `groups:history`, `groups:read`; Event Subscriptions: `message.channels`, `message.groups`), install the app again and reconnect it.
   - Microsoft Teams (a preview, not yet tried in a real organisation): [add the app to the team or group chat](TEAMS.md#in-a-channel-or-a-group-chat). It gets only messages that mention `@OpenTeam`, until the app has a [permission](TEAMS.md#every-message) for all. Do not count on private channels.
   - Telegram: in @BotFather send `/setprivacy` and choose **Disable** (or make the bot an administrator), add it to both groups, and write one message in each.
3. Open Settings, **Phone and chat apps**, **Channel agents**, press **New channel agent**, fill in the form and press **Add channel agent**.
4. Try a question on its page. Nothing is posted.
5. Switch it on. From a terminal: `openteam desk check NAME`, then `openteam desk on NAME`.

## Which login it may use

The terms of personal subscriptions (Claude Pro and Max) do not allow answering for other people. A channel agent takes an API key, Bedrock or Vertex login ([Logins](ACCOUNTS.md)), or a Team or Enterprise login after you confirm that your organisation allows it. Only Claude Code can be chosen: it can be kept to the folders you name.

## What it may read

Choose folders of your projects and single files. Mark each one **May be quoted in public** or leave it internal. The agent reads a private copy: hidden files and folders, links and password files are left out, and known forms of secrets are removed. Other secrets are not recognised, so choose folders with care.

- Every answer must quote its source word for word. A program checks each quote; a wrong one means "not sure".
- **It answers alone when it is sure** reads only the sources that may be quoted. If that is not enough, it writes a draft for your team, with the internal ones too.
- Before it answers alone, a second, separate look checks every sentence of the answer against the quoted passages. It cannot open a file: it judges only what was quoted. If it finds a sentence without a source, or does not finish, your team gets the draft. You can switch this off in the form; it costs one more short piece of work per answer.
- A draft that was written with internal sources in reach can repeat what they say in other words. The card says so. Read it before you send it.

## For your team

A draft arrives in your channel with **Send**, **Change** and **Drop**. In its thread you can also write:

| Write | What happens |
|---|---|
| `ok` | The draft is posted. |
| `say: your words` | Your words are posted, and saved for next time. |
| `fix: what to change` | It writes a new draft. When you send that, it is saved. |
| `drop` | Nothing is posted. |
| `forget` | The answer saved from this question is deleted. |
| `wrong: the right words` | For an answer that is posted. It is changed where it stands, the person who asked is told, and the right words are saved. |
| `wrong` | The posted answer is taken back, the person who asked is told, and the question comes to you again. |

An answer that it gave alone has no thread in your channel. Write `wrong: …` below the answer itself, or press **Correct** beside the question on the page.

Only the people you chose for the agent can decide. Silence never posts anything: one reminder after 4 hours, and after 24 hours it gives up and says so, to you and to the person who asked. You can still answer it from **Asked lately** on the page. Without a channel for your team, you decide on the page, under **Waits for you**.

When anyone of your team answers in the open thread, the agent leaves the question to them. For this it knows the people who have written in the channel of your team.

## What it learned from the team

Your own words, your corrections and the drafts you had changed are kept and used for the next question like them. The page of the agent lists them, with how often each was used and until when it is kept. You can change or forget each one. When an answer would rest only on something the team said more than 90 days ago, the team is asked whether it is still true; sending the draft renews it.

## How it does

Its page says what became of the questions of the last 7 days: answered alone, sent as drafted, changed, left undecided, and how many answers were taken back. That a person wrote nothing more is never counted as a success. When the last 30 days suggest it, one line of advice stands below. The channel of your team gets the same line once a week, after Monday 9:00.

**Asked again and again, and not written down** lists what people keep asking and the documentation does not say. It appears when something is asked a second time, and is forgotten after 90 days without a question. **Write it down** opens a conversation in your project with the questions and the team's answers in the message box; you read it and send it. **Not needed** takes it off the list for good.

## For people who ask

They get the answer in a thread (in Telegram and in group chats of Microsoft Teams, as a reply), with the source names and a note that an AI answered. While your team looks at a question, the person who asked is told so once (you can switch this off). A reply `human` sends the question to your team. Nothing anyone writes there can start other work of your team, change a file or show an internal one.
