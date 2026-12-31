// The tab "Team": who is here, what each one does now, its last steps and sub-agents while they go on, and how full its memory is.
import { $, h } from '../../parts/element.js';
import { bar } from '../../parts/bar.js';
import { button, linkButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { keyed } from '../../parts/keyed.js';
import { meter } from '../../parts/meter.js';
import { count, label, list, ticking, tokens, visible, when, who, capital } from '../../parts/words.js';
import { state } from '../../parts/state.js';
import { panelId } from '../../app/address.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { active, approvals, phase, rooms, stepsOf } from '../conversation/talk.js';
import { own, stepList, summary } from '../conversation/steps.js';
import { stop } from '../head.js';
import { blank } from './blank.js';
import { memberPanel } from './member.js';
import { toAsks } from './work.js';
import { lookAtTodo, todo } from './todo.js';

const LAST = 3;
const small = matchMedia('(max-width: 860px)');

// Everyone once, though a member has a room of its own for each task: with all it did, the newest last.
export function crew() {
  const out = new Map();
  for (const r of rooms()) {
    for (const seat of r.seats) {
      const one = out.get(seat.name) ?? { name: seat.name, turns: [] };
      one.turns.push(...r.turns.filter((t) => t.seat === seat.name).map((t) => ({ t, r })));
      out.set(seat.name, one);
      if (!one.seat || r.room.lead) Object.assign(one, { seat, home: r });
      one.leads ||= r.room.lead;
    }
  }
  for (const one of out.values()) {
    one.turns.sort((a, b) => a.t.id - b.t.id);
    one.last = one.turns.at(-1) ?? null;
    one.now = one.turns.findLast(({ t }) => t.state === 'running') ?? null;
  }
  return [...out.values()];
}

export const program = (one) =>
  `${[label(one.seat.harness), one.last?.t.model ?? one.seat.model, one.seat.effort && `${one.seat.effort} effort`].filter(Boolean).join(', ')}.`;
export const rights = (one) =>
  `${one.leads ? 'Leads, ' : ''}${one.seat.write ? 'may change files' : 'read only'}.`.replace(/^./, (c) =>
    c.toUpperCase(),
  );

// How much of what its model can hold this conversation takes, when its program says so.
export function room(one) {
  const { used, size } = one.turns.findLast(({ t }) => t.usage?.context)?.t.usage.context ?? {};
  if (!size) return '';
  const part = Math.min(100, Math.round((100 * used) / size));
  return h(
    'div',
    { class: 'room-used' },
    meter('Room for this conversation', part, `${part}% used`),
    part >= 80 ? h('p', { class: 'small' }, `Nearly full. ${capital(who(one.name))} will go on with a summary.`) : '',
  );
}

async function writeTo(name) {
  const { write } = await import('../conversation/compose.js');
  if (small.matches) hooks.closePanel();
  const text = $('text').value;
  write(new RegExp(`@${name}\\b`, 'i').test(text) ? text : `@${name} ${text}`);
}

// A member alone in its room can be stopped by itself; in a group "Stop" would end the work of the others too.
export function actOf(one) {
  const run = one.now && active(one.now.r);
  return run && one.now.r.seats.length === 1
    ? button(`Stop ${who(one.name)}`, () => stop(one.now.r.room.id, run.id), { class: 'low' })
    : ['lead', 'crew'].includes(one.name)
      ? ''
      : button(`Write to ${label(one.name)}`, () => writeTo(one.name), { class: 'low' });
}

function nowOf(one) {
  const ask = approvals().find((a) => one.turns.some(({ t }) => t.id === a.turn));
  const task =
    todo().tasks.find((t) => t.who === one.name && t.state === 'doing') ??
    todo().tasks.find((t) => t.who === one.name && t.state === 'open');
  const { t, r } = one.now ?? one.last ?? {};
  const see = () => memberPanel(r?.room.id ?? one.home.room.id, one.name);
  const out = [];
  if (ask)
    out.push({
      key: 'ask',
      sign: `${ask.id}`,
      make: () =>
        bar('yours', 'Waits for your yes or no', visible(ask.detail.title ?? ask.detail.path ?? ''), '', toAsks),
    });
  if (task) {
    const after = task.waits_for?.length
      ? `After ${list(
          task.waits_for.map((n) => {
            const x = todo().tasks.find((y) => y.number === (n.number ?? n));
            return x ? `“${x.title}”` : 'another task';
          }),
        )}`
      : task.word;
    const kind = task.state === 'doing' && one.now ? 'doing' : 'waits';
    if (!ask || kind === 'waits')
      out.push({
        key: `task ${task.id}`,
        sign: `${kind}${after}${task.progress}`,
        make: () =>
          bar(
            kind,
            task.title,
            kind === 'doing' ? visible(task.progress ?? '') : after,
            kind === 'doing' ? ticking(one.now.t.started) : '',
            see,
          ),
      });
  } else if (one.now && !ask)
    out.push({
      key: 'works',
      sign: `${phase(active(r))}`,
      make: () =>
        h(
          'p',
          { class: 'line-now' },
          state(
            'doing',
            (phase(active(r)) ?? 'working').replace(/^./, (c) => c.toUpperCase()),
          ),
          ticking(t.started),
        ),
    });
  else if (t?.state === 'queued')
    out.push({ key: 'next', sign: '', make: () => h('p', {}, state('next', 'Starts when there is a place')) });
  if (t && !one.now && t.ended)
    out.push({
      key: 'did',
      sign: `${t.id}${t.state}`,
      make: () =>
        h(
          'p',
          {},
          t.state === 'done'
            ? 'Finished '
            : t.state === 'cancelled' || t.state === 'interrupted'
              ? 'Stopped '
              : 'Ended ',
          when(t.ended),
          stepsOf(r, t.id).length ? `: ${summary(stepsOf(r, t.id), null)}.` : '.',
        ),
    });
  if (t?.error && !one.now)
    out.push({
      key: 'error',
      sign: t.error,
      make: () => h('p', { class: 'error' }, t.why ? `${t.why.says} ${t.why.next}` : visible(t.error)),
    });
  if (!t) out.push({ key: 'not', sign: '', make: () => h('p', { class: 'quiet' }, 'Has nothing to do yet.') });
  return out;
}

function card(name) {
  const head = h('div', { class: 'card-head' });
  const now = h('div', { class: 'loose' });
  const steps = h('ol', { class: 'steps' });
  const foot = h('div', { class: 'loose' });
  const el = h(
    'section',
    { class: 'person-now', 'aria-label': label(name) },
    face(name, 'big'),
    head,
    now,
    steps,
    foot,
  );
  return {
    el,
    update(one) {
      const at = one.now ?? one.last;
      const see = () => memberPanel(at?.r.room.id ?? one.home.room.id, name);
      keyed(head, [
        {
          key: 'who',
          sign: program(one) + rights(one) + one.seat.role,
          make: () =>
            h(
              'div',
              {},
              h('h3', {}, label(name)),
              h('p', { class: 'quiet small' }, program(one), ' ', rights(one)),
              one.seat.role ? h('p', { class: 'quiet small', dir: 'auto' }, one.seat.role) : '',
            ),
        },
        { key: 'act', sign: `${!!one.now}`, make: () => h('div', {}, actOf(one)) },
      ]);
      keyed(now, nowOf(one));
      // The last steps, and every sub-agent that is still at work.
      const all = at
        ? own(stepsOf(at.r, at.t.id)).filter((s) => !['think', 'plan'].includes(s.kind) || s.state === 'running')
        : [];
      const shown = one.now
        ? all.filter((s, i) => i >= all.length - LAST || (s.kind === 'agent' && s.state === 'running'))
        : [];
      stepList(steps, shown, at?.r ?? one.home);
      steps.hidden = !shown.length;
      const full = room(one);
      keyed(foot, [
        ...(full ? [{ key: 'room', sign: full.textContent, make: () => full }] : []),
        ...(at
          ? [
              {
                key: 'all',
                sign: String(all.length),
                make: () =>
                  h(
                    'p',
                    { class: 'small' },
                    linkButton(`All work of ${who(name)}`, see, { 'data-open': panelId('member', at.r.room.id, name) }),
                  ),
              },
            ]
          : []),
      ]);
    },
  };
}

export function teamPanel() {
  const cards = new Map();
  const update = (box) => {
    lookAtTodo();
    const all = crew();
    const today = app.me?.usage_today;
    keyed(box, [
      ...all.map((one) => ({
        key: `member ${one.name}`,
        sign: face(one.name).className,
        make: () => {
          const made = card(one.name);
          cards.set(one.name, made);
          return made.el;
        },
      })),
      ...(all.length
        ? []
        : [
            {
              key: 'none',
              sign: '',
              make: () =>
                blank('people', 'Nobody is here yet', 'Write to your team, and who takes part shows up here.'),
            },
          ]),
      ...(today?.runs
        ? [
            {
              key: 'today',
              sign: JSON.stringify(today),
              make: () =>
                h(
                  'section',
                  { class: 'about-all' },
                  h('h3', {}, 'All conversations today'),
                  h(
                    'p',
                    { class: 'quiet small' },
                    `${count(today.runs, 'task')}${tokens(today) ? `. Tokens: ${tokens(today)}` : ''}.`,
                  ),
                ),
            },
          ]
        : []),
    ]);
    all.forEach((one) => cards.get(one.name).update(one));
  };
  hooks.showPanel({
    id: 'team',
    title: 'Team',
    tab: 'team',
    draw: (box) => {
      box.classList.add('team-view', 'flush');
      update(box);
    },
    update,
  });
}
hooks.panels.team = teamPanel;
