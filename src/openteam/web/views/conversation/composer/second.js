// "Second opinion", below the message box: two of different programs answer the same message, each on their own, and check each other.
// It is the way "Check each other", one press away. Names that stand in the text already are kept.
import { $, h, icon } from '../../../parts/element.js';
import { label, list } from '../../../parts/words.js';
import { app, mayLead, named, ready } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { signedOut } from '../../settings/programs/install.js';
import { asking } from '../first.js';
import { addressed, mine } from '../compose.js';
import { people } from '../talk.js';
import { address } from './choosers.js';

const able = (harness) => ready().includes(harness) && !signedOut(harness) && mayLead(harness); // one at an address hands in nothing that could be compared
// The members first; a program without a name only where no member works with it.
const everyone = () => [
  ...named().filter((m) => able(m.harness)),
  ...ready()
    .filter((n) => able(n) && !named().some((m) => m.harness === n))
    .map((n) => ({ name: n, harness: n })),
];

// The two, the first of them named by the person if there is a name in the text. Null where there are no two.
export function couple(names = []) {
  const all = everyone();
  const one = names.length ? people().find((p) => p.name.toLowerCase() === names[0] && able(p.harness)) : all[0];
  const two = one && all.find((p) => p.harness !== one.harness);
  return two ? [one.name.toLowerCase(), two.name.toLowerCase()] : null;
}

export function lacks() {
  if (asking().length) return 'Still looking for your AI programs. Try again in a moment.';
  const here = [...new Set(everyone().map((p) => p.harness))];
  return `A second opinion needs two different AI programs. ${here.length ? `Only ${list(here.map(label))} is ready here.` : 'None is ready here.'}`;
}

const isOn = () => addressed().way === 'deliberation';

export function second(on = true) {
  const now = mine();
  const { to, team } = addressed();
  const names = team || to[0] === 'crew' ? [] : to;
  if (!on) {
    Object.assign(now, { pair: false, way: null, lacks: false });
    if (names.length) address([]);
  } else if (names.length > 1) Object.assign(now, { way: 'deliberation', lacks: false });
  else if (couple(names)) {
    Object.assign(now, { pair: true, way: null, lacks: false });
    if (team || to.length > names.length) address([]);
  } else now.lacks = !now.lacks;
  hooks.redraw();
}

export function pressSecond(e) {
  second(!isOn());
  if (e.detail && matchMedia('(pointer: fine)').matches) $('text').focus();
}

export function drawSecond() {
  const el = $('second');
  el.hidden = !app.me || !ready().length || !!addressed().question;
  if (!el.childElementCount) el.append(h('span', {}, icon('two', 's'), h('span', { class: 'cut' }, 'Second opinion')));
  const on = isOn();
  el.setAttribute('aria-pressed', String(on));
  el.title = on
    ? 'One answer again'
    : couple()
      ? 'Two AIs answer on their own, check each other, and show where they differ'
      : lacks();
}
