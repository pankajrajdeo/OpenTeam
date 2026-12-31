// Who it is: people are round, members are square. Each has a picture or the first letter of the name; the colour belongs to the name.
import { asset, h, icon } from './element.js';
import { brand, hasBrand } from './brand.js';
import { label } from './words.js';

let order = [];
// The members of the crew in their order, so that the first four never share a colour. Says whether colours change with it.
export function lineUp(names) {
  const was = order.join();
  order = names.map((n) => n.toLowerCase());
  return order.join() !== was;
}

// 1 to 4: which of the colours for members.
export const tone = (name) => {
  const at = order.indexOf(name.toLowerCase());
  return ((at >= 0 ? at : [...name].reduce((sum, c) => sum + c.codePointAt(0), 0)) % 8) + 1;
};

// The pictures that were chosen: { name: picture }. A picture is one of faces.js or one that the person gave. Says whether any changed.
let pictures = {};
export function setPictures(all) {
  const was = JSON.stringify(pictures);
  pictures = Object.fromEntries(Object.entries(all).map(([name, one]) => [name.toLowerCase(), one]));
  return JSON.stringify(pictures) !== was;
}
export const pictureOf = (name) => pictures[name === 'crew' ? 'lead' : name.toLowerCase()] ?? null;
export const photo = (id, more = {}) =>
  h('img', {
    src: /^[0-9a-f]{32}$/.test(id) ? `/api/pictures/${id}` : asset(`faces/${id}.webp`),
    alt: '',
    draggable: 'false',
    ...more,
  });

const PROGRAMS = new Set(['claude', 'codex', 'antigravity', 'copilot']); // a program that works under its own name shows its own mark
let programs = new Set();
export const alsoPrograms = (names) => {
  programs = new Set(names.filter(hasBrand));
};

// `person`: somebody of the team who is not a program. `chosen`: another picture than the saved one, null for none.
export function face(name, size = '', person = false, chosen = pictureOf(name)) {
  const kind =
    name === 'human'
      ? 'me'
      : person
        ? 'person'
        : ['lead', 'crew', 'openteam'].includes(name)
          ? 'crew'
          : (PROGRAMS.has(name) || programs.has(name)) && !order.includes(name)
            ? 'program'
            : `m${tone(name)}`;
  if (chosen && !person && kind !== 'program' && name !== 'openteam')
    return h(
      'span',
      { class: `face ${kind} pic-${chosen} ${size}`.trim(), 'aria-hidden': 'true' },
      photo(chosen, { decoding: 'sync' }),
    );
  return h(
    'span',
    { class: `face ${kind} ${size}`.trim(), 'aria-hidden': 'true' },
    kind === 'me'
      ? icon('agent')
      : kind === 'crew'
        ? icon('crew')
        : kind === 'program'
          ? brand(name, 'fill')
          : [...label(name)][0],
  );
}
