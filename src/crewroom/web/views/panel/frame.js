// The place at the right for everything a conversation made: one panel with tabs. It never opens by itself. On a phone it is
// a view of its own. What it shows is in the address, so "back", a reload and a link lead to the same.
//
// showPanel({ id, title, tab, draw(box), update(box), body, under, up, focus })
//   body    panels of the same name share what is drawn: only `update` runs when one follows the other
//   under   it is opened from inside the panel: "back" leads out of it. `up` is where to, when there is no step to go back
//   focus   what gets the focus, as a selector
import { $, h } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { tabs } from '../../parts/tabs.js';
import { store } from '../../app/store.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { here, leavePanel, panelOf, toPanel } from '../../app/address.js';

let before = null;       // what had the focus when the panel opened
let drawn = null;        // the panel that is in it now
let trail = [];          // the panels that lead to this one, for a "back" without a step of the browser
let following = false;   // the address opens it, not a press

const offered = () => hooks.panelTabs.filter((t) => t.offered?.() ?? true);

function drawFrame() {
  const { panel } = app;
  const wide = store.get('panel-wide') === 'yes';
  $('app').classList.toggle('open', !!panel);
  $('app').classList.toggle('wider', !!panel && wide);
  $('panel-wider').setAttribute('aria-pressed', String(wide));
  $('panel-open').setAttribute('aria-expanded', String(!!panel));
  if (!panel) return;
  $('panel').setAttribute('aria-label', panel.title);
  $('panel-body').setAttribute('role', 'tabpanel');
  $('panel-body').setAttribute('aria-label', panel.title);
  const all = offered().map(({ id, words, count }) => ({ id, words, count: count?.() }));
  const sign = JSON.stringify([panel.tab, all]);
  if ($('panel-tabs').dataset.sign === sign) return;
  $('panel-tabs').dataset.sign = sign;
  const held = $('panel-tabs').contains(document.activeElement);
  $('panel-tabs').replaceChildren(tabs('What this conversation made', all, panel.tab, (id) => { store.set('panel-tab', id); offered().find((t) => t.id === id).open(); }, 'panel-body'));
  if (held) $('panel-tabs').querySelector('[aria-selected="true"]')?.focus();
}

// Fills the panel once; `update`, if there is one, runs again after each change.
export function drawPanel() {
  const { panel } = app;
  drawFrame();
  if (!panel) { drawn = null; $('panel-body').replaceChildren(); return; }
  const box = $('panel-body').lastElementChild;
  if (drawn === panel || (drawn?.body && drawn.body === panel.body)) { drawn = panel; panel.update?.(box); return; }
  drawn = panel;
  const fresh = h('div', { class: 'panel-view' });
  $('panel-body').replaceChildren(...(panel.under ? [h('div', { class: 'panel-head' }, iconButton('back', 'Back', back, { class: 'low panel-back' }), h('h2', { class: 'cut', dir: 'auto' }, panel.title))] : [h('h2', { class: 'sr' }, panel.title)]), fresh);
  $('panel-body').scrollTop = 0;
  panel.draw(fresh);
}

let due = 0;
export function drawPanelLive() {
  if (!app.panel?.update || due) return;
  due = requestAnimationFrame(() => { due = 0; drawPanel(); });
}

function show(panel) {
  const was = app.panel;
  if (!was) before = document.activeElement === document.body ? null : document.activeElement;
  if (!following && panel.id !== was?.id) { if (was && (panel.under || panel.inner)) trail.push(was.id); else trail = []; }
  const inside = $('panel').contains(document.activeElement);
  app.panel = panel;
  if (panel.id !== was?.id) toPanel(panel.id, !!was && !panel.under && !panel.inner);
  drawPanel();
  const find = (selector) => $('panel').querySelector(selector);
  if (following) {
    // Gone back: the focus is on what led away from here.
    if (was && (inside || document.activeElement === document.body)) (find(`[data-open="${CSS.escape(was.id)}"]`) ?? $('panel-close')).focus();
  } else if (panel.focus && find(panel.focus)) find(`${panel.focus}:enabled`)?.focus();
  else if (!was) $('panel-close').focus({ preventScroll: true });
  else if (panel.under || panel.inner) find('.panel-back')?.focus({ preventScroll: true });
  if ((was || !following) && document.activeElement === document.body) (find('.panel-back') ?? $('panel-close')).focus({ preventScroll: true });
}

function back() {
  if (history.state?.deep > 1) { history.back(); return; }
  const from = trail.pop();
  if (from) { open(from); return; }
  if (app.panel.up) app.panel.up(); else offered().find((t) => t.id === app.panel.tab)?.open();
}

// Opens what an address names. The focus goes to what led away from it.
function open(id) {
  following = true;
  try { const [kind, ...parts] = panelOf(id); hooks.panels[kind]?.(...parts); } catch { /* a damaged address */ }
  following = false;
}

// The address decides: it names a panel that is not open, or none while one is.
export function followPanel() {
  const { panel: id } = here();
  if (!id) { if (app.panel) shut(); return; }
  if (app.panel?.id === id || !app.talk) return;
  if (trail.at(-1) === id) trail.pop();
  open(id);
  if (app.panel?.id !== id) leavePanel();          // nothing opens for it
}

function shut() {
  app.panel = null;
  trail = [];
  drawPanel();
  const to = before?.isConnected && before.getClientRects().length ? before : app.view === 'talk' ? $('text') : $('title');
  before = null;
  to.focus({ preventScroll: true });
}

export function closePanel() {
  if (!app.panel) return;
  leavePanel();
  if (!here().panel && app.panel) shut();      // else it closes when the address has changed
}

Object.assign(hooks, { showPanel: show, closePanel, panelBack: back });

$('panel-close').addEventListener('click', closePanel);
$('panel-wider').addEventListener('click', () => { store.set('panel-wide', store.get('panel-wide') === 'yes' ? null : 'yes'); drawPanel(); });
// The tab that was looked at last, else the first one with something in it.
$('panel-open').addEventListener('click', () => {
  if (app.panel) { closePanel(); return; }
  const all = offered();
  (all.find((t) => t.id === store.get('panel-tab')) ?? all.find((t) => (t.some ?? t.count)()) ?? all[0])?.open();
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || e.defaultPrevented || !$('panel').contains(document.activeElement) || document.querySelector('dialog[open], :popover-open')) return;
  const full = $('panel').querySelector('.full-toggle:not([hidden])');
  if (full) full.click(); else closePanel();
});
// What fits beside a list depends on the width.
new ResizeObserver(() => drawPanelLive()).observe($('panel'));
