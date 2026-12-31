// The first time: which AI programs are ready here and what helps where one is not. The first team is made by the first task, see starters.js.
import { h } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { label } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { logins } from '../settings/limits.js';

// A member for each program, with a part that suits it. Name, part and model can be changed under Team.
export const STARTERS = {
  claude: ['Ada', 'Plans the work, reads closely, and checks what others made'],
  codex: ['Grace', 'Does the work, in text or in code, and tries out whether it holds'],
  antigravity: ['Lin', 'Long documents, pictures and pages'],
};
const HOME = { claude: 'https://code.claude.com/docs/en/setup', codex: 'https://developers.openai.com/codex/cli', antigravity: 'https://antigravity.google/' };

export const signedOut = (name) => { const own = logins.data?.harnesses.find((a) => a.name === name)?.logins ?? []; return own.length > 0 && own.every((l) => l.identity?.signed_in === false); };
export const able = () => ready().filter((n) => STARTERS[n] && !signedOut(n));

export const isFirst = () => !!app.me && !app.me.device && !named().length;

function program(name) {
  const now = app.me.harnesses[name];
  const [says, help] = !now?.ok ? [state('failed', now?.off ? 'Switched off' : now?.reason ?? 'Not found here'), now?.off ? h('a', { class: 'b low', href: '#settings=programs' }, 'Switch on') : h('a', { class: 'b low', href: HOME[name], target: '_blank', rel: 'noreferrer' }, 'How to install')]
    : signedOut(name) ? [state('yours', 'Not signed in'), h('a', { class: 'b low', href: '#settings=usage' }, 'Sign in')] : [state('done', 'Ready'), ''];
  return h('li', {}, brand(name), h('b', {}, label(name)), says, help);
}

/* ---------- whether there is an AI to work with ---------- */

// Whether one is signed in is known only after a look. A phone cannot look, and takes what the computer says.
export const known = () => !!app.me && (!!app.me.device || !!logins.data || !!logins.error);
let looks = null;
export const look = () => { if (!known()) looks ??= logins.load().then(() => { looks = null; hooks.redraw(); }); };
export const connects = () => known() && !ready().some((n) => !signedOut(n));
export const connectSign = () => [able(), Object.values(app.me?.harnesses ?? {}).map((s) => s.reason)];
// The person was elsewhere to install one or to sign in.
document.addEventListener('visibilitychange', () => { if (!document.hidden && connects()) { hooks.reload(); logins.load(); } });

// With `back` the person has one and wants a second.
export function connect(back) {
  if (app.me.device) return h('p', { class: 'first-run' }, 'Do this on the computer where OpenTeam runs. Then this page goes on by itself.');
  return h('section', { class: 'first-run', 'aria-label': back ? 'A second AI' : 'Programs' },
    h('h3', {}, back ? 'Connect a second AI, and the two can check each other' : 'Which of these do you pay for? One is enough. With two, they can check each other.'),
    h('ul', {}, Object.keys(STARTERS).map(program)),
    h('div', { class: 'acts' }, back ? button('Back to the tasks', back) : '', h('a', { class: 'b plain', href: '#settings=programs' }, 'Use another program')));
}
