// What Microsoft Teams needs, in steps with commands to copy. The page of the app and the form of a channel agent both show it.
import { h } from '../../parts/element.js';
import { copyButton } from '../../parts/button.js';

export const command = (text) =>
  h(
    'div',
    { class: 'copyline' },
    h('pre', { class: 'copied', tabindex: '0', 'aria-label': 'Command to copy' }, text),
    copyButton(text),
  );
const folded = (key, title, ...content) =>
  h('details', { class: 'more', 'data-key': key }, h('summary', {}, title), h('div', { class: 'stacked' }, content));

export const toAdministrator = () => {
  const text = `I would like to use a small private Microsoft Teams app, a bot that only I talk to. It runs on my own computer and connects out to Microsoft on port 443. It has no public endpoint, requests no Microsoft Graph permissions and no single sign-on, and is not published to the store. Its replies can quote files from my own projects, and they are stored in Microsoft Teams like any chat message. I need three things:

1. To upload one custom app for my own account: "Upload custom apps" in an app setup policy assigned to me, and "Let users interact with custom apps in preview" in the org-wide app settings. If you prefer, I send you the app package, you upload it in the Microsoft Teams admin center and allow it for my account only.
2. To register one Microsoft Entra application with a client secret (the Microsoft Teams developer CLI does this), or that you create it and give me the application id, the tenant id and the secret.
3. If outgoing traffic is filtered: HTTPS and WebSocket to login.microsoftonline.com, *.botapi.skype.com, *.service.signalr.net and smba.trafficmanager.net.`;
  return folded(
    'administrator',
    'If you may not add apps in Microsoft Teams',
    h('p', { class: 'quiet' }, 'Your administrator can allow it. You can send this text.'),
    h(
      'div',
      { class: 'copyline' },
      h('p', { class: 'copied letter', tabindex: '0' }, text),
      copyButton(text, 'Copy the text'),
    ),
  );
};

export const addToTeam = () =>
  folded(
    'add',
    'How to add OpenTeam to a team or a group chat',
    h(
      'p',
      { class: 'quiet' },
      'Find the id of your app, then let the second command print its link. Open the link, press Add, choose the team or chat, and press Go. An owner of the team may have to do it.',
    ),
    command('teams app list'),
    command('teams app get APP_ID --install-link'),
    h('p', { class: 'quiet' }, 'If teams and group chats are not offered there, run this and add it again.'),
    command('teams app update APP_ID --scopes personal,team,groupChat'),
  );

export const everyMessage = () =>
  folded(
    'every',
    'How to let every message arrive',
    h(
      'p',
      { class: 'quiet' },
      'Give the app two permissions. Then remove it from the team or chat and add it again: that is the consent, and it counts only there. If Microsoft Teams refuses, your organization has switched such consent off, and an administrator can allow it.',
    ),
    command('teams app rsc set APP_ID --permissions ChannelMessage.Read.Group,ChatMessage.Read.Chat'),
    h('p', { class: 'quiet' }, 'OpenTeam then also reads what came while this computer slept.'),
  );
