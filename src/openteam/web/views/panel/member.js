// All the work of one member: what it does now, what it did before, and how to go on with it in a terminal.
import { h } from '../../parts/element.js';
import { copyButton, linkButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { blank } from './blank.js';
import { keyed } from '../../parts/keyed.js';
import { state } from '../../parts/state.js';
import { update as refill } from '../../parts/text.js';
import { count, label, list as joined, ticking, tokens, visible, when } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { approvals, questions, stepsOf } from '../conversation/talk.js';
import { doing, own, stepList, summary } from '../conversation/steps.js';
import { Writing } from '../conversation/writing.js';
import { actOf, crew, teamPanel, program, rights, room } from './team.js';
import { todo } from './todo.js';
import { fileContext } from './viewer.js';
import { toAsks } from './work.js';

const MOST = 12;
const ENDED = {
  queued: 'starts when there is a place',
  done: 'answered without steps',
  interrupted: 'stopped to hear you',
  cancelled: 'stopped',
  failed: 'failed',
  timeout: 'ran out of time',
  lost: 'stopped',
};
const HELPERS = 3; // sub-agents that are named; the rest is counted

// Why the member shows what it shows, beyond what its list of steps says: how long nothing new has come, how many sub-agents are under
// way, what waits for it, and what waits for you. All of it is from what the page already holds.
function whyRows(one) {
  const rows = [];
  const add = (key, sign, ...words) => rows.push({ key, sign, make: () => h('li', {}, ...words) });
  const { t, r } = one.now ?? one.last ?? {};
  if (!t) return rows;
  const steps = stepsOf(r, t.id);
  const ask = approvals().find((a) => a.turn === t.id);
  if (one.now) {
    if (ask)
      add(
        'ask',
        `${ask.id}`,
        state('yours', 'Waits for you'),
        `: ${visible(ask.detail.title ?? ask.detail.path ?? '')}.`,
      );
    const news = Math.max(t.started, ...steps.map((x) => x.ended ?? x.started));
    add(
      'news',
      steps.length ? 'news' : 'none',
      steps.length ? 'Last news ' : 'Nothing yet, at work for ',
      ticking(news),
      steps.length ? ' ago.' : '.',
    );
    const helpers = steps.filter((x) => x.kind === 'agent' && x.state === 'running' && !x.parent).length;
    if (helpers) add('helpers', `${helpers}`, `${count(helpers, 'sub-agent')} at work.`);
  } else if (t.state === 'lost' && questions().some((q) => q.turn === t.id)) {
    add('lost', 'lost', state('yours', 'Waits for you'), 'It was stopped.', linkButton('Answer it', toAsks));
  }
  const waiting = one.turns
    .filter(({ t: x }) => x.state === 'queued' && x.id !== t.id)
    .reduce((n, { t: x }) => n + (x.seqs?.length ?? 0), 0);
  if (waiting)
    add(
      'waiting',
      `${waiting}`,
      `${count(waiting, 'message')} for it ${waiting === 1 ? 'waits' : 'wait'} for its next turn.`,
    );
  return rows;
}

// What went wrong more than once, by name and how often: a reason that comes back says that something must be put right.
function wentWrong(one) {
  const found = new Map();
  for (const { t } of one.turns)
    if (t.why) found.set(t.why.reason, { ...t.why, n: (found.get(t.why.reason)?.n ?? 0) + 1 });
  return [...found.values()]
    .filter((x) => x.n > 1)
    .map((x) => ({
      key: `wrong ${x.reason}`,
      sign: `${x.n}`,
      make: () => h('li', {}, state('failed', `${count(x.n, 'time')}`), `${x.says} ${x.next}`),
    }));
}

function turn({ t: first, r: home }) {
  const title = h('h3', {});
  const list = h('ol', { class: 'steps' });
  const reason = h('p', { class: 'small', hidden: true });
  const text = h('div', { class: 'prose', dir: 'auto' });
  const context = fileContext(home.room.id, [], { root: home.room.cwd });
  const writing = new Writing(text, context);
  let drawn = null;
  return {
    el: h('section', {}, title, reason, list, text),
    update({ t, r }) {
      const steps = stepsOf(r, first.id);
      const live = t.state === 'running';
      const task = todo().tasks.find((x) => x.child_run === t.run);
      keyed(title, [
        {
          key: 'title',
          sign: `${t.state}${steps.length}${task?.title}${t.waits}`,
          make: () =>
            h(
              'span',
              {},
              h('span', {}, live ? 'Now' : t.started ? when(t.started) : 'Waiting', task ? `: ${task.title}` : ''),
              h(
                'span',
                { class: 'quiet small' },
                live
                  ? ticking(t.started)
                  : steps.length
                    ? summary(steps, t)
                    : (t.state === 'queued' && t.waits) || (ENDED[t.state] ?? t.state),
              ),
            ),
        },
      ]);
      stepList(list, own(steps), r);
      list.hidden = !steps.length;
      reason.hidden = !t.why;
      if (t.why) reason.replaceChildren(h('span', { class: 'error' }, t.why.says), ` ${t.why.next}`);
      const answer = live
        ? (r.live?.[t.id]?.text ?? '')
        : (r.messages.findLast((m) => m.turn === t.id && m.kind === 'answer')?.text ?? '');
      if (live) {
        writing.set(answer);
        return;
      }
      if (drawn === answer) return;
      drawn = answer;
      clearInterval(writing.timer);
      text.hidden = !answer;
      refill(text, answer, { ...context, live: false });
    },
  };
}

export function memberPanel(roomId, name) {
  const head = h('div', { class: 'member-head' });
  const reasons = h('ul', { class: 'why-list' });
  const why = h('section', { class: 'member-why', hidden: true }, h('h3', {}, 'Why it shows this'), reasons);
  const wrong = h('ul', { class: 'why-list' });
  const went = h('section', { class: 'member-why', hidden: true }, h('h3', {}, 'Went wrong more than once'), wrong);
  const list = h('div', { class: 'turns' });
  const foot = h('div', { class: 'loose' });
  const turns = new Map();
  const update = () => {
    const one = crew().find((x) => x.name === name);
    if (!one) {
      keyed(head, []);
      keyed(reasons, []);
      keyed(wrong, []);
      why.hidden = went.hidden = true;
      keyed(list, [
        {
          key: 'gone',
          sign: '',
          make: () => blank('people', 'This member is not here any more', 'Open the overview to see who is at work.'),
        },
      ]);
      return;
    }
    keyed(head, [
      {
        key: 'who',
        sign: `${program(one)}${!!one.now}${face(name).className}`,
        make: () =>
          h(
            'div',
            { class: 'card-head' },
            face(name, 'big'),
            h(
              'div',
              {},
              h('p', {}, program(one), ' ', rights(one)),
              one.seat.role ? h('p', { class: 'quiet small', dir: 'auto' }, one.seat.role) : '',
            ),
            actOf(one),
          ),
      },
    ]);
    const rows = whyRows(one);
    keyed(reasons, rows);
    why.hidden = !rows.length;
    const before = wentWrong(one);
    keyed(wrong, before);
    went.hidden = !before.length;
    const shown = one.turns.slice(-MOST).reverse();
    keyed(
      list,
      shown.length
        ? shown.map((x) => ({
            key: x.t.id,
            sign: '',
            make: () => {
              const made = turn(x);
              turns.set(x.t.id, made);
              return made.el;
            },
          }))
        : [
            {
              key: 'none',
              sign: '',
              make: () => blank('clock', 'Has not begun yet', 'Its work shows up here as soon as it starts.'),
            },
          ],
    );
    shown.forEach((x) => turns.get(x.t.id).update(x));
    const sum = {};
    for (const { t } of one.turns)
      for (const [key, n] of Object.entries(t.usage ?? {})) if (typeof n === 'number') sum[key] = (sum[key] ?? 0) + n;
    const full = room(one);
    const { resume } = (one.last?.r ?? one.home).seats.find((s) => s.name === name) ?? {};
    keyed(foot, [
      ...(full ? [{ key: 'room', sign: full.textContent, make: () => full }] : []),
      ...(tokens(sum)
        ? [{ key: 'used', sign: tokens(sum), make: () => h('p', { class: 'quiet small' }, `Tokens: ${tokens(sum)}.`) }]
        : []),
      ...(resume
        ? [
            {
              key: 'terminal',
              sign: resume,
              make: () =>
                h(
                  'details',
                  { class: 'more' },
                  h('summary', {}, 'Advanced'),
                  h('h3', {}, 'Go on in a terminal'),
                  h(
                    'p',
                    { class: 'quiet small' },
                    `This is an ordinary ${label(one.seat.harness)} session of yours. This command opens it:`,
                  ),
                  h('div', { class: 'command' }, h('code', {}, visible(resume)), copyButton(resume)),
                ),
            },
          ]
        : []),
    ]);
  };
  hooks.showPanel({
    id: panelId('member', roomId, name),
    title: label(name),
    tab: 'team',
    under: true,
    up: teamPanel,
    draw: (box) => {
      box.append(head, why, list, went, foot);
      update();
    },
    update,
  });
}
hooks.panels.member = memberPanel;
