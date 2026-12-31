// All the work of one member: what it does now, what it did before, and how to go on with it in a terminal.
import { h } from '../../parts/element.js';
import { copyButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { blank } from './blank.js';
import { keyed } from '../../parts/keyed.js';
import { update as refill } from '../../parts/text.js';
import { label, ticking, tokens, visible, when } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { stepsOf } from '../conversation/talk.js';
import { own, stepList, summary } from '../conversation/steps.js';
import { Writing } from '../conversation/writing.js';
import { actOf, crew, teamPanel, program, rights, room } from './team.js';
import { todo } from './todo.js';
import { fileContext } from './viewer.js';

const MOST = 12;
const ENDED = {
  queued: 'starts when there is a place',
  done: 'answered without steps',
  interrupted: 'stopped to hear you',
  cancelled: 'stopped',
  failed: 'failed',
  timeout: 'ran out of time',
};

function turn({ t: first, r: home }) {
  const title = h('h3', {});
  const list = h('ol', { class: 'steps' });
  const text = h('div', { class: 'prose', dir: 'auto' });
  const context = fileContext(home.room.id, [], { root: home.room.cwd });
  const writing = new Writing(text, context);
  let drawn = null;
  return {
    el: h('section', {}, title, list, text),
    update({ t, r }) {
      const steps = stepsOf(r, first.id);
      const live = t.state === 'running';
      const task = todo().tasks.find((x) => x.child_run === t.run);
      keyed(title, [
        {
          key: 'title',
          sign: `${t.state}${steps.length}${task?.title}`,
          make: () =>
            h(
              'span',
              {},
              h('span', {}, live ? 'Now' : t.started ? when(t.started) : 'Waiting', task ? `: ${task.title}` : ''),
              h(
                'span',
                { class: 'quiet small' },
                live ? ticking(t.started) : steps.length ? summary(steps, t) : (ENDED[t.state] ?? t.state),
              ),
            ),
        },
      ]);
      stepList(list, own(steps), r);
      list.hidden = !steps.length;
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
  const list = h('div', { class: 'turns' });
  const foot = h('div', { class: 'loose' });
  const turns = new Map();
  const update = () => {
    const one = crew().find((x) => x.name === name);
    if (!one) {
      keyed(head, []);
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
      box.append(head, list, foot);
      update();
    },
    update,
  });
}
hooks.panels.member = memberPanel;
