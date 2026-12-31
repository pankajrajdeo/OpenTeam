// The shared work as rows: who, and what each one has done, does now and does next. The same rows over a conversation and on the page of a project.
import { h } from '../../parts/element.js';
import { bar } from '../../parts/bar.js';
import { linkButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { keyed } from '../../parts/keyed.js';
import { count, label, list, ticking, visible, capital } from '../../parts/words.js';

const SOME = 3; // finished tasks of one member that are in sight at once

const doer = (task) => (task.kind === 'person' ? (task.who ?? 'human') : task.kind === 'crew' ? 'lead' : task.who);
const isPerson = (task) => task.kind === 'person' && !!task.who;

export function afterWords(task, all) {
  const before = task.waits_for
    .map((n) => all.find((x) => x.room === task.room && x.number === n)?.title)
    .filter(Boolean);
  return before.length > 1
    ? `After “${before[0]}” and ${before.length - 1} more`
    : before.length
      ? `After “${before[0]}”`
      : 'After another task';
}

// Where a task stands: its column, the kind of its strip and a word about it. `now(task)` knows what goes on: { ask, step }.
export function standing(task, all, now = () => ({})) {
  const { ask, step } = now(task);
  const words = visible(task.error ?? '');
  if (ask) return ['now', 'yours', 'Waits for your yes'];
  if (task.terminal) return ['now', 'doing', 'You, in the terminal'];
  if (task.yours) return ['now', task.who ? 'waits' : 'yours', task.who ? `Waits for ${task.who}` : 'Waits for you'];
  switch (task.state) {
    case 'done':
      return ['done', 'done', task.word === 'done, not checked' ? 'Not checked' : ''];
    case 'dropped':
      return ['done', 'stopped', 'Left out'];
    case 'doing':
      return ['now', 'doing', visible(task.progress ?? '') || step || ''];
    case 'joining':
      return ['now', 'doing', 'Its changes are joined with the others'];
    case 'failed':
      return ['now', 'failed', words || 'It did not come through'];
    case 'stopped':
      return ['now', 'stopped', 'Stopped'];
    case 'planned':
      return task.after.length
        ? ['next', 'waits', afterWords({ ...task, waits_for: task.after }, all)]
        : ['next', 'next', ''];
    default:
      return task.waits_for.length
        ? ['next', 'waits', afterWords(task, all)]
        : [
            'next',
            'next',
            task.word.startsWith('waits for the limit')
              ? capital(task.word)
              : task.kind === 'crew'
                ? 'The team decides who does it'
                : '',
          ];
  }
}

export function board(open, heading = 'h3') {
  const rows = h('ul', { class: 'board-rows' });
  const el = h(
    'div',
    { class: 'board' },
    h(
      'p',
      { class: 'board-head', 'aria-hidden': 'true' },
      h('span', {}),
      h('span', {}, 'Done'),
      h('span', {}, 'Now'),
      h('span', {}, 'Next'),
    ),
    rows,
  );
  const whole = new Set();
  const update = (tasks, now) => {
    const who = Map.groupBy(tasks, doer);
    // First the team, then its members, then the people, and the person who looks last: next to the message box.
    const rank = (n) => (n === 'lead' ? 0 : n === 'human' ? 3 : isPerson(who.get(n)[0]) ? 2 : 1);
    const order = [...who.keys()].sort((a, b) => rank(a) - rank(b));
    keyed(
      rows,
      order.map((name) => ({ key: name, sign: '', make: () => row(name, rank(name) === 2) })),
    );
    for (const name of order) rows.kept.get(name).el.update(who.get(name), tasks, now);
  };
  function row(name, person) {
    const cells = {
      done: h('ul', { class: 'done' }),
      now: h('ul', { class: 'now' }),
      next: h('ul', { class: 'next' }),
    };
    const li = h(
      'li',
      {},
      h(heading, {}, face(name, '', person), h('span', { dir: 'auto' }, label(name))),
      Object.values(cells),
    );
    li.update = (mine, all, now) => {
      const items = { done: [], now: [], next: [] };
      for (const task of mine) {
        const [column, kind, about] = standing(task, all, now);
        items[column].push({
          key: String(task.id),
          sign: [kind, about, task.title].join('|'),
          make: () =>
            h(
              'li',
              {},
              bar(kind, task.title, about, kind === 'doing' && task.started ? ticking(task.started) : '', () =>
                open(task.id),
              ),
            ),
        });
      }
      const many = items.done.length > SOME + 1;
      if (many) {
        const every = whole.has(name);
        const rest = items.done.length - SOME;
        if (!every) items.done.splice(0, rest);
        items.done.unshift({
          key: 'more',
          sign: `${every}${rest}`,
          make: () =>
            h(
              'li',
              {},
              linkButton(
                every ? 'Show less' : `${rest} more done`,
                () => {
                  every ? whole.delete(name) : whole.add(name);
                  li.update(mine, all, now);
                },
                { 'aria-expanded': String(every) },
              ),
            ),
        });
      }
      for (const [column, cell] of Object.entries(cells)) {
        keyed(cell, items[column]);
        cell.setAttribute('aria-label', column === 'done' ? 'Done' : column === 'now' ? 'Now' : 'Next');
        cell.hidden = false;
        cell.classList.toggle('none', !items[column].length);
      }
    };
    return li;
  }
  return { el, update };
}

// The same in one line: how much is done, what waits for the person, who works.
export function counted(tasks, now = () => ({})) {
  const kept = tasks.filter((t) => t.state !== 'dropped');
  const kinds = Map.groupBy(kept, (t) => standing(t, kept, now)[1]);
  const of = (kind) => kinds.get(kind) ?? [];
  const others = [...new Set(kept.filter((t) => t.yours && t.who).map((t) => t.who))];
  return {
    all: kept.length,
    done: of('done').length,
    yours: of('yours').length,
    failed: of('failed').length,
    busy: [
      ...new Set(
        of('doing')
          .filter((t) => !t.terminal)
          .map(doer),
      ),
    ],
    others: others.length ? list(others) : '',
    planned: kept.length > 0 && kept.some((t) => t.state === 'planned'),
  };
}
export const doneWords = (c) =>
  c.done === c.all
    ? c.all === 1
      ? 'The task is done'
      : c.all === 2
        ? 'Both tasks are done'
        : `All ${c.all} tasks are done`
    : c.done
      ? `${c.done} of ${c.all} tasks done`
      : count(c.all, 'task');
