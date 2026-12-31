// Which model answers, below the message box: that of the lead, or of the one member that gets the message.
import { $, h, icon } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { face } from '../../../parts/face.js';
import { pick } from '../../../parts/menu.js';
import { label } from '../../../parts/words.js';
import { app, named, ready } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { big, known, models, nameOf, readModels } from '../../settings/fields.js';
import { addressed, choice, choose, fail, leadNow } from '../compose.js';
import { leadRoom, rooms } from '../talk.js';

const member = (name) => named().find((m) => m.name.toLowerCase() === String(name).toLowerCase());
const seatIn = (room, name) => (room?.models?.[name] ? { harness: room.harnesses[name], model: room.models[name][0], effort: room.models[name][1] } : null);

// { who, harness, model, effort, set } of the one that answers; null where several do, or nobody can say yet.
function answers() {
  if (!app.me) return null;
  const { to, team, question } = addressed();
  if (team || question || to.length > 1) return null;
  const one = to[0] && to[0] !== 'crew' ? to[0] : null;
  if (app.id) {
    const at = one ? rooms().find((r) => Object.keys(r.room.models ?? {}).some((n) => n.toLowerCase() === one)) : leadRoom();
    const seat = at && (one ? Object.keys(at.room.models).find((n) => n.toLowerCase() === one) : at.room.lead ? 'lead' : at.room.seats.length === 1 ? at.room.seats[0] : null);
    const now = seat && seatIn(at.room, seat);
    if (now) return { who: seat === 'lead' ? 'The lead' : label(seat), scope: 'In this conversation, from the next answer on', ...now,
      set: (to_) => change(() => api(`/api/rooms/${encodeURIComponent(at.room.id)}/model`, { seat, ...to_ }), hooks.refresh) };
  }
  if (one) {
    const m = member(one);
    return m && !app.me.device ? { who: label(m.name), scope: `For ${label(m.name)}, in every new conversation`, harness: m.harness, model: m.model, effort: m.effort,
      set: (to_) => change(() => api('/api/members', { ...m, ...to_, was: m.name }), hooks.reload) } : null;
  }
  if (app.id) return null;
  const lead = leadNow() ?? app.me.lead;
  const m = typeof lead === 'string' ? member(lead) ?? { harness: lead } : lead ?? {};
  return { who: 'The lead', lead: true, harness: m.harness, model: m.model, effort: m.effort };
}

async function change(send, then) {
  fail('');
  try { await send(); await then(); } catch (error) { fail(error.message); }
}

export function drawModel() {
  const el = $('model');
  const now = answers();
  el.hidden = !now;
  if (!now) return;
  readModels();
  const words = !now.harness ? 'Model' : now.model ? nameOf(now.harness, now.model) : label(now.harness);
  const full = `${now.who}: ${now.harness ? `${label(now.harness)}, ${now.model ? nameOf(now.harness, now.model) : 'its usual model'}${now.effort ? `, ${now.effort} effort` : ''}` : 'chosen for you'}`;
  const key = `${full}|${words}`;
  if (el.dataset.key === key) return;
  el.dataset.key = key;
  el.replaceChildren(h('span', {}, now.harness ? brand(now.harness, 'in') : icon('think', 's'), h('span', { class: 'cut' }, words), now.effort ? h('span', { class: 'effort' }, big(now.effort)) : ''), icon('chevron', 's'));
  el.setAttribute('aria-label', `Model. ${full}`);
  el.title = full;
}

const usual = (m) => ({ title: 'Its usual model', about: 'What the program itself is set to', checked: !m });

// The models of one program, and how long the chosen one thinks.
async function ofProgram(harness, now, button, set) {
  const all = await models(harness);
  const own = now.harness === harness;
  const levels = all.find((m) => m.id === now.model)?.efforts ?? [];
  const keep = (m) => (m.efforts?.includes(now.effort) ? now.effort : null);
  return [
    { heading: label(harness) },
    { ...usual(own ? now.model : 'other'), act: () => set({ harness, model: null, effort: null }) },
    ...all.map((m) => ({ title: m.name ?? m.id, checked: own && m.id === now.model, act: () => set({ harness, model: m.id, effort: keep(m) }) })),
    own && levels.length ? { line: true } : null,
    own && levels.length ? { title: 'Effort…', about: now.effort ? big(now.effort) : 'The usual', icon: 'think', act: () => pick(button, 'Effort', [{ heading: 'How long it thinks' },
      { title: 'The usual', checked: !now.effort, act: () => set({ harness, model: now.model, effort: null }) },
      ...levels.map((e) => ({ title: big(e), checked: e === now.effort, act: () => set({ harness, model: now.model, effort: e }) }))]) } : null,
  ];
}

export function pickModel(button) {
  const now = answers();
  if (!now) return undefined;
  if (!now.lead) return pick(button, `Model of ${now.who}`, ofProgram(now.harness, now, button, ({ model, effort }) => now.set({ model, effort })).then((all) => [{ heading: now.scope }, ...all.slice(1)]));
  const lead = choice.lead;
  const free = typeof lead === 'object' && lead;
  return pick(button, 'Who answers, and with which model', [
    { heading: 'Who answers first' },
    { title: 'The usual lead', about: app.me.lead ? label(app.me.lead) : 'OpenTeam chooses one that is ready', icon: 'crew', checked: !lead, act: () => choose({ lead: null }) },
    ...named().map((m) => ({ title: label(m.name), about: `${label(m.harness)}${m.model ? `, ${nameOf(m.harness, m.model)}` : ''}`, face: face(m.name), checked: lead === m.name, act: () => choose({ lead: m.name }) })),
    { heading: 'Or a program, with the model you choose' },
    ...ready().map((n) => ({ title: `${label(n)}…`, about: free && free.harness === n ? [free.model ? nameOf(n, free.model) : 'Its usual model', free.effort && `${free.effort} effort`].filter(Boolean).join(', ') : known.get(n) ? `${known.get(n).length} models` : '', face: brand(n), checked: (free && free.harness === n) || lead === n,
      act: () => pick(button, `Models of ${label(n)}`, ofProgram(n, free || {}, button, (to_) => choose({ lead: Object.fromEntries(Object.entries(to_).filter(([, v]) => v)) }))) })),
  ]);
}
