# Talk to OpenTeam from Telegram

You write to your own bot in Telegram, on a phone or a computer. The bot runs on your computer and asks Telegram for new messages, so it needs no public address and no extra package.

## Set it up

On the computer you can do all of this on the page: Settings, **Phone and chat apps**, Telegram. Or in a terminal:

1. In Telegram, open a chat with **@BotFather** (it has a blue check mark), send `/newbot`, and choose a name and a username that ends in `bot`. BotFather shows a **token**. Treat it like a password.
2. On your computer, run `openteam telegram setup` and paste the token. It stays hidden while you paste. OpenTeam checks it, saves it for your user only, and shows a link and a code.
3. Run `openteam telegram on`.
4. Within ten minutes, open the link and press **Start**. Or send your bot `link` and the code.
5. The bot answers "Linked". Send it a task.

From now on it listens only to you, in your private chat with it. Messages from other people get no answer. Groups and channels are ignored in this version. Leave topics off for this bot (they are off unless you turn them on in @BotFather).

## Use it

| You write | What happens |
|---|---|
| any message | Goes on with the latest conversation if that is less than 4 hours old, else starts one. The lead of the crew answers. |
| a reply to a message | Goes on with the conversation of that message, or answers its question. |
| `/new fix the tests` or `new: fix the tests` | Starts another conversation. |
| `my-app: why does the login test fail?` | A new conversation in the project `my-app`. |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several at once. |
| `/stop`, `/status` | As a reply: that conversation. Otherwise: whatever is running. |
| `/rooms`, `/projects`, `/help` | Recent rooms, the projects you can name, this list. |

The bot's messages quote the message that began their conversation. Eyes on your message mean that it was received. It does not run forwarded messages.

**Files.** Send a photo or a document, with a caption saying what to do; the crew reads it (Telegram hands a bot files up to 20 MB). Pictures and files that members show are sent to the chat (up to 50 MB).

To carry on with a room that you started on the computer, run `openteam share ROOM --door telegram` there. A room can be in one chat app at a time.

## What you see while they work

One message shows who is working, the plan as a checklist (☐ to do, ☑ done) and the last three steps in plain words, with a count of the earlier ones. It is changed in place, at most every 3 seconds. At the end it becomes one line such as "12 steps · 2 files changed · 1 min 20 s". The answer comes as a new message, so your phone notifies you.

When a member asks you something and offers choices, they are buttons. You can also reply in your own words.

## When something waits elsewhere

Settings, **Phone and chat apps**, Telegram, **Also tell me in Telegram when something waits** sends you questions, things to allow and finished work that took five minutes or more, also of conversations begun on the page. Your first answer counts, wherever you give it, under the same rules as below: allowing from here needs **Say yes from Telegram**, and what may be allowed only on the computer stays so. One chat app at a time. A routine can also post its result to your chat or a project's channel (the field **Also post the result in**).

## Saying yes from here

On the computer, open the page, Settings, **Phone and chat apps**, Telegram, and turn on **Say yes from Telegram**. It is off until you do. With it on, the crew may ask to change files or run commands, and each such action comes to you as a card: what will be done, the whole command, who asks, the project, and **Allow once** and **Deny**. Only you can press them. After you decide, on either side, or when it expires, the card shows the result and loses its buttons.

A command that is too long to show whole (more than 2,500 characters or 40 lines), or that holds something that looks like a password, has no **Allow once** button: open the page to read all of it. Characters that hide or reorder text are written out, for example ⟨U+202E⟩.

With it off, you are only told that something waits, with the page's address.

## If the computer sleeps

Telegram keeps what you send for 24 hours. Messages sent while your computer is asleep or offline are handled when it is back. After 24 hours they are lost; send them again. Messages sent while Telegram is turned off with `openteam telegram off` are never run.

## What is private and what is not

- **Chats with a bot are not end-to-end encrypted.** Your messages and the replies pass through Telegram's servers and are stored there. Telegram's secret chats cannot be used with bots.
- Replies can quote your project files. **Do not use this for work, patient or other confidential data unless your organisation allows Telegram for it.**
- Anybody who has the token can read what you send to the bot and write as the bot. If it may have leaked, send `/revoke` to @BotFather and run `openteam telegram setup` with the new one.
- Anybody who takes over your Telegram account can give your crew work. Turn on two-step verification in Telegram.
- Passwords and keys are removed from replies, and a post that still seems to contain one is held back. This finds common kinds of secret, not all of them.

## What it may do

Agents only read, unless you turned on **Say yes from Telegram** (above). To let them change files in one project for a while, run this on the computer: `openteam grant --project my-app --write --door telegram --expires 8h`. Nothing sent in Telegram can do that. Only `@codex` can then make changes, because it works in a sandbox. `[telegram] runs_per_day` in the config limits the runs per day.

## If something is wrong

- `openteam telegram status` shows whether it is on, linked and running, and the last problem. `openteam doctor` checks the rest.
- **"Another program is reading this bot's messages"**: one bot serves one computer. Stop the other program, or make a second bot.
- **No answer**: the computer is asleep or offline, or the message is from another Telegram account than the linked one.
- **The code has expired, or you want to link another account**: run `openteam telegram setup` again and press Enter to keep the token.
- **Remove it**: `openteam telegram off`, then send `/deletebot` to @BotFather.
