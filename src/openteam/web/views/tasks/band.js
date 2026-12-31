// Shared work over the messages: one line at rest that says how much is done, what waits for the person and who works. One press opens the board.
import { $, h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { keyed } from '../../parts/keyed.js';
import { unfold, unfolded } from '../../parts/move.js';
import { state } from '../../parts/state.js';
import { sayBad } from '../said.js';
import { clock, used, visible, everyone, capital } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { homeOf, rooms, stepsOf } from '../conversation/talk.js';
import { WORKS, own } from '../conversation/steps.js';
import { lookAtTodo, todo } from '../panel/todo.js';
import { memberPanel } from '../panel/member.js';
import { board, counted, doneWords } from './board.js';
import { addTask, openTask } from './task.js';

const chosen = new Map(); // conversation: open or shut, as the person left it

// What the member of a task does at this moment, and whether it waits for a yes.
function now(task) {
  const room = task.child_room && homeOf(task.child_room);
  if (!room || !['doing', 'joining'].includes(task.state)) return {};
  const turn = room.turns.findLast((t) => t.state === 'running');
  const step = turn && own(stepsOf(room, turn.id)).findLast((s) => WORKS[s.kind]);
  return {
    ask: (room.approvals ?? []).some((a) => a.state === 'pending'),
    step: step ? (step.state === 'running' && step.says) || `${WORKS[step.kind]} ${visible(step.title)}` : '',
  };
}

const again = () => {
  lookAtTodo(true);
  hooks.refresh();
};
const see = (task) => memberPanel(task.child_room, task.by ?? task.who);
function open(id) {
  const { tasks } = todo();
  openTask(
    tasks.find((t) => t.id === id),
    tasks,
    { done: again, see },
  );
}

// The line says first what matters most. On a narrow page the names give way to their number.
function line(c, shared) {
  const works = c.busy.length;
  const names = capital(everyone(c.busy));
  return [
    c.planned
      ? state('yours', 'The plan waits for your yes')
      : c.yours
        ? state('yours', `${c.yours} ${c.yours === 1 ? 'waits' : 'wait'} for you`)
        : '',
    c.failed ? state('failed', `${c.failed} failed`) : '',
    works
      ? state(
          'doing',
          h(
            'span',
            { class: works < 4 ? 'names' : null },
            works < 4 ? `${names} ${works === 1 ? 'works' : 'work'}` : `${works} at work`,
          ),
          works < 4 ? h('span', { class: 'number' }, `${works} at work`) : '',
        )
      : '',
    !works && shared.until ? state('next', `Goes on at ${clock.format(shared.until * 1000)}`) : '',
    c.others ? h('span', { class: 'quiet more' }, `Waits for ${c.others}`) : '',
  ].filter(Boolean);
}

// Whether a second agent checks the result before the person gets it. On another device it is only said.
function second() {
  const { check, tasks } = todo();
  const flip = async (e) => {
    const el = e.currentTarget;
    el.disabled = true;
    try {
      await api(`/api/rooms/${encodeURIComponent(tasks[0].room)}/check-results`, { on: !check });
    } catch (error) {
      sayBad(error.message);
    }
    el.disabled = false;
    again();
  };
  const name = 'Check the result with a second agent';
  return app.me?.device
    ? h('span', { class: 'quiet small' }, check ? 'A second agent checks the result.' : '')
    : [h('span', { 'aria-hidden': 'true' }, name), toggle(name, check, flip)];
}

let parts = null;
function build() {
  const all = board(open, 'h2');
  const words = h('span', { class: 'sum' });
  const fold = h(
    'button',
    {
      type: 'button',
      class: 'fold',
      'aria-controls': 'taskboard',
      onclick: () => {
        chosen.set(app.id, !unfolded(parts.box));
        drawBand();
      },
    },
    icon('chevron', 's'),
    words,
  );
  const add = button(
    [icon('plus', 's'), 'Add a task'],
    () => {
      const { tasks } = todo();
      addTask({ room: tasks[0].room, project: tasks[0].project, tasks, done: again });
    },
    { class: 'plain low' },
  );
  const spent = h('p', { class: 'small quiet' });
  const check = h('div', { class: 'second' });
  const box = h(
    'div',
    { id: 'taskboard', role: 'region', 'aria-label': 'Who does what', tabindex: '0' },
    all.el,
    h('div', { class: 'acts' }, add, check),
    spent,
  );
  parts = { all, words, fold, box, spent, check };
  $('taskband').append(fold, box);
}

export function drawBand() {
  const el = $('taskband');
  const home = app.view === 'talk' && app.talk && rooms().find((r) => r.room.tasks);
  if (home) lookAtTodo();
  const tasks = home ? todo().tasks : [];
  el.hidden = !tasks.length;
  if (el.hidden) return;
  if (!parts) build();
  const c = counted(tasks, now);
  const shown = chosen.get(app.id);
  const bits = [
    h(
      'b',
      {},
      doneWords(c).split(' tasks done')[0],
      doneWords(c).endsWith(' tasks done') ? [h('span', { class: 'names' }, ' tasks'), ' done'] : '',
    ),
    ...line(c, home.room.tasks),
  ];
  keyed(
    parts.words,
    bits.map((bit, i) => ({ key: String(i), sign: `${bit.className}${bit.textContent}`, make: () => bit })),
  );
  parts.fold.setAttribute('aria-expanded', String(!!shown));
  if (shown) parts.all.update(tasks, now);
  unfold(parts.box, !!shown);
  if (!shown) return;
  keyed(parts.check, [{ key: 'check', sign: String(todo().check), make: () => h('div', {}, second()) }]);
  const whole = used(todo().used);
  parts.spent.textContent = whole && `Everything together. ${whole}`;
}
