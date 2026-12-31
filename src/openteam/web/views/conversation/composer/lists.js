// The lists that open while one writes: members, groups and files after @, and what else can be done after /.
import { $, h, icon } from '../../../parts/element.js';
import { label } from '../../../parts/words.js';
import { face } from '../../../parts/face.js';
import { app } from '../../../app/state.js';
import { handle, people } from '../talk.js';
import { typed } from '../compose.js';
import { commands } from './choosers.js';
import { lookForSkills, skills } from './skills.js';
import { figure } from './ways.js';
import { fileNames } from './names.js';

let at = 0;
let found = [];
let from = -1;
let closed; // where the person closed the list with Escape

export function shutList() {
  $('mentions').hidden = true;
  found = [];
  $('text').removeAttribute('aria-activedescendant');
  $('text').removeAttribute('aria-controls');
}

export function suggest() {
  const box = $('text');
  const m =
    app.dictating || document.activeElement !== box
      ? null
      : box.value.slice(0, box.selectionStart).match(/(?:^|[\s(])(?:(@)([\w./-]*)|(\/)([\w-]*))$/);
  const sigil = m?.[1] ?? m?.[3];
  const typedWords = m?.[2] ?? m?.[4];
  if (sigil === '/' && box.selectionStart - typedWords.length - 1 !== from) lookForSkills(suggest);
  const start = m ? box.selectionStart - typedWords.length - 1 : -1;
  const words = typedWords?.toLowerCase();
  const all =
    !m || start === closed
      ? []
      : sigil === '@'
        ? [
            ...people()
              .filter((p) => [p.name, handle(p.name)].some((n) => n.toLowerCase().startsWith(words)))
              .map((p) => ({
                title: label(p.name),
                about: p.team?.problem ?? p.about,
                face: () => face(p.name),
                end: p.team && (() => figure(p.team.way)),
                name: p.name,
              })),
            // Members come first, always.
            ...fileNames(words, suggest).map((path) => ({
              title: path.slice(path.lastIndexOf('/') + 1),
              about: path.slice(0, Math.max(0, path.lastIndexOf('/'))),
              face: () => icon('read'),
              path,
              // With a space in it the name would break apart after @.
              put: /\s/.test(path) ? `\`${path}\` ` : `@${path} `,
            })),
          ]
        : [...commands(), ...skills()]
            .filter((c) => c.title.toLowerCase().includes(words))
            .map((c) => ({ ...c, face: () => (c.way ? figure(c.way) : icon(c.icon)) }));
  if (start !== from || at >= all.length) at = 0;
  if (start !== closed) closed = undefined;
  from = start;
  if (!all.length) return shutList();
  found = all;
  $('mentions').hidden = false;
  const first = found.findIndex((x) => x.path);
  const rows = found.map((x, i) =>
    h(
      'li',
      {
        id: `mention-${i}`,
        class: x.path ? 'file' : null,
        role: 'option',
        'aria-selected': String(i === at),
        'aria-label': x.path ? `File ${x.path}` : null,
        onpointerdown: (e) => {
          e.preventDefault();
          take(i);
        },
      },
      x.face(),
      h('span', {}, h('b', {}, x.title), x.about ? h('small', {}, x.about) : ''),
      x.end ? x.end() : '',
    ),
  );
  if (first >= 0) rows.splice(first, 0, h('li', { class: 'group', role: 'presentation' }, 'Files'));
  $('mentions').replaceChildren(...rows);
  $('mentions').setAttribute('aria-label', 'Members, files and more');
  box.setAttribute('aria-controls', 'mentions');
  box.setAttribute('aria-activedescendant', `mention-${at}`);
  $(`mention-${at}`).scrollIntoView({ block: 'nearest' });
}

function take(i) {
  const one = found[i];
  const box = $('text');
  box.setRangeText(one.name ? `@${handle(one.name)} ` : (one.put ?? ''), from, box.selectionStart, 'end');
  typed();
  suggest();
  one.act?.();
}

// Whether the key belonged to the open list.
export function listKey(e) {
  if (!found.length) return false;
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step) {
    at = (at + step + found.length) % found.length;
    suggest();
  } else if (e.key === 'Enter' || (e.key === 'Tab' && !e.shiftKey)) take(at);
  else if (e.key === 'Escape') {
    closed = from;
    shutList();
  } else return false;
  e.preventDefault();
  e.stopPropagation();
  return true;
}
