// The first time, under the message box: which programs are ready here, what helps where one is not, and one press for a first team.
import { h } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button, linkButton } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { label } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { logins } from '../settings/limits.js';
import { ask, missing, signIn, signedOut } from '../settings/programs/install.js';

// A member for each program, with a part that suits it. Name, part and model can be changed under Team.
const STARTERS = {
  claude: ['Ada', 'Plans the work, reads before anything is changed, and checks what others made'],
  codex: ['Grace', 'Writes and repairs code, and runs the tests'],
  antigravity: ['Lin', 'Pages, pictures and long documents'],
};
const able = () => ready().filter((n) => STARTERS[n] && !signedOut(n));

export const isFirst = () => !!app.me && !app.me.device && !named().length;
export const firstSign = () => [able(), Object.values(app.me?.harnesses ?? {}).map((s) => s.reason), !!logins.data || !!logins.error, missing().map((p) => p.name), Object.keys(STARTERS).filter(signedOut), trouble];

// One that is on this computer: ready, or what it needs.
function program(name) {
  const now = app.me.harnesses[name];
  const [says, help] = now.off ? [state('stopped', 'Switched off'), h('a', { class: 'b low', href: '#settings=programs' }, 'Switch on')]
    : !now.ok ? [state('failed', now.reason ?? 'It does not start'), '']
      : !logins.data && !logins.error ? [state('doing', 'Checking the sign-in'), '']
        : signedOut(name) ? [state('yours', 'Not signed in'), button('Sign in', () => enter(name), { class: 'low', 'aria-label': `Sign in to ${label(name)}` })] : [state('done', 'Ready'), ''];
  return h('li', {}, brand(name), h('b', {}, label(name)), says, help);
}
const offer = (p) => h('li', {}, brand(p.name), h('b', {}, p.plan), h('span', { class: 'quiet small' }, `${p.label}, by ${p.maker}`), button('Install', () => ask(p), { class: 'low', 'aria-label': `Install ${p.label}` }));

let trouble = '';
async function enter(name) {
  trouble = '';
  try { await signIn(name); } catch (error) { trouble = error.message; }
  hooks.redraw();
}

async function begin(names, go) {
  trouble = '';
  go.disabled = true;
  try {
    for (const harness of names) await api('/api/members', { name: STARTERS[harness][0], harness, role: STARTERS[harness][1] });
  } catch (error) { trouble = error.message; }
  await hooks.reload();
  hooks.redraw();
}

const wrongNow = () => (trouble ? h('p', { class: 'error', role: 'alert' }, trouble) : '');

export function firstTeam() {
  const known = !!logins.data || !!logins.error;
  if (!known) logins.load().then(() => hooks.redraw());
  const gone = missing();
  const here = Object.keys(STARTERS).filter((n) => app.me.harnesses[n] && !gone.some((p) => p.name === n) && (known || app.me.harnesses[n].ok));
  if (!here.length) {
    return h('section', { class: 'first-run', 'aria-label': 'Your team' }, !known ? h('p', { role: 'status' }, state('doing', 'Looking which programs are on this computer'))
      : [h('h3', {}, 'Which of these do you pay for?'), h('p', { class: 'quiet' }, 'Your team works with a subscription you already have. One is enough.'), h('ul', {}, gone.map(offer)), wrongNow()]);
  }
  const names = known ? able() : [];
  const go = names.length ? button(names.length > 1 ? `Make a team of ${names.length}` : `Make ${label(names[0])} a member`, () => begin(names, go), { class: 'main' }) : '';
  return h('section', { class: 'first-run', 'aria-label': 'Your team' },
    h('h3', {}, 'Your team works with the programs and subscriptions you have'),
    h('ul', {}, here.map(program)),
    h('div', { class: 'acts' }, go, h('a', { class: 'b plain', href: '#settings=crew&do=new' }, 'Choose the members myself'), h('a', { class: 'b plain', href: '#settings=programs' }, 'Use another agent')),
    gone.length ? h('p', { class: 'others quiet small' }, h('span', {}, `Do you also have ${gone.map((p) => p.plan).join(' or ')}?`), gone.map((p) => linkButton(`Install ${p.label}`, () => ask(p)))) : '',
    wrongNow());
}
