// What is set for this browser only: the colours and how text reads, the key that sends, and whether keys of one letter do something.
import { segments, toggle } from '../../parts/choice.js';
import { store } from '../../app/store.js';
import { sendsWith, setSendsWith } from '../../app/send-key.js';
import { lettersOn, turnLetters } from '../find/keys.js';
import { redraw } from './page.js';

export const MAC = /Mac|iP/.test(navigator.platform);
export const SEND_KEY = MAC ? '⌘\u202fEnter' : 'Ctrl Enter';

// Segments that keep their value in this browser. The same words stand in several rows ("Usual"), so each radio has its
// own name to find the focus again after the page is drawn.
function kept(name, key, options, after) {
  const value = store.get(key);
  const el = segments(name, options, options.some(([v]) => v === value) ? value : '', (to) => {
    store.set(key, to);
    after?.(to);
  });
  for (const input of el.querySelectorAll('input')) input.dataset.key = `${key} ${input.value}`;
  return el;
}

export const colours = () =>
  kept(
    'Colours',
    'theme',
    [
      ['', 'Like the system'],
      ['light', 'Light'],
      ['dark', 'Dark'],
    ],
    (value) => window.theme(value),
  );

const reading = (name, key, options) => kept(name, key, options, () => window.reading());
export const textSize = () =>
  reading('Text size', 'openteam.text', [
    ['small', 'Small'],
    ['', 'Usual'],
    ['large', 'Large'],
  ]);
export const textWidth = () =>
  reading('Width of text', 'openteam.width', [
    ['', 'Usual'],
    ['wide', 'Wide'],
  ]);
export const font = () =>
  reading('Font', 'openteam.font', [
    ['', 'Usual'],
    ['easy', 'Easier to read'],
  ]);

// The message box reads the same choice when a key is pressed (app/send-key.js).
export function sendWith() {
  const el = segments(
    'Send with',
    [
      ['enter', 'Enter'],
      ['mod', SEND_KEY],
    ],
    sendsWith(),
    (value) => {
      setSendsWith(value);
      redraw(); // the sentence beside it says what Enter does now
    },
  );
  for (const input of el.querySelectorAll('input')) input.dataset.key = `send ${input.value}`;
  return el;
}

export const keySwitch = () => {
  const el = toggle('Keys of one letter', lettersOn(), () => {
    turnLetters(!lettersOn());
    el.setAttribute('aria-checked', String(lettersOn()));
  });
  return el;
};
