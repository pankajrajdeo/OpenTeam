// Choosing: segments for two or three words, a list when each needs a sentence, a switch for what acts at once.
import { h } from './element.js';

let made = 0;
const radios = (options, value, onpick, draw) => {
  const name = `choice-${++made}`;
  return options.map(([key, words, about]) => {
    const input = h('input', { type: 'radio', name, value: key, onchange: () => onpick(key) });
    input.checked = key === value;
    return draw(input, words, about);
  });
};

// options: [[value, words, sentence?], …]
export const segments = (name, options, value, onpick) =>
  h(
    'fieldset',
    { class: 'seg' },
    h('legend', { class: 'sr' }, name),
    radios(options, value, onpick, (input, words) => h('label', {}, input, words)),
  );
export const choices = (name, options, value, onpick) =>
  h(
    'fieldset',
    {},
    h('legend', { class: 'sr' }, name),
    radios(options, value, onpick, (input, words, about) =>
      h('label', { class: 'pick' }, input, h('span', {}, words), about ? h('small', {}, about) : ''),
    ),
  );

export const toggle = (name, on, act, more = {}) =>
  h('button', {
    type: 'button',
    role: 'switch',
    class: 'sw',
    'aria-checked': String(!!on),
    'aria-label': name,
    onclick: act,
    ...more,
  });
