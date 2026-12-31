// Settings > Skills: instructions that members can be given, and where new ones come from.
import { h } from '../../../parts/element.js';
import { count, visible } from '../../../parts/words.js';
import { button, linkButton, mainButton } from '../../../parts/button.js';
import { search } from '../../../parts/field.js';
import { row, rows } from '../../../parts/row.js';
import { bones, empty, failed, note } from '../../../parts/notice.js';
import { pick } from '../../../parts/menu.js';
import { app } from '../../../app/state.js';
import { address, backTo, only, titled } from '../page.js';
import { loadProposed, proposals } from '../proposed.js';
import { having } from '../giving.js';
import { fromFolder, fromGitHub, fromZip, write } from './add.js';
import { changed, load, origin, show, skills, where } from './data.js';
import { paintReading } from './reading.js';
import { paintSkill } from './skill.js';

let words = '';
const open = new Set(); // groups that the person opened

const add = (e) =>
  pick(e.currentTarget, 'Add a skill', [
    { title: 'From a folder', about: 'On this computer', act: fromFolder },
    { title: 'From a zip file', act: fromZip },
    { title: 'From GitHub', about: 'A folder or repository that is open to everyone', act: fromGitHub },
    { title: 'Write or paste one', act: write },
  ]);

// The first sentence says what a skill is for; the rest is on its page.
const first = (text) => text.match(/^[\s\S]*?[.!?](?=\s+[A-Z]|$)/)?.[0] ?? text;

function skill(s) {
  const who = having('skills', s.name);
  return row({
    title: h('a', { class: 'open', href: address('skills', { of: s.name }), 'data-of': s.name }, s.name),
    about: h('span', {}, first(s.description || 'No description')),
    end: who.length ? h('small', { class: 'quiet' }, who.join(', ')) : null,
  });
}

// What was added here or given to somebody stands open: with many skills these are the ones a person comes for. The rest is
// folded by where it comes from. A search opens every group that has a hit.
function list() {
  const box = h('div', { class: 'skills' });
  const found = h('p', { class: 'sr', role: 'status' });
  const draw = () => {
    const wanted = words.trim().toLowerCase();
    const fit = skills.all
      .filter((s) => `${s.name} ${s.description}`.toLowerCase().includes(wanted))
      .sort((a, b) => a.name.localeCompare(b.name));
    const ours = fit.filter((s) => s.from === 'OpenTeam' || having('skills', s.name).length);
    const rest = [
      ...Map.groupBy(
        fit.filter((s) => !ours.includes(s)),
        origin,
      ),
    ].sort(([a], [b]) => a.localeCompare(b));
    found.textContent = wanted ? `${count(fit.length, 'skill')} found` : '';
    box.replaceChildren(
      ...[
        ours.length ? rows(ours.map(skill)) : '',
        ...rest.map(([from, some]) => {
          const group = h(
            'details',
            { class: 'more', 'data-key': `skills ${from}`, open: !!wanted || open.has(from) },
            h('summary', {}, `${from} (${some.length})`),
            rows(some.map(skill)),
          );
          group.addEventListener('toggle', () => {
            if (!words.trim()) group.open ? open.add(from) : open.delete(from);
          });
          return group;
        }),
        fit.length
          ? ''
          : h(
              'p',
              { class: 'nothing' },
              `No skill fits “${words.trim()}”. `,
              linkButton('Show all skills', () => {
                words = find.value = '';
                draw();
                find.focus();
              }),
            ),
      ].filter(Boolean),
    );
  };
  const finder = search('Find a skill', 'Find a skill', {
    value: words,
    oninput: () => {
      words = find.value;
      draw();
    },
  });
  const find = finder.querySelector('input');
  draw();
  return [skills.all.length > 8 ? h('div', { class: 'findbar' }, finder) : '', found, box];
}

export const title = (at) => (at.do === 'read' ? 'Read a skill' : (at.of ?? 'Skills'));
export const enter = () => {
  loadProposed();
  if (!app.me.device) load();
};

// The whole of a proposed one, as it would be written. Once it is kept, its page says who has it.
export const inFull = (p) => [
  h('p', { dir: 'auto' }, p.about),
  h(
    'pre',
    { class: 'skill-text', tabindex: '0', role: 'region', 'aria-label': `SKILL.md of ${p.name}` },
    visible(p.text),
  ),
  p.there ? note(`There is a skill ${p.name} ${where(p.there)} too. Members would use this one from then on.`) : '',
];
const proposed = () =>
  proposals('skill', inFull, async (p) => {
    await changed();
    show(p.name);
  });

export function draw(at) {
  if (app.me.device) return [titled('Skills'), only('Skills are added and given to members'), proposed()];
  if (at.do === 'read' || (at.of && skills.all)) {
    const box = h('div', {});
    if (at.do === 'read') paintReading(box);
    else paintSkill(box, at.of);
    return [...box.childNodes];
  }
  return [
    at.of ? backTo('skills', 'Skills') : '',
    titled(
      at.of ?? 'Skills',
      skills.all && !at.of ? mainButton('Add', add, { 'aria-label': 'Add a skill', 'aria-haspopup': 'menu' }) : '',
    ),
    skills.error
      ? failed(skills.error, load)
      : !skills.all
        ? bones('Looking for skills', 5)
        : [
            proposed(),
            skills.all.length
              ? [
                  list(),
                  h(
                    'p',
                    { class: 'quiet small' },
                    'A skill is a folder of instructions for one kind of work, such as how you review a change. A member with a skill reads it when the work calls for it.',
                  ),
                ]
              : empty(
                  'No skill yet',
                  'Skills of Claude Code and Codex show up here by themselves. You can also write one, or fetch one from GitHub.',
                  button('Write a skill', write),
                ),
          ],
  ];
}
