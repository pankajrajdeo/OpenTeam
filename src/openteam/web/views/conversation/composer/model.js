// Who works with which model, below the message box: the button says what answers this message. Its menu is about one of the team at a time:
// who, the models of its provider, how hard it thinks, and the provider. Each row says what is set now, and each choice counts at once.
import { $, h, icon } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { face } from '../../../parts/face.js';
import { pick } from '../../../parts/menu.js';
import { label } from '../../../parts/words.js';
import { app, mayLead, named, ready } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { big, known, models, nameOf, readModels } from '../../settings/fields.js';
import { addressed, choose, fail, leadNow, setting } from '../compose.js';
import { leadRoom, rooms } from '../talk.js';
import { leadName, leads } from './choosers.js';

const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
const member = (name) => named().find((m) => same(m.name, name));

// How full the context window of a member is in this conversation, in percent, when its program says so.
const fill = (room, name) => {
  const c = room.context?.[name];
  return c?.size ? Math.min(100, Math.round((100 * c.used) / c.size)) : null;
};
const HALF = 50; // from here the ring stands beside the model
const NEARLY = 80; // and from here it is said in words too

function ring(part) {
  const make = (tag, set) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(set)) el.setAttribute(k, v);
    return el;
  };
  const svg = make('svg', {
    class: `gauge ctx${part >= NEARLY ? ' near' : ''}`,
    viewBox: '0 0 16 16',
    'aria-hidden': 'true',
  });
  svg.append(
    make('circle', { cx: 8, cy: 8, r: 6 }),
    make('circle', { cx: 8, cy: 8, r: 6, pathLength: 100, 'stroke-dasharray': `${part} 100` }),
  );
  return svg;
}

/* ---------- the people, each with what it works with ---------- */

// In every new conversation. Another provider has other accounts and other sub-agents, so these begin anew.
const asMember = (m, leads) => ({
  key: m.name,
  title: label(m.name),
  face: () => face(m.name),
  leads,
  now: m,
  scope: 'In every new conversation',
  set: async (next) => {
    await api('/api/members', {
      ...m,
      ...next,
      ...(next.harness === m.harness ? {} : { account: null, sub: null }),
      was: m.name,
    });
    await hooks.reload();
  },
});

// In this conversation. What it knows belongs to its provider, so that one stays.
const asSeat = (room, name) => ({
  key: name,
  title: name === 'lead' ? 'Team lead' : label(name),
  face: () => face(name),
  leads: name === 'lead',
  fixed: true,
  now: { harness: room.harnesses[name], model: room.models[name][0], effort: room.models[name][1] },
  full: fill(room, name),
  scope: `In this conversation${fill(room, name) == null ? '' : `. Context ${fill(room, name)}% full`}`,
  set: async ({ model, effort }) => {
    await api(`/api/rooms/${encodeURIComponent(room.id)}/model`, { seat: name, model, effort });
    await hooks.refresh();
  },
});

function everyone() {
  const members = app.me.device ? [] : named();
  if (app.id) {
    const here = new Map();
    for (const { room } of [...rooms()].sort((a, b) => a.room.lead - b.room.lead))
      for (const name of Object.keys(room.models ?? {})) here.set(name.toLowerCase(), asSeat(room, name));
    const lead = here.get('lead');
    here.delete('lead');
    return [
      ...(lead ? [lead] : []),
      ...here.values(),
      ...members.filter((m) => !here.has(m.name.toLowerCase())).map((m) => asMember(m)),
    ];
  }
  const chosen = leadNow();
  const usual = app.me.leads?.[setting().project?.name ?? ''] ?? {};
  const name = typeof chosen === 'string' ? chosen : chosen ? null : usual.member;
  const leader = name && member(name);
  if (leader && !app.me.device)
    return [asMember(leader, true), ...members.filter((m) => m !== leader).map((m) => asMember(m))];
  const now = chosen && typeof chosen === 'object' ? chosen : name ? (leader ?? { harness: name }) : usual;
  return [
    {
      key: 'lead',
      title: 'Team lead',
      face: () => face('lead'),
      leads: true,
      now,
      scope: 'In the conversation you begin',
      set: async (next) => choose({ lead: Object.fromEntries(Object.entries(next).filter(([, v]) => v)) }),
    },
    ...members.map((m) => asMember(m)),
  ];
}

// Of these, the one whose context is the fullest, from half on.
const fullest = (some) => some.filter((p) => p.full >= HALF).sort((a, b) => b.full - a.full)[0];

// Those who get what is written now.
function getting(all) {
  const { to, team, question } = addressed();
  const names = question ? [question.sender] : team ? team.members.map((m) => m.name) : to.filter((n) => n !== 'crew');
  const found = all.filter((p) => names.some((n) => same(n, p.key)));
  if (found.length) return found;
  return names.length
    ? []
    : all
        .filter((p) => p.leads)
        .slice(0, 1)
        .concat(app.id && !leadRoom()?.room.lead ? all.filter((p) => p.fixed) : [])
        .slice(0, app.id && !leadRoom()?.room.lead ? 9 : 1);
}

/* ---------- the button ---------- */

const bare = (model) => !model || model === 'default';
const modelOf = ({ harness, model }) => (bare(model) ? 'Default model' : nameOf(harness, model));
const small = (now) => [brand(now.harness, 'in'), modelOf(now), now.effort ? ` ${big(now.effort)}` : ''];
const inFull = (p) =>
  `${p.title}: ${label(p.now.harness)}, ${bare(p.now.model) ? 'its default model' : nameOf(p.now.harness, p.now.model)}${p.now.effort ? `, ${big(p.now.effort).toLowerCase()} effort` : ''}${p.full >= HALF ? `, context ${p.full}% full` : ''}`;
const everybody = () => everyone().filter((p) => p.now.harness);

export function drawModel() {
  const el = $('model');
  const all = app.me && ready().length ? everybody() : [];
  el.hidden = !all.length;
  if (el.hidden) return;
  readModels();
  const some = getting(all);
  const [one] = some.length ? some : all;
  const words =
    some.length === 1
      ? bare(one.now.model)
        ? label(one.now.harness)
        : nameOf(one.now.harness, one.now.model)
      : 'Models';
  const full = (some.length ? some : all).map(inFull).join('. ');
  const held = fullest(some);
  const key = `${words}|${full}`;
  if (el.dataset.key !== key) {
    el.dataset.key = key;
    const marks = [...new Set((some.length ? some : all).map((p) => p.now.harness))];
    el.replaceChildren(
      h(
        'span',
        {},
        held ? ring(held.full) : '',
        marks.map((n) => brand(n, 'in')),
        h('span', { class: 'cut' }, words),
        some.length === 1
          ? h(
              'span',
              { class: 'effort' },
              [bare(one.now.model) && 'Default model', one.now.effort && big(one.now.effort)]
                .filter(Boolean)
                .join(', '),
            )
          : '',
        held?.full >= NEARLY ? h('span', { class: 'nearly' }, `${held.full}% full`) : '',
      ),
      icon('chevron', 's'),
    );
    el.setAttribute('aria-label', `Models. ${full}`);
    el.title = full;
  }
  if (el.menu?.isConnected && el.dataset.drawn !== menuKey()) el.menu.again();
}

/* ---------- the menu ---------- */

const FIRST = 5; // so many models stand in the menu itself
let shown = null; // about whom it is

const menuKey = () =>
  JSON.stringify([
    shown,
    everybody().map((p) => [p.key, p.now.harness, p.now.model, p.now.effort, p.full]),
    [...known.keys()],
  ]);

async function set(person, next) {
  fail('');
  try {
    await person.set(next);
  } catch (error) {
    fail(error.message);
  }
  hooks.redraw();
}

// The efforts of a model. For the default one, whose name the program keeps to itself, those that all its models have.
const levels = (offered, model) =>
  bare(model) && !offered.some((m) => m.id === 'default')
    ? offered.map((m) => m.efforts ?? []).reduce((a, b) => a.filter((e) => b.includes(e)), offered[0]?.efforts ?? [])
    : (offered.find((m) => m.id === (model || 'default'))?.efforts ?? []);

function items() {
  $('model').dataset.drawn = menuKey();
  const all = everybody();
  const person = all.find((p) => p.key === shown) ?? all[0];
  if (!person) return [];
  const { harness, model, effort } = person.now;
  const offered = known.get(harness);
  const who = {
    title: person.title,
    about: person.scope,
    face: person.face(),
    stay: true,
    more: () =>
      all.map((p) => ({
        title: p.title,
        about: small(p.now),
        face: p.face(),
        checked: p === person,
        stay: true,
        act: () => {
          shown = p.key;
        },
      })),
  };
  if (!offered) {
    models(harness).then(() => $('model').menu?.again());
    return [
      who,
      !app.id && person.leads ? { title: 'Who leads', value: leadName(), more: leads } : null,
      { line: true },
      { text: 'Reading its models…' },
    ];
  }
  const own = offered.some((m) => m.id === 'default');
  const every = [...(own ? [] : [{ id: '', name: 'Default model' }]), ...offered];
  const now = every.find((m) => m.id === (model || (own ? 'default' : '')));
  const row = (m) => ({
    title: m.name ?? m.id,
    checked: m === now,
    act: () =>
      set(person, { harness, model: m.id || null, effort: levels(offered, m.id).includes(effort) ? effort : null }),
  });
  const first = every.slice(0, every.length > FIRST + 1 ? FIRST : every.length);
  if (now && !first.includes(now)) first.splice(-1, 1, now);
  const rest = every.filter((m) => !first.includes(m));
  const efforts = levels(offered, model);
  const away = ['claude', 'codex', 'antigravity'].filter((n) => !ready().includes(n));
  // What helps, where the ring shows.
  const helps = person.full >= HALF ? { text: 'A new conversation starts with an empty context.' } : null;
  // In a new conversation also who the lead is: here is its one place while the model's button is in sight.
  const lead = !app.id && person.leads ? { title: 'Who leads', value: leadName(), more: leads } : null;
  return [
    who,
    helps,
    lead,
    { line: true },
    ...first.map(row),
    rest.length
      ? { title: 'More models', more: () => [rest.length > 8 ? { find: 'Search models' } : null, ...rest.map(row)] }
      : null,
    efforts.length || !person.fixed ? { line: true } : null,
    efforts.length
      ? {
          title: 'Effort',
          value: effort ? big(effort) : 'Default',
          more: () => [
            { text: 'With more effort an answer is more thorough. It takes longer and uses more of your limit.' },
            ...['', ...efforts].map((e) => ({
              title: e ? big(e) : 'Default',
              checked: (effort ?? '') === e,
              act: () => set(person, { harness, model: model || null, effort: e || null }),
            })),
          ],
        }
      : null,
    person.fixed
      ? null
      : {
          title: 'Provider',
          value: [brand(harness, 'in'), label(harness)],
          more: () => [
            ...ready()
              .filter((n) => !person.leads || mayLead(n))
              .map((n) => ({
                title: label(n),
                face: brand(n),
                checked: n === harness,
                stay: true,
                act: () => (n === harness ? null : set(person, { harness: n, model: null, effort: null })),
              })),
            ...(app.me.device
              ? []
              : [
                  ...away.map((n) => ({
                    title: label(n),
                    pill: 'Set up',
                    face: brand(n),
                    act: () => {
                      location.hash = 'settings=programs';
                    },
                  })),
                  {
                    title: 'Add an agent…',
                    icon: 'plus',
                    foot: true,
                    act: () => {
                      location.hash = 'settings=programs';
                    },
                  },
                ]),
          ],
        },
  ];
}

export function pickModel(button) {
  const all = everybody();
  const some = getting(all);
  shown = (fullest(some) ?? some[0] ?? all[0])?.key;
  pick(button, 'Models of the team', items);
}
