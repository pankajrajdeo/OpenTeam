// Settings > Tools: tool servers (MCP) of the person, which members can be given. Only on the computer that OpenTeam runs on.
import { h } from '../../../parts/element.js';
import { count } from '../../../parts/words.js';
import { button, mainButton } from '../../../parts/button.js';
import { row, rows } from '../../../parts/row.js';
import { bones, empty, failed } from '../../../parts/notice.js';
import { pick } from '../../../parts/menu.js';
import { app } from '../../../app/state.js';
import { address, inside, titled } from '../inside.js';
import { having } from '../giving.js';
import { addSection } from '../settings.js';
import { SERVICES, attempt, load, page, tools } from './data.js';
import { edit } from './form.js';
import { lookElsewhere, paintBring, paintPaste } from './found.js';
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

function paint(box, at) {
  if (at.do === 'bring') { paintBring(box); return; }
  if (at.do === 'paste') { paintPaste(box); return; }
  if (at.of && tools.all) { paintServer(box, at.of); return; }
  box.append(titled(at.of ?? 'Tools', at.of || (!tools.all && tools.error) ? '' : mainButton('Add', add, { 'aria-label': 'Add a tool server', 'aria-haspopup': 'menu' })));
  if (tools.error) { box.append(failed(tools.error, load)); return; }
  if (!tools.all) { box.append(bones('Loading the tool servers')); return; }
  box.append(h('p', {}, 'Tool servers (MCP) let members use other services, such as an issue tracker or a database. Add one here, then give it to the members who need it.'));
  if (tools.all.length) box.append(rows(tools.all.map(line)));
  else box.append(empty('No tool server yet', 'If you use some in Claude Code or Codex already, you can take them over with their keys.', button('Bring in from other programs', lookElsewhere)));
}

const pages = inside('tools', paint);
page.again = () => { if (!new URLSearchParams(location.hash.slice(1)).has('do')) pages.again(); };

addSection({ id: 'tools', title: 'Tools', order: 13, live: false, draw(box) {
  if (app.me.device) return box.append(h('h2', {}, 'Tools'), h('p', {}, 'Tool servers are added and changed on the computer that OpenTeam runs on.'));
  pages.open(box);
  load();
} });
