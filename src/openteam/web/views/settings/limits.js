// What is left of each account: said at the upper right when one comes near its limit, and read by the pages of the settings.
import { $, h } from '../../parts/element.js';
import { clock, compact, date, label, list, weekday } from '../../parts/words.js';
import { brand } from '../../parts/brand.js';
import { meter } from '../../parts/meter.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { act, address, line, source, wrongAt } from './page.js';
import { toggle } from '../../parts/choice.js';

export const usage = source('/api/usage');
export const logins = source('/api/logins'); // only the computer itself may read it

export const pace = source('/api/pause');

const money = new Intl.NumberFormat('en', { style: 'currency', currency: 'USD' });
const isToday = (t) => new Date(t * 1000).toDateString() === new Date().toDateString();

export function moment(t) {
  const at = new Date(t * 1000);
  if (isToday(t)) return clock.format(at);
  return Math.abs(at - Date.now()) < 6 * 86400000 ? `${weekday.format(at)} ${clock.format(at)}` : date.format(at);
}
export const onOrAt = (t) => `${isToday(t) ? 'at ' : ''}${moment(t)}`;
// Work that waits for a limit, in the list. `known`: the program said when there is room again.
export const waitsFor = ({ until, known }) =>
  known ? `Limit used up until ${moment(until)}` : `Limit used up, tries again ${onOrAt(until)}`;
export const amount = (s) =>
  s.turns
    ? `${compact.format(s.input + s.output)} tokens${s.cost_usd ? `, about ${money.format(s.cost_usd)}` : ''}`
    : 'Nothing';
const span = (name) => name.replace(/^5 hours/, 'These 5 hours').replace(/^Week/, 'This week');

// The meters of one account, with when each starts again.
export const meters = (login) =>
  login.limits?.windows.length
    ? h(
        'div',
        { class: 'meters' },
        login.limits.windows.map((w) =>
          h(
            'div',
            {},
            meter(span(w.name), w.used, w.used == null ? 'Started again since it was read' : `${w.used}% used`),
            w.used != null && w.resets_at ? h('small', { class: 'quiet' }, `Starts again ${onOrAt(w.resets_at)}`) : '',
          ),
        ),
      )
    : '';
export const reached = (login, name) =>
  login.limits?.hit
    ? `The limit is used up. ${login.members.length ? list(login.members.map(label)) : name} cannot work ${login.limits.hit.until ? `until ${moment(login.limits.hit.until)}` : 'for now'}.`
    : '';

/* ---------- the fifth that is kept ---------- */

export function keepPart() {
  const keep = pace.data?.keep;
  if (!keep) return '';
  const words = 'Keep a fifth of my plan for me';
  const set = () => act('keep', () => api('/api/keep-fifth', { on: !keep.on }), pace.load);
  return h(
    'section',
    {},
    line(
      words,
      'Work that OpenTeam starts by itself (routines, goals, waking a lead) waits while more than 80% of a limit is used. What you start goes on.',
      toggle(words, keep.on, set),
    ),
    wrongAt('keep'),
    keep.on
      ? keep.waits.map((w) =>
          h('p', { class: 'small' }, `${label(w.name)}: such work waits now, until ${moment(w.until)}.`),
        )
      : '',
    keep.on && keep.untold.length
      ? h(
          'p',
          { class: 'quiet small' },
          `${list(keep.untold.map(label))} ${keep.untold.length > 1 ? 'do' : 'does'} not tell how much is used, so nothing can be kept for you there.`,
        )
      : '',
  );
}

/* ---------- at the upper right ---------- */

const shown = () => (usage.data?.harnesses ?? []).filter((a) => a.ok);
const used = (a) => (a.paid ? 0 : a.hit ? 100 : (a.tight?.used ?? 0));

// Only when a limit comes near: in words where there is room, else the mark of the program and the number, with the words as its name. The rest stands in the settings.
function head() {
  const near = shown().reduce((a, b) => (!a || used(b) > used(a) ? b : a), null);
  const host = $('usage');
  host.hidden = !near || used(near) < 80;
  if (host.hidden) return;
  if (!$('usage-open'))
    host.replaceChildren(
      h('button', { type: 'button', id: 'usage-open', class: 'b plain low', popovertarget: 'usage-pop' }),
    );
  const words = near.hit
    ? `${label(near.name)}: limit used up${near.hit.until ? ` until ${moment(near.hit.until)}` : ''}`
    : `${label(near.name)}: ${near.tight.used}% used`;
  const button = $('usage-open');
  if (button.dataset.words !== words) {
    button.dataset.words = button.title = words;
    button.setAttribute('aria-label', words);
    button.replaceChildren(
      h('span', { class: 'full' }, words),
      h('span', { class: 'short' }, brand(near.name, 'in'), near.hit ? 'Limit' : `${near.tight.used}%`),
    );
  }
  if ($('usage-pop').matches(':popover-open')) popover();
}

function popover() {
  $('usage-pop').replaceChildren(
    h('h2', {}, 'What is left'),
    ...shown().map((agent) =>
      h(
        'section',
        {},
        h('h3', {}, label(agent.name)),
        agent.logins
          .filter((l) => l.default || l.members.length || l.limits?.hit)
          .map((l) =>
            h(
              'div',
              {},
              agent.logins.length > 1 ? h('p', { class: 'quiet small' }, l.name) : '',
              l.kind === 'subscription' ? '' : h('p', { class: 'small' }, 'Paid by use, without a limit'),
              reached(l, label(agent.name)) ? h('p', {}, reached(l, label(agent.name))) : '',
              meters(l),
            ),
          ),
      ),
    ),
    h('a', { class: 'b', href: address('usage'), onclick: () => $('usage-pop').hidePopover() }, 'Accounts and usage'),
  );
}
window.addEventListener('hashchange', () => $('usage-pop').matches(':popover-open') && $('usage-pop').hidePopover());
$('usage-pop').addEventListener('toggle', (e) => {
  if (e.newState === 'open') {
    popover();
    readUsage();
  }
});

/* ---------- reading ---------- */

let timer = 0;
export async function readUsage() {
  clearTimeout(timer);
  const data = await usage.load();
  head();
  if (data?.refreshing) timer = setTimeout(readUsage, 2500);
}

// The page gets its state again after each run: then the numbers are read again, and at least once a minute.
let state = null;
let read = 0;
setInterval(() => {
  if (!app.me || document.hidden) return;
  if ((app.me !== state && Date.now() - read > 3000) || Date.now() - read > 60000) {
    state = app.me;
    read = Date.now();
    readUsage();
  }
}, 500);
