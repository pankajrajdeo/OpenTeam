// The line of tabs at the top of the panel. The open one can be closed, a plus offers what is not open.
// Arrow keys, Home and End move between the tabs; Delete closes the one that has the focus, as the small x does for a pointer.
import { h, icon } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';

// all: { id, words, fixed }. more: the same for what the plus offers, with `icon` and `value`.
export function strip({ all, chosen, more, controls, onpick, onclose }) {
  const list = h(
    'div',
    { class: 'pstrip-tabs', role: 'tablist', 'aria-label': 'Panel' },
    all.map((t) => {
      const on = t.id === chosen;
      return h(
        'span',
        { class: `ptab${on ? ' on' : ''}${t.fixed ? '' : ' closes'}`, role: 'presentation' },
        h(
          'button',
          {
            type: 'button',
            role: 'tab',
            'data-tab': t.id,
            'aria-selected': String(on),
            'aria-controls': controls,
            'aria-keyshortcuts': t.fixed ? null : 'Delete',
            tabindex: on ? '0' : '-1',
            onclick: () => onpick(t.id),
          },
          t.words,
        ),
        t.fixed
          ? ''
          : h(
              'span',
              { class: 'ptab-x', 'aria-hidden': 'true', title: `Close ${t.words}`, onclick: () => onclose(t.id) },
              icon('close', 's'),
            ),
      );
    }),
  );
  const focus = (id) => document.querySelector(`[role=tab][data-tab="${CSS.escape(id)}"]`)?.focus();
  list.addEventListener('keydown', (e) => {
    const at = all.findIndex((t) => t.id === e.target.dataset.tab);
    if (at < 0) return;
    if (e.key === 'Delete' && !all[at].fixed) {
      e.preventDefault();
      onclose(all[at].id);
      return;
    }
    const next = { ArrowRight: all[(at + 1) % all.length], ArrowLeft: all.at(at - 1), Home: all[0], End: all.at(-1) }[
      e.key
    ];
    if (!next) return;
    e.preventDefault();
    onpick(next.id);
    focus(next.id);
  });
  const plus = more.length
    ? iconButton(
        'plus',
        'Open another tab',
        () =>
          pick(
            plus,
            'Open another tab',
            more.map((t) => ({
              title: t.words,
              icon: t.icon,
              value: t.value,
              act: () => {
                onpick(t.id);
                focus(t.id);
              },
            })),
          ),
        { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
      )
    : '';
  return h('div', { class: 'pstrip' }, list, plus);
}
