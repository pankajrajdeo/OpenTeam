// A routine or a skill that a member proposes: all of it, with "Add" and "Do not add". Shown at the head of the page where it would be kept.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { button, plainButton } from '../../parts/button.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { act, only, part, source, wrongAt } from './page.js';

const proposed = source('/api/proposals');
export const loadProposed = proposed.load;

// `by`: how the same card under "Waits for you" answers.
export function card(p, tell, added, by = null) {
  const key = `proposed ${p.id}`;
  const kept = (keep) =>
    act(
      key,
      async () => {
        await api(`/api/proposals/${p.id}`, { keep });
        if (keep) await added(p);
      },
      async () => {
        await Promise.all([proposed.load(), hooks.reload()]);
      },
    );
  const answer = by ?? kept;
  const from = [
    `Proposed by ${label(p.by)}`,
    p.read_web && 'after it had read the web',
    p.used_tools && 'after it had used other services',
    p.cleaned && 'something that looked like a secret was taken out',
  ]
    .filter(Boolean)
    .join(', ');
  return h(
    'li',
    { class: 'awaits' },
    by ? '' : h('b', { dir: 'auto' }, p.name),
    tell(p),
    h(
      'p',
      { class: 'quiet small' },
      `${from}. `,
      p.room && !by ? h('a', { href: `#room=${encodeURIComponent(p.room)}` }, 'See the conversation') : '',
    ),
    app.me.device
      ? ''
      : h(
          'div',
          { class: 'acts' },
          button('Add', () => answer(true), { 'aria-label': `Add: ${p.name}` }),
          plainButton('Do not add', () => answer(false), { 'aria-label': `Do not add: ${p.name}` }),
        ),
    wrongAt(key),
  );
}

// `tell` draws what is in it; `added` is called once it is kept.
export function proposals(kind, tell, added) {
  const mine = (proposed.data ?? []).filter((p) => p.kind === kind);
  return mine.length
    ? part(
        'Proposed by your team',
        null,
        app.me.device ? only('This is decided') : h('p', { class: 'quiet' }, 'Nothing of it counts before you add it.'),
        h(
          'ul',
          { class: 'rows' },
          mine.map((p) => card(p, tell, added)),
        ),
      )
    : '';
}
