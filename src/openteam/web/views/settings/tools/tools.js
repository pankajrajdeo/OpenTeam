// Settings > Tools: tool servers (MCP) of the person, which members can be given. Only on the computer that OpenTeam runs on.
import { h } from '../../../parts/element.js';
import { count } from '../../../parts/words.js';
import { button } from '../../../parts/button.js';
import { row, rows } from '../../../parts/row.js';
import { bones, failed } from '../../../parts/notice.js';
import { pick } from '../../../parts/menu.js';
import { app } from '../../../app/state.js';
import { address, only, headed, part } from '../page.js';
import { having } from '../giving.js';
import { attempt, load, markOf, nameOf, tools } from './data.js';
import { edit } from './form.js';
import { foundPage, lookElsewhere } from './found.js';
import { health } from './health.js';
import { gallery } from './services.js';
import { paintServer } from './server.js';
import { signIn } from './signin.js';

// What is not in the list of services: an address or a command of one's own, a pasted configuration, or what another program has.
const custom = (e) =>
  pick(e.currentTarget, 'Add another service', [
    {
      title: 'Enter an address or a command',
      about: 'Any tool server (MCP), also one of your own',
      act: () => edit(null),
    },
    {
      title: 'Paste a configuration',
      about: 'From the instructions of the tool server',
      act: () => {
        location.hash = address('tools', { do: 'paste' });
      },
    },
    {
      title: 'Bring in from other programs',
      about: 'Claude Code, Codex and others on this computer',
      act: lookElsewhere,
    },
  ]);

function line(t) {
  const who = having('tools', t.name);
  const off = t.tools.filter((x) => x.use === 'off').length;
  const go =
    t.state === 'sign_in'
      ? button('Sign in', () => signIn(t), { 'aria-label': `Sign in to ${t.name}` })
      : t.state === 'works'
        ? ''
        : button(
            t.state ? 'Try again' : 'Try',
            async () => {
              go.disabled = true;
              go.textContent = 'Trying';
              await attempt(t.name);
            },
            { 'aria-label': `Try ${t.name}` },
          );
  return row({
    front: markOf(t),
    title: h('a', { class: 'open', href: address('tools', { of: t.name }), 'data-of': t.name }, nameOf(t)),
    about: [
      t.about ? h('span', {}, t.about) : '',
      h(
        'span',
        {},
        health(t),
        t.tools.length ? ` · ${count(t.tools.length, 'tool')}${off ? `, ${off} off` : ''}` : '',
        ` · ${who.length ? who.join(', ') : 'No member has it'}`,
      ),
    ],
    end: go,
  });
}

export const title = (at) =>
  ({ bring: 'Bring in from other programs', paste: 'Paste a configuration' })[at.do] ?? at.of ?? 'Tools';
export const enter = () => {
  if (!app.me.device) load();
};

export function draw(at) {
  if (app.me.device) return [headed('Tools'), only('Tool servers are added and changed')];
  if (['bring', 'paste'].includes(at.do)) return [foundPage(at.do)];
  if (at.of && tools.all) {
    const box = h('div', {});
    paintServer(box, at.of);
    return [...box.childNodes];
  }
  const other = h(
    'details',
    { class: 'more', 'data-key': 'advanced' },
    h('summary', {}, 'Advanced'),
    button('Add another service', custom, { 'aria-haspopup': 'menu' }),
  );
  return [
    headed(
      'Tools',
      'The services your team can work with. A member uses only what you give it, and asks before it changes something there.',
    ),
    tools.error
      ? failed(tools.error, load)
      : !tools.all
        ? bones('Loading the tools')
        : [tools.all.length ? part('Connected', '', rows(tools.all.map(line))) : '', gallery(() => edit(null)), other],
  ];
}
