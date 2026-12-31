# Talk to OpenTeam from Microsoft Teams (preview)

Write to a bot in a one-to-one chat in Microsoft Teams, on any device. A [channel agent](channel-agents.md) can also answer other people in a channel or group chat. The bot runs on your own computer and connects out to Microsoft, so it needs no public address.

**Read this first.**

- **It is a preview.** Microsoft calls this connection, *socket mode*, a [public preview](https://learn.microsoft.com/en-us/microsoftteams/platform/agents-in-teams/agent-connectivity) for development and testing. It may change or stop working.
- **Nothing is delivered later.** A message sent while the computer is asleep, off or offline is lost for the bot. Send it again.
- **You need a Microsoft 365 work or school account** that may upload custom apps. An administrator may have to allow it: [what to ask for](#ask-your-administrator). Do not count on a personal account.
- **It has not been tried in a real organisation.** It was tested with Microsoft's SDK against a stand-in for its service.

## Set it up

Microsoft's SDK adds about 30 packages to OpenTeam's own folder. Step 3 can also be done on the page, under Settings > Phone and chat apps > Microsoft Teams.

1. Install Microsoft's Teams command line (needs Node.js 22.12 or later) and sign in with your work or school account. It says whether you may upload custom apps ("Sideloading").

   ```sh
   npm install -g "@microsoft/teams.cli@>=3.1.0"
   teams login
   ```

2. Create the bot (no Azure subscription needed). It prints `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID` and a link that installs the app.

   ```sh
   teams app create --name OpenTeam --messaging-mode socket --sign-in-audience myOrg
   ```

3. Run `openteam teams setup` and enter the three values. OpenTeam checks them and shows a code.
4. Open the installation link and add the app. Run `openteam teams on`.
5. In the chat with **OpenTeam**, send `link` and the code within ten minutes. After five wrong tries you need a new code.

The bot answers "Linked". From now on it works only for you.

## Use it

| You write | What happens |
|---|---|
| any message | Work for your team. The lead answers, and asks others if that helps |
| `project my-app` | New conversations work in this project. `project none` works without a folder |
| `my-app: why does the login test fail?` | A new conversation in the project `my-app` |
| `@codex is that right?` | Goes straight to Codex. Also `@claude`, `@antigravity`, `@team` (the lead), or several |
| `stop` | Stops the work of this conversation |
| `status`, `conversations`, `projects`, `help` | What is running, recent conversations, projects, this list and the limits |

Type names as plain words. A member's name stands in bold above what it says.

**Files.** An attached file is given to the team (the app's manifest needs `supportsFiles`; not tried in a real organisation). Attach pictures as files; pasted ones are not read. Pictures up to 1 MB that members show appear in the chat; other files stay on the page.

**Conversations.** If your chat has [threads](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/agent-chat-threads) (another Microsoft preview), each new message starts a conversation. If not, the whole chat is one conversation; `project NAME` or `my-app: ...` starts a new one, and quoting one of the bot's messages goes back to an older one.

To continue a conversation that you started on the computer, run `openteam share ID --door teams` there. A conversation can be in one chat app at a time (`--off` takes it out).

## Progress, approvals and permissions

[In every chat app](guide.md#in-every-chat-app) says what you see while they work, how to say yes, how to let them change files, and what is private. For Teams, turn on **Say yes from Microsoft Teams** under Settings > Phone and chat apps > Microsoft Teams. Your organisation may keep, search and read what is posted, and replies can quote your project files, so check that this is allowed. `openteam teams off` disconnects at once; messages sent while it is off are never run.

## In a channel or a group chat

The bot does nothing there until you set up a [channel agent](channel-agents.md) or connect the channel to a project.

1. `teams app get APP_ID --install-link` prints the app's link (`teams app list` shows the id). Open it, press **Add**, choose the team or group chat and press **Go**. Do the same where your team is asked. An owner of the team may have to do it.
2. Open Settings > Phone and chat apps > Channel agents, press **New channel agent** and choose **Microsoft Teams (preview)**.
3. Under **Where they are asked** choose a group chat or a standard channel. Everybody who can read it sees the drafts. Do not count on private channels: Microsoft's pages disagree on whether a bot can post there.
4. People can be chosen as deciders after they wrote there once and mentioned `@OpenTeam`. They are recognised by their Microsoft Entra object id, never by name.

If your app does not offer teams and group chats: `teams app update APP_ID --scopes personal,team,groupChat`, then add it again.

### Every message

The bot gets only messages that mention `@OpenTeam`, so questions and replies such as `ok` must begin with it (buttons work without). To get every message, give the app two permissions:

```sh
teams app rsc set APP_ID --permissions ChannelMessage.Read.Group,ChatMessage.Read.Chat
```

Then remove the app from the team or chat and add it again. Adding it is the consent, for that team or chat only. If Teams refuses, your organisation has switched this off: [send this text](#for-channels-and-group-chats). With these permissions the bot receives everything people write there, and after the computer slept reads again the last 50 posts and their replies that a channel agent watches.

If you write the manifest yourself:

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

Write `@OpenTeam project my-app` in a channel or group chat to connect it. Then `@OpenTeam` and a task starts a conversation in that thread. Only you can give work there, the team only reads, and everybody in the channel can read the answers. A colleague who writes to the team starts nothing: it waits for your **Run** or **Ignore**, here and on the page, for 7 days, at most 20 per channel. `@OpenTeam done 3: what came out` ticks off a task that the team left for you. Files attached in a channel do not reach the bot; send them in the one-to-one chat.

### What to expect

- Shared channels need `supportsChannelFeatures: "tier1"` and the app added to that channel itself.
- Group chats have no threads; the bot quotes the message that it answers.
- Messages of other bots never arrive.

## Ask your administrator

If `teams login` says that you may not upload custom apps, or the bot cannot connect, forward this:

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

Send this as well if a channel agent is to answer there ([Microsoft's page on approval](https://learn.microsoft.com/en-us/microsoftteams/preapproval-rsc-permissions) has more options):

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

## If something is wrong

- `openteam teams status` shows whether it is on, linked and running, and the last problem. `openteam doctor` checks the rest; `teams app doctor` checks Microsoft's side.
- **No answer**: the computer was asleep or offline. Send it again.
- **No answer in a channel**: mention `@OpenTeam`. If that works, the permission of [Every message](#every-message) is missing. If not, the app is not in that team or chat.
- **"Microsoft refused socket mode (403)"**: run `teams app update APP_ID --messaging-mode socket`. Microsoft offers it only for newly created bots, so create a new bot for an older one. It may not be available to your organisation yet, and is not in government clouds.
- **"Microsoft did not accept the application id, tenant id or secret"**: make a new secret with `teams app auth secret create APP_ID`, then run `openteam teams setup` again.
- **"You may have this message already"**: the connection broke while a reply was posted.
- **The code has expired, or you want to link another person**: run `openteam teams setup` again and press Enter three times to keep the values.
- **Replies stay outside your new threads**: `openteam teams off`, then `openteam teams on`.
- **Remove it**: `openteam teams off`, remove the app in Teams, and delete it in the [Developer Portal](https://dev.teams.microsoft.com/apps) and its registration in Microsoft Entra. That also makes the secret useless.
