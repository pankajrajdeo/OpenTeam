// The settings: a list of sections. Each module adds its own with addSection.
import { $, h } from '../../parts/element.js';
import { bones, failed } from '../../parts/notice.js';
import { store } from '../../app/store.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';

const sections = [];
let shown = null;

// { id, title, order, live, draw(box) }. draw fills an empty box. With `live` it is drawn again when the state of
// OpenTeam changes; a section with half-filled fields leaves that out and redraws itself with redraw().
export function addSection(section) {
  sections.push(section);
  sections.sort((a, b) => a.order - b.order);
}

const now = () => sections.find((s) => s.id === app.page) ?? sections[0];
export const sectionName = () => now().title;

export function redraw() { shown = null; drawSettings(); }

export function drawSettings() {
  const view = $('settings');
  view.hidden = app.view !== 'settings';
  $('scroll').hidden = ['settings', 'project', 'work'].includes(app.view);
  $('dock').hidden = $('scroll').hidden || (!!app.id && !app.talk && app.talkError?.status === 404);      // no box for a conversation that is not there
  if (view.hidden) { shown = null; return; }
  const section = now();
  // The links stay, so that the focus does.
  const nav = $('settings-nav');
  if (nav.children.length !== sections.length) nav.replaceChildren(...sections.map((s) => h('li', {}, h('a', { href: `#settings=${s.id}` }, s.title))));
  sections.forEach((s, i) => {
    const link = nav.children[i].firstChild;
    const on = s === section;
    if (on === link.hasAttribute('aria-current')) return;
    if (on) { link.setAttribute('aria-current', 'page'); link.scrollIntoView({ block: 'nearest', inline: 'center' }); } else link.removeAttribute('aria-current');
  });
  if (!app.me) {
    shown = null;
    $('settings-body').replaceChildren(app.stateError ? failed(app.stateError, () => hooks.reload()) : bones('Loading the settings'));
    return;
  }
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
  const theme = h('select', { onchange: (e) => { store.set('theme', e.target.value); window.theme(e.target.value); } },
    h('option', { value: '' }, 'Like the system'), h('option', { value: 'light' }, 'Light'), h('option', { value: 'dark' }, 'Dark'));
  theme.value = store.get('theme') ?? '';
  box.append(h('h2', {}, 'Appearance'), h('label', { class: 'f narrow' }, 'Colours', theme));
} });
