// The tab "Remembered": what every member knows about the project when it begins. Members propose, the person decides.
import { h, icon } from '../../parts/element.js';
import { busy, button, linkButton, submit, unread } from '../../parts/button.js';
import { form } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { label, visible } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { hrefOf } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { openMemory } from '../settings/memory.js';
import { say, sayBad } from '../said.js';

const DAY = /\s*\((\d{4}-\d\d-\d\d)(?:, ([^()]{1,60}))?\)$/;
const day = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
const plain = (line) => line.replace(DAY, '').replace(/^- /, '');
const amount = new Intl.NumberFormat();

export async function load(project) { const found = await api(`/api/memory?project=${encodeURIComponent(project)}`); return { ...found, waiting: found.proposals.length }; }

function card(p, after, project) {
  const early = unread();
  const decide = (keep) => (e) => { if (early(e)) return; busy(e.currentTarget, async () => { try { await api(`/api/memory/${p.id}`, { keep }); } catch (error) { sayBad(error.message); } await after(); }); };
  return h('section', { class: 'yours-card' }, h('header', {}, icon('hand'), h('h2', {}, p.rewrite ? 'A shorter text for all of this is proposed' : 'Shall this be remembered?')),
    h('div', { class: 'inner' }, p.rewrite ? '' : h('p', { dir: 'auto' }, visible(p.text)), p.replaces ? h('p', { class: 'quiet small', dir: 'auto' }, 'Instead of: ', h('s', {}, plain(p.replaces))) : '',
      h('p', { class: 'quiet small', dir: 'auto' }, [`Proposed by ${p.by === 'your own agent' ? p.by : label(p.by)}`, p.why ? `: ${p.why}` : ''].join(''), p.room ? [' ', h('a', { href: hrefOf(p.room) }, 'See the conversation')] : '')),
    h('div', { class: 'acts' }, button('Do not keep it', decide(false)), p.rewrite ? button('Compare the two', () => openMemory(project)) : button('Remember it', decide(true), { class: 'main' })));
}

export function draw(box, found, again, project) {
  const after = async () => { await hooks.reload(); await again(); };
  const lines = found.text.split('\n').filter((l) => l.trim());
  const remove = (line) => (e) => busy(e.currentTarget, async () => {
    try {
      await api('/api/memory/take-out', { project, line });
      const [change] = (await load(project)).history;
      say('It is no longer remembered.', async () => { try { await api(`/api/memory/history/${change.id}`, {}); } catch (error) { sayBad(error.message); } after(); });
    } catch (error) { sayBad(error.message); }
    await after();
  });
  const line = (text) => {
    const [, at, by] = text.match(DAY) ?? [];
    return h('li', {}, h('div', { class: 'r bare' }, h('span', { class: 'what' }, h('span', { dir: 'auto' }, plain(text)), at ? h('small', {}, day.format(new Date(`${at}T12:00`)), by ? `, proposed by ${label(by)}` : '') : ''),
      button('Remove', remove(text), { class: 'plain low', 'aria-label': `Remove “${plain(text).slice(0, 60)}”` })));
  };
  const list = () => { const el = h('ul', { class: 'rows' }); el.update = () => keyed(el, lines.map((l, i) => ({ key: `${l}${lines.indexOf(l) === i ? '' : i}`, sign: '', make: () => line(l) }))); return el; };
  const adding = () => {
    const input = h('input', { name: 'text', maxlength: 400, required: true, autocomplete: 'off', dir: 'auto', 'aria-label': 'Something to remember', placeholder: 'Prices are kept in cents…' });
    return h('div', { class: 'add-line' }, form(async () => { await api('/api/memory/add', { project, text: input.value }); input.value = ''; await after(); input.focus(); }, input, submit('Add')));
  };
  keyed(box, [
    { key: 'about', sign: '', make: () => h('p', { class: 'quiet' }, 'Every member knows this when it begins, whichever program it is. In a conversation you can also write “remember: …”.') },
    ...found.proposals.map((p) => ({ key: `p${p.id}`, sign: '', make: () => card(p, after, project) })),
    lines.length ? { key: 'lines', sign: '', make: list } : { key: 'none', sign: '', make: () => h('p', {}, 'Nothing is remembered yet.') },
    { key: 'add', sign: '', make: adding },
    { key: 'more', sign: String([...found.text].length), make: () => h('p', { class: 'quiet small' }, `${amount.format([...found.text].length)} of ${amount.format(found.most)} characters. `, linkButton('Edit all of it, or see earlier changes', () => openMemory(project))) },
  ]);
  box.kept.get('lines')?.el.update();
}
