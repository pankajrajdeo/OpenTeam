// The names of files, and of the places where work is done.
import { h, icon } from './element.js';
import { visible } from './words.js';

// A project ('folder'), a branch ('branch') or a separate copy ('sheets'), with the icon that it has everywhere.
export const named = (kind, words) => h('span', { class: 'named' }, icon(kind, 's'), words);

// A file in one line: the folders give way first, and the whole of it is in the title.
export function path(name) {
  const at = name.lastIndexOf('/') + 1;
  return h(
    'span',
    { class: 'path', title: visible(name) },
    at ? h('span', { class: 'quiet' }, visible(name.slice(0, at))) : '',
    h('bdi', { dir: 'ltr' }, visible(name.slice(at))),
  );
}
