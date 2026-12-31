// A state is a sign and a word, never a colour alone. yours: it waits for you (the only gold), doing, done, failed, stopped, next.
import { h, icon } from './element.js';

const SIGN = { yours: 'hand', done: 'done', failed: 'warn' };
export const ring = () => h('span', { class: 'ring', 'aria-hidden': 'true' });
export const state = (kind, ...words) =>
  h('span', { class: `st ${kind}` }, kind === 'doing' ? ring() : SIGN[kind] ? icon(SIGN[kind], 's') : '', words);
