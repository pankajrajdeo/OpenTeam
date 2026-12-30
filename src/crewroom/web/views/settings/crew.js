// Settings > Crew: who works here, with which agent, and who leads.
import { $, h } from '../../parts/element.js';
import { label, list } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection } from './settings.js';
import { accountField } from './usage.js';
import { extras, helpers, skills } from './fields.js';

function editMember(member) {
  const tools = Object.keys(app.me.harnesses);
  const harness = h('select', { name: 'harness' }, tools.map((n) => h('option', { value: n }, label(n))));
  harness.value = member?.harness ?? ready()[0] ?? tools[0];
  const model = h('select', { name: 'model' });
  const effort = h('select', { name: 'effort' });
  const field = h('label', { class: 'f' }, 'Effort', effort);
  let models = [];
  // A company cloud has its own model ids: the pinned ones are offered and any other id or ARN can be typed.
  const typed = h('input', { name: 'model', list: 'pinned-models', autocomplete: 'off', spellcheck: 'false', value: member?.model ?? '', disabled: true });
  const pinned = h('datalist', { id: 'pinned-models' });
  const typedField = h('label', { class: 'f', hidden: true }, 'Model id (empty for the usual one)', typed, pinned);
  const modelField = h('label', { class: 'f' }, 'Model', model);
  const account = h('div', {});
  const pick = (login) => {
    const cloud = ['bedrock', 'vertex'].includes(login?.kind);
    model.disabled = modelField.hidden = cloud;
    typed.disabled = typedField.hidden = !cloud;
    pinned.replaceChildren(...Object.entries(login?.models ?? {}).map(([family, id]) => h('option', { value: id }, family)));
  };
  const accounts = () => account.replaceChildren(accountField(harness.value, harness.value === member?.harness ? member.account : null, pick));
  const efforts = () => {
    const levels = models.find((m) => m.id === model.value)?.efforts ?? [];
    effort.replaceChildren(h('option', { value: '' }, 'The usual'), ...levels.map((e) => h('option', { value: e }, e)));
    effort.value = levels.includes(member?.effort) ? member.effort : '';
    field.hidden = !levels.length;
  };
  const fill = async () => {
    const chosen = harness.value;
    model.replaceChildren(h('option', { value: '' }, 'The usual one'), member?.model && chosen === member.harness ? h('option', { value: member.model }, member.model) : '');
    model.value = (chosen === member?.harness && member?.model) || '';
    models = [];
    efforts();
    const found = (await api(`/api/models?harness=${encodeURIComponent(chosen)}`).catch(() => ({})))[chosen]?.models ?? [];
    if (harness.value !== chosen) return;
    const keep = model.value;
    models = found.map((m) => (typeof m === 'string' ? { id: m } : m));
    model.replaceChildren(h('option', { value: '' }, 'The usual one'), ...models.map((m) => h('option', { value: m.id }, m.id)), keep && !models.some((m) => m.id === keep) ? h('option', { value: keep }, keep) : '');
    model.value = keep;
    efforts();
  };
  const sub = helpers(member?.sub);
  const skill = skills(member?.skills);
  const reach = extras(member);
  harness.addEventListener('change', () => { pick(null); accounts(); fill(); sub.draw(harness.value); reach.draw(harness.value); });
  model.addEventListener('change', efforts);
  dialog(member ? `Change ${label(member.name)}` : 'Add a member', form(async (data) => {
    const body = Object.fromEntries([...data].map(([k, v]) => [k, String(v).trim() || null]));
    await api('/api/members', { ...body, skills: skill.value(), ...reach.value(), sub: sub.value(), was: member?.name });
    close();
    await hooks.reload();
  }, h('label', { class: 'f' }, 'Name', h('input', { name: 'name', value: member?.name ?? '', required: true, maxlength: 24, pattern: '[A-Za-z][A-Za-z0-9_\\-]*', title: 'Letters, digits, - and _, beginning with a letter', autocomplete: 'off', placeholder: 'ada' })),
  h('label', { class: 'f' }, 'Works with', harness), account, modelField, typedField, field,
  h('label', { class: 'f' }, 'What they are good at (optional)', h('textarea', { name: 'role', maxlength: 1000, placeholder: 'Reviews code for mistakes that tests do not catch' }, member?.role ?? '')),
  reach.box, sub.box, skill.box,
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, member ? 'Save member' : 'Add member'))));
  accounts();
  fill();
  sub.draw(harness.value);
  reach.draw(harness.value);
}

function removeMember(member) {
  dialog(`Remove ${label(member.name)}?`, form(async () => {
    await api(`/api/members/${encodeURIComponent(member.name)}/delete`, {});
    close();
    await hooks.reload();
  }, h('p', {}, 'Earlier conversations keep what they said. You can add them again at any time.'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Remove member'))));
}

/* ---------- the page ---------- */

let problem = '';

async function crew(change) {
  problem = '';
  try { await api('/api/crew', change); } catch (error) { problem = error.message; }
  await hooks.reload();
}

// A phone sees who is here; the crew is changed on the computer.
function lookOnly(box) {
  const rows = [...named().map((m) => [m.name, m.harness, [label(m.harness), m.model, m.role].filter(Boolean).join(' · ')]),
    ...Object.entries(app.me.harnesses).map(([n, s]) => [n, n, s.ok ? 'Ready' : s.off ? 'Switched off' : s.reason ?? 'Not found'])];
  box.append(h('h2', {}, 'Crew'), h('p', {}, 'The crew is changed on the computer that Crewroom runs on.'),
    ...rows.map(([name, harness, about]) => h('div', { class: 'member' }, face(name, 'big'), h('div', {}, h('strong', {}, label(name)), h('p', {}, about)))));
}

addSection({ id: 'crew', title: 'Crew', order: 10, live: true, draw(box) {
  if (app.me.device) return lookOnly(box);
  const lead = h('select', { 'aria-label': 'Who leads', onchange: (e) => crew({ lead: e.target.value || null }) }, h('option', { value: '' }, 'Choose for me'),
    ...[...named().map((m) => m.name), ...Object.keys(app.me.harnesses).filter((n) => app.me.harnesses[n].ok || n === app.me.lead)].map((n) => h('option', { value: n }, label(n))));
  lead.value = app.me.lead ?? '';
  box.append(...[
    h('h2', {}, 'Named members'),
    h('p', {}, 'Give an agent a name, a model and something it is good at. Then write @name here or in a chat app, and the crew can call on them too.'),
    named().map((m) => h('div', { class: 'member' }, face(m.name, `big${app.me.harnesses[m.harness]?.ok ? '' : ' off'}`),
      h('div', {}, h('strong', {}, label(m.name)), h('p', {}, [label(m.harness), m.model, m.effort && `${m.effort} effort`, m.web && 'web', m.tools?.length && list(m.tools), m.sub && 'sub-agents', m.skills?.length && `${m.skills.length} ${m.skills.length === 1 ? 'skill' : 'skills'}`].filter(Boolean).join(' · ')), m.role ? h('p', {}, m.role) : ''),
      h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b plain', 'aria-label': `Change ${label(m.name)}`, onclick: () => editMember(m) }, 'Change'), h('button', { type: 'button', class: 'b plain bad', 'aria-label': `Remove ${label(m.name)}`, onclick: () => removeMember(m) }, 'Remove')))),
    h('button', { type: 'button', class: 'b add', onclick: () => editMember(null) }, 'Add a member'),
    h('h2', {}, 'Coding agents on this computer'),
    h('p', {}, 'Switch off what you do not want to use. With only one left on, the whole crew works with that one.'),
    Object.entries(app.me.harnesses).map(([name, s]) => h('div', { class: 'member' }, face(name, `big${s.ok ? '' : ' off'}`),
      h('div', {}, h('strong', {}, label(name)), h('p', { class: s.ok || s.off ? null : 'error' }, s.ok ? `Ready, version ${s.version ?? 'unknown'}` : s.off ? 'Switched off' : s.reason ?? 'Not found')),
      s.ok || s.off ? h('div', { class: 'acts' }, h('button', { type: 'button', role: 'switch', class: 'sw', 'aria-checked': String(!s.off), 'aria-label': `Use ${label(name)}`,
        onclick: () => crew({ off: Object.entries(app.me.harnesses).filter(([n, o]) => (n === name ? !o.off : o.off)).map(([n]) => n) }) })) : '')),
    h('h2', {}, 'Who leads'),
    h('p', {}, 'The lead reads your message first, answers it or forms a team, and tells you the result.'),
    h('div', { class: 'pick' }, lead),
    problem ? h('p', { class: 'error', role: 'alert' }, problem) : '',
  ].flat(2));
} });
