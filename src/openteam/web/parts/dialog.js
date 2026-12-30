// The one dialog. It takes the focus, keeps it, closes on Escape and gives it back. No dialog opens a second one: its content is replaced.
import { h } from './element.js';
import { button, plainButton } from './button.js';

let box = null;
let keep = null;      // the question whether to give up what was typed

const written = () => [...box.querySelectorAll('form input:not([type=checkbox], [type=radio], [type=search]), form textarea')].some((x) => x.value.trim() && x.value !== x.defaultValue);

function build() {
  box = h('dialog', { id: 'dialog', 'aria-labelledby': 'dialog-title' });
  // Escape does not throw away what was typed without asking. A second Escape does.
  box.addEventListener('cancel', (e) => {
    if (keep?.isConnected || !written()) return;
    e.preventDefault();
    keep = h('div', { class: 'note', role: 'alert' }, h('p', {}, 'Give up what you typed?'), plainButton('Keep writing', () => { keep.remove(); box.querySelector('input, textarea')?.focus(); }), button('Give up', close));
    box.append(keep);
    keep.scrollIntoView({ block: 'nearest' });
  });
  document.body.append(box);
}

export function dialog(heading, ...content) {
  if (!box) build();
  keep = null;
  box.replaceChildren(h('h2', { id: 'dialog-title' }, heading), ...content);
  if (!box.open) box.showModal();
  return box;
}
export const close = () => box?.close();
export const cancel = () => plainButton('Cancel', close);
export const dialogOpen = () => !!box?.open;
