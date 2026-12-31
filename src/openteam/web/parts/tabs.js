// Tabs: { id, words, count }. One is in the Tab order, the arrow keys move to the others.
import { h } from './element.js';

export function tabs(name, all, chosen, onpick, controls) {
  const box = h(
    'div',
    { class: 'tabs', role: 'tablist', 'aria-label': name },
    all.map((t) =>
      h(
        'button',
        {
          type: 'button',
          role: 'tab',
          'data-tab': t.id,
          'aria-selected': String(t.id === chosen),
          'aria-controls': controls,
          tabindex: t.id === chosen ? '0' : '-1',
          onclick: () => onpick(t.id),
        },
        t.words,
        t.count ? h('span', { class: 'count' }, String(t.count)) : '',
      ),
    ),
  );
  box.addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = all[(all.findIndex((t) => t.id === e.target.dataset.tab) + step + all.length) % all.length].id;
    onpick(next);
    document.querySelector(`[role=tab][data-tab="${CSS.escape(next)}"]`)?.focus();
  });
  return box;
}
