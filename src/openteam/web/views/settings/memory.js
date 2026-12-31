// What the crew remembers: Settings > Memory, and "remember: …" in the message box.
import { $, h } from '../../parts/element.js';
import { count, date, label, when } from '../../parts/words.js';
import { button, iconButton, plainButton, submit, submitForGood } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { note } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { act, address, backTo, dropUndo, line, notYet, part, redraw, source, titled, undo, wrongAt } from './page.js';

const DAY = /\s*\((\d{4}-\d\d-\d\d)(?:, ([^()]{1,60}))?\)$/;
const OLD = 180 * 86400000;
const DID = { added: 'Added', accepted: 'Proposed, and you said yes', replaced: 'Corrected', removed: 'Taken out', edited: 'Edited', tidied: 'Tidied', 'put back': 'Put back', 'taken from the project': 'Taken over from the folder of the project' };

let about = '';                  // the project it is about, '' for all
let written = null;              // what is written while the whole is edited as text: { seen, text }
const query = () => (about ? `?project=${encodeURIComponent(about)}` : '');
const memory = source(() => `/api/memory${query()}`);

export const openMemory = (project) => { turnTo(project ?? ''); location.hash = address('memory'); };
function turnTo(project) {
  if (project === about) return;
  about = project;
  written = null;
  memory.data = null;
  memory.load();
}

/* ---------- "remember: …" in the message box ---------- */

const ASKED = /^remember(?:\s*:\s*|\s+that\s+)(\S[\s\S]*)$/i;
export const toRemember = (text) => text.match(ASKED)?.[1].trim();

export async function remember(text, project) {
  const kept = await api('/api/memory/add', { project: project ?? null, text });
  const box = $('kept');
  const undo = h('button', { type: 'button', class: 'b plain low', onclick: async () => { await api('/api/memory/take-out', { project: project ?? null, line: kept.line }); box.hidden = true; $('announce').textContent = 'Not remembered.'; } }, 'Undo');
  box.replaceChildren(h('span', {}, `Remembered for ${project ?? 'every project'}.`), undo, h('a', { href: '#settings=memory', onclick: () => turnTo(project ?? '') }, 'See the memory'));
  box.hidden = false;
  clearTimeout(remember.timer);
  remember.timer = setTimeout(() => { if (!box.contains(document.activeElement)) box.hidden = true; }, 12000);
}

/* ---------- the settings page ---------- */

export const live = true;
export function enter() {
  if (about && !app.me.projects.some((p) => p.name === about)) turnTo('');
  memory.load();
}

const read = async () => { await Promise.all([memory.load(), hooks.reload()]); };
const send = (key, path, body) => act(key, () => api(path, body), read);
const letters = new Intl.NumberFormat('en');
const long = (text) => [...text].length;
const filled = (text, most) => `${letters.format(long(text))} of ${letters.format(most)} characters`;
const plain = (row) => row.replace(DAY, '').replace(/^- /, '');

const changes = (lines) => h('ul', { class: 'gone-new' }, lines.filter(([, row]) => row.trim()).map(([sign, row]) => h('li', { class: sign === '+' ? 'plus' : sign === '-' ? 'minus' : null, dir: 'auto' },
  sign === ' ' ? '' : h('span', { class: 'sr' }, sign === '+' ? 'New: ' : 'Gone: '), row.replace(/^- /, ''))));

function proposal(p) {
  const key = `proposal ${p.id}`;
  const text = h('textarea', { rows: 2, maxlength: 400, dir: 'auto', 'aria-label': 'What to remember', 'data-key': key }, p.text);
  const from = [`Proposed by ${label(p.by)}`, p.project ? `for ${p.project}` : 'for every project', p.read_web && 'after it had read the web', p.used_tools && 'after it had used other services', p.cleaned && 'something that looked like a secret was taken out'].filter(Boolean).join(', ');
  return h('li', { class: 'awaits' },
    p.rewrite ? [h('b', {}, `A shorter memory for ${p.project}`), p.why ? h('p', {}, p.why) : '', changes(p.difference)] : text,
    !p.rewrite && p.replaces ? h('p', { class: 'quiet small' }, 'Instead of: ', h('s', {}, p.replaces.replace(/^- /, ''))) : '',
    !p.rewrite && p.why ? h('p', { class: 'quiet small' }, `Why: ${p.why}`) : '',
    h('p', { class: 'quiet small' }, `${from}. `, p.room ? h('a', { href: `#room=${encodeURIComponent(p.room)}` }, 'See the conversation') : ''),
    h('div', { class: 'acts' }, button(p.rewrite ? 'Use the shorter one' : 'Remember it', () => send(key, `/api/memory/${p.id}`, { keep: true, text: p.rewrite ? undefined : text.value }), { 'aria-label': `${p.rewrite ? 'Use the shorter one' : 'Remember it'}: ${p.text.slice(0, 60)}` }),
      plainButton('No', () => send(key, `/api/memory/${p.id}`, { keep: false }), { 'aria-label': `No: ${p.text.slice(0, 60)}` })), wrongAt(key));
}

async function takeOut(row) {
  const project = about || null;
  if (!await send(row, '/api/memory/take-out', { project, line: row })) return;
  const [last] = memory.data?.history ?? [];
  if (last?.action === 'removed') undo('Taken out. It stays under “Earlier changes”.', async () => { await api(`/api/memory/history/${last.id}`, {}); await read(); });
}
const forGood = (row) => dialog('Delete this for good?', form(async () => { await api('/api/memory/erase', { project: about || null, line: row }); close(); dropUndo(); await read(); },
  h('p', { dir: 'auto' }, plain(row)), h('p', { class: 'quiet' }, 'It goes from the earlier changes too, and cannot be put back.'), h('div', { class: 'acts' }, cancel(), submitForGood('Delete for good'))));

function entry(row) {
  const [, day, who] = row.match(DAY) ?? [];
  const at = day && new Date(`${day}T12:00`);
  const text = plain(row);
  const more = iconButton('more', `More for: ${text.slice(0, 60)}`, () => pick(more, 'More for this', [{ title: 'Take out', act: () => takeOut(row) }, { title: 'Delete for good…', bad: true, act: () => forGood(row) }]), { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' });
  return h('li', {}, h('div', { class: 'r bare' }, h('span', { class: 'what' }, h('span', { dir: 'auto' }, text),
    at ? h('small', {}, [date.format(at), who && `proposed by ${label(who)}`, Date.now() - at > OLD && 'is it still true?'].filter(Boolean).join(', ')) : ''), more), wrongAt(row));
}

function asText({ text: seen, most }) {
  // No maxlength: it would cut what is pasted without saying so. OpenTeam refuses a text that is too long.
  const full = h('span', { class: 'num' }, filled(written.text, most));
  const text = h('textarea', { class: 'memo', rows: 14, spellcheck: 'true', dir: 'auto', oninput: () => { written.text = text.value; full.textContent = filled(text.value.trim(), most); } });
  text.value = written.text;
  const leave = () => { written = null; redraw(); };
  return h('div', { class: 'stacked' }, field('The whole memory as text', text, 'One line for each thing, beginning with “- ”. A new line gets the date of today.'), h('p', { class: 'quiet small' }, full), wrongAt('text'),
    h('div', { class: 'acts' }, button('Cancel', leave, { class: 'plain' }), button('Save', async () => { if (await send('text', '/api/memory', { project: about || null, text: text.value, seen: written.seen ?? seen })) leave(); }, { class: 'main' })));
}

async function bring() {
  const list = h('div', { class: 'picklist', role: 'status' }, h('p', { class: 'quiet' }, 'Looking…'));
  const add = submit('Add the chosen ones');
  add.disabled = true;
  dialog('What Claude Code remembers', form(async () => {
    for (const box of list.querySelectorAll('input:checked')) await api('/api/memory/add', { project: about, text: box.value });
    close();
    await read();
  }, h('p', {}, `Claude Code keeps a memory of its own for the folder of ${about}. It stays as it is. What you choose here is then known to every member.`), list, h('div', { class: 'acts' }, cancel(), add)));
  try {
    const { found } = await api(`/api/memory/found${query()}`);
    list.replaceChildren(...(found.length ? found.map((f) => h('label', { class: 'pick' }, h('input', { type: 'checkbox', value: f.text }), h('span', { dir: 'auto' }, f.text))) : [h('p', { class: 'quiet' }, 'Nothing that is not here already.')]));
    list.addEventListener('change', () => { add.disabled = !list.querySelector('input:checked'); });
  } catch (error) { list.replaceChildren(h('p', { class: 'error' }, error.message)); }
}

const tidy = () => act('memory', async () => { location.hash = `room=${encodeURIComponent((await api('/api/memory/tidy', { project: about })).room)}`; });

// Why a line is there, and where it came from.
const why = (c) => [c.why ? h('p', { class: 'quiet small', dir: 'auto' }, `Why: ${c.why}`) : '', c.room ? h('p', { class: 'small' }, 'From ', h('a', { href: `#room=${encodeURIComponent(c.room)}${c.seq ? `&at=${c.seq}` : ''}` }, h('bdi', {}, c.name))) : ''];

function kept(found) {
  const rows = found.text.split('\n').filter((row) => row.trim());
  const near = long(found.text) > found.most * 0.8;
  const fresh = h('input', { name: 'fresh', maxlength: 400, autocomplete: 'off', dir: 'auto', placeholder: 'Prices are kept in cents…', 'aria-label': 'Something to remember' });
  return [
    long(found.text) > found.most ? note(`This is longer than the ${letters.format(found.most)} characters that members read, so its end is cut off. Take something out${about ? ', or let a member shorten it' : ''}.`) : '',
    rows.length ? h('ul', { class: 'rows' }, rows.map(entry)) : h('p', { class: 'quiet' }, 'Nothing yet. Write the first thing that every member should know, such as a rule of your project.'),
    h('form', { class: 'pair', onsubmit: async (e) => { e.preventDefault(); const text = fresh.value.trim(); if (text && await send('fresh', '/api/memory/add', { project: about || null, text })) { const now = $('settings-body').querySelector('[name=fresh]'); if (now) { now.value = ''; now.focus(); } } } }, fresh, h('button', { type: 'submit', class: 'b' }, 'Add')), wrongAt('fresh'),
    near ? h('p', { class: 'quiet small' }, `Nearly full: ${filled(found.text, found.most)}`) : '',
  ];
}

function upkeep(found) {
  const here = !app.me.device;
  const turn = (key, title, words, on, path, body) => [line(title, words, toggle(title, on, () => send(key, path, { project: about, ...body(!on) }))), wrongAt(key)];
  return part('Upkeep', null,
    turn('weekly', 'Shorten it once a week', 'A member proposes a shorter text, and you decide', found.weekly, '/api/memory/tidy', (on) => ({ weekly: on })),
    here ? turn('inside', 'Keep a copy in the folder of the project', 'In .openteam/memory.md, for others who use the same repository. Put nothing private in it.', found.inside, '/api/memory/inside', (on) => ({ on })) : '');
}

export function draw() {
  const found = memory.data;
  const here = !app.me.device && about;
  const from = h('select', { id: 'memory-about', onchange: (e) => turnTo(e.target.value) }, h('option', { value: '' }, 'Every project'), app.me.projects.map((p) => h('option', { value: p.name }, p.name)));
  from.value = about;
  const more = found && !written ? iconButton('more', 'More for the memory', () => pick(more, 'More for the memory', [
    { title: 'Edit as text', act: () => { written = { seen: found.text, text: found.text }; redraw(); $('settings-body').querySelector('.memo')?.focus(); } },
    here && { title: 'Bring in from Claude Code…', about: 'What it remembers about this project', act: bring },
    about && found.text && { title: 'Let a member shorten it now', about: 'You see the proposal before anything changes', act: tidy },
  ]), { title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' }) : '';
  return [
    backTo('crew', 'Crew'), titled('Memory', more),
    h('p', { class: 'quiet' }, 'What every member knows when it begins. Members can propose something; you decide. In a conversation you can also write “remember: …”.'),
    h('div', { class: 'f narrow' }, h('label', { for: 'memory-about' }, 'About'), from), wrongAt('memory'),
    notYet(memory, 'Reading the memory') ?? [
      found.proposals.length ? part('Waits for you', null, h('ul', { class: 'rows' }, found.proposals.map(proposal))) : '',
      found.changed_inside ? h('div', { class: 'awaits' }, h('b', {}, 'Somebody else changed the copy in the folder of the project'), changes(found.changed_inside),
        here ? h('div', { class: 'acts' }, button('Take it over', () => send('changed', '/api/memory/inside', { project: about, take: true })), plainButton('Keep mine', () => send('changed', '/api/memory/inside', { project: about, take: false }))) : h('p', { class: 'quiet small' }, 'This is decided on the computer that OpenTeam runs on.'), wrongAt('changed')) : '',
      written ? asText(found) : kept(found),
      about && !written ? upkeep(found) : '',
      found.history.length ? h('details', { class: 'more', 'data-key': 'history' }, h('summary', {}, `Earlier changes (${count(found.history.length, 'change')})`), h('ul', { class: 'rows' }, found.history.map((c) => h('li', { class: 'awaits' },
        h('p', {}, h('b', {}, DID[c.action] ?? c.action), h('span', { class: 'quiet' }, ', ', when(c.at), c.by === 'you' ? '' : `, by ${label(c.by)}`)), changes(c.lines), why(c),
        h('div', { class: 'acts' }, plainButton('Undo this', () => send(`history ${c.id}`, `/api/memory/history/${c.id}`, {}), { class: 'low', 'aria-label': `Undo: ${DID[c.action] ?? c.action}, ${plain(c.lines[0]?.[1] ?? '').slice(0, 50)}` })), wrongAt(`history ${c.id}`))))) : '',
    ],
  ];
}
