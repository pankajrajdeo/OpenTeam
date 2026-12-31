// The ways in which several members work on one message, each with its figure. A full square changes files, an empty one only reads and answers.
const NS = 'http://www.w3.org/2000/svg';

// words, sentence, squares [x, y, full], lines
export const WAYS = {
  share: [
    'The team decides',
    'One leads, splits it up and asks the others.',
    [
      [2, 10, 1],
      [48, 1, 1],
      [48, 19, 1],
    ],
    'M14 15h12M44 6H34q-8 0-8 9t8 9h10',
  ],
  relay: [
    'One after another',
    'Plan, then the work, then the check.',
    [
      [1, 10],
      [25, 10, 1],
      [49, 10],
    ],
    'M14 15h7M19 13l2 2-2 2M38 15h7M43 13l2 2-2 2',
  ],
  review: [
    'Build and review',
    'One builds, and what the others find is repaired.',
    [
      [2, 10, 1],
      [48, 10],
    ],
    'M16 11h27M40 8l3 3-3 3M44 20H17M20 17l-3 3 3 3',
  ],
  deliberation: [
    'Check each other',
    'Everyone answers, then checks the others.',
    [
      [2, 10],
      [48, 10],
    ],
    'M17 15h26M20 12l-3 3 3 3M40 12l3 3-3 3',
  ],
  parallel: [
    'Each on their own',
    'Everyone answers alone, at the same time.',
    [
      [5, 10],
      [25, 10],
      [45, 10],
    ],
    '',
  ],
};

export function figure(way) {
  const make = (tag, values) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(values)) el.setAttribute(k, v);
    return el;
  };
  const [, , squares, lines] = WAYS[way];
  const svg = make('svg', { class: 'way-fig', viewBox: '0 0 60 30', 'aria-hidden': 'true' });
  svg.append(
    ...squares.map(([x, y, full]) =>
      make('rect', { x, y, width: 10, height: 10, rx: 2.5, ...(full ? { class: 'full' } : {}) }),
    ),
    make('path', { d: lines }),
  );
  return svg;
}

// Who does what, from the order of the names. The server deals the same parts: Groups.unsaved.
export const parts = (way, n) =>
  way === 'relay'
    ? [...(n > 2 ? ['plans'] : []), 'works', ...Array(Math.max(0, n - (n > 2 ? 2 : 1))).fill('checks')]
    : way === 'review'
      ? ['works', ...Array(n - 1).fill('checks')]
      : Array(n).fill('checks');
export const inOrder = (members) =>
  [...members].sort(
    (a, b) => ['plans', 'works', 'checks'].indexOf(a.part) - ['plans', 'works', 'checks'].indexOf(b.part),
  );
