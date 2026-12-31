// Several conversations at once: boxes in the list, and what can be done with those that are chosen.
import { $, h } from '../parts/element.js';
import { button, plainButton } from '../parts/button.js';
import { count } from '../parts/words.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { archive, exportAll, remove } from './talk-actions.js';
import { talkOf } from './talks.js';

const chosen = new Set();
let on = false;

export const choosing = {
  get on() {
    return on;
  },
  has: (t) => chosen.has(t.id),
  begin(id) {
    on = true;
    if (id) chosen.add(id);
    hooks.redraw();
    ($('list').querySelector('input:checked') ?? $('list').querySelector('input'))?.focus();
  },
  end() {
    if (!on) return;
    const held = $('side').contains(document.activeElement);
    on = false;
    chosen.clear();
    hooks.redraw();
    if (held) $('list-more').focus();
  },
  turn(t, yes) {
    yes ? chosen.add(t.id) : chosen.delete(t.id);
    drawChoosing();
  },
};

export function drawChoosing() {
  const bar = $('choosing');
  bar.hidden = !on;
  $('foot').hidden = on;
  if (!on) {
    bar.replaceChildren();
    delete bar.dataset.sign;
    return;
  }
  const all = [...chosen].map(talkOf).filter(Boolean);
  const back = all.length > 0 && all.every((t) => t.archived);
  const sign = JSON.stringify([all.map((t) => t.id), back]);
  if (bar.dataset.sign === sign) return;
  bar.dataset.sign = sign;
  const held = bar.contains(document.activeElement) ? document.activeElement.dataset.do : null;
  const none = !all.length;
  const act = (id, words, work, more = {}) =>
    button(words, () => work(all), { class: 'low', 'data-do': id, disabled: none, ...more });
  bar.replaceChildren(
    h(
      'div',
      { class: 'acts' },
      h('p', { role: 'status' }, none ? 'Choose conversations' : `${all.length} chosen`),
      plainButton('Done', choosing.end, { class: 'low', 'data-do': 'end' }),
    ),
    h(
      'div',
      { class: 'acts' },
      act('archive', back ? 'Bring back' : 'Archive', async (those) => {
        choosing.end();
        await archive(back ? those : those.filter((t) => !t.archived), !back);
      }),
      act('export', all.length > 1 ? `Export ${count(all.length, 'conversation')}` : 'Export conversation', exportAll),
      app.me?.device ? '' : act('delete', 'Delete…', remove, { class: 'low bad' }),
    ),
  );
  if (held) (bar.querySelector(`[data-do="${held}"]:enabled`) ?? bar.querySelector('[data-do="end"]')).focus();
}

document.addEventListener('keydown', (e) => {
  if (
    e.key === 'Escape' &&
    on &&
    !e.defaultPrevented &&
    $('side').contains(document.activeElement) &&
    !document.querySelector('dialog[open], :popover-open')
  ) {
    e.preventDefault();
    choosing.end();
  }
});
