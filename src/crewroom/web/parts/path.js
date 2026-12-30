// The name of a file in one line: the folders give way first, and the whole of it is in the title.
import { h } from './element.js';
import { visible } from './words.js';

export function path(name) {
  const at = name.lastIndexOf('/') + 1;
  return h('span', { class: 'path', title: visible(name) }, at ? h('span', { class: 'quiet' }, visible(name.slice(0, at))) : '', h('bdi', { dir: 'ltr' }, visible(name.slice(at))));
}
