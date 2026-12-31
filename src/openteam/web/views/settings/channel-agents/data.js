// The channel agents as the page knows them, and what differs from one chat app to the next.
import { h } from '../../../parts/element.js';
import { app } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { act, source } from '../page.js';

export const desk = source('/api/desk');

// where: how a channel comes into the list. team: the channel where the people who decide are asked. ids: how one finds a person.
export const APPS = {
  slack: {
    name: 'Slack',
    where: 'Send /invite @OpenTeam in the channel, and it is listed here.',
    team: 'Choose a private channel.',
    ids: 'In Slack open a profile, then the three dots, then Copy member ID.',
  },
  teams: {
    name: 'Microsoft Teams',
    option: 'Microsoft Teams (preview)',
    where: 'Add the OpenTeam app to the team or group chat, and it is listed here.',
    team: 'Choose a group chat, or a channel that only these people can read.',
    ids: 'People are listed here after they wrote there and mentioned OpenTeam. An administrator finds the object ID of anyone else in Microsoft Entra, under Users.',
  },
  telegram: {
    name: 'Telegram',
    option: 'A Telegram group',
    where:
      'In BotFather send /setprivacy and choose Disable. Add the bot to the group and write one message there, and it is listed here.',
    team: 'Choose a private group.',
    ids: 'People are listed here after they wrote in that group.',
  },
};

export async function load() {
  const data = await desk.load();
  if (data && data.waiting.length !== (app.me.questions ?? 0)) hooks.reload(); // the list of conversations counts them too
}
// Something is done at one place; what went wrong is said there.
export const send = (key, path, body) =>
  act(
    key,
    async () => {
      const reply = await api(path, body);
      if (reply?.note) throw new Error(reply.note);
    },
    load,
  );

export const shownName = (kind, c) =>
  kind === 'slack' ? `#${c.name}` : c.kind === 'private' ? `${c.name} (private)` : c.name;
export function channelName(kind, id) {
  const found = desk.data.apps[kind].channels.find((c) => c.id === id);
  return found ? shownName(kind, found) : id;
}
// Somebody in Microsoft Teams is a long object ID. Its beginning tells two people with the same name apart.
export const personName = (kind, id, name) =>
  kind !== 'teams'
    ? name
      ? `${name} (${id})`
      : id
    : `${name || 'Somebody'} (${id.slice(0, 8)}…${id.includes('@') ? ', from another organization' : ''})`;

export const quotes = (list) =>
  h(
    'ul',
    { class: 'quotes' },
    list.map((s) =>
      h(
        'li',
        {},
        h('code', {}, s.path),
        s.ok ? '' : h('span', { class: 'error' }, ` ${s.problem}`),
        s.quote ? h('blockquote', { dir: 'auto' }, s.quote) : '',
      ),
    ),
  );
