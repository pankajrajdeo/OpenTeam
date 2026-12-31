# Channel agents

A channel agent answers questions that people post in a channel, from sources that you name. When it is not sure, it asks your team in a channel of their own, and remembers what they say. It runs on your computer, so it answers while that computer is on.

Typical use: an open channel where people ask questions, and a private channel of the people who know the answers.

## Set it up

1. Connect [Slack](slack.md), [Microsoft Teams](teams.md) or [Telegram](telegram.md).
2. Add the bot to both channels.
   - **Slack**: `/invite @OpenTeam` in each. If the page says that the app lacks permissions, add `channels:history`, `channels:read`, `groups:history` and `groups:read`, and the events `message.channels` and `message.groups`, at api.slack.com/apps, then reinstall and reconnect.
   - **Microsoft Teams** (preview, not tried in a real organisation): [add the app to the team or group chat](teams.md#in-a-channel-or-a-group-chat). It gets only messages that mention `@OpenTeam`, until it has a [permission](teams.md#every-message) for all. Do not count on private channels.
   - **Telegram**: in @BotFather send `/setprivacy` and choose **Disable** (or make the bot an administrator), add it to both groups and write one message in each.
3. Open Settings > Phone and chat apps > Channel agents, press **New channel agent**, fill in the form and press **Add channel agent**.
4. Try a question on its page. Nothing is posted.
5. Switch it on there, or run `openteam desk check NAME`, then `openteam desk on NAME`.

**Login.** Personal subscriptions (Claude Pro and Max) do not allow answering for other people. Use an API key, Bedrock or Vertex login ([Logins](accounts.md)), or a Team or Enterprise login after you confirm that your organisation allows it. Only Claude Code can be used.

## What it may read

Choose folders of your projects and single files, and mark each **May be quoted in public** or leave it internal. The agent reads a private copy without hidden files, links and password files, and with known kinds of secrets removed. Other secrets are not recognised, so choose with care.

- Every answer must quote its source word for word. A program checks each quote; a wrong one means "not sure".
- **It answers alone** only when it is sure, and then reads only the sources that may be quoted. Otherwise it writes a draft for your team, which may also use the internal ones.
- Before it answers alone, a second look checks every sentence against the quoted passages. If it finds a sentence without a source, your team gets the draft. You can switch this off.
- A draft made with internal sources can repeat their content in other words. The card says so. Read it before you send it.

## For your team

A draft arrives in your channel with **Send**, **Change** and **Drop**. In its thread you can also write:

| Write | What happens |
|---|---|
| `ok` | The draft is posted |
| `say: your words` | Your words are posted and saved for next time |
| `fix: what to change` | It writes a new draft. When you send that, it is saved |
| `drop` | Nothing is posted |
| `forget` | The saved answer to this question is deleted |
| `wrong: the right words` | A posted answer is changed, the person is told, and your words are saved |
| `wrong` | The posted answer is taken back and the question comes to you again |

For an answer that it gave alone, write `wrong: ...` below the answer, or press **Correct** on the page. Only the people you chose for the agent can decide. Silence never posts anything: after 4 hours there is one reminder, and after 24 hours it gives up and tells you and the asker. You can still answer under **Asked lately** on the page. Without a team channel, you decide on the page under **Waits for you**. When one of your team answers in the open thread, the agent leaves the question to them.

## What it learns

Your words, corrections and changed drafts are kept and used for similar questions. The agent's page lists them; you can change or forget each. An answer that rests only on something older than 90 days is checked with the team first.

The page also shows what became of the last 7 days' questions, and **Asked again and again, and not written down**: questions people repeat that the documents do not answer. **Write it down** starts a conversation in your project with those questions; **Not needed** removes it.

## For people who ask

They get the answer in a thread (in Telegram and Microsoft Teams group chats, as a reply), with the source names and a note that an AI answered. While your team looks, they are told once (you can switch that off). Replying `human` sends the question to your team. Nothing they write can start other work, change a file or show an internal source.
