// The settings: a list of sections. Each module adds its own with addSection.
import { h } from '../../parts/text.js';
import { $, app, store } from '../../parts/ui.js';

const sections = [];
let shown = null;

// { id, title, order, live, draw(box) }. draw fills an empty box. With `live` it is drawn again when the state of
// Crewroom changes; a section with half-filled fields leaves that out and redraws itself with redraw().
export function addSection(section) {
  sections.push(section);
  sections.sort((a, b) => a.order - b.order);
}

export function redraw() { shown = null; drawSettings(); }

export function drawSettings() {
  const view = $('settings');
  view.hidden = app.view !== 'settings';
  $('scroll').hidden = $('dock').hidden = ['settings', 'project'].includes(app.view);
  if (view.hidden) { shown = null; return; }
  if (!app.me) return;
  const section = sections.find((s) => s.id === app.page) ?? sections[0];
  $('settings-nav').replaceChildren(...sections.map((s) => h('li', {}, h('a', { href: `#settings=${s.id}`, 'aria-current': s === section ? 'page' : null }, s.title))));
  if (shown === section.id && !section.live) return;
  const spot = $('settings-body').contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : null;
  const at = shown === section.id ? view.scrollTop : 0;
  shown = section.id;
  const box = h('div', { class: 'section' });
  section.draw(box);
  $('settings-body').replaceChildren(box);
  view.scrollTop = at;
  if (spot) box.querySelector(`[aria-label="${CSS.escape(spot)}"]`)?.focus();
}

addSection({ id: 'page', title: 'Appearance', order: 90, live: false, draw(box) {
  const root = document.documentElement;
  const theme = h('select', { onchange: (e) => { store.set('theme', e.target.value); if (e.target.value) root.dataset.theme = e.target.value; else delete root.dataset.theme; } },
    h('option', { value: '' }, 'Like the system'), h('option', { value: 'light' }, 'Light'), h('option', { value: 'dark' }, 'Dark'));
  theme.value = store.get('theme') ?? '';
  box.append(h('h2', {}, 'Appearance'), h('label', { class: 'field pick' }, 'Colours', theme));
} });
