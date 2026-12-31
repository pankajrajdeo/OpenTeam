# Talk to OpenTeam from Microsoft Teams (preview)

You write to a bot in a one-to-one chat in Microsoft Teams, on any device. A [channel agent](CHANNEL-AGENT.md) can also answer other people in a channel of a team or in a group chat. The bot runs on your own computer and connects out to Microsoft, so it needs no public address.

**Read this first.**

- **It is a preview.** Microsoft calls this way of connecting, *socket mode*, a [public preview](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/agent-connectivity). It is meant for development and testing; for production Microsoft recommends a public HTTPS address, which OpenTeam does not have. It may change or stop working.
- **Nothing is delivered later.** A message that you send to the bot while the computer is asleep, off or offline is lost for it. Send it again. In channels and group chats a channel agent reads again what it missed, but only [with a permission](#every-message).
- **It needs a Microsoft 365 work or school account** that may upload custom apps. In many organisations an administrator has to allow that. [What to ask for](#ask-your-administrator) is below.
- **A personal Microsoft account**: [Microsoft's instructions](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/quickstart-create-agent-teams-sdk) ask for a work or school account with permission to install custom apps. We found no page that says a personal account can do it, and none that rules it out, so do not count on it. Slack works in any workspace where you may add an app.
- **It has not been tried in a real organisation.** It has been tested with Microsoft's SDK against a stand-in for its service.

## Set it up

Microsoft's SDK brings about 30 other packages. They go into OpenTeam's own folder.

You can also do step 3 on the page: Settings, **Phone and chat apps**, Microsoft Teams. It offers to install the SDK, takes the three values, checks them and shows the code.

1. Install Microsoft's Teams command line. It needs Node.js 22.12 or later. Sign in with your work or school account:

   ```sh
   npm install -g "@microsoft/teams.cli@>=3.1.0"
   teams login
   ```

   It says whether you may upload custom apps ("Sideloading"). If you may not, write to your administrator first.
2. Create the bot. It needs no Azure subscription:

   ```sh
   teams app create --name OpenTeam --messaging-mode socket --sign-in-audience myOrg
   ```

   It prints `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID` and a link that installs the app in Microsoft Teams.
3. Run `openteam teams setup` and enter the three values. The secret stays hidden while you paste. OpenTeam connects once to check them, saves them for your user only, and shows a code.
4. Open the installation link and add the app. Run `openteam teams on`.
5. In the chat with **OpenTeam**, send `link` and the code, within ten minutes. After five wrong tries you need a new code.

The bot answers "Linked". From now on it works only for you. In a channel or a group chat it does nothing until you set up a [channel agent](#in-a-channel-or-a-group-chat) there or connect the channel to a project.

## Use it

| You write | What happens |
|---|---|
| any message | Work for your team. The lead answers, and asks other members when that helps. |
| `project my-app` | New conversations work in this project, and the next message starts one. `project none` works without a folder. |
| `my-app: why does the login test fail?` | A new conversation in the project `my-app`. |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, or several at once. |
| `@team ...` | Goes to the lead. |
| `stop` | Stops the work of this conversation. |
| `status`, `rooms`, `projects`, `help` | What is running, recent rooms, the projects you can name, this list and the limits. |

Type the names as plain words; Microsoft Teams does not suggest them. The bot has one name in Microsoft Teams, so a member's name stands in bold above what it says.

**Files.** A file that you attach is fetched from Microsoft 365 and given to the team (this needs an app whose manifest has `supportsFiles`; we have not tried it in a real organisation). A picture pasted into the message is not read: attach it as a file. A picture up to 1 MB that a member shows appears in the chat; other files stay on the page, and the bot says so.

**Where one conversation ends.** [Threads in one-to-one chats](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/agent-chat-threads) are another preview of Microsoft, and many accounts do not have them.

- With threads, each new message starts a conversation, and replies in its thread go on with it.
- Without threads, the whole chat is one conversation. `project NAME`, or a message that begins with `my-app:`, starts a new one. To go on with an older one, quote one of the bot's messages in it.

OpenTeam notices which kind of chat you have.

To carry on with a room that you started on the computer, run `openteam share ROOM --door teams` there. A room can be in Slack or in Microsoft Teams, not in both: `openteam share ROOM --off` takes it out of one, and then it can go to the other. Microsoft Teams never sees the rooms of Slack, nor Slack those of Microsoft Teams, and neither sees a room that is not shared.

Projects are folders that you name in `~/.openteam/config.toml`:

```toml
[projects]
my-app = "/path/to/my-app"
```

## In a channel or a group chat

A channel agent answers the questions of other people there and asks your team when it is not sure. What it does and how your team decides is in [Channel agents](CHANNEL-AGENT.md). Here is what Microsoft Teams needs.

1. Add the app. `teams app get APP_ID --install-link` prints the link (`teams app list` shows the id). Open it, press **Add**, then search for the team or group chat with the questions, choose it and press **Go**. Do the same where your team is asked. An owner of the team may have to do it.
2. Open Settings, **Phone and chat apps**, **Channel agents**, press **New channel agent** and choose **Microsoft Teams (preview)**. The channels of a team appear in the form shortly after the app was added to it.
3. Under **Where they are asked** choose a group chat, or a standard channel of a small team. Everybody who can read it sees the drafts. Private channels are marked: Microsoft says that a bot cannot post in them.
4. People can be chosen as deciders after they wrote there once and mentioned `@OpenTeam`. They are kept by their Microsoft Entra object id, so nobody can decide by taking another person's name.

The command that creates the bot allows teams and group chats. If yours does not offer them: `teams app update APP_ID --scopes personal,team,groupChat`, then add it again.

### Every message

Without more, the bot gets only messages that mention it. Questions have to begin with `@OpenTeam`, and so do replies such as `ok` or `human`. The buttons work without that. The form says which of the two it is, as far as it has seen.

To get every message, give the app two permissions and add it again:

```sh
teams app rsc set APP_ID --permissions ChannelMessage.Read.Group,ChatMessage.Read.Chat
```

Then remove the app from the team or chat and add it again, as in step 1. Adding it is the consent, for that team or chat only. If Microsoft Teams refuses, your organisation has switched such consent off: see [the text for channels](#for-channels-and-group-chats). OpenTeam notices the first message that does not mention it.

With these permissions the bot receives everything that people write there, and OpenTeam can read again what came while the computer slept: the last 50 posts and their replies, from Microsoft Graph. Only what a channel agent watches is read again.

The parts of the manifest that matter, if you write it yourself:

```json
"supportsChannelFeatures": "tier1",
"bots": [{ "botId": "CLIENT_ID", "scopes": ["personal", "team", "groupChat"] }],
"webApplicationInfo": { "id": "CLIENT_ID" },
"authorization": { "permissions": { "resourceSpecific": [
  { "name": "ChannelMessage.Read.Group", "type": "Application" },
  { "name": "ChatMessage.Read.Chat", "type": "Application" }
] } }
```

### Your team in a channel

Write `@OpenTeam project my-app` in a channel or group chat to connect it. After that `@OpenTeam` and a task, or `@OpenTeam @codex` and a question, starts a conversation in that thread. Only you can give work there, and the team only reads. `@OpenTeam done 3: what came out` ticks off a task that the team left for you. Everybody in the channel can read the answers. Files that are attached in a channel do not reach the bot; send them in the one-to-one chat.

## What you see while they work

One message shows who is working, the plan as a checklist (☐ to do, ☑ done) and the last three steps in plain words, with a count of the earlier ones. It is changed in place, at most every 3 seconds. At the end it becomes one line such as "12 steps · 2 files changed · 1 min 20 s". The answer comes as a new message, so your phone notifies you.

When a member asks you something and offers choices, they are buttons. You can also reply in your own words.

## When something waits elsewhere

Settings, **Phone and chat apps**, Microsoft Teams, **Also tell me in Microsoft Teams when something waits** sends you questions, things to allow and finished work that took five minutes or more, also of conversations begun on the page. Your first answer counts, wherever you give it, under the same rules as below: allowing from here needs **Say yes from Microsoft Teams**, and what may be allowed only on the computer stays so. One chat app at a time. A routine can also post its result to your chat or a project's channel (the field **Also post the result in**). When a colleague writes to the team in a channel of a project, nothing starts: it waits for your **Run** or **Ignore**, here and on the page, for 7 days, at most 20 per channel. Run is your request, with your rights in that channel. Up to six earlier lines of a thread go along with your request where the app may read every message.

## Saying yes from here

On the computer, open the page, Settings, **Phone and chat apps**, Microsoft Teams, and turn on **Say yes from Microsoft Teams**. It is off until you do. With it on, the team may ask to change files or run commands, and each such action comes to you as a card: what will be done, the whole command, who asks, the project, and **Allow once** and **Deny**. Only you can press them. After you decide, on either side, or when it expires, the card shows the result and loses its buttons.

A command that is too long to show whole (more than 2,500 characters or 40 lines), or that holds something that looks like a password, has no **Allow once** button: open the page to read all of it. Characters that hide or reorder text are written out, for example ⟨U+202E⟩.

With it off, you are only told that something waits, with the page's address.

## What it may do

- Agents only read, unless you turned on **Say yes from Microsoft Teams** (above). To let them change files in one project for a while, run this on the computer: `openteam grant --project my-app --write --door teams --expires 8h`. Nothing sent in Microsoft Teams can do that, and a grant for Slack does not count here. Only `@codex` can then make changes, because it works in a sandbox.
- No member reads the web for work from Microsoft Teams.
- `[teams] runs_per_day` in the config limits the runs per day.
- Passwords and keys are removed from replies, and a post that still seems to contain one is held back. This finds common kinds of secret, not all of them.
- Replies are stored in Microsoft Teams like any chat message. Your organisation may keep, search and read them, and they can quote your project files. Check that your organisation allows that for these files.
- `openteam teams off` disconnects at once. Messages sent while it is off are never run.

## Ask your administrator

If `teams login` says that you may not upload custom apps, or the bot cannot connect, you can forward this:

> I would like to use a small private Microsoft Teams app, a bot that only I talk to. It runs on my own computer and connects out to
> Microsoft on port 443. It has no public endpoint, requests no Microsoft Graph permissions and no single sign-on, and is not
> published to the store. Its replies can quote files from my own projects, and they are stored in Microsoft Teams like any chat message.
> I need three things:
> 1. To upload one custom app for my own account: "Upload custom apps" in an app setup policy assigned to me, and "Let users
>    interact with custom apps in preview" in the org-wide app settings. If you prefer, I send you the app package, you upload it
>    in the Microsoft Teams admin center and allow it for my account only.
> 2. To register one Microsoft Entra application with a client secret (Microsoft's Teams developer CLI does this), or that you
>    create it and give me the application id, the tenant id and the secret.
> 3. If outgoing traffic is filtered: HTTPS and WebSocket to login.microsoftonline.com, *.botapi.skype.com,
>    *.service.signalr.net and smba.trafficmanager.net.
> The bot uses the "socket mode" delivery method, which Microsoft lists as a public preview.

### For channels and group chats

Send this as well if a channel agent is to answer there:

> The same app is also to be added to one team and one group chat, where it answers questions from documents that I choose.
> It needs two resource-specific permissions, which apply only where the app is added: ChannelMessage.Read.Group and
> ChatMessage.Read.Chat. With them it receives every message of that team or chat, reads the ones it missed while my computer
> was asleep, and passes questions to an AI service, with a login that our organisation allows for this. Without them it sees only messages that mention it.
> Please either allow resource-specific consent for this app, or approve it beforehand:
>     New-MgBetaTeamAppPreapproval -TeamsAppId APP_ID -ResourceSpecificApplicationPermissionsAllowedForTeams
>     @('ChannelMessage.Read.Group') -ResourceSpecificApplicationPermissionsAllowedForChats @('ChatMessage.Read.Chat')
>     -TeamLevelSensitivityLabelCondition AnySensitivityLabel    (all on one line)
> If outgoing traffic is filtered: also HTTPS to graph.microsoft.com.
> The app must be allowed for the people who add it to the team and the chat, not only for me.

The command is from [Microsoft's page on approval](https://learn.microsoft.com/en-us/microsoftteams/preapproval-rsc-permissions), which has more options, such as limiting it to certain teams.

## If something is wrong

- `openteam teams status` shows whether it is on, linked and running, and the last problem with the connection. `openteam doctor` checks the rest. `teams app doctor` checks Microsoft's side.
- **No answer to a message**: the computer was asleep or offline. Send it again.
- **No answer in a channel**: mention `@OpenTeam`. If that works, the permission of [Every message](#every-message) is missing. If not, the app is not in that team or chat.
- **"Microsoft refused socket mode (403)"**: turn it on with `teams app update APP_ID --messaging-mode socket`. Microsoft offers it only for newly created bots, so for an older one create a new bot. If it stays, your organisation may not have it yet. It is not available in the clouds for governments.
- **"Microsoft did not accept the application id, tenant id or secret"**: the secret is wrong or has expired. `teams app auth secret create APP_ID` makes a new one; then run `openteam teams setup` again.
- **A reply says "You may have this message already"**: the connection broke while it was posted, and Microsoft Teams cannot be asked whether it arrived.
- **The code has expired, or you want to link another person**: run `openteam teams setup` again and press Enter three times to keep the values.
- **You have threads now, but replies stay outside them**: `openteam teams off`, then `openteam teams on`.
- **Remove it**: `openteam teams off`, remove the app in Microsoft Teams, and delete it in the [Developer Portal](https://dev.teams.microsoft.com/apps) and its registration in Microsoft Entra. That also makes the secret useless.

## What Microsoft allows in channels and group chats

Looked up in December 2026. *Documented* means that Microsoft's page says so. *Tried* means that we ran it: with the real SDK (2.3.1) against a stand-in for Microsoft's service. **Nothing in this table was tried in a real organisation.**

| Question | Answer | How we know |
|---|---|---|
| Does socket mode bring messages from channels and group chats? | Yes. It delivers "the same activities with the same payloads" as a public address does. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/agent-connectivity), in general words: the page names no kind of chat. The SDK does not filter by kind. Tried for a standard channel and a group chat. |
| Every message, or only when mentioned? | Only messages that mention the bot. Every message of people if the app has `ChannelMessage.Read.Group` (channels) or `ChatMessage.Read.Chat` (group chats). Messages of other bots never arrive. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/enable-receive-all-chat-messages) |
| Who has to agree? | Adding the app to the team or chat is the consent. One page says both "only administrators or resource owners" and "a team owner or member". Expect to need an owner of the team. An administrator can switch this kind of consent off or on for the organisation, or approve one app beforehand. | Documented: [consent](https://learn.microsoft.com/en-us/microsoftteams/platform/graph-api/rsc/resource-specific-consent), [approval](https://learn.microsoft.com/en-us/microsoftteams/preapproval-rsc-permissions) |
| Shared channels? | Yes, with `supportsChannelFeatures: "tier1"` in the manifest, and the app added to that channel itself, not only to its team. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/build-apps-for-shared-private-channels) |
| Private channels? | Do not count on them. The page above includes them; [another](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/channel-and-group-conversations) says that a bot cannot post messages or cards in them. | Documented, and the pages disagree |
| Does an answer stay in the thread? | In channels, yes. Group chats have no threads yet; Microsoft announces a preview. There the bot quotes the message that it answers. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/agent-chat-threads), tried |
| Can it change what it posted? Cards with buttons? Who pressed? | Yes. A pressed button arrives with the person's Microsoft Entra object id. | Documented: [changing](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/update-and-delete-bot-messages), [buttons](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions). Tried |
| How much may it send? | Per conversation 7 messages in a second, 60 in 30 seconds, 1,800 in an hour. OpenTeam waits when Microsoft says so. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/rate-limit) |
| What is lost while the computer sleeps? | Everything: a message is delivered once, to a connection that is open, and has to be accepted within 25 seconds. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/agent-connectivity) |
| Can it be read again? | From [channels](https://learn.microsoft.com/en-us/graph/api/channel-list-messages) and [group chats](https://learn.microsoft.com/en-us/graph/api/chat-list-messages), through Microsoft Graph, with the two permissions above. OpenTeam reads the last 50 posts with their replies. Not from the one-to-one chat: there is no such permission for it. | Documented. Tried against the stand-in only |
| Files in channels? | A bot gets files only in a one-to-one chat. | [Documented](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/bots-filesv4) |

A public HTTPS address would bring a delivery that Microsoft recommends for production. It would not bring more messages: which ones arrive depends on the permissions.
