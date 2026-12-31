// The first time: which AI programs are ready here and what helps where one is not. The first team is made by the first task, see starters.js.
import { h } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { label } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { logins } from '../settings/limits.js';
import { ask, missing, signIn, signedOut } from '../settings/programs/install.js';

// A member for each program, with a part that suits it. Name, part and model can be changed under Team.
export const STARTERS = {
  claude: ['Ada', 'Plans the work, reads closely, and checks what others made'],
  codex: ['Grace', 'Does the work, in text or in code, and tries out whether it holds'],
  antigravity: ['Lin', 'Long documents, pictures and pages'],
};
export const able = () => ready().filter((n) => STARTERS[n] && !signedOut(n));

export const isFirst = () => !!app.me && !app.me.device && !named().length;

// One that is on this computer: ready, or what it needs.
function program(name) {
  const now = app.me.harnesses[name];
  const [says, help] = now.off
    ? [state('stopped', 'Switched off'), h('a', { class: 'b low', href: '#settings=programs' }, 'Switch on')]
    : !now.ok
      ? [state('failed', now.reason ?? 'It does not start'), '']
      : !logins.data && !logins.error
        ? [state('doing', 'Checking the sign-in'), '']
        : signedOut(name)
          ? [
              state('yours', 'Not signed in'),
              button('Sign in', () => enter(name), { class: 'low', 'aria-label': `Sign in to ${label(name)}` }),
            ]
          : [state('done', 'Ready'), ''];
  return h('li', {}, brand(name), h('b', {}, label(name)), says, help);
}
const offer = (p) =>
  h(
    'li',
    {},
    brand(p.name),
    h('b', {}, p.plan),
    h('span', { class: 'quiet small' }, `${p.label}, by ${p.maker}`),
    button('Install', () => ask(p), { class: 'low', 'aria-label': `Install ${p.label}` }),
  );

/* ---------- whether there is an AI to work with ---------- */

// Whether one is signed in is known only after a look. A phone cannot look, and takes what the computer says.
export const known = () => !!app.me && (!!app.me.device || !!logins.data || !!logins.error);
let looks = null;
export const look = () => {
  if (!known())
    looks ??= logins.load().then(() => {
      looks = null;
      hooks.redraw();
    });
};
export const connects = () => known() && !ready().some((n) => !signedOut(n));
export const connectSign = () => [
  able(),
  Object.values(app.me?.harnesses ?? {}).map((s) => s.reason),
  missing().map((p) => p.name),
  Object.keys(STARTERS).filter(signedOut),
  trouble,
];
// The person was elsewhere to install one or to sign in.
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && connects()) {
    hooks.reload();
    logins.load();
  }
});

let trouble = '';
async function enter(name) {
  trouble = '';
  try {
    await signIn(name);
  } catch (error) {
    trouble = error.message;
  }
  hooks.redraw();
}

export const looking = () =>
  h(
    'section',
    { class: 'first-run', 'aria-label': 'Programs' },
    h('p', { role: 'status' }, state('doing', 'Looking which programs are on this computer')),
  );

// One list: what is on this computer, then what can be installed. With `back` the person has one and wants a second.
export function connect(back) {
  if (app.me.device)
    return h(
      'p',
      { class: 'first-run' },
      'Open OpenTeam on the computer where it runs, and sign in there. Then this page goes on by itself.',
    );
  const gone = missing();
  const here = Object.keys(STARTERS).filter((n) => app.me.harnesses[n] && !gone.some((p) => p.name === n));
  return h(
    'section',
    { class: 'first-run', 'aria-label': back ? 'A second AI' : 'Programs' },
    back ? h('h3', {}, 'With a second AI, the two can check each other') : '',
    h(
      'p',
      { class: 'quiet' },
      back
        ? 'Connect another subscription that you already have.'
        : 'Your team works with a subscription you already have. One is enough. Two can check each other.',
    ),
    h('ul', {}, here.map(program), gone.map(offer)),
    trouble ? h('p', { class: 'error', role: 'alert' }, trouble) : '',
    h(
      'div',
      { class: 'acts' },
      back ? button('Back to the tasks', back, { class: 'plain' }) : '',
      h('a', { class: 'b plain', href: '#settings=programs' }, 'Use another agent'),
    ),
  );
}
