// The first time, under the message box: which programs are ready here, what helps where one is not, and one press for a first team.
import { h } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { label } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { logins } from '../settings/limits.js';

// A member for each program, with a part that suits it. Name, part and model can be changed under Team.
const STARTERS = {
  claude: ['Ada', 'Plans the work, reads before anything is changed, and checks what others made'],
  codex: ['Grace', 'Writes and repairs code, and runs the tests'],
  antigravity: ['Lin', 'Pages, pictures and long documents'],
};
const HOME = { claude: 'https://code.claude.com/docs/en/setup', codex: 'https://developers.openai.com/codex/cli', antigravity: 'https://antigravity.google/' };

export const signedOut = (name) => { const own = logins.data?.harnesses.find((a) => a.name === name)?.logins ?? []; return own.length > 0 && own.every((l) => l.identity?.signed_in === false); };
const able = () => ready().filter((n) => STARTERS[n] && !signedOut(n));

export const isFirst = () => !!app.me && !app.me.device && !named().length;
export const firstSign = () => [able(), Object.values(app.me?.harnesses ?? {}).map((s) => s.reason), trouble];

function program(name) {
  const now = app.me.harnesses[name];
  const [says, help] = !now?.ok ? [state('failed', now?.off ? 'Switched off' : now?.reason ?? 'Not found here'), now?.off ? h('a', { class: 'b low', href: '#settings=programs' }, 'Switch on') : h('a', { class: 'b low', href: HOME[name], target: '_blank', rel: 'noreferrer' }, 'How to install')]
    : signedOut(name) ? [state('yours', 'Not signed in'), h('a', { class: 'b low', href: '#settings=usage' }, 'Sign in')] : [state('done', 'Ready'), ''];
  return h('li', {}, brand(name), h('b', {}, label(name)), says, help);
}

let trouble = '';
async function begin(names, go) {
  trouble = '';
  go.disabled = true;
  try {
    for (const harness of names) await api('/api/members', { name: STARTERS[harness][0], harness, role: STARTERS[harness][1] });
  } catch (error) { trouble = error.message; }
  await hooks.reload();
  hooks.redraw();
}

export function firstTeam() {
  if (!logins.data && !logins.error) logins.load().then(() => hooks.redraw());
  const names = able();
  const go = names.length ? button(names.length > 1 ? `Make a team of ${names.length}` : `Make ${label(names[0])} a member`, () => begin(names, go), { class: 'main' }) : '';
  return h('section', { class: 'first-run', 'aria-label': 'Your team' },
    h('h3', {}, 'Your team works with the programs and subscriptions you have'),
    h('ul', {}, Object.keys(STARTERS).map(program)),
    h('div', { class: 'acts' }, go, h('a', { class: 'b plain', href: '#settings=crew&do=new' }, 'Choose the members myself'), h('a', { class: 'b plain', href: '#settings=programs' }, 'Use another agent')),
    trouble ? h('p', { class: 'error', role: 'alert' }, trouble) : '');
}
