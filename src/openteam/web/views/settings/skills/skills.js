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

const FIRST = 40;
let words = '';
let whole = false;

const add = (e) => pick(e.currentTarget, 'Add a skill', [
  { title: 'From a folder', about: 'On this computer', act: fromFolder },
  { title: 'From a zip file', act: fromZip },
  { title: 'From GitHub', about: 'A folder or repository that is open to everyone', act: fromGitHub },
  { title: 'Write or paste one', act: write },
]);

function list() {
  const box = h('div', {});
  const found = h('p', { class: 'sr', role: 'status' });
  const draw = () => {
    const wanted = words.trim().toLowerCase();
    // Those that were given to somebody or added here stand first: with many skills these are the ones a person comes for.
    const rank = (s) => (having('skills', s.name).length ? 0 : s.from === 'OpenTeam' ? 1 : 2);
    const fit = skills.all.filter((s) => `${s.name} ${s.description}`.toLowerCase().includes(wanted)).sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
    const shown = whole ? fit : fit.slice(0, FIRST);
    found.textContent = wanted ? `${count(fit.length, 'skill')} found` : '';
    box.replaceChildren(...[rows(shown.map((s) => {
      const who = having('skills', s.name);
      return row({ title: h('a', { class: 'open', href: address('skills', { of: s.name }), 'data-of': s.name }, s.name),
        about: [h('span', { class: 'two' }, s.description || 'No description'), h('span', {}, `${origin(s)}${who.length ? ` · ${who.join(', ')}` : ''}`)] });
    })), fit.length > shown.length ? button(`Show all ${fit.length}`, () => { whole = true; draw(); box.querySelectorAll('a.open')[FIRST]?.focus(); }, { class: 'add' }) : '',
    fit.length ? '' : h('p', { class: 'nothing' }, `No skill fits “${words.trim()}”. `, linkButton('Show all skills', () => { words = find.value = ''; draw(); find.focus(); }))].filter(Boolean));
  };
  const finder = search('Find a skill', 'Find a skill', { value: words, oninput: () => { words = find.value; draw(); } });
  const find = finder.querySelector('input');
  draw();
  return [skills.all.length > 8 ? h('div', { class: 'findbar' }, finder) : '', found, box];
}

export const title = (at) => (at.do === 'read' ? 'Read a skill' : at.of ?? 'Skills');
export const enter = () => { loadProposed(); if (!app.me.device) load(); };

// The whole of a proposed one, as it would be written. Once it is kept, its page says who has it.
const inFull = (p) => [h('p', { dir: 'auto' }, p.about), h('pre', { class: 'skill-text', tabindex: '0', role: 'region', 'aria-label': `SKILL.md of ${p.name}` }, visible(p.text)),
  p.there ? note(`There is a skill ${p.name} ${where(p.there)} too. Members would use this one from then on.`) : ''];
const proposed = () => proposals('skill', inFull, async (p) => { await changed(); show(p.name); });

export function draw(at) {
  if (app.me.device) return [titled('Skills'), only('Skills are added and given to members'), proposed()];
  if (at.do === 'read' || (at.of && skills.all)) { const box = h('div', {}); if (at.do === 'read') paintReading(box); else paintSkill(box, at.of); return [...box.childNodes]; }
  return [
    at.of ? backTo('skills', 'Skills') : backTo('crew', 'Crew'), titled(at.of ?? 'Skills', skills.all && !at.of ? mainButton('Add', add, { 'aria-label': 'Add a skill', 'aria-haspopup': 'menu' }) : ''),
    skills.error ? failed(skills.error, load) : !skills.all ? bones('Looking for skills', 5) : [
      h('p', { class: 'quiet' }, 'A skill is a folder of instructions for one kind of work, such as how you review a change. A member with a skill reads it when the work calls for it.'),
      proposed(),
      skills.all.length ? list() : empty('No skill yet', 'Skills of Claude Code and Codex show up here by themselves. You can also write one, or fetch one from GitHub.', button('Write a skill', write))],
  ];
}
