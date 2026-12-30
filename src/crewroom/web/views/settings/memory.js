// What the crew remembers: Settings > Memory, and "remember: …" in the message box.
import { $, h } from '../../parts/element.js';
import { label, when } from '../../parts/words.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection, redraw } from './settings.js';

const DAY = /\s*\((\d{4}-\d\d-\d\d)(?:, ([^()]{1,60}))?\)$/;
const OLD = 180 * 86400;
const DID = { added: 'Added', accepted: 'Proposed, and you said yes', replaced: 'Corrected', removed: 'Taken out', edited: 'Edited', tidied: 'Tidied', 'put back': 'Put back', 'taken from the project': 'Taken over from the project’s folder' };
const count = (n) => n.toLocaleString('en');
const filled = (text, most) => `${count([...text].length)} of ${count(most)} characters`;
const query = (project) => (project ? `?project=${encodeURIComponent(project)}` : '');

let about = '';
let writing = false;

export const openMemory = (project) => { about = project ?? ''; location.hash = 'settings=memory'; redraw(); };

/* ---------- "remember: …" in the message box ---------- */

const ASKED = /^remember(?:\s*:\s*|\s+that\s+)(\S[\s\S]*)$/i;
export const toRemember = (text) => text.match(ASKED)?.[1].trim();

export async function remember(text, project) {
  const kept = await api('/api/memory/add', { project: project ?? null, text });
  const box = $('kept');
  const undo = h('button', { type: 'button', class: 'b plain', onclick: async () => { await api('/api/memory/take-out', { project: project ?? null, line: kept.line }); box.hidden = true; $('announce').textContent = 'Not remembered.'; } }, 'Undo');
  box.replaceChildren(h('span', {}, `Remembered for ${project ?? 'every project'}.`), undo, h('a', { href: '#settings=memory', onclick: () => { about = project ?? ''; } }, 'See the memory'));
  box.hidden = false;
  clearTimeout(remember.timer);
  remember.timer = setTimeout(() => { if (!box.contains(document.activeElement)) box.hidden = true; }, 12000);
}

/* ---------- the settings page ---------- */

const changes = (lines) => h('div', { class: 'memo-diff' }, lines.filter(([, line]) => line.trim()).map(([sign, line]) => h('p', { class: sign === '+' ? 'add' : sign === '-' ? 'del' : '' }, h('span', { class: 'sr' }, sign === '+' ? 'New: ' : sign === '-' ? 'Gone: ' : ''), line.replace(/^- /, ''))));

function proposal(p, act) {
  const line = h('textarea', { rows: 2, maxlength: 400, 'aria-label': 'What to remember' });
  line.value = p.text;
  const from = [label(p.by), p.project ?? 'everywhere', p.read_web && 'had read the web', p.used_tools && 'had used tool servers', p.cleaned && 'something that looked like a secret was taken out'].filter(Boolean).join(' · ');
  return h('div', { class: 'proposal' },
    p.rewrite ? h('div', {}, h('strong', {}, `A tidied memory for ${p.project}`), p.why ? h('p', {}, p.why) : '', changes(p.difference)) : line,
    !p.rewrite && p.replaces ? h('p', { class: 'quiet small' }, 'Instead of: ', h('s', {}, p.replaces.replace(/^- /, ''))) : '',
    !p.rewrite && p.why ? h('p', { class: 'quiet small' }, `Why: ${p.why}`) : '',
    h('p', { class: 'quiet small' }, from, p.room ? [' · ', h('a', { href: `#room=${encodeURIComponent(p.room)}` }, 'See the conversation')] : ''),
    h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b', onclick: () => act(() => api(`/api/memory/${p.id}`, { keep: true, text: p.rewrite ? undefined : line.value })) }, p.rewrite ? 'Use the tidied text' : 'Remember'),
      h('button', { type: 'button', class: 'b plain', onclick: () => act(() => api(`/api/memory/${p.id}`, { keep: false })) }, 'No')));
}

// Why a line is there, and where it came from.
function source(c) {
  if (!c.why && !c.room) return '';
  const link = c.room ? h('a', { href: `#room=${encodeURIComponent(c.room)}${c.seq ? `&at=${c.seq}` : ''}` }, h('bdi', {}, c.name)) : '';
  return h('p', { class: 'quiet small' }, c.why ? [h('bdi', {}, `Why: ${c.why}`), link ? ' · ' : ''] : '', link ? ['From: ', link] : '');
}

function forget(line, act) {
  dialog('Take this out?', form(async (data) => {
    const how = data.get('how');
    close();
    await act(() => api(how === 'good' ? '/api/memory/erase' : '/api/memory/take-out', { project: about || null, line }));
  }, h('p', {}, line.replace(/^- /, '')),
  h('label', { class: 'check' }, h('input', { type: 'radio', name: 'how', value: 'out', checked: true }), 'Take it out. It stays under Earlier changes, and can be put back'),
  h('label', { class: 'check' }, h('input', { type: 'radio', name: 'how', value: 'good' }), 'Delete it for good, also from the earlier changes'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Take it out'))));
}

async function bring(act) {
  const list = h('div', { class: 'picks' }, h('p', { role: 'status' }, 'Looking…'));
  const add = h('button', { type: 'submit', class: 'b main', disabled: true }, 'Add the chosen ones');
  dialog('What Claude Code remembers', form(async () => {
    const chosen = [...list.querySelectorAll('input:checked')].map((i) => i.value);
    for (const text of chosen) await api('/api/memory/add', { project: about, text });
    close();
    await act(async () => {});
  }, h('p', {}, `These are from the memory that Claude Code keeps on this computer for the folder of ${about}. It is not changed. What you choose is then known to every member.`), list,
  h('div', { class: 'acts' }, cancel(), add)));
  try {
    const { found } = await api(`/api/memory/found${query(about)}`);
    list.replaceChildren(...(found.length ? found.map((f) => h('label', { class: 'check' }, h('input', { type: 'checkbox', value: f.text }), h('span', {}, f.text))) : [h('p', {}, 'Nothing that is not here already.')]));
    list.addEventListener('change', () => { add.disabled = !list.querySelector('input:checked'); });
  } catch (error) { list.replaceChildren(h('p', { class: 'error' }, error.message)); }
}

function lines(found, act) {
  const rows = found.text.split('\n').filter((l) => l.trim());
  if (!rows.length) return h('p', { class: 'quiet small' }, 'Nothing yet.');
  return h('ul', { class: 'memo-list' }, rows.map((line) => {
    const day = line.match(DAY);
    const old = day && Date.now() / 1000 - new Date(day[1]).getTime() / 1000 > OLD;
    const text = line.replace(DAY, '').replace(/^- /, '');
    return h('li', {}, h('p', { dir: 'auto' }, text), h('p', { class: 'quiet small' }, [day?.[1], day?.[2] && `proposed by ${label(day[2])}`].filter(Boolean).join(' · '), old ? h('strong', {}, ' · Still true?') : ''),
      h('button', { type: 'button', class: 'b plain', 'aria-label': `Take out: ${text.slice(0, 60)}`, onclick: () => forget(line, act) }, 'Take out'));
  }));
}

function asText(found, act) {
  // No maxlength: it would cut what is pasted without saying so, and Crewroom refuses a text that is too long.
  const full = h('span', {}, filled(found.text, found.most));
  const text = h('textarea', { class: 'memo', rows: 12, 'aria-label': 'What the crew remembers', 'aria-describedby': 'memo-rule', oninput: () => { full.textContent = filled(text.value.trim(), found.most); } });
  text.value = found.text;
  return h('div', {}, text, h('p', { class: 'quiet small', id: 'memo-rule' }, 'One line for each thing, beginning with “- ”. A new line gets the date of today. ', full, '.'), h('div', { class: 'acts' },
    h('button', { type: 'button', class: 'b main', onclick: () => act(async () => { await api('/api/memory', { project: about || null, text: text.value, seen: found.text }); writing = false; }) }, 'Save'),
    h('button', { type: 'button', class: 'b', onclick: () => { writing = false; redraw(); } }, 'Cancel')));
}

addSection({ id: 'memory', title: 'Memory', order: 14, live: false, draw(box) {
  const pick = h('select', { onchange: (e) => { about = e.target.value; writing = false; load(); } }, h('option', { value: '' }, 'Every project'), app.me.projects.map((p) => h('option', { value: p.name }, p.name)));
  pick.value = app.me.projects.some((p) => p.name === about) ? about : '';
  about = pick.value;
  const said = h('p', { class: 'error', role: 'alert', hidden: true });
  const waiting = h('div', {});
  const spot = h('div', {});
  const fresh = h('input', { maxlength: 400, autocomplete: 'off', placeholder: 'Prices are kept in cents', 'aria-label': 'Something to remember' });
  const act = async (work) => {
    said.hidden = true;
    try { await work(); } catch (error) { said.textContent = error.message; said.hidden = false; said.scrollIntoView({ block: 'nearest' }); return; }
    await Promise.all([load(), hooks.reload()]);
  };
  const load = async () => {
    const want = about;
    let found;
    try { found = await api(`/api/memory${query(want)}`); } catch (error) { said.textContent = error.message; said.hidden = false; return; }
    if (want !== about) return;
    const here = !app.me.device && about;
    const over = [...found.text].length > found.most;
    waiting.replaceChildren(...(found.proposals.length ? [h('h3', {}, 'Waiting for your yes'), ...found.proposals.map((p) => proposal(p, act))] : []));
    const setting = (words, note, on, change) => h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: on, onchange: (e) => act(() => change(e.target.checked)) }), h('span', {}, words, h('small', {}, ` · ${note}`)));
    spot.replaceChildren(...[
      found.changed_inside ? h('div', { class: 'proposal' }, h('strong', {}, 'The copy in the project’s folder was changed by somebody else'), changes(found.changed_inside), h('div', { class: 'acts' },
        here ? [h('button', { type: 'button', class: 'b', onclick: () => act(() => api('/api/memory/inside', { project: about, take: true })) }, 'Take it over'), h('button', { type: 'button', class: 'b plain', onclick: () => act(() => api('/api/memory/inside', { project: about, take: false })) }, 'Write ours over it')] : h('p', { class: 'quiet small' }, 'Decide this on the computer.'))) : '',
      over ? h('div', { class: 'note memo-over' }, h('p', {}, `The memory is longer than ${count(found.most)} characters and is cut for the members. You have to shorten it.`)) : '',
      writing ? asText(found, act) : lines(found, act),
      writing || !found.text ? '' : h('p', { class: 'quiet small' }, filled(found.text, found.most), !over && [...found.text].length > found.most * 0.8 ? '. Nearly full: tidy it, or take something out.' : ''),
      writing ? '' : h('form', { class: 'memo-add', onsubmit: (e) => { e.preventDefault(); if (fresh.value.trim()) act(async () => { await api('/api/memory/add', { project: about || null, text: fresh.value }); fresh.value = ''; }); } }, fresh, h('button', { type: 'submit', class: 'b' }, 'Add')),
      writing ? '' : h('div', { class: 'acts memo-more' }, h('button', { type: 'button', class: 'b plain', onclick: () => { writing = true; load(); } }, 'Edit as text'),
        here ? h('button', { type: 'button', class: 'b plain', onclick: () => bring(act) }, 'Bring in from Claude Code…') : '',
        about && found.text && !over ? h('button', { type: 'button', class: 'b plain', onclick: async (e) => { e.currentTarget.disabled = true; try { location.hash = `room=${(await api('/api/memory/tidy', { project: about })).room}`; } catch (error) { said.textContent = error.message; said.hidden = false; load(); } } }, 'Tidy it now') : ''),
      about ? h('div', { class: 'stack' }, h('h3', {}, 'Upkeep'),
        setting('Tidy it once a week', 'a member proposes a shorter text, and you decide', found.weekly, (on) => api('/api/memory/tidy', { project: about, weekly: on })),
        here ? setting('Keep a copy in the project’s folder', '.crewroom/memory.md, for teammates who use the same repository. Put nothing private in it', found.inside, (on) => api('/api/memory/inside', { project: about, on })) : '') : '',
      found.history.length ? h('details', { class: 'memo-history' }, h('summary', {}, 'Earlier changes'), found.history.map((c) => h('div', {}, h('p', {}, h('strong', {}, DID[c.action] ?? c.action), ' · ', when(c.at), c.by === 'you' ? '' : ` · ${label(c.by)}`),
        changes(c.lines), source(c), h('button', { type: 'button', class: 'b plain', onclick: () => act(() => api(`/api/memory/history/${c.id}`, {})) }, 'Undo this')))) : '',
    ].filter(Boolean));
  };
  box.append(h('h2', {}, 'Memory'), h('p', {}, 'What every member knows when it begins, whichever agent it is. Members can propose something; only you decide. In a conversation you can write “remember: …”.'),
    waiting, h('label', { class: 'f narrow' }, 'About', pick), said, spot);
  load();
} });
