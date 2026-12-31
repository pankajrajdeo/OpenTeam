// Who it is: people are round, members are square with the first letter of their name. The colour belongs to the name.
import { h, icon } from './element.js';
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
  return (at >= 0 ? at : [...name].reduce((sum, c) => sum + c.codePointAt(0), 0)) % 8 + 1;
};

const PROGRAMS = new Set(['claude', 'codex', 'antigravity', 'copilot']);        // a program that works under its own name shows its own mark
let programs = new Set();
export const alsoPrograms = (names) => { programs = new Set(names.filter(hasBrand)); };

// `person`: somebody of the team who is not a program.
export function face(name, size = '', person = false) {
  const kind = name === 'human' ? 'me' : person ? 'person' : ['lead', 'crew', 'openteam'].includes(name) ? 'crew' : (PROGRAMS.has(name) || programs.has(name)) && !order.includes(name) ? 'program' : `m${tone(name)}`;
  return h('span', { class: `face ${kind} ${size}`.trim(), 'aria-hidden': 'true' }, kind === 'me' ? icon('agent') : kind === 'crew' ? icon('crew') : kind === 'program' ? brand(name, 'fill') : [...label(name)][0]);
}
