// The place at the right for everything a conversation made: one panel with tabs. It never opens by itself. On a phone it is
// a view of its own. What it shows is in the address, so "back", a reload and a link lead to the same.
//
// showPanel({ id, title, tab, draw(box), update(box), body, under, up, focus })
//   body    panels of the same name share what is drawn: only `update` runs when one follows the other
//   under   it is opened from inside the panel: "back" leads out of it. `up` is where to, when there is no step to go back
//   focus   what gets the focus, as a selector
import { $, h } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { slide } from '../../parts/move.js';
import { store } from '../../app/store.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { here, leavePanel, panelOf, toPanel } from '../../app/address.js';
import { strip } from './strip.js';
import './width.js';

// On a phone the panel is the whole view, so it is the main part of the page and its name the first heading.
const small = matchMedia('(max-width: 860px)');
const title = () => (small.matches ? 'h1' : 'h2');
let before = null; // what had the focus when the panel opened
let drawn = null; // the panel that is in it now
let trail = []; // the panels that lead to this one, for a "back" without a step of the browser
let following = false; // the address opens it, not a press

// Where the focus goes in a panel that just opened: the close button where it is in view, else the chosen tab.
const way = () =>
  $('panel-close').getClientRects().length
    ? $('panel-close')
    : ($('panel').querySelector('[role="tab"][aria-selected="true"]') ?? $('panel-close'));

const offered = () => hooks.panelTabs.filter((t) => t.offered?.() ?? true);
const kept = () => store.read('panel-tabs', Array.isArray, []);
const open = (id) =>
  offered()
    .find((t) => t.id === id)
    ?.open();

// The tabs that are open: the overview, then the others in the order they were opened.
const openTabs = () => [
  offered()[0],
  ...kept()
    .map((id) => offered().find((t) => t.id === id && !t.fixed))
    .filter(Boolean),
];

function closeTab(id) {
  const all = openTabs();
  const at = all.findIndex((t) => t.id === id);
  store.write(
    'panel-tabs',
    kept().filter((x) => x !== id),
  );
  if (app.panel.tab === id) all[at - 1].open();
  else drawFrame();
  $('panel-tabs').querySelector('[aria-selected="true"]')?.focus();
}

function drawFrame() {
  const { panel } = app;
  const wide = store.get('panel-wide') === 'yes';
  const is = $('app').classList;
  if (is.contains('open') !== !!panel || is.contains('wider') !== (!!panel && wide))
    slide(
      () => {
        is.toggle('open', !!panel);
        is.toggle('wider', !!panel && wide);
      },
      () => {
        if (!app.panel) $('panel-body').replaceChildren();
      },
    );
  $('panel-wider').setAttribute('aria-pressed', String(wide));
  $('panel-open').setAttribute('aria-expanded', String(!!panel));
  $('panel-open').title = panel ? 'Close the panel' : 'Show what this conversation made';
  $('panel-open').setAttribute('aria-label', $('panel-open').title);
  if (!panel) return;
  $('panel').setAttribute('role', small.matches ? 'main' : 'complementary');
  $('panel').setAttribute('aria-label', panel.title);
  $('panel-body').setAttribute('role', 'tabpanel');
  $('panel-body').setAttribute('aria-label', panel.title);
  if (panel.tab !== 'overview' && !kept().includes(panel.tab)) store.write('panel-tabs', [...kept(), panel.tab]);
  const all = openTabs();
  const more = offered()
    .filter((t) => !all.includes(t))
    .map((t) => ({ ...t, value: t.value?.() || undefined }));
  const sign = JSON.stringify([panel.tab, all.map((t) => t.id), more.map((t) => [t.id, t.value])]);
  if ($('panel-tabs').dataset.sign === sign) return;
  $('panel-tabs').dataset.sign = sign;
  const held = $('panel-tabs').contains(document.activeElement);
  $('panel-tabs').replaceChildren(
    strip({ all, more, chosen: panel.tab, controls: 'panel-body', onpick: open, onclose: closeTab }),
  );
  if (held) $('panel-tabs').querySelector('[aria-selected="true"]')?.focus({ preventScroll: true });
  $('panel-tabs').querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

// Fills the panel once; `update`, if there is one, runs again after each change.
export function drawPanel() {
  const { panel } = app;
  drawFrame();
  if (!panel) {
    drawn = null;
    return;
  }
  const box = $('panel-body').lastElementChild;
  if (drawn === panel || (drawn?.body && drawn.body === panel.body)) {
    drawn = panel;
    panel.update?.(box);
    return;
  }
  drawn = panel;
  const fresh = h('div', { class: 'panel-view' });
  $('panel-body').replaceChildren(
    ...(panel.under
      ? [
          h(
            'div',
            { class: 'panel-head' },
            iconButton('back', 'Back', back, { class: 'low panel-back' }),
            h(title(), { class: 'cut', dir: 'auto' }, panel.title),
          ),
        ]
      : [h(title(), { class: 'sr' }, panel.title)]),
    fresh,
  );
  $('panel-body').scrollTop = 0;
  panel.draw(fresh);
}

let due = 0;
export function drawPanelLive() {
  if (!app.panel?.update || due) return;
  due = requestAnimationFrame(() => {
    due = 0;
    drawPanel();
  });
}

function show(panel) {
  const was = app.panel;
  if (!was) before = document.activeElement === document.body ? null : document.activeElement;
  if (!following && panel.id !== was?.id) {
    if (was && (panel.under || panel.inner)) trail.push(was.id);
    else trail = [];
  }
  const inside = $('panel').contains(document.activeElement);
  app.panel = panel;
  if (panel.id !== was?.id) toPanel(panel.id, !!was && !panel.under && !panel.inner);
  drawPanel();
  const find = (selector) => $('panel').querySelector(selector);
  if (following) {
    // Gone back: the focus is on what led away from here.
    if (was && (inside || document.activeElement === document.body))
      (find(`[data-open="${CSS.escape(was.id)}"]`) ?? way()).focus();
  } else if (panel.focus && find(panel.focus)) find(`${panel.focus}:enabled`)?.focus();
  else if (!was) way().focus({ preventScroll: true });
  else if (panel.under || panel.inner) find('.panel-back')?.focus({ preventScroll: true });
  if ((was || !following) && document.activeElement === document.body)
    (find('.panel-back') ?? way()).focus({ preventScroll: true });
}

function back() {
  if (history.state?.deep > 1) {
    history.back();
    return;
  }
  const from = trail.pop();
  if (from) {
    openAt(from);
    return;
  }
  if (app.panel.up) app.panel.up();
  else open(app.panel.tab);
}

// Opens what an address names. The focus goes to what led away from it.
function openAt(id) {
  following = true;
  try {
    const [kind, ...parts] = panelOf(id);
    hooks.panels[kind]?.(...parts);
  } catch {
    /* a damaged address */
  }
  following = false;
}

// The address decides: it names a panel that is not open, or none while one is.
export function followPanel() {
  const { panel: id } = here();
  if (!id) {
    if (app.panel) shut();
    return;
  }
  if (app.panel?.id === id || !app.talk) return;
  if (trail.at(-1) === id) trail.pop();
  openAt(id);
  if (app.panel?.id !== id) leavePanel(); // nothing opens for it
}

function shut() {
  app.panel = null;
  trail = [];
  drawPanel();
  const to =
    before?.isConnected && before.getClientRects().length ? before : app.view === 'talk' ? $('text') : $('title');
  before = null;
  to.focus({ preventScroll: true });
}

function closePanel() {
  if (!app.panel) return;
  leavePanel();
  if (!here().panel && app.panel) shut(); // else it closes when the address has changed
}

Object.assign(hooks, { showPanel: show, closePanel, panelBack: back });

$('panel-close').addEventListener('click', closePanel);
$('panel-wider').addEventListener('click', () => {
  store.set('panel-wide', store.get('panel-wide') === 'yes' ? null : 'yes');
  drawPanel();
});
// It opens with the overview.
$('panel-open').addEventListener('click', () => {
  if (app.panel) closePanel();
  else open('overview');
});
document.addEventListener('keydown', (e) => {
  if (
    e.key !== 'Escape' ||
    e.defaultPrevented ||
    !$('panel').contains(document.activeElement) ||
    document.querySelector('dialog[open], :popover-open')
  )
    return;
  const full = $('panel').querySelector('.full-toggle:not([hidden])');
  if (full) full.click();
  else closePanel();
});
// What fits beside a list depends on the width.
new ResizeObserver(() => drawPanelLive()).observe($('panel'));
