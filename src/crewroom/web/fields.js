// The choice of a coding agent with its model and effort, as fields of a form.
import { h } from './text.js';
import { api, app, label, ready } from './ui.js';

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
  const effortField = h('label', { class: 'field' }, 'Effort: how long it thinks', effort);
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
  const modelField = h('label', { class: 'field' }, 'Model', model, about);
  return { harness, model, effort, modelField, effortField, all: [h('label', { class: 'field' }, 'Works with', harness), modelField, effortField] };
}
