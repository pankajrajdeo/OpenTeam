// The choice of a coding agent with its model and effort, as fields of a form.
import { brand } from '../../parts/brand.js';
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { field, search } from '../../parts/field.js';
import { app, ready } from '../../app/state.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { usage } from './limits.js';

export const known = new Map(); // what an agent offers, kept while the page is open

export async function models(harness) {
  if (!known.has(harness)) {
    const found = (await api(`/api/models?harness=${encodeURIComponent(harness)}`).catch(() => ({})))[harness]?.models;
    if (!found) return [];
    known.set(
      harness,
      found.map((m) => (typeof m === 'string' ? { id: m } : m)),
    );
  }
  return known.get(harness);
}

export const big = (effort) => ({ xhigh: 'Extra high' })[effort] ?? effort[0].toUpperCase() + effort.slice(1);
export const nameOf = (harness, id) => known.get(harness)?.find((m) => m.id === id)?.name ?? id;
export const engineWords = ({ harness, model, effort }) =>
  [
    label(harness),
    model ? nameOf(harness, model) : 'its default model',
    effort && `${big(effort).toLowerCase()} effort`,
  ]
    .filter(Boolean)
    .join(', ');
// The names of the models, for rows and for the message box; drawn again when they are there.
let reading;
export function readModels() {
  reading ??= Promise.all(
    ready()
      .filter((n) => !known.has(n))
      .map(models),
  )
    .then((all) => {
      if (all.length) hooks.redraw();
    })
    .finally(() => {
      reading = null;
    });
}
const inWords = (m) => (m.name && m.name !== m.id ? `${m.name} (${m.id})` : m.id);
const options = (list) => list.map(([v, words]) => h('option', { value: v }, words));

// Returns { all, harness, model, effort }: `all` are the labelled fields in order.
export function engine(now = {}, { onAgent = () => {}, words = 'Works with' } = {}) {
  const names = Object.keys(app.me.harnesses);
  const harness = h(
    'select',
    { name: 'harness' },
    names.map((n) => h('option', { value: n }, label(n), app.me.harnesses[n].ok ? '' : ' (not ready)')),
  );
  harness.value = now.harness ?? ready()[0] ?? names[0];
  const model = h('select', { name: 'model' });
  const effort = h('select', { name: 'effort' });
  const effortField = field('Reasoning effort', effort);
  // A company cloud has model ids of its own: those of the account are offered, and any other can be written.
  const typed = h('input', {
    name: 'model',
    list: 'pinned-models',
    autocomplete: 'off',
    spellcheck: 'false',
    value: now.model ?? '',
    disabled: true,
  });
  const pinned = h('datalist', { id: 'pinned-models' });
  const typedField = field('Model id (optional)', typed, 'Leave it empty for the usual one.');
  typedField.append(pinned);
  typedField.hidden = true;
  let offered = [];
  const efforts = () => {
    const levels = offered.find((m) => m.id === model.value)?.efforts ?? [];
    effort.replaceChildren(...options([['', 'The usual'], ...levels.map((e) => [e, big(e)])]));
    effort.value = levels.includes(now.effort) ? now.effort : '';
    effortField.hidden = !levels.length;
    about.textContent = offered.find((m) => m.id === model.value)?.description ?? '';
    about.hidden = !about.textContent;
  };
  const fill = async () => {
    const agent = harness.value;
    const keep = agent === now.harness && now.model ? now.model : '';
    const draw = () => {
      model.replaceChildren(
        ...options([
          ['', 'The usual one'],
          ...offered.map((m) => [m.id, inWords(m)]),
          ...(keep && !offered.some((m) => m.id === keep) ? [[keep, keep]] : []),
        ]),
      );
      model.value = keep;
      efforts();
    };
    offered = known.get(agent) ?? [];
    draw();
    const found = await models(agent);
    if (harness.value !== agent || found === offered) return;
    offered = found;
    draw();
  };
  const modelField = field('Model', model, ' ');
  const about = modelField.querySelector('small');
  harness.addEventListener('change', () => {
    forLogin(null);
    onAgent(harness.value);
    fill();
  });
  model.addEventListener('change', efforts);
  fill();
  function forLogin(login) {
    const cloud = ['bedrock', 'vertex'].includes(login?.kind);
    model.disabled = modelField.hidden = cloud;
    typed.disabled = typedField.hidden = !cloud;
    pinned.replaceChildren(
      ...Object.entries(login?.models ?? {}).map(([family, id]) => h('option', { value: id }, family)),
    );
  }
  // the mark of the chosen program stands inside its field
  const program = field(words, harness);
  const marked = h('span', { class: 'with-i' });
  const showMark = () => {
    marked.querySelector('.official')?.remove();
    marked.prepend(brand(harness.value, 'in'));
  };
  harness.replaceWith(marked);
  marked.append(harness);
  harness.addEventListener('change', showMark);
  showMark();
  return {
    harness,
    model,
    effort,
    modelField,
    effortField,
    forLogin,
    all: [program, modelField, typedField, effortField],
  };
}

// The choice of an account, shown when the program has more than one. onPick gets what is known about the chosen one:
// { kind, models, note }, or null for the choice of the team and the usual login.
export function accountField(harness, value, onPick = () => {}) {
  const select = h('select', { name: 'account' }, h('option', { value: value ?? '' }, value ?? ''));
  const wrap = field('Account', select, ' ');
  const note = wrap.querySelector('small');
  wrap.hidden = true;
  api(`/api/models?harness=${encodeURIComponent(harness)}`)
    .then((found) => {
      const choices = found[harness]?.logins ?? {};
      const used = usage.data?.harnesses.find((a) => a.name === harness)?.default ?? null;
      const all = Object.keys(choices);
      select.replaceChildren(
        ...options([
          ['', used ? `The one your team uses (${used})` : 'The one your team uses'],
          ['main', 'Usual login'],
          ...all.map((n) => [n, n]),
        ]),
      );
      select.value = all.includes(value) || value === 'main' ? value : '';
      const pick = () => {
        const chosen = choices[select.value || used] ?? null;
        note.textContent = chosen?.note ?? '';
        note.hidden = !note.textContent;
        onPick(chosen);
      };
      select.addEventListener('change', pick);
      wrap.hidden = !all.length;
      pick();
    })
    .catch(() => select.remove());
  return wrap;
}

const chosenFrom = (list, value) => {
  const el = h('select', {}, options(list));
  el.value = list.some(([v]) => String(v) === String(value)) ? value : list[0][0];
  return el;
};
const tick = (on, words, about = '', more = {}) => {
  const box = h('input', { type: 'checkbox', ...more });
  box.checked = Boolean(on);
  return [box, h('label', { class: 'pick' }, box, h('span', {}, words), about ? h('small', {}, about) : '')];
};

// The sub-agents a member may start. `draw(harness)` fits the fields to another agent; `value()` is what the server wants.
export function helpers(now) {
  const [on, first] = tick(
    now,
    'Sub-agents',
    'It may start others for separate parts of a task. They use the same account.',
  );
  const depth = chosenFrom(
    [
      [1, 'No'],
      [2, 'One level more'],
      [3, 'Two levels more'],
    ],
    now?.depth ?? 2,
  );
  const many = chosenFrom(
    [1, 2, 3, 4, 5, 6, 7, 8].map((n) => [n, `${n} at once`]),
    now?.at_once ?? 3,
  );
  const model = h('select', {});
  const effort = h('select', {});
  const effortField = field('Their effort', effort);
  const more = h(
    'div',
    { class: 'two-up inset' },
    field('Their model', model),
    effortField,
    field('How many', many),
    field('May they start their own?', depth),
  );
  const box = h('div', {}, first, more);
  const about = first.querySelector('small');
  const usual = about.textContent;
  let agent = '';
  let offered = [];
  const show = () => {
    const can = app.me.harnesses[agent]?.subs ?? {};
    on.disabled = !can.ok;
    more.hidden = !can.ok || !on.checked;
    about.textContent = can.ok ? [usual, on.checked && can.note].filter(Boolean).join(' ') : (can.note ?? '');
    const levels = offered.find((m) => m.id === model.value)?.efforts ?? [];
    effortField.hidden = !levels.length;
    const keep = effort.value || now?.effort || '';
    effort.replaceChildren(...options([['', 'The usual'], ...levels.map((e) => [e, big(e)])]));
    effort.value = levels.includes(keep) ? keep : '';
  };
  const draw = async (harness) => {
    const begins = !agent;
    agent = harness;
    const fill = (keep) => {
      const all = [
        ['same', 'The same as the member'],
        ['any', 'The member chooses'],
        ...offered.map((m) => [m.id, inWords(m)]),
      ];
      model.replaceChildren(...options(all.some(([v]) => v === keep) ? all : [...all, [keep, keep]]));
      model.value = keep;
      show();
    };
    offered = known.get(harness) ?? [];
    fill((begins && now?.model) || 'same');
    const found = await models(harness);
    if (agent !== harness || found === offered) return;
    offered = found;
    fill(model.value);
  };
  on.addEventListener('change', show);
  model.addEventListener('change', show);
  return {
    box,
    draw,
    value: () =>
      on.checked && !on.disabled
        ? {
            depth: Number(depth.value),
            at_once: Number(many.value),
            model: model.value,
            ...(effort.value && !effortField.hidden ? { effort: effort.value } : {}),
          }
        : null,
  };
}

// The skills on this computer, to be given to a member. Chosen ones stand first.
export function skills(now = []) {
  const chosen = new Set(now);
  const list = h('div', { class: 'picklist' }, h('p', { class: 'quiet small' }, 'Looking for skills…'));
  const many = h('span', { class: 'quiet' });
  const finder = search('Find a skill', 'Find a skill');
  const find = finder.querySelector('input');
  const tell = () => {
    many.textContent = chosen.size ? `, ${chosen.size} chosen` : ', none';
  };
  const box = h('details', {}, h('summary', {}, 'Skills', many), h('div', { class: 'stacked' }, finder, list));
  let all = null;
  const draw = () => {
    const words = find.value.trim().toLowerCase();
    const rows = all
      .filter((s) => `${s.name} ${s.description}`.toLowerCase().includes(words))
      .sort((a, b) => chosen.has(b.name) - chosen.has(a.name));
    finder.hidden = all.length < 8;
    list.replaceChildren(
      ...rows.slice(0, 80).map(
        (s) =>
          tick(chosen.has(s.name), s.name, s.description || 'No description', {
            onchange: (e) => {
              chosen[e.target.checked ? 'add' : 'delete'](s.name);
              tell();
            },
          })[1],
      ),
      ...(rows.length
        ? []
        : [
            h(
              'p',
              { class: 'quiet small' },
              all.length ? 'No skill fits.' : 'There is no skill yet. Add one under Tools, Skills.',
            ),
          ]),
      rows.length > 80 ? h('p', { class: 'quiet small' }, `${rows.length - 80} more. Write a word to find them.`) : '',
    );
  };
  box.addEventListener('toggle', async () => {
    if (!box.open || all) return;
    try {
      all = await api('/api/skills');
      draw();
    } catch (error) {
      list.replaceChildren(h('p', { class: 'error' }, error.message));
    }
  });
  find.addEventListener('input', () => all && draw());
  tell();
  return { box, value: () => [...chosen] };
}

// The web and the tool servers that a member may use.
export function extras(now) {
  const [web, first] = tick(now?.web, 'The web', 'Also in a conversation where you switched it off for the others.');
  const ticks = (app.me.tools ?? []).map((t) => [
    t.name,
    ...tick(now?.tools?.includes(t.name), label(t.name), t.about),
  ]);
  const servers = h(
    'div',
    {},
    ticks.map(([, , row]) => row),
  );
  const note = h('p', { class: 'quiet small', hidden: true });
  const box = h('div', {}, first, servers, note);
  const draw = (harness) => {
    servers.hidden = !app.me.harnesses[harness]?.tools;
    note.textContent = servers.hidden && ticks.length ? `${label(harness)} cannot use your tool servers.` : '';
    note.hidden = !note.textContent;
  };
  return {
    box,
    draw,
    value: () => ({
      web: web.checked,
      tools: servers.hidden ? [] : ticks.filter(([, box_]) => box_.checked).map(([name]) => name),
    }),
  };
}
