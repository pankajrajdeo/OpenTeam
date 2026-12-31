// A member: the form to add or change one, and taking one out.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { button, submit } from '../../parts/button.js';
import { field, form } from '../../parts/field.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { accountField, engine, extras, helpers, skills } from './fields.js';
import { toUndo, undo } from './page.js';

// At once and with "Undo": nothing is lost, and what the member said stays.
async function remove(member) {
  const { name, harness, model, effort, role, account, web, sub } = member;
  await api(`/api/members/${encodeURIComponent(name)}/delete`, {});
  await hooks.reload();
  undo(`${label(name)} is removed. What it said stays in the conversations.`, async () => {
    await api('/api/members', { name, harness, model, effort, role, account, web, sub, skills: member.skills ?? [], tools: member.tools ?? [] });
    await hooks.reload();
  });
}

export function editMember(member, harness) {
  const account = h('div', {});
  const picked = engine(member ?? { harness }, { onAgent: (name) => { accounts(); may.draw(name); reach.draw(name); } });
  const accounts = () => account.replaceChildren(accountField(picked.harness.value, picked.harness.value === member?.harness ? member.account : null, picked.forLogin));
  const [may, own, reach] = [helpers(member?.sub), skills(member?.skills), extras(member)];
  const gone = member ? button('Remove', async () => {
    try { await remove(member); close(); toUndo(); } catch (error) { said.textContent = error.message; }
  }, { class: 'plain bad first' }) : '';
  const said = h('p', { class: 'error', role: 'alert' });
  dialog(member ? `Change ${label(member.name)}` : 'New member', form(async (data) => {
    const body = Object.fromEntries([...data].map(([k, v]) => [k, String(v).trim() || null]));
    await api('/api/members', { ...body, skills: own.value(), ...reach.value(), sub: may.value(), was: member?.name });
    close();
    await hooks.reload();
  }, field('Name', h('input', { name: 'name', value: member?.name ?? '', required: true, maxlength: 24, pattern: '[A-Za-z][A-Za-z0-9_\\-]*', title: 'Letters, digits, - and _, beginning with a letter', autocomplete: 'off', spellcheck: 'false', placeholder: 'Ada…' }), 'One word of up to 24 letters. Write @ and the name to ask this member.'),
  picked.all,
  field('Good at (optional)', h('textarea', { name: 'role', maxlength: 1000, rows: 2, dir: 'auto', placeholder: 'Finds mistakes that tests do not catch…' }, member?.role ?? ''), 'The lead reads this when it chooses who does what.'),
  h('details', {}, h('summary', {}, 'What it may use'), h('div', { class: 'stacked' }, account, reach.box, may.box)),
  own.box, said,
  h('div', { class: 'acts' }, gone, cancel(), submit(member ? 'Save' : 'Add member'))));
  accounts();
  may.draw(picked.harness.value);
  reach.draw(picked.harness.value);
}
