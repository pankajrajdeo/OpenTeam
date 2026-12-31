// What stands where something else is expected: a note, an empty place, something that loads, something that failed.
import { h, icon } from './element.js';
import { button } from './button.js';

export const note = (words, ...actions) => h('div', { class: 'note' }, h('p', {}, words), actions);
// What to read before one decides, in a dialog.
export const caution = (words) => h('div', { class: 'note warn' }, icon('warn'), h('p', {}, words));
const goodNote = (words, ...actions) => h('div', { class: 'note good' }, icon('done'), h('p', {}, words), actions);
export const badNote = (words, ...actions) => h('div', { class: 'note bad', role: 'alert' }, icon('warn'), h('p', {}, words), actions);
// What could not be loaded or done, with the way to try it once more.
export const failed = (error, again) => badNote(error?.message ?? String(error), again ? button('Try again', again) : '');

export const empty = (title, words, action) => h('div', { class: 'empty' }, h('h2', {}, title), words ? h('p', {}, words) : '', action ?? '');
export const bones = (words, lines = 3) => h('div', { class: 'bones', role: 'status' }, h('span', { class: 'sr' }, words), Array.from({ length: lines }, () => h('i')));
