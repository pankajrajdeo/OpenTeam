// An empty place in the panel: a picture, what it is in one line, and what to do about it.
import { h, icon } from '../../parts/element.js';

export const blank = (glyph, title, words, action) =>
  h('div', { class: 'blank' }, icon(glyph), h('h2', {}, title), words ? h('p', {}, words) : '', action ?? '');
