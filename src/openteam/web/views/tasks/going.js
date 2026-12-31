// A conversation that goes on, as a row: who works, since when, what it waits for. On the page of a project and on "At work".
import { h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { count, label, list, ticking, visible, everyone, capital } from '../../parts/words.js';
import { hrefOf, projectHref } from '../../app/address.js';
import { waitsFor } from '../settings/limits.js';
import { STATES } from '../conversation/talk.js';
import { newsWords } from '../talks.js';

export const waitsForPerson = (r) => !!(r.questions || r.approvals || r.tasks?.yours);

const SOME = 3; // of those who say how far they are
const short = (text) => {
  const line = (
    visible(text)
      .split('\n')
      .find((l) => l.trim()) ?? ''
  ).replace(/:\s*$/, '');
  return line.length > 120 ? `${line.slice(0, 120).trim()}…` : line;
};

// What it waits for, or who works. The same words as in the list.
function says(r) {
  if (r.approvals) return [state('yours', r.approvals > 1 ? `${r.approvals} things to allow` : 'Waits for your yes')];
  if (r.questions)
    return [state('yours', 'Waits for your answer'), h('span', { dir: 'auto' }, short(r.questions[0].question))];
  if (r.news) return [state(...newsWords(r.news))];
  const mine = r.people?.filter((t) => !t.who) ?? [];
  const theirs = r.people?.filter((t) => t.who) ?? [];
  return [
    mine.length || (!r.people && r.tasks?.yours)
      ? state('yours', mine.length === 1 ? `Waits for you: ${mine[0].title}` : 'Waits for you')
      : '',
    r.busy?.length
      ? state(
          'doing',
          r.busy.length > 3
            ? `${r.busy.length} at work`
            : `${capital(everyone(r.busy))} ${r.busy.length === 1 ? 'works' : 'work'}`,
        )
      : r.paused
        ? state('next', waitsFor(r.paused))
        : r.state === 'queued'
          ? state('next', r.waits === 'place' ? 'Waits for a free place' : STATES.queued[1])
          : '',
    theirs.length ? h('span', {}, `Waits for ${list([...new Set(theirs.map((t) => t.who))])}`) : '',
  ];
}

export function goingRow(r, { where = false, stop = null } = {}) {
  const far = r.tasks?.all ? h('span', {}, `${r.tasks.done} of ${count(r.tasks.all, 'task')} done`) : '';
  const project = where
    ? r.project
      ? h('a', { class: 'with-icon', href: projectHref(r.project) }, icon('folder', 's'), r.project)
      : h('span', {}, 'No project')
    : '';
  return h(
    'li',
    { class: 'going' },
    icon('say'),
    h(
      'div',
      { class: 'what' },
      h('a', { class: 'name', href: hrefOf(r.room), dir: 'auto' }, r.name),
      h('div', { class: 'stands' }, project, says(r), far),
      r.progress?.length
        ? h(
            'ul',
            { class: 'far' },
            r.progress
              .slice(0, SOME)
              .map((p) =>
                h(
                  'li',
                  { dir: 'auto' },
                  r.progress.length > 1 || r.busy?.length > 1 ? h('b', {}, `${label(p.who)}: `) : '',
                  visible(p.text),
                ),
              ),
            r.progress.length > SOME ? h('li', {}, `${r.progress.length - SOME} more at work`) : '',
          )
        : '',
    ),
    r.since && r.busy?.length ? ticking(r.since) : '',
    stop && r.active !== false
      ? button('Stop', (e) => stop(e.currentTarget, r), { class: 'low', 'aria-label': `Stop “${r.name}”` })
      : '',
  );
}
export const goingSign = (r) =>
  JSON.stringify([
    r.name,
    r.state,
    r.busy,
    r.tasks,
    r.progress,
    r.approvals,
    r.questions?.map((q) => q.question),
    r.people,
    r.project,
    r.active,
    r.paused,
    r.news,
  ]);
