// The keys of the page: the list of them on "?", and the switch that turns off those of one letter.
import { $, h } from '../../parts/element.js';
import { close, dialog, dialogOpen } from '../../parts/dialog.js';
import { app } from '../../app/state.js';
import { hrefOf } from '../../app/address.js';
import { store } from '../../app/store.js';
import { sendKey, sendsWith } from '../../app/send-key.js';
import { announce } from '../notices.js';
import { OPEN_KEY } from '../panel/outside.js';
import { talks, unseen, waitsForYou } from '../talks.js';

const MAC = /Mac|iP/.test(navigator.platform);
const withCommand = (key) => (MAC ? `⌘\u202f${key}` : `Ctrl ${key}`);

// Not Ctrl Shift U: on Linux that types a character by its number. Alt Shift N is in no list of Chrome or Safari.
export const NEXT = MAC ? '⌥\u202f⇧\u202fN' : 'Alt Shift N';

// Made when the list is shown: the key that sends can be chosen.
const keys = () => [
  [
    'Everywhere',
    [
      [[withCommand('K')], 'Go to a conversation, a project or a setting'],
      [[withCommand('B')], 'Hide or show the list'],
      [['/'], 'Write a message', true],
      [['?'], 'This list', true],
      [['Esc'], 'Close what is open'],
    ],
  ],
  [
    'When something waits',
    [
      [[NEXT], 'Next conversation that waits for you'],
      [['1…9', 'Enter'], 'Answer a question', true],
      [['A', 'Enter'], 'Allow once', true],
      [['Esc'], 'Leave the card, nothing is answered'],
    ],
  ],
  [
    'In the list',
    [
      [['↑', '↓'], 'Go through the conversations'],
      [['Enter'], 'Open'],
      [['F2'], 'Rename'],
    ],
  ],
  [
    'While you write',
    [
      [[sendKey()], 'Send'],
      [[sendsWith() === 'mod' ? 'Enter' : 'Shift Enter'], 'New line'],
      [['@'], 'Name a member, a group or a file'],
      [['Esc'], 'Close the suggestions'],
    ],
  ],
  [
    'In the terminal',
    [
      [['⌃\u202f`'], 'Show or hide the floating terminal'],
      [['F6'], 'Leave the terminal for its tabs'],
      [[withCommand('F')], 'Find in the output'],
      [[MAC ? '⌃\u202f1…9' : 'Alt 1…9'], 'Run a saved command'],
    ],
  ],
  [
    'In the files of a project',
    [
      [[withCommand('P')], 'Open a file by name, or name:12 at a line'],
      [[withCommand('⇧\u202fF')], 'Search in the files'],
      [[OPEN_KEY], 'Open the file in your editor'],
      [['F2'], 'Rename in the tree'],
      [['Delete'], 'Delete in the tree'],
    ],
  ],
  [
    'In the changes',
    [
      [['J', 'K'], 'Next or previous file', true],
      [['V'], 'Mark a file as seen', true],
    ],
  ],
];

// Somebody who writes by voice, or rests a hand on the keys, can turn the single ones off (WCAG 2.1.4).
export const lettersOn = () => store.get('letters') !== 'off';
export const turnLetters = (on) => store.set('letters', on ? null : 'off');

export const writes = (el) =>
  el?.matches?.('input:not([type="checkbox"], [type="radio"]), textarea, select, [contenteditable]');
const single = (e) => e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.metaKey && !e.altKey;
// First of all, so that no other part of the page has to ask whether they are on.
window.addEventListener(
  'keydown',
  (e) => {
    if (!lettersOn() && single(e) && !writes(e.target)) e.stopImmediatePropagation();
  },
  true,
);

export function showKeys() {
  const on = lettersOn();
  dialog(
    'Keys',
    h(
      'div',
      { class: 'keylist' },
      keys().map(([title, rows]) =>
        h(
          'section',
          {},
          h('h3', {}, title),
          h(
            'dl',
            {},
            rows
              .filter(([, , letter]) => on || !letter)
              .map(([names, does]) =>
                h(
                  'div',
                  {},
                  h(
                    'dt',
                    {},
                    names.map((k) => h('kbd', {}, k)),
                  ),
                  h('dd', {}, does),
                ),
              ),
          ),
        ),
      ),
    ),
    h(
      'p',
      { class: 'quiet small' },
      on ? '' : 'Keys of one letter are switched off. ',
      h('a', { href: '#settings=page', onclick: close }, on ? 'Switch keys of one letter off' : 'Switch them on'),
    ),
  );
}

// The next of the conversations under "Waits for you", round and round. What was looked at may have left the list, so the place is kept.
let seen = { id: null, at: -1 };
export function toNextWaiting() {
  const all = talks().filter(waitsForYou);
  const list = [...all.filter((t) => !unseen(t)), ...all.filter(unseen)];
  if (!list.length) {
    announce('Nothing waits for you.');
    return;
  }
  const open = app.view === 'talk' ? list.findIndex((t) => t.ids.includes(app.id)) : -1;
  const at = (app.view === 'talk' && open < 0 && seen.id === app.id ? seen.at : open + 1) % list.length;
  seen = { id: list[at].id, at };
  if (at === open) announce('No other conversation waits for you.');
  location.hash = hrefOf(list[at].id);
}
const free = () => app.me && !$('app').hidden && !dialogOpen() && !document.querySelector('dialog[open]');
document.addEventListener('keydown', (e) => {
  if (e.code !== 'KeyN' || !e.altKey || !e.shiftKey || e.ctrlKey || e.metaKey || e.defaultPrevented || !free()) return;
  e.preventDefault();
  if (!e.repeat) toNextWaiting();
});
// "/" goes to the message box. In the box it opens the list of commands, as before.
document.addEventListener('keydown', (e) => {
  if (
    e.key !== '/' ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    e.defaultPrevented ||
    writes(e.target) ||
    !free() ||
    document.querySelector(':popover-open') ||
    !$('text').checkVisibility()
  )
    return;
  e.preventDefault();
  $('text').focus();
});

document.addEventListener('keydown', (e) => {
  if (
    e.key !== '?' ||
    !single(e) ||
    writes(e.target) ||
    dialogOpen() ||
    document.querySelector('dialog[open], :popover-open') ||
    document.getElementById('app').hidden
  )
    return;
  e.preventDefault();
  showKeys();
});
