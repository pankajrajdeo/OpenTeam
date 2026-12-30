// What a press in the list or in the head did, said where the person looks, with the way back. It goes away by itself.
import { $ } from '../parts/element.js';
import { button, iconButton } from '../parts/button.js';
import { badNote, note } from '../parts/notice.js';

const LONG = 9000;
let last = null;

export function hush() {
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
  const go = () => { if (last === me) hush(); };
  const later = () => { clearTimeout(me.timer); if (!stays) me.timer = setTimeout(() => (el.matches(':hover, :focus-within') ? later() : go()), LONG); };
  later();
}

export const say = (words, undo) => put(note(words, undo ? button('Undo', () => { hush(); undo(); }, { class: 'low' }) : '', iconButton('close', 'Close', hush, { class: 'low' })), false);
export const sayBad = (words) => put(badNote(words, iconButton('close', 'Close', hush, { class: 'low' })), true);
