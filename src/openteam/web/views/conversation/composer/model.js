// Who works with which model, below the message box: the button says what answers this message, and its panel holds the whole team. Left
// the people, right the provider, its models, and the reasoning efforts that the chosen model has. Each choice counts at once.
import { $, h, icon } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { choices, segments } from '../../../parts/choice.js';
import { face } from '../../../parts/face.js';
import { beside } from '../../../parts/menu.js';
import { label, list } from '../../../parts/words.js';
import { app, named, ready } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { big, known, models, nameOf, readModels } from '../../settings/fields.js';
import { addressed, choice, choose, leadNow, setting } from '../compose.js';
import { leadRoom, rooms } from '../talk.js';

const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
const member = (name) => named().find((m) => same(m.name, name));

/* ---------- the people, each with what it works with ---------- */

// In every new conversation. Another provider has other accounts and other sub-agents, so these begin anew.
const asMember = (m, leads) => ({ key: m.name, title: label(m.name), face: () => face(m.name), leads, now: m, scope: `For ${label(m.name)} in every new conversation`,
  set: async (next) => { await api('/api/members', { ...m, ...next, ...(next.harness === m.harness ? {} : { account: null, sub: null }), was: m.name }); await hooks.reload(); } });

// In this conversation. What it knows belongs to its provider, so that one stays.
const asSeat = (room, name) => ({ key: name, title: name === 'lead' ? 'Team lead' : label(name), face: () => face(name), leads: name === 'lead', fixed: true,
  now: { harness: room.harnesses[name], model: room.models[name][0], effort: room.models[name][1] }, scope: 'In this conversation, from the next answer on',
  set: async ({ model, effort }) => { await api(`/api/rooms/${encodeURIComponent(room.id)}/model`, { seat: name, model, effort }); await hooks.refresh(); } });

function everyone() {
  const members = app.me.device ? [] : named();
  if (app.id) {
    const here = new Map();
    for (const { room } of [...rooms()].sort((a, b) => a.room.lead - b.room.lead)) for (const name of Object.keys(room.models ?? {})) here.set(name.toLowerCase(), asSeat(room, name));
    const lead = here.get('lead');
    here.delete('lead');
    return [...(lead ? [lead] : []), ...here.values(), ...members.filter((m) => !here.has(m.name.toLowerCase())).map((m) => asMember(m))];
  }
  const chosen = leadNow();
  const usual = app.me.leads?.[setting().project?.name ?? ''] ?? {};
  const name = typeof chosen === 'string' ? chosen : chosen ? null : usual.member;
  const leader = name && member(name);
  if (leader && !app.me.device) return [asMember(leader, true), ...members.filter((m) => m !== leader).map((m) => asMember(m))];
  const now = chosen && typeof chosen === 'object' ? chosen : name ? leader ?? { harness: name } : usual;
  return [{ key: 'lead', title: 'Team lead', face: () => face('lead'), leads: true, now, scope: 'For the conversations that you begin here',
    set: async (next) => choose({ lead: Object.fromEntries(Object.entries(next).filter(([, v]) => v)) }) }, ...members.map((m) => asMember(m))];
}

// Those who get what is written now.
function getting(all) {
  const { to, team, question } = addressed();
  const names = question ? [question.sender] : team ? team.members.map((m) => m.name) : to.filter((n) => n !== 'crew');
  const found = all.filter((p) => names.some((n) => same(n, p.key)));
  if (found.length) return found;
  return names.length ? [] : all.filter((p) => p.leads).slice(0, 1).concat(app.id && !leadRoom()?.room.lead ? all.filter((p) => p.fixed) : []).slice(0, app.id && !leadRoom()?.room.lead ? 9 : 1);
}

/* ---------- the button ---------- */

const modelOf = ({ harness, model, effort }) => [brand(harness, 'in'), (model && model !== 'default' ? nameOf(harness, model) : 'Default model') + (effort ? `, ${big(effort).toLowerCase()}` : '')];
const inFull = (p) => `${p.title}: ${label(p.now.harness)}, ${p.now.model && p.now.model !== 'default' ? nameOf(p.now.harness, p.now.model) : 'its default model'}${p.now.effort ? `, ${big(p.now.effort).toLowerCase()} effort` : ''}`;

export function drawModel() {
  const el = $('model');
  const all = app.me && ready().length ? everyone().filter((p) => p.now.harness) : [];
  el.hidden = !all.length;
  if (el.hidden) return;
  readModels();
  const some = getting(all);
  const [one] = some.length ? some : all;
  const words = some.length === 1 ? (one.now.model && one.now.model !== 'default' ? nameOf(one.now.harness, one.now.model) : label(one.now.harness)) : 'Models';
  const full = (some.length ? some : all).map(inFull).join('. ');
  const key = `${words}|${full}`;
  if (el.dataset.key !== key) {
    el.dataset.key = key;
    const marks = [...new Set((some.length ? some : all).map((p) => p.now.harness))];
    el.replaceChildren(h('span', {}, marks.map((n) => brand(n, 'in')), h('span', { class: 'cut' }, words), some.length === 1 && one.now.effort ? h('span', { class: 'effort' }, big(one.now.effort)) : ''), icon('chevron', 's'));
    el.setAttribute('aria-label', `Models. ${full}`);
    el.title = full;
  }
  if (panel?.isConnected) drawPanel();
}

/* ---------- the panel ---------- */

let panel = null;
let shown = null;       // whose choices stand at the right
let wrong = '';
let saving = false;
let waiting = null;

// One after the other: with the arrow keys a choice can come before the last one is saved, and then the newest counts.
async function set(person, next) {
  waiting = [person, next];
  if (saving) return;
  [wrong, saving] = ['', true];
  while (waiting) {
    const [who, what] = waiting;
    waiting = null;
    try { await who.set(what); wrong = ''; } catch (error) { wrong = error.message; }
  }
  saving = false;
  hooks.redraw();
  drawPanel();
}

// Provider, model, effort: a new provider begins with its default model, a new model keeps the effort if it has it.
function right(person) {
  const { harness, model, effort } = person.now;
  const offered = known.get(harness);
  const own = offered?.some((m) => m.id === 'default') ? 'default' : '';
  const chosen = offered?.find((m) => m.id === (model || own));
  const providers = Object.keys(app.me.harnesses).filter((n) => ready().includes(n) || n === harness);
  const away = ['claude', 'codex', 'antigravity'].filter((n) => !ready().includes(n));
  const levels = chosen?.efforts ?? [];
  return [
    h('section', {}, h('h3', {}, 'Provider'), person.fixed ? h('p', { class: 'fixed' }, brand(harness, 'in'), label(harness), h('small', {}, 'It keeps what it knows here, so this stays.'))
      : segments('Provider', providers.map((n) => [n, [brand(n, 'in'), label(n)]]), harness, (n) => set(person, { harness: n, model: null, effort: null })),
      away.length && !person.fixed ? h('p', { class: 'quiet small' }, `Not ready on this computer: ${list(away.map(label))}. `, h('a', { href: '#settings=usage' }, 'See why')) : ''),
    h('section', {}, h('h3', {}, 'Model'), offered ? h('div', { class: 'models' }, choices('Model', [...(own ? [] : [['', `Default of ${label(harness)}`]]), ...offered.map((m) => [m.id, m.name ?? m.id, m.description])], model || own,
      (id) => set(person, { harness, model: id || null, effort: offered.find((m) => m.id === id)?.efforts?.includes(effort) ? effort : null }))) : h('p', { class: 'quiet', role: 'status' }, 'Reading its models')),
    h('section', { class: 'levels' }, h('h3', {}, 'Reasoning effort'), levels.length ? segments('Reasoning effort', [['', 'Default'], ...levels.map((e) => [e, big(e)])], effort ?? '', (e) => set(person, { harness, model: model || own || null, effort: e || null }))
      : h('p', { class: 'quiet small' }, chosen ? 'This model has no levels to choose from.' : 'Choose a model to set how long it thinks.')),
  ];
}

function drawPanel() {
  if (!panel?.isConnected) return;
  const all = everyone().filter((p) => p.now.harness);
  const person = all.find((p) => p.key === shown) ?? all[0];
  if (!person) { panel.hidePopover(); return; }
  if (!known.has(person.now.harness)) models(person.now.harness).then(drawPanel);
  const key = JSON.stringify([all.map((p) => [p.key, p.now.harness, p.now.model, p.now.effort]), person.key, known.has(person.now.harness), wrong, ready()]);
  if (panel.dataset.key === key) return;
  panel.dataset.key = key;
  // It is drawn anew: the same choice has the focus again, and the list of models stands where it stood.
  const at = document.activeElement;
  const had = panel.contains(at) && at.type === 'radio' && at.closest('fieldset').querySelector('legend').textContent;
  const down = panel.querySelector('.models')?.scrollTop ?? 0;
  const people = choices('Who', all.map((p) => [p.key, p.title, modelOf(p.now)]), person.key, (k) => { [shown, wrong] = [k, '']; drawPanel(); });
  [...people.querySelectorAll('label')].forEach((el, i) => { const name = el.querySelector(':scope > span'); name.className = 'name'; el.prepend(all[i].face()); if (all[i].leads && all[i].key !== 'lead') name.append(' ', h('span', { class: 'badge' }, 'Leads')); });
  panel.replaceChildren(h('div', { class: 'staff' }, people), h('div', { class: 'engine-of' }, right(person), wrong ? h('p', { class: 'error', role: 'alert' }, wrong) : '', h('p', { class: 'quiet small scope' }, `${person.scope}.`)));
  const box = panel.querySelector('.models');
  for (const el of box?.querySelectorAll('.pick') ?? []) el.append(icon('done', 's'));
  if (box) { box.scrollTop = down; const now = box.querySelector(':checked')?.closest('label'); if (now && (now.offsetTop < box.scrollTop || now.offsetTop + now.offsetHeight > box.scrollTop + box.clientHeight)) box.scrollTop = now.offsetTop - 60; }
  if (had) [...panel.querySelectorAll('fieldset')].find((f) => f.querySelector('legend').textContent === had)?.querySelector(':checked')?.focus({ preventScroll: true });
  people.querySelector(':checked')?.closest('label').scrollIntoView({ block: 'nearest', inline: 'nearest' });
  beside(panel, $('model').getBoundingClientRect());
}

export function pickModel(button) {
  if (panel?.isConnected) { panel.hidePopover(); return; }
  const all = everyone().filter((p) => p.now.harness);
  [shown, wrong] = [(getting(all)[0] ?? all[0])?.key, ''];
  panel = h('div', { class: 'engine', popover: 'auto', role: 'dialog', 'aria-label': 'Models of the team' });
  const box = panel;
  box.addEventListener('toggle', (e) => { if (e.newState !== 'closed') return; const mine = box.contains(document.activeElement) || document.activeElement === document.body; box.remove(); button.setAttribute('aria-expanded', 'false'); if (mine) button.focus(); });
  button.after(box);
  button.setAttribute('aria-expanded', 'true');
  box.showPopover();
  drawPanel();
  box.querySelector('.staff :checked')?.focus({ preventScroll: true });
}
