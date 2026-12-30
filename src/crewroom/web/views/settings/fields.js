// The choice of a coding agent with its model and effort, as fields of a form.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { app, ready } from '../../app/state.js';
import { api } from '../../app/server.js';

const known = new Map();     // what an agent offers, kept while the page is open

export async function models(harness) {
  if (!known.has(harness)) {
    const found = (await api(`/api/models?harness=${encodeURIComponent(harness)}`).catch(() => ({})))[harness]?.models;
    if (!found) return [];
    known.set(harness, found.map((m) => (typeof m === 'string' ? { id: m } : m)));
  }
  return known.get(harness);
}

// Returns { all, harness, model, effort }: `all` are the labelled fields in order.
export function engine(now = {}, { onAgent = () => {} } = {}) {
  const names = Object.keys(app.me.harnesses);
  const harness = h('select', { name: 'harness' }, names.map((n) => h('option', { value: n }, label(n), app.me.harnesses[n].ok ? '' : ' (not ready)')));
  harness.value = now.harness ?? ready()[0] ?? names[0];
  const model = h('select', { name: 'model' });
  const effort = h('select', { name: 'effort' });
  const about = h('small', {});
  const effortField = h('label', { class: 'f' }, 'Effort: how long it thinks', effort);
  let offered = [];
  const efforts = () => {
    const chosen = offered.find((m) => m.id === model.value);
    const levels = chosen?.efforts ?? [];
    effort.replaceChildren(h('option', { value: '' }, 'The usual'), ...levels.map((e) => h('option', { value: e }, e[0].toUpperCase() + e.slice(1))));
    effort.value = levels.includes(now.effort) ? now.effort : '';
    effortField.hidden = !levels.length;
    about.textContent = chosen?.description ?? '';
  };
  const fill = async () => {
    const agent = harness.value;
    const keep = agent === now.harness && now.model ? now.model : '';
    const draw = () => {
      model.replaceChildren(h('option', { value: '' }, 'The usual one'), ...offered.map((m) => h('option', { value: m.id }, m.name && m.name !== m.id ? `${m.name} (${m.id})` : m.id)),
        keep && !offered.some((m) => m.id === keep) ? h('option', { value: keep }, keep) : '');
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
  harness.addEventListener('change', () => { onAgent(harness.value); fill(); });
  model.addEventListener('change', efforts);
  fill();
  const modelField = h('label', { class: 'f' }, 'Model', model, about);
  return { harness, model, effort, modelField, effortField, all: [h('label', { class: 'f' }, 'Works with', harness), modelField, effortField] };
}

const chosenFrom = (name, options, value) => { const el = h('select', { name }, options.map(([v, words]) => h('option', { value: v }, words))); el.value = options.some(([v]) => String(v) === String(value)) ? value : options[0][0]; return el; };

// The sub-agents a member may start. `draw(harness)` fits the fields to another agent; `value()` is what the server wants.
export function helpers(now) {
  const on = h('input', { type: 'checkbox' });
  on.checked = Boolean(now);
  const depth = chosenFrom('', [[1, 'No'], [2, 'Yes, one level more'], [3, 'Yes, two levels more']], now?.depth ?? 2);
  const many = chosenFrom('', [1, 2, 3, 4, 5, 6, 7, 8].map((n) => [n, `${n} at once`]), now?.at_once ?? 3);
  const model = h('select', {});
  const effort = h('select', {});
  const effortField = h('label', { class: 'f' }, 'Their effort', effort);
  const more = h('div', { class: 'stack' }, h('label', { class: 'f' }, 'Their model', model), effortField,
    h('div', { class: 'pair' }, h('label', { class: 'f' }, 'How many', many), h('label', { class: 'f' }, 'May they start their own?', depth)));
  const note = h('small', {});
  const box = h('fieldset', {}, h('legend', {}, 'Sub-agents'), h('label', { class: 'check' }, on, 'May start sub-agents for separate parts of a task'), more, note);
  let agent = '';
  let offered = [];
  const show = () => {
    const about = app.me.harnesses[agent]?.subs ?? {};
    on.disabled = !about.ok;
    more.hidden = !about.ok || !on.checked;
    note.textContent = about.ok ? [on.checked && 'They look and report, and use the same limits as the member. You see each of them at work.', on.checked && about.note].filter(Boolean).join(' ') : about.note ?? '';
    const levels = offered.find((m) => m.id === model.value)?.efforts ?? [];
    effortField.hidden = !levels.length;
    const keep = effort.value || now?.effort || '';
    effort.replaceChildren(h('option', { value: '' }, 'The usual'), ...levels.map((e) => h('option', { value: e }, e[0].toUpperCase() + e.slice(1))));
    effort.value = levels.includes(keep) ? keep : '';
  };
  const draw = async (harness) => {
    const first = !agent;
    agent = harness;
    const fill = (keep) => {
      model.replaceChildren(h('option', { value: 'same' }, 'The same as the member'), h('option', { value: 'any' }, 'The member chooses for each'), ...offered.map((m) => h('option', { value: m.id }, m.name && m.name !== m.id ? `${m.name} (${m.id})` : m.id)),
        !['same', 'any'].includes(keep) && !offered.some((m) => m.id === keep) ? h('option', { value: keep }, keep) : '');
      model.value = keep;
      show();
    };
    offered = known.get(harness) ?? [];
    fill((first && now?.model) || 'same');
    const found = await models(harness);
    if (agent !== harness || found === offered) return;
    offered = found;
    fill(model.value);
  };
  on.addEventListener('change', show);
  model.addEventListener('change', show);
  return { box, draw, value: () => (on.checked && !on.disabled ? { depth: Number(depth.value), at_once: Number(many.value), model: model.value, ...(effort.value && !effortField.hidden ? { effort: effort.value } : {}) } : null) };
}

// The skills on this computer, to be given to a member. Chosen ones stand first.
export function skills(now = []) {
  const chosen = new Set(now);
  const list = h('div', { class: 'picks' }, h('p', { class: 'quiet small' }, 'Looking for skills…'));
  const count = h('span', { class: 'quiet small' });
  const find = h('input', { type: 'search', placeholder: 'Find a skill', 'aria-label': 'Find a skill', autocomplete: 'off' });
  const tell = () => { count.textContent = chosen.size ? ` · ${chosen.size} chosen` : ' · none chosen'; };
  const box = h('details', { class: 'skills' }, h('summary', {}, 'Skills', count), find, list);
  let all = null;
  const draw = () => {
    const words = find.value.trim().toLowerCase();
    const rows = all.filter((s) => `${s.name} ${s.description}`.toLowerCase().includes(words)).sort((a, b) => chosen.has(b.name) - chosen.has(a.name));
    list.replaceChildren(...rows.slice(0, 80).map((s) => {
      const tick = h('input', { type: 'checkbox', onchange: () => { chosen[tick.checked ? 'add' : 'delete'](s.name); tell(); } });
      tick.checked = chosen.has(s.name);
      return h('label', { class: 'check' }, tick, h('span', {}, h('strong', {}, s.name), h('small', {}, s.description || 'No description'), h('small', {}, `From ${s.from}`)));
    }), ...(rows.length ? [] : [h('p', { class: 'quiet small' }, all.length ? 'No skill fits.' : 'No skills were found. A skill is a folder with a SKILL.md, such as ~/.claude/skills/review.')]), rows.length > 80 ? h('p', { class: 'quiet small' }, `${rows.length - 80} more. Write a word to find them.`) : '');
  };
  box.addEventListener('toggle', async () => {
    if (!box.open || all) return;
    try { all = await api('/api/skills'); draw(); } catch (error) { list.replaceChildren(h('p', { class: 'error' }, error.message)); }
  });
  find.addEventListener('input', () => all && draw());
  tell();
  return { box, value: () => [...chosen] };
}

// The web and the tool servers that a member may use.
export function extras(now) {
  const web = h('input', { type: 'checkbox' });
  web.checked = Boolean(now?.web);
  const ticks = (app.me.tools ?? []).map((t) => { const tick = h('input', { type: 'checkbox', value: t.name }); tick.checked = Boolean(now?.tools?.includes(t.name)); return [t, tick]; });
  const servers = h('div', { class: 'stack' }, ticks.map(([t, tick]) => h('label', { class: 'check' }, tick, h('span', {}, t.name, t.about ? h('small', {}, ` · ${t.about}`) : ''))));
  const note = h('small', {});
  const box = h('fieldset', {}, h('legend', {}, 'What they may use'), h('label', { class: 'check' }, web, h('span', {}, 'The web', h('small', {}, ' · in every conversation on this page'))), servers, note);
  const draw = (harness) => {
    const able = app.me.harnesses[harness]?.tools;
    servers.hidden = !able;
    note.textContent = !able ? `${label(harness)} cannot use your tool servers here.` : ticks.length ? '' : 'Your own tools, such as an issue tracker, are added under Settings, Tools.';
  };
  return { box, draw, value: () => ({ web: web.checked, tools: servers.hidden ? [] : ticks.filter(([, tick]) => tick.checked).map(([t]) => t.name) }) };
}
