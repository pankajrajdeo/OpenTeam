// Settings > Tools: tool servers (MCP) of the person, which members can be given. Only on the computer that OpenTeam runs on.
import { h } from '../../../parts/element.js';
import { count } from '../../../parts/words.js';
import { button, mainButton } from '../../../parts/button.js';
import { row, rows } from '../../../parts/row.js';
import { bones, empty, failed } from '../../../parts/notice.js';
import { pick } from '../../../parts/menu.js';
import { app } from '../../../app/state.js';
import { address, backTo, only, titled } from '../page.js';
import { having } from '../giving.js';
import { SERVICES, attempt, load, tools } from './data.js';
import { edit } from './form.js';
import { foundPage, lookElsewhere } from './found.js';
import { health } from './health.js';
import { paintServer } from './server.js';
import { signIn } from './signin.js';

const add = (e) => pick(e.currentTarget, 'Add a tool server', [
  { title: 'Bring in from other programs', about: 'Claude Code, Codex and others on this computer', act: lookElsewhere },
  { title: 'Paste a configuration', about: 'From the instructions of the tool server', act: () => { location.hash = address('tools', { do: 'paste' }); } },
  { title: 'Enter an address or a command', act: () => edit(null) },
  { heading: 'Services' },
  ...SERVICES.map((s) => ({ title: s.title, about: s.about, off: tools.all?.some((t) => t.url === s.url), act: () => edit(null, s) })),
]);

function line(t) {
  const who = having('tools', t.name);
  const off = t.tools.filter((x) => x.use === 'off').length;
  const go = t.state === 'sign_in' ? button('Sign in', () => signIn(t), { 'aria-label': `Sign in to ${t.name}` })
    : t.state === 'works' ? '' : button(t.state ? 'Try again' : 'Try', async () => { go.disabled = true; go.textContent = 'Trying'; await attempt(t.name); }, { 'aria-label': `Try ${t.name}` });
  return row({ title: h('a', { class: 'open', href: address('tools', { of: t.name }), 'data-of': t.name }, t.name),
    about: [t.about ? h('span', {}, t.about) : '', h('span', {}, health(t), t.tools.length ? ` · ${count(t.tools.length, 'tool')}${off ? `, ${off} off` : ''}` : '', ` · ${who.length ? who.join(', ') : 'No member has it'}`)], end: go });
}

export const title = (at) => ({ bring: 'Bring in from other programs', paste: 'Paste a configuration' }[at.do] ?? at.of ?? 'Tools');
export const enter = () => { if (!app.me.device) load(); };

export function draw(at) {
  if (app.me.device) return [titled('Tools'), only('Tool servers are added and changed')];
  if (['bring', 'paste'].includes(at.do)) return [foundPage(at.do)];
  if (at.of && tools.all) { const box = h('div', {}); paintServer(box, at.of); return [...box.childNodes]; }
  const start = () => mainButton('Add', add, { 'aria-label': 'Add a tool server', 'aria-haspopup': 'menu' });
  return [
    at.of ? backTo('tools', 'Tools') : backTo('crew', 'Crew'), titled(at.of ?? 'Tools', tools.all && !at.of ? start() : ''),
    tools.error ? failed(tools.error, load) : !tools.all ? bones('Loading the tool servers') : [
      h('p', { class: 'quiet' }, 'Tool servers (MCP) let members use other services, such as an issue tracker or a database. Add one here, then give it to the members who need it.'),
      tools.all.length ? rows(tools.all.map(line)) : empty('No tool server yet', 'If you use some in Claude Code or Codex already, you can take them over with their keys.', button('Bring in from other programs', lookElsewhere))],
  ];
}
