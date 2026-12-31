// Everything is paused: since when, and the one press that lets it go on. It stands above every view, on a phone also above the list.
import { $, h, icon } from '../parts/element.js';
import { busy, button } from '../parts/button.js';
import { clock, date } from '../parts/words.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { hooks } from '../app/hooks.js';
import { sayBad } from './said.js';

const since = (t) => {
  const at = new Date(t * 1000);
  return at.toDateString() === new Date().toDateString() ? clock.format(at) : `${date.format(at)}, ${clock.format(at)}`;
};

export const setPause = (el, on) =>
  busy(el, async () => {
    try {
      await api('/api/pause', { on });
    } catch (error) {
      sayBad(error.message);
    }
    await hooks.reload();
    hooks.redraw();
    hooks.refresh();
    // The button that was pressed is gone: the focus goes to the one that lets it go on again.
    // Two of them exist, and only one is on screen (the other belongs to the other width).
    if (app.me.paused) [...document.querySelectorAll('.paused button')].find((b) => b.offsetParent)?.focus();
  });

export function drawPaused() {
  const at = app.me?.paused ?? '';
  for (const id of ['paused', 'paused-side']) {
    const host = $(id);
    if (host.dataset.at === String(at)) continue;
    const held = host.contains(document.activeElement);
    host.dataset.at = String(at);
    host.replaceChildren(
      at
        ? h(
            'div',
            { class: 'note warn' },
            icon('clock'),
            h('p', {}, h('b', {}, `Paused since ${since(at)}.`), ' Nothing runs until you go on.'),
            button('Go on', (e) => setPause(e.currentTarget, false)),
          )
        : '',
    );
    if (held && !at) $('title').focus();
  }
}
