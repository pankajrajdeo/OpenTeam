// What a press in the list or in the head did, said where the person looks, with the way back. It goes away by itself.
import { $, adrift, h } from '../parts/element.js';
import { button, iconButton } from '../parts/button.js';
import { badNote, note } from '../parts/notice.js';
import { announce } from './notices.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';

const LONG = 9000;
let last = null;

function hush() {
  clearTimeout(last?.timer);
  last?.el.remove();
  last = null;
}

function put(el, stays) {
  hush();
  el.classList.add('passing');
  const box = $('side').checkVisibility() ? $('list-said') : $('notices');
  box.append(el);
  const me = { el, timer: 0 };
  last = me;
  const go = () => {
    if (last === me) hush();
  };
  const later = () => {
    clearTimeout(me.timer);
    if (!stays)
      me.timer = setTimeout(() => (el.matches(':hover') || el.querySelector(':focus-visible') ? later() : go()), LONG);
  };
  later();
  // What was pressed is gone: the way back is what comes next, also with the keyboard.
  if (adrift()) el.querySelector('button')?.focus({ preventScroll: true });
}

export const say = (words, undo) => {
  announce(words);
  put(
    note(
      words,
      undo
        ? button(
            'Undo',
            async () => {
              hush();
              await undo();
              if (document.activeElement === document.body) $('title').focus({ preventScroll: true });
            },
            { class: 'low' },
          )
        : '',
      iconButton('close', 'Close', hush, { class: 'low' }),
    ),
    false,
  );
};
export const sayBad = (words) => put(badNote(words, iconButton('close', 'Close', hush, { class: 'low' })), true);

// What can only be changed by hand. "Show file" opens it in Finder, so it is offered only on that computer.
export const byHand = () =>
  h(
    'p',
    { class: 'small quiet' },
    'Set by hand in the settings file. ',
    app.me.device
      ? ''
      : button('Show file', () => api('/api/settings-file/show', {}).catch((error) => sayBad(error.message)), {
          class: 'low',
        }),
  );
