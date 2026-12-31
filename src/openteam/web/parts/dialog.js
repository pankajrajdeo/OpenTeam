// The one dialog. It takes the focus, keeps it, closes on Escape and gives it back. No dialog opens a second one: its content is replaced.
import { h } from './element.js';
import { button, iconButton, plainButton } from './button.js';

let box = null;
let keep = null; // the question whether to give up what was typed

const written = () =>
  [...box.querySelectorAll('form input:not([type=checkbox], [type=radio], [type=search]), form textarea')].some(
    (x) => x.value.trim() && x.value !== x.defaultValue,
  );

// What was typed is not thrown away without asking: true while the person is being asked.
function asks() {
  if (keep?.isConnected || !written()) return false;
  keep = h(
    'div',
    { class: 'note', role: 'alert' },
    h('p', {}, 'Give up what you typed?'),
    plainButton('Keep writing', () => {
      keep.remove();
      box.querySelector('input, textarea')?.focus();
    }),
    button('Give up', close),
  );
  box.append(keep);
  keep.scrollIntoView({ block: 'nearest' });
  return true;
}

function build() {
  box = h('dialog', { id: 'dialog', 'aria-labelledby': 'dialog-title' });
  // Escape and the button in the corner ask first. A second time they do it.
  box.addEventListener('cancel', (e) => {
    if (asks()) e.preventDefault();
  });
  document.body.append(box);
}

export function dialog(heading, ...content) {
  if (!box) build();
  keep = null;
  const corner = iconButton(
    'close',
    'Close',
    () => {
      if (!asks()) close();
    },
    { class: 'low dialog-x' },
  );
  box.replaceChildren(corner, h('h2', { id: 'dialog-title' }, heading), ...content);
  if (!box.open) {
    box.showModal();
    // The focus starts in the content, not on the button in the corner.
    if (document.activeElement === corner)
      box
        .querySelector(
          ':is(input:not([type=hidden]), select, textarea, button, a[href], summary):enabled:not(.dialog-x), a[href]',
        )
        ?.focus();
  }
  return box;
}
export const close = () => box?.close();
// Somewhere else was opened behind it: it goes, unless something is written in it.
export const leave = () => {
  if (box?.open && !written()) close();
};
export const cancel = () => plainButton('Cancel', close);
export const dialogOpen = () => !!box?.open;
