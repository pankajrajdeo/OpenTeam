// What waits for the person, as the server says it (engine/yours.py): their number, the same everywhere, and the rows of the list for
// what has no conversation. They are answered as cards under "At work" (cards.js).
import { h } from '../parts/element.js';
import { state } from '../parts/state.js';
import { app } from '../app/state.js';

export const pending = () => (app.atWork?.items ?? []).filter((i) => !app.answered.has(i.key));
export const waitCount = () => pending().length;

// Those that wait in a conversation. A proposal may name the conversation it came from, but nothing there waits for it.
const IN_TALK = ['approval', 'question', 'task', 'tool', 'limit', 'failed'];
export const inTalks = () => pending().filter((i) => IN_TALK.includes(i.kind));

// kind: what one is called, what several are, and who asks.
const KINDS = {
  memory: ['Something to remember', 'things to remember', 'Proposed by your team'],
  desk: ['A question to decide', 'questions to decide', 'Asked by a channel agent'],
  check: ['A check to keep', 'checks to keep', 'Proposed by your team'],
  new_routine: ['A routine to add', 'routines to add', 'Proposed by your team'],
  new_skill: ['A skill to add', 'skills to add', 'Proposed by your team'],
  routine: ['A routine waits for you', 'routines wait for you', 'Paused until you look at it'],
  request: ['A request from others', 'requests from others', 'Nothing runs until you say so'],
};
export const decisions = () =>
  Object.entries(Object.groupBy(pending(), (i) => i.kind))
    .filter(([kind]) => KINDS[kind])
    .map(([kind, { length: n }]) => {
      const [one, many, from] = KINDS[kind];
      return { key: kind, title: n === 1 ? one : `${n} ${many}`, from };
    });

export const decisionRow = (d) => ({
  key: d.key,
  sign: `${d.title}${d.from}`,
  make: () =>
    h(
      'li',
      { class: 'item' },
      h(
        'a',
        { class: 'talk', href: '#work' },
        h('span', { class: 'cut' }, d.title),
        h('span', { class: 'under' }, state('yours', d.from)),
      ),
    ),
});
