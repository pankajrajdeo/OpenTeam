// The keys of the page: the list of them on "?", and the switch that turns off those of one letter.
import { h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { close, dialog, dialogOpen } from '../../parts/dialog.js';
import { store } from '../../app/store.js';

const MAC = /Mac|iP/.test(navigator.platform);
const withCommand = (key) => (MAC ? `⌘\u202f${key}` : `Ctrl ${key}`);

const KEYS = [
  ['Everywhere', [[[withCommand('K')], 'Go to a conversation, a project or a setting'], [[withCommand('B')], 'Hide or show the list'], [['?'], 'This list', true], [['Esc'], 'Close what is open']]],
  ['In the list', [[['↑', '↓'], 'Go through the conversations'], [['Enter'], 'Open'], [['F2'], 'Rename']]],
  ['While you write', [[['Enter'], 'Send'], [['Shift Enter'], 'New line'], [['@'], 'Name a member or a group'], [['Esc'], 'Close the suggestions']]],
  ['In the changes', [[['J', 'K'], 'Next or previous file', true], [['V'], 'Mark a file as seen', true]]],
];

// Somebody who writes by voice, or rests a hand on the keys, can turn the single ones off (WCAG 2.1.4).
export const lettersOn = () => store.get('letters') !== 'off';
export const turnLetters = (on) => store.set('letters', on ? null : 'off');

const writes = (el) => el?.matches?.('input:not([type="checkbox"], [type="radio"]), textarea, select, [contenteditable]');
const single = (e) => e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.metaKey && !e.altKey;
// First of all, so that no other part of the page has to ask whether they are on.
window.addEventListener('keydown', (e) => { if (!lettersOn() && single(e) && !writes(e.target)) e.stopImmediatePropagation(); }, true);

export function showKeys() {
  const on = lettersOn();
  dialog('Keys', h('div', { class: 'keylist' }, KEYS.map(([title, keys]) => h('section', {}, h('h3', {}, title), h('dl', {}, keys.filter(([, , letter]) => on || !letter)
    .map(([names, does]) => h('div', {}, h('dt', {}, names.map((k) => h('kbd', {}, k))), h('dd', {}, does))))))),
  h('p', { class: 'quiet small' }, on ? '' : 'Keys of one letter are switched off. ', h('a', { href: '#settings=page', onclick: close }, on ? 'Switch keys of one letter off' : 'Switch them on')),
  h('div', { class: 'acts' }, button('Close', close)));
}

document.addEventListener('keydown', (e) => {
  if (e.key !== '?' || !single(e) || writes(e.target) || dialogOpen() || document.querySelector('dialog[open], :popover-open') || document.getElementById('app').hidden) return;
  e.preventDefault();
  showKeys();
});
