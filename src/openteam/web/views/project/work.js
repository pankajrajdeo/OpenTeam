// The tab "Work": the tasks of the project with who does what, its conversations, its goals and routines.
import { h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { keyed } from '../../parts/keyed.js';
import { row } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { ago, label, list } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { hrefOf } from '../../app/address.js';
import { STATES } from '../conversation/talk.js';
import { board, counted, doneWords } from '../tasks/board.js';
import { goingRow, goingSign, waitsForPerson } from '../tasks/going.js';
import { addTask, openTask } from '../tasks/task.js';
import { inWords, needsYou, often } from '../settings/routines.js';
import { forYou, waitingPart } from '../waiting.js';

export async function load(project) {
  const at = `?project=${encodeURIComponent(project)}`;
  const [now, { tasks }, { routines }] = await Promise.all([
    api(`/api/overview${at}`),
    api(`/api/todo${at}`),
    api('/api/routines'),
  ]);
  return { waiting: now.proposals, now, tasks, routines: routines.filter((r) => r.project === project) };
}

const head = (title, ...more) => h('div', { class: 'part-head' }, h('h2', {}, title), more);

function tasksPart() {
  let last = null;
  const all = board((id) =>
    openTask(
      last.tasks.find((t) => t.id === id),
      last.tasks,
      {
        done: last.again,
        told: true,
        see: (t) => {
          location.hash = hrefOf(t.child_room);
        },
      },
    ),
  );
  const sum = h('p', { class: 'quiet', role: 'status' });
  const add = button([icon('plus', 's'), 'Add a task'], () => addTask({ project: last.project, done: last.again }), {
    class: 'low',
  });
  const none = h(
    'p',
    { class: 'quiet' },
    'Nothing is planned. Add a task here, or write to your team: it splits larger work by itself.',
  );
  const el = h('section', {}, head('Tasks', sum, add), none, all.el);
  el.update = (now) => {
    last = now;
    const { tasks } = now;
    const c = counted(tasks);
    none.hidden = !!tasks.length;
    all.el.hidden = !tasks.length;
    const words = [
      tasks.length ? doneWords(c) : '',
      c.yours ? `${c.yours} ${c.yours === 1 ? 'waits' : 'wait'} for you` : '',
      c.others ? `${tasks.length ? 'waits' : 'Waits'} for ${c.others}` : '',
    ]
      .filter(Boolean)
      .join(', ');
    if (sum.textContent !== words) sum.textContent = words;
    all.update(tasks);
  };
  return el;
}

const ended = (r) =>
  row({
    front: icon('say'),
    title: r.name,
    href: hrefOf(r.room),
    end: h('time', { class: 'quiet small', datetime: new Date(r.at * 1000).toISOString() }, ago(r.at)),
    about: [
      r.state === 'done' ? '' : state(...(STATES[r.state] ?? ['failed', 'Failed'])),
      r.result
        ? h('span', { class: 'came', dir: 'auto' }, r.result)
        : h('span', { class: 'came' }, list(r.members.map(label))),
    ],
  });

function talksPart() {
  const rows = h('ul', { class: 'rows' });
  const none = h('p', { class: 'quiet' }, 'No conversation yet.');
  const el = h('section', {}, head('Conversations'), none, rows);
  el.update = ({ now }) => {
    const work = [...now.at_work].sort((a, b) => waitsForPerson(b) - waitsForPerson(a));
    none.hidden = !!(work.length || now.finished_lately.length);
    keyed(rows, [
      ...work.map((r) => ({ key: r.room, sign: goingSign(r), make: () => goingRow(r) })),
      ...now.finished_lately.map((r) => ({
        key: r.room,
        sign: `${r.name}${r.state}${r.result}${ago(r.at)}`,
        make: () => ended(r),
      })),
    ]);
  };
  return el;
}

function routineRow(r) {
  const stands = needsYou(r)
    ? state('yours', 'Waits for you')
    : r.paused === 'done'
      ? state('done', 'Reached')
      : r.paused
        ? state('stopped', 'Paused')
        : '';
  const next = !r.paused && r.next ? `, next ${inWords(r.next)}` : '';
  return row({
    front: icon(r.until ? 'goal' : 'clock'),
    title: r.name,
    href: '#settings=routines',
    about: [
      stands,
      h(
        'span',
        { dir: 'auto' },
        r.until
          ? `Until: ${r.until.done_when}. ${r.until.runs} of at most ${r.until.most} runs${next}`
          : `${often(r.when)}${next}`,
      ),
    ],
  });
}

function routinesPart() {
  const rows = h('ul', { class: 'rows' });
  const none = h(
    'p',
    { class: 'quiet' },
    'Nothing repeats here. A routine runs at the times you choose, a goal until it is reached.',
  );
  const el = h(
    'section',
    {},
    head('Goals and routines', h('a', { class: 'b low', href: '#settings=routines' }, 'Change')),
    none,
    rows,
  );
  el.update = ({ routines }) => {
    none.hidden = !!routines.length;
    keyed(
      rows,
      routines.map((r) => ({
        key: String(r.id),
        sign: JSON.stringify([r.name, r.when, r.next && inWords(r.next), r.paused, r.until]),
        make: () => routineRow(r),
      })),
    );
  };
  return el;
}

export function draw(box, data, again, project) {
  keyed(box, [
    { key: 'asked', sign: '', make: () => waitingPart() },
    { key: 'tasks', sign: '', make: tasksPart },
    {
      key: 'halves',
      sign: '',
      make: () => {
        const parts = [talksPart(), routinesPart()];
        const el = h('div', { class: 'halves' }, parts);
        el.update = (now) => parts.forEach((p) => p.update(now));
        return el;
      },
    },
  ]);
  box.kept.get('asked').el.update(forYou(project));
  for (const key of ['tasks', 'halves']) box.kept.get(key).el.update({ ...data, again, project });
}
