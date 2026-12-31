// Tasks that run by themselves: Settings > Routines, and what waits to be looked at again in the open conversation.
import { $, h } from '../../parts/element.js';
import { clock, count, date, label, visible, weekday } from '../../parts/words.js';
import { button, iconButton, mainButton, plainButton, submit, submitForGood } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { empty, note } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { act, address, notYet, only, headed, part, source, wrongAt } from './page.js';
import { loadProposed, proposals } from './proposed.js';
import { DAYS, READY, editRoutine } from './routine.js';
import { byHand } from '../said.js';

const OUTCOME = {
  done: 'Done',
  failed: 'Failed',
  timeout: 'Ran out of time',
  lost: 'Interrupted',
  cancelled: 'Stopped',
  deleted: 'Conversation deleted',
  running: 'Working',
  starting: 'Starting',
  looking: 'Looking',
  nothing: 'Nothing new',
  limit: 'Left out, because the limit was used up',
};
const CHECK = {
  passed: 'passed',
  failed: 'failed',
  timeout: 'ran out of time',
  stopped: 'stopped',
  running: 'running',
  lost: 'not known',
};
const WAITS = ['reached', 'blocked', 'circles', 'most'];
export const needsYou = (r) => r.paused === 'failures' || WAITS.includes(r.paused);
const routines = source('/api/routines');

// "today at 09:00", "tomorrow at 09:00", "Monday at 09:00", "Mar 3 at 09:00"
export function inWords(t) {
  const at = new Date(t * 1000);
  const days = Math.round((new Date(at).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  const day =
    days === 0
      ? 'today'
      : days === 1
        ? 'tomorrow'
        : days === -1
          ? 'yesterday'
          : days > 1 && days < 7
            ? weekday.format(at)
            : date.format(at);
  return `${day} at ${clock.format(at)}`;
}

const timeOf = (at) => clock.format(new Date(`2001-01-01T${at}`));

export function often(w) {
  if (w.every === 'minutes') return `Every ${w.minutes} minutes`;
  if (w.every === 'hours') return w.hours === 1 ? 'Every hour' : `Every ${w.hours} hours`;
  if (w.every === 'once') return `Once, on ${date.format(new Date(`${w.date}T12:00`))} at ${timeOf(w.at)}`;
  return `${w.every === 'day' ? 'Every day' : w.every === 'weekdays' ? 'Monday to Friday' : `Every ${DAYS[w.day]}`} at ${timeOf(w.at)}`;
}

export const live = true;
export const tick = () => {
  routines.load();
  loadProposed();
};
export function enter(at) {
  tick();
  if (at.do !== 'new' || app.me.device) return undefined;
  editRoutine(null, read);
  return address('routines');
}

const read = async () => {
  await Promise.all([routines.load(), hooks.reload()]);
  hooks.refresh();
};
const send = (r, path, body = {}) => act(`routine ${r.id}`, () => api(`/api/routines/${r.id}/${path}`, body), read);

const remove = (r) =>
  dialog(
    `Delete ${r.name}?`,
    form(
      async () => {
        await api(`/api/routines/${r.id}/delete`, {});
        close();
        await read();
      },
      h('p', {}, 'It does not run again. The conversations it made stay.'),
      h('div', { class: 'acts' }, cancel(), submitForGood('Delete routine')),
    ),
  );

/* ---------- what it did ---------- */

function history(r) {
  const [last] = r.history;
  if (!last) return '';
  const looked = ['nothing', 'looking'].includes(last.state) || (r.look && last.state === 'failed' && !last.room);
  return h(
    'details',
    { class: 'more', 'data-key': `history ${r.id}` },
    h('summary', {}, `Last ${looked ? 'look' : 'run'} ${inWords(last.at)}: ${OUTCOME[last.state] ?? last.state}`),
    rows(
      r.history.map((one) =>
        row({
          title: inWords(one.at),
          about: [
            h(
              'span',
              { class: ['failed', 'timeout', 'lost'].includes(one.state) ? 'error' : null },
              one.looks > 1 ? `Looked ${one.looks} times, nothing new` : (OUTCOME[one.state] ?? one.state),
            ),
            one.error && one.state !== 'done' ? h('span', {}, one.error) : '',
          ],
          end: one.room
            ? h(
                'a',
                { href: `#room=${encodeURIComponent(one.room)}`, 'aria-label': `Open the run of ${inWords(one.at)}` },
                'Open',
              )
            : '',
        }),
      ),
    ),
  );
}

// What the person allowed it every time. Without a line here it asks again.
function without(r) {
  if (!r.allowed.length) return '';
  const remove = (one) =>
    plainButton(
      'Remove',
      () => act(`routine ${r.id}`, () => api(`/api/routines/${r.id}/allowed`, { remove: one.key }), read),
      { class: 'low', 'aria-label': `Remove: ${one.command}` },
    );
  return h(
    'details',
    { class: 'more', 'data-key': `allowed ${r.id}` },
    h('summary', {}, `Runs ${count(r.allowed.length, 'command')} without asking`),
    rows(
      r.allowed.map((one) =>
        row({
          title: h('span', { class: 'mono', dir: 'ltr' }, visible(one.command)),
          about: `${one.folder ? `In ${one.folder}. ` : ''}Allowed on ${date.format(new Date(one.at * 1000))}`,
          end: app.me.device ? '' : remove(one),
        }),
      ),
    ),
  );
}

/* ---------- what waits for a decision ---------- */

// A decision that takes words, or ends a goal, is asked for by itself. The words survive a new drawing of the page behind it.
function decide(r, what, heading, about, words, asks) {
  dialog(
    heading,
    form(
      async (values) => {
        await api(`/api/routines/${r.id}/goal`, { decide: what, text: values.get('text') });
        close();
        await read();
      },
      h('p', {}, about),
      asks ? field(asks, h('textarea', { name: 'text', required: true, rows: 3, maxlength: 4000, dir: 'auto' })) : '',
      h('div', { class: 'acts' }, cancel(), submit(words)),
    ),
  );
}

// Why the last run that failed did: its first line.
// It wraps: what to do about it is often at the end of the line.
const lastReason = (r) => {
  const why = r.paused === 'failures' && (r.why || r.history.find((one) => one.error)?.error);
  return why ? h('p', { class: 'quiet', dir: 'auto', title: visible(why) }, visible(why.split('\n')[0])) : '';
};

// The proof can be long: its start is in sight, and the rest is said to be there.
const said = (r, text) =>
  text.length <= 280
    ? h('p', { class: 'told', dir: 'auto' }, text)
    : [
        h('p', { class: 'told', dir: 'auto' }, `${text.slice(0, 280).replace(/[\s.,;:]+$/, '')}…`),
        h(
          'details',
          { class: 'more', 'data-key': `said ${r.id}` },
          h('summary', {}, 'Read all of it'),
          h('p', { class: 'told', dir: 'auto' }, text),
        ),
      ];

// `go(path, body)` answers; `card` is the block under "Waits for you", where the title is that of the card, the reason of a pause stands in
// one line and the way to the last run is in the line over the card.
export const stoppedWords = (r) => {
  const who = r.to ? label(r.to) : 'The team';
  return {
    failures: `“${r.name}” paused after 3 failed runs`,
    reached: `“${r.name}”: ${who} says the goal is reached`,
    blocked: `“${r.name}”: ${who} needs something from you`,
    circles: `“${r.name}” ran three times and changed nothing`,
    most: `“${r.name}” ran ${r.until?.runs} times, as many as you allowed`,
  }[r.paused];
};
export function waiting(r, go = (path, body) => send(r, path, body), card = false) {
  const { until: goal, paused } = r;
  const who = r.to ? label(r.to) : 'The team';
  const title = {
    failures: 'It paused itself after 3 failed runs',
    reached: `${who} says the goal is reached`,
    blocked: `${who} needs something from you`,
    circles: 'Three runs in a row changed nothing',
    most: `It ran ${goal?.runs} times, as many as you allowed`,
  }[paused];
  const act_ = (words, run, main = false) =>
    button(words, run, { 'aria-label': `${words}: ${r.name}`, class: card && main ? 'main' : '' });
  const stop = act_('Stop here', () =>
    decide(r, 'stop', `Stop ${r.name}?`, 'It does not run any more. Its conversation stays.', 'Stop the routine'),
  );
  const acts = {
    failures: [act_('Run again as planned', () => go('resume'), true)],
    reached: [
      act_('Yes, it is reached', () => go('goal', { decide: 'yes' }), true),
      act_('Not yet', () =>
        decide(
          r,
          'no',
          'Not reached yet',
          'It goes on at once with what you write.',
          'Send and go on',
          'What is missing?',
        ),
      ),
    ],
    blocked: [
      act_(
        'Answer',
        () => decide(r, 'answer', `${who} needs something from you`, goal.said, 'Send and go on', 'Your answer'),
        true,
      ),
      stop,
    ],
    circles: [act_('Keep going', () => go('goal', { decide: 'keep' }), true), stop],
    most: [act_('Run 10 more', () => go('goal', { decide: 'more' }), true), stop],
  }[paused];
  const talk = r.history.find((one) => one.room);
  return h(
    'div',
    { class: 'awaits' },
    card ? '' : state('yours', title),
    lastReason(r),
    goal?.said ? said(r, goal.said) : '',
    r.checks?.length
      ? h(
          'p',
          {},
          `Checks of the project: ${r.checks.map((c) => `${c.name} ${CHECK[c.state] ?? 'not run'}`).join(', ')}.`,
        )
      : '',
    talk && !card
      ? h(
          'a',
          { href: `#room=${encodeURIComponent(talk.room)}` },
          paused === 'failures' ? 'Look at the last run' : 'Read the conversation',
        )
      : '',
    app.me.device
      ? h('p', { class: 'quiet small' }, 'This is decided on the computer that OpenTeam runs on.')
      : h('div', { class: 'acts' }, card ? [...acts].reverse() : acts),
  );
}

/* ---------- the page ---------- */

const looksAt = (look) =>
  look &&
  (look.kind === 'files'
    ? `only after a change in ${look.paths.join(', ')}`
    : look.kind === 'git'
      ? `only when ${look.ref} has new commits`
      : `only when “${look.run}” says something new`);

function standing(r) {
  const goal = r.until;
  if (r.paused === 'done')
    return `${goal.last === 'reached' ? 'Reached' : 'Stopped'} after ${count(goal.runs, 'run')}. To take it up again, change when it is reached.`;
  if (r.paused) return 'Paused';
  if (r.history[0]?.state === 'running') return state('doing', 'Working');
  if (r.again) return `Failed. Tries again ${inWords(r.again)}`;
  if (r.next && r.next * 1000 < Date.now() && r.note) return ''; // it waits, and the note says until when
  return `${r.next ? `${r.look ? 'Next look' : 'Next run'} ${inWords(r.next)}` : 'It ran its one time'}${goal ? `. ${goal.runs} of at most ${count(goal.most, 'run')} done${goal.next ? `. Next: ${goal.next}` : ''}` : ''}`;
}

function routine(r) {
  const waits = needsYou(r);
  const stays = WAITS.includes(r.paused) || r.paused === 'done'; // only a decision or a change moves it on
  const about = [
    [often(r.when), looksAt(r.look)].filter(Boolean).join(', '),
    [
      r.to ? label(r.to) : 'The team',
      r.project && `in ${r.project}`,
      r.project && (r.access === 'ask' ? 'Ask before changes' : 'Read only'),
      !r.web && 'does not read the web',
    ]
      .filter(Boolean)
      .join(', '),
  ];
  const more = iconButton(
    'more',
    `More for ${r.name}`,
    () =>
      pick(more, `More for ${r.name}`, [
        !stays && { title: 'Run now', act: () => send(r, 'run') },
        !stays &&
          (r.paused
            ? { title: 'Go on', act: () => send(r, 'resume') }
            : r.next && { title: 'Pause', act: () => send(r, 'pause') }),
        { title: 'Delete…', bad: true, act: () => remove(r) },
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  const el = row({
    title: r.name,
    about: [
      about.map((x) => h('span', {}, x)),
      waits ? '' : h('span', { class: 'now', dir: 'auto' }, standing(r)),
      r.again && r.why ? h('span', { class: 'error', dir: 'auto' }, r.why) : '',
      r.note && !r.paused ? h('span', {}, r.note) : '',
    ],
    end: app.me.device
      ? ''
      : h(
          'span',
          { class: 'acts' },
          plainButton('Change', () => editRoutine(r, read), { class: 'low', 'aria-label': `Change ${r.name}` }),
          more,
        ),
  });
  el.append(...[waits ? waiting(r) : '', wrongAt(`routine ${r.id}`), without(r), history(r)].filter(Boolean));
  return el;
}

const checkWords = (c) => `${c.seat === 'lead' ? 'The team' : label(c.seat)} looks at this again ${inWords(c.at)}`;
const cancelCheck = (c, after) =>
  plainButton(
    'Cancel',
    async (e) => {
      e.currentTarget.disabled = true;
      await api(`/api/checks/${c.id}/cancel`, {}).catch(() => {});
      after();
    },
    { class: 'low', 'aria-label': `Cancel: ${checkWords(c)}` },
  );

// All that would be kept of a proposed one, in the words of the form.
export const fields = (p) => [
  h(
    'dl',
    { class: 'facts' },
    [
      ['When', often(p.when)],
      ['Who does it', p.to ? label(p.to) : 'The team'],
      ['Project', p.project ?? 'No project'],
      ['What it may do', p.access === 'ask' ? 'Ask before changes' : 'Read only'],
      [
        'Where it works',
        !p.project ? 'In no folder' : p.place === 'copy' ? 'In a separate copy' : 'In the project folder',
      ],
      ['Conversation', p.same ? 'Always the same' : 'A new one each time'],
      ...(p.web ? [] : [['The web', 'Not read']]),
    ].map(([name, value]) => [h('dt', {}, name), h('dd', { dir: 'auto' }, value)]),
  ),
  h(
    'div',
    { class: 'quoted', tabindex: '0', role: 'region', 'aria-label': `What to do: ${p.name}` },
    h('p', { class: 'told', dir: 'auto' }, visible(p.text)),
  ),
];

// On an empty page: some to choose from. A press opens the form, filled in.
const ready = () =>
  part(
    'Start from a ready one',
    null,
    rows(
      READY.map((x) =>
        row({
          title: x.name,
          about: [h('span', {}, x.about), h('span', {}, often(x.when))],
          end: button('Set up', () => editRoutine({ name: x.name, text: x.text, when: x.when }, read), {
            'aria-label': `Set up: ${x.name}`,
          }),
        }),
      ),
    ),
  );

export function draw() {
  const { data } = routines;
  const here = !app.me.device;
  const add = () => mainButton('New routine', () => editRoutine(null, read));
  return [
    headed(
      'Routines',
      'Tasks that run by themselves at the times you choose. Each is “Read only” or “Ask before changes”.',
      here && data?.routines.length ? add() : '',
    ),
    here ? '' : only('Routines are changed'),
    notYet(routines, 'Loading the routines') ?? [
      proposals('routine', fields, routines.load),
      data.full
        ? [note(`${data.full} runs began by themselves in the last 24 hours, and the rest wait.`), byHand()]
        : '',
      data.routines.length
        ? rows([...data.routines].sort((a, b) => needsYou(b) - needsYou(a)).map(routine))
        : [
            empty(
              'No routine yet',
              'Let a member look at your folder at a set time, and read the result when you come.',
              here ? add() : '',
            ),
            here && app.me.projects.length ? ready() : '',
          ],
      data.checks.length
        ? part(
            'Looked at again later',
            null,
            h('p', { class: 'quiet' }, 'A member wants to come back to something by itself.'),
            rows(
              data.checks.map((c) =>
                row({
                  title: checkWords(c),
                  about: [
                    h('span', { dir: 'auto' }, c.note),
                    h('a', { href: `#room=${encodeURIComponent(c.room)}` }, c.name),
                  ],
                  end: here ? cancelCheck(c, routines.load) : '',
                }),
              ),
            ),
          )
        : '',
    ],
  ];
}

// Above the message box: what waits to happen in this conversation.
export function drawChecks() {
  const box = $('checks');
  const found = app.view === 'talk' ? (app.talk?.checks ?? []) : [];
  const sign = JSON.stringify(found);
  box.hidden = !found.length;
  if (box.dataset.sign === sign) return;
  box.dataset.sign = sign;
  box.replaceChildren(
    ...found.map((c) =>
      h(
        'li',
        {},
        h('span', { title: c.note }, `${checkWords(c)}: ${c.note}`),
        app.me?.device ? '' : cancelCheck(c, () => hooks.refresh()),
      ),
    ),
  );
}

// A routine can pause itself without a run that the page hears about.
setInterval(() => {
  if (app.me && !document.hidden) hooks.reload();
}, 60000);
