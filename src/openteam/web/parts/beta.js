// What was never tried with the real service or program says so: a small mark, and on its own page one sentence.
import { h } from './element.js';

export const beta = () => h('span', { class: 'badge' }, 'Beta');
export const betaNote = (what) =>
  h('p', { class: 'small quiet' }, `Beta: ${what} has not been tried in real work yet, so something may not work.`);
