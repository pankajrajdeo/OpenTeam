// One row of a list: who or what stands in front, a name with a second line, and what can be done with it.
import { h } from './element.js';

export const row = ({ front, title, about, end, href }) =>
  h(
    'li',
    {},
    h(
      href ? 'a' : 'div',
      { class: front ? 'r' : 'r bare', href },
      front ?? '',
      h('span', { class: 'what' }, h('b', { dir: 'auto' }, title), about ? h('small', {}, about) : ''),
      end ?? '',
    ),
  );
export const rows = (...all) => h('ul', { class: 'rows' }, all);
