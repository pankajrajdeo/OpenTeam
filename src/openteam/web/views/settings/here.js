// What is set for this browser only: the colours, and whether keys of one letter do something.
import { segments, toggle } from '../../parts/choice.js';
import { store } from '../../app/store.js';
import { lettersOn, turnLetters } from '../find/keys.js';

export const colours = () =>
  segments(
    'Colours',
    [
      ['', 'Like the system'],
      ['light', 'Light'],
      ['dark', 'Dark'],
    ],
    store.get('theme') ?? '',
    (value) => {
      store.set('theme', value);
      window.theme(value);
    },
  );

export const keySwitch = () => {
  const el = toggle('Keys of one letter', lettersOn(), () => {
    turnLetters(!lettersOn());
    el.setAttribute('aria-checked', String(lettersOn()));
  });
  return el;
};
