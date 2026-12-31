# Talk to OpenTeam from Telegram

Write to your own bot in Telegram, on a phone or a computer. The bot runs on your computer and asks Telegram for new messages, so it needs no public address and no extra package.

## Set it up

You can do all of this on the page: Settings > Phone and chat apps > Telegram. Or:

1. In Telegram, open a chat with **@BotFather** (blue check mark), send `/newbot`, and choose a name and a username ending in `bot`. Treat the **token** it shows like a password.
2. On your computer, run `openteam telegram setup` and paste the token. It shows a link and a code.
3. Run `openteam telegram on`.
4. Within ten minutes, open the link and press **Start**, or send your bot `link` and the code.

The bot answers "Linked". From now on it listens only to you, in your private chat with it. Other people, groups and channels get no answer here (for groups, see [Channel agents](channel-agents.md)). Leave topics off in @BotFather.

## Use it

| You write | What happens |
|---|---|
| any message | Continues the latest conversation if it is under 4 hours old, else starts one |
| a reply to a message | Continues that conversation, or answers its question |
| `/new fix the tests` or `new: fix the tests` | Starts another conversation |
| `my-app: why does the login test fail?` | A new conversation in the project `my-app` |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several |
| `/stop`, `/status` | As a reply: that conversation. Otherwise: whatever is running |
| `/conversations`, `/projects`, `/help` | Recent conversations, projects, this list |

Eyes on your message mean that it was received. Forwarded messages are not run.

Send a photo or document with a caption saying what to do (up to 20 MB). Files that members show are sent to the chat (up to 50 MB). To continue a conversation from the computer, run `openteam share ID --door telegram` there. A conversation can be in one chat app at a time.

## Progress, approvals and permissions

[In every chat app](guide.md#in-every-chat-app) says what you see while they work, how to say yes, how to let them change files, and limits. For Telegram, turn on **Say yes from Telegram** under Settings > Phone and chat apps > Telegram.

## If the computer sleeps

Telegram keeps what you send for 24 hours, and it is handled when the computer is back. After that, send it again. Messages sent while Telegram is turned off with `openteam telegram off` are never run.

## Privacy

- **Chats with a bot are not end-to-end encrypted.** Your messages and the replies are stored on Telegram's servers. Secret chats do not work with bots.
- Replies can quote your project files. **Do not use this for work, patient or other confidential data unless your organisation allows Telegram for it.**
- Anybody with the token can read what you send to the bot and write as the bot. If it may have leaked, send `/revoke` to @BotFather and run `openteam telegram setup` with the new one.
- Anybody who takes over your Telegram account can give your team work. Turn on two-step verification.
- Passwords and keys of common kinds are removed from replies. Other secrets are not recognised.

## If something is wrong

- `openteam telegram status` shows whether it is on, linked and running, and the last problem. `openteam doctor` checks the rest.
- **"Another program is reading this bot's messages"**: one bot serves one computer. Stop the other program, or make a second bot.
- **No answer**: the computer is asleep or offline, or you are writing from another Telegram account than the linked one.
- **The code has expired, or you want to link another account**: run `openteam telegram setup` again and press Enter to keep the token.
- **Remove it**: `openteam telegram off`, then send `/deletebot` to @BotFather.
