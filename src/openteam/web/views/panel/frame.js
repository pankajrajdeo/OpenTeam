// The place at the right for everything a conversation made: one panel, with tabs for what is always there. On a phone it
// is a view of its own. What it shows is in the address, so "back", a reload and a link lead to the same.
import { $, h } from '../../parts/element.js';
import { tabs } from '../../parts/tabs.js';
import { store } from '../../app/store.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { here, leavePanel, panelOf, toPanel } from '../../app/address.js';

let before = null;       // what had the focus when the panel opened
let drawn = null;        // the id of what is in it now
let following = false;   // the address opens it, not a press: then the focus stays

const small = matchMedia('(max-width: 860px)');

function drawFrame() {
  const { panel } = app;
  const all = app.talk ? hooks.panelTabs.map((t) => ({ ...t, count: t.count?.() })) : [];
  const tab = panel?.tab ?? null;
  const sign = JSON.stringify([tab, panel?.title, all]);
  const wide = store.get('panel-wide') === 'yes';
  $('app').classList.toggle('open', !!panel);
  $('app').classList.toggle('wider', !!panel && wide);
  $('panel-wider').setAttribute('aria-pressed', String(wide));
  $('panel').setAttribute('aria-label', panel?.title ?? 'Panel');
  $('panel-open').setAttribute('aria-expanded', String(!!panel));
  if ($('panel-tabs').dataset.sign === sign) return;
  $('panel-tabs').dataset.sign = sign;
  const held = $('panel-tabs').contains(document.activeElement);
  $('panel-tabs').replaceChildren(all.length ? tabs('What the panel shows', all, tab, (id) => hooks.panelTabs.find((t) => t.id === id).open(), 'panel-body') : '');
  if (held) $('panel-tabs').querySelector('[aria-selected="true"]')?.focus();
  // What no tab stands for says its name itself.
  $('panel-title').textContent = panel?.title ?? '';
  $('panel-title').hidden = !panel || !!tab;
}

// Fills the panel once; `update`, if there is one, runs again after each change.
export function drawPanel() {
  const { panel } = app;
  drawFrame();
  if (!panel) { drawn = null; $('panel-body').replaceChildren(); return; }
  if (drawn === panel.id) { panel.update?.($('panel-body').firstElementChild); return; }
  drawn = panel.id;
  const box = h('div', { class: 'panel-view' });
  $('panel-body').replaceChildren(box);
  $('panel-body').scrollTop = 0;
  panel.draw(box);
}

let due = 0;
export function drawPanelLive() {
  if (!app.panel?.update || due) return;
  due = requestAnimationFrame(() => { due = 0; drawPanel(); });
}

function show(panel) {
  const first = !app.panel;
  if (first) before = document.activeElement;
  const beside = !!panel.tab && !!app.panel?.tab;
  app.panel = panel;
  drawn = null;
  toPanel(panel.id, beside);
  drawPanel();
  if (!following && (first || small.matches)) $('panel-close').focus({ preventScroll: true });
}

// The address decides: it names a panel that is not open, or none while one is.
export function followPanel() {
  const { panel: id } = here();
  if (!id) { if (app.panel) shut(); return; }
  if (app.panel?.id === id || !app.talk) return;
  following = true;
  try { const [kind, ...parts] = panelOf(id); hooks.panels[kind]?.(...parts); } catch { /* a damaged address */ }
  following = false;
  if (app.panel?.id !== id) leavePanel();          // nothing opens for it
}

function shut() {
  app.panel = null;
  drawPanel();
  const back = before?.isConnected && before.getClientRects().length ? before : app.view === 'talk' ? $('text') : $('title');
  before = null;
  back.focus({ preventScroll: true });
}

export function closePanel() {
  if (!app.panel) return;
  leavePanel();
  if (!here().panel && app.panel) shut();      // else it closes when the address has changed
}

Object.assign(hooks, { showPanel: show, closePanel });

$('panel-close').addEventListener('click', closePanel);
$('panel-wider').addEventListener('click', () => { store.set('panel-wide', store.get('panel-wide') === 'yes' ? null : 'yes'); drawFrame(); });
$('panel-open').addEventListener('click', () => (app.panel ? closePanel() : hooks.panelTabs[0]?.open()));
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !e.defaultPrevented && $('panel').contains(document.activeElement) && !document.querySelector('dialog[open], :popover-open')) closePanel();
});
