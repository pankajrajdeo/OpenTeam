// What waits for the person: the rows under "Waits for you" and their number, by the same rule as the server (engine/yours.py) counts it for
// the Mac app. A conversation is one row; each kind of thing to decide that has no conversation is one too.
import { h } from '../parts/element.js';
import { count } from '../parts/words.js';
import { state } from '../parts/state.js';
import { app } from '../app/state.js';
import { forYou } from './waiting.js';
import { talks, waitsForYou } from './talks.js';

// Each as { key, title, href, from }: where it is decided, and who asks.
export function decisions() {
  const { me } = app;
  const kinds = [
    [me?.proposals, '#settings=memory', 'Something to remember', 'things to remember', 'Proposed by your team'],
    [
      me?.questions,
      '#settings=channel-agents',
      'A question to decide',
      'questions to decide',
      me?.device ? 'Decide it on the computer' : 'Asked by a channel agent',
    ],
    [me?.check_proposals?.length, '#settings=projects', 'A check to keep', 'checks to keep', 'Proposed by your team'],
    [me?.proposed?.routine, '#settings=routines', 'A routine to add', 'routines to add', 'Proposed by your team'],
    [me?.proposed?.skill, '#settings=skills', 'A skill to add', 'skills to add', 'Proposed by your team'],
    [
      me?.routines_stuck,
      '#settings=routines',
      'A routine waits for you',
      'routines wait for you',
      'Paused until you look at it',
    ],
  ];
  return kinds
    .filter(([n]) => n)
    .map(([n, href, one, many, from]) => ({ key: one, title: n === 1 ? one : `${n} ${many}`, href, from }));
}
export function requests() {
  const n = forYou().length;
  return n
    ? [
        {
          key: 'asked',
          title: count(n, 'request from others', 'requests from others'),
          href: '#work',
          from: 'Nothing runs until you say so',
        },
      ]
    : [];
}
export const decisionRow = (d) => ({
  key: d.key,
  sign: `${d.title}${d.from}`,
  make: () =>
    h(
      'li',
      { class: 'item' },
      h(
        'a',
        { class: 'talk', href: d.href },
        h('span', { class: 'cut' }, d.title),
        h('span', { class: 'under' }, state('yours', d.from)),
      ),
    ),
});

export const waitCount = () => talks().filter(waitsForYou).length + decisions().length + requests().length;
