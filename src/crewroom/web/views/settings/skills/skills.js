// Settings > Skills: instructions that members can be given, and where new ones come from.
import { h } from '../../../parts/element.js';
import { count } from '../../../parts/words.js';
import { button, linkButton, mainButton } from '../../../parts/button.js';
import { search } from '../../../parts/field.js';
import { row, rows } from '../../../parts/row.js';
import { bones, empty, failed } from '../../../parts/notice.js';
import { pick } from '../../../parts/menu.js';
import { app } from '../../../app/state.js';
import { address, inside, titled } from '../inside.js';
import { having } from '../giving.js';
import { addSection } from '../settings.js';
import { fromFolder, fromGitHub, fromZip, write } from './add.js';
import { load, origin, page, skills } from './data.js';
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
    const rank = (s) => (having('skills', s.name).length ? 0 : s.from === 'Crewroom' ? 1 : 2);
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

function paint(box, at) {
  if (at.do === 'read') { paintReading(box); return; }
  if (at.of && skills.all) { paintSkill(box, at.of); return; }
  box.append(titled(at.of ?? 'Skills', at.of || (!skills.all && skills.error) ? '' : mainButton('Add', add, { 'aria-label': 'Add a skill', 'aria-haspopup': 'menu' })));
  if (skills.error) { box.append(failed(skills.error, load)); return; }
  if (!skills.all) { box.append(bones('Looking for skills', 5)); return; }
  box.append(h('p', {}, 'A skill is a folder of instructions for one kind of work, such as how you review a change. A member with a skill reads it when the work calls for it.'));
  if (skills.all.length) box.append(...list().filter(Boolean));
  else box.append(empty('No skill yet', 'Skills of Claude Code and Codex show up here by themselves. You can also write one, or fetch one from GitHub.', button('Write a skill', write)));
}

const pages = inside('skills', paint);
page.again = pages.again;

addSection({ id: 'skills', title: 'Skills', order: 14, live: false, draw(box) {
  if (app.me.device) return box.append(h('h2', {}, 'Skills'), h('p', {}, 'Skills are added and given to members on the computer that Crewroom runs on.'));
  pages.open(box);
  load();
} });
