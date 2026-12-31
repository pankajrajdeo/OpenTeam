// The floating terminal: along the bottom of every view, with the tabs of the project the person chooses. It belongs to no
// conversation. Hiding it leaves its terminals running; closing a terminal's tab stops it.
import { $, h } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { deck } from './deck.js';
import { shells } from './link.js';
import { styled } from './screen.js';

const LEAST = 240; // the sheet
const ROOM = 200; // what the view above keeps
const STEP = 16;
let box = null;
let made = null;
let chosen = null;
let before = null;

const projects = () => app.me?.projects ?? [];
const openIn = (name) => [...shells.values()].filter((s) => !s.info.room && s.info.project === name).length;

// The terminal is a sheet along the bottom, right of the list: the view above is made shorter by as much, so that the message box
// stays in sight. Its top edge can be dragged or moved with the arrows, and this browser keeps the height.
const root = document.documentElement;
const usual = () => Math.round(innerHeight * (innerWidth <= 860 ? 0.5 : 0.4));
const most = () => Math.max(LEAST, innerHeight - ROOM);
let live = null; // the height while the edge is dragged
const high = () => Math.max(LEAST, Math.min(live ?? (Number(store.get('terminal-height')) || usual()), most()));
function place(on = box && !box.hidden, measure = true) {
  const sheet = $('app').classList;
  sheet.toggle('term-docked', !!on);
  if (!on) return;
  root.style.setProperty('--term-h', `${high()}px`);
  // Where the list ends is read only when the window or the list changed, not on every step of a drag.
  if (measure) root.style.setProperty('--term-left', `${Math.round($('main').getBoundingClientRect().left)}px`);
  const edge = box.querySelector('.term-edge');
  edge.setAttribute('aria-valuemin', String(LEAST));
  edge.setAttribute('aria-valuemax', String(most()));
  edge.setAttribute('aria-valuenow', String(high()));
  edge.setAttribute('aria-valuetext', `${high()} pixels`);
}
const size = (px) => {
  store.set('terminal-height', px === null ? null : Math.round(Math.max(LEAST, Math.min(px, most()))));
  place();
};
function edgeOf() {
  const edge = h('div', {
    class: 'term-edge',
    role: 'separator',
    tabindex: '0',
    'aria-orientation': 'horizontal',
    'aria-label': 'Height of the terminal',
    title: 'Drag to change the height. Double click for the usual height.',
  });
  let from = null;
  edge.addEventListener('pointerdown', (e) => {
    if (e.button) return;
    e.preventDefault();
    edge.setPointerCapture(e.pointerId);
    from = { y: e.clientY, height: high(), moved: false };
    $('app').classList.add('sizing');
  });
  edge.addEventListener('pointermove', (e) => {
    if (!from || (!from.moved && e.clientY === from.y)) return;
    from.moved = true;
    live = from.height + from.y - e.clientY;
    place(true, false);
  });
  edge.addEventListener('lostpointercapture', () => {
    $('app').classList.remove('sizing');
    const moved = from?.moved;
    from = null;
    const kept = live;
    live = null;
    if (moved) size(kept);
  });
  edge.addEventListener('dblclick', () => size(null));
  edge.addEventListener('keydown', (e) => {
    const to = { ArrowUp: high() + STEP, ArrowDown: high() - STEP, Home: LEAST, End: most(), Enter: null }[e.key];
    if (to === undefined || e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    size(to);
  });
  return edge;
}

const select = h('select', { id: 'term-float-project', 'aria-label': 'Project of the terminals' });
const hide = iconButton('close', 'Hide the terminal (Control `)', () => toggleFloating(), { class: 'low' });

function build() {
  const body = h('div', { class: 'term-float-body' });
  box = h('section', { class: 'term-float', 'aria-label': 'Terminal', hidden: true }, edgeOf(), body);
  select.addEventListener('change', () => {
    store.set('terminal-project', select.value);
    toggleFloating(select.value); // to the terminals of that project, or a first one there
  });
  box.addEventListener('keydown', (e) => {
    if (
      e.key === 'Escape' &&
      !e.defaultPrevented &&
      !e.target.closest('.term-screen') &&
      !document.querySelector('dialog[open], :popover-open')
    ) {
      e.preventDefault();
      toggleFloating();
    }
  });
  document.body.append(box);
  addEventListener('resize', () => place());
  new ResizeObserver(() => place()).observe($('main'));
}

function fill() {
  select.replaceChildren(
    ...projects().map((p) =>
      h(
        'option',
        { value: p.name },
        p.name === chosen || !openIn(p.name) ? p.name : `${p.name}, ${openIn(p.name)} open`,
      ),
    ),
  );
  select.value = chosen;
  made?.stop();
  const body = box.querySelector('.term-float-body');
  if (!projects().length) {
    made = null;
    body.replaceChildren(
      h('div', { class: 'term-head' }, h('div', { class: 'term-tools' }, hide)),
      h(
        'div',
        { class: 'term-blank' },
        h('h2', {}, 'No project yet'),
        h('p', {}, 'A terminal opens in the folder of a project. Add a project first.'),
        h('a', { class: 'b main', href: '#settings=projects' }, 'Add a project'),
      ),
    );
    return;
  }
  const project = chosen;
  made = deck({
    key: `float:${chosen}`,
    where: () => ({ project: chosen }),
    mine: (info) => !info.room && info.project === project,
    project,
    folder: () => projects().find((p) => p.name === chosen)?.folder ?? chosen,
    file: () => {},
    atStart: select,
    atEnd: hide,
  });
  body.replaceChildren(made.el);
  return made.draw();
}

export async function toggleFloating(project) {
  await styled();
  if (!box) build();
  if (!box.hidden && !project) {
    box.hidden = true;
    place(false);
    (before?.isConnected ? before : document.body).focus?.();
    return;
  }
  if (box.hidden) before = document.activeElement;
  const names = projects().map((p) => p.name);
  const wanted = [
    project,
    chosen,
    store.get('terminal-project'),
    app.talk?.rooms?.find((r) => r.room.project)?.room.project,
    names[0],
  ];
  const next = wanted.find((n) => names.includes(n)) ?? null;
  const again = next !== chosen || !made;
  chosen = next;
  box.hidden = false;
  place(true);
  if (again) await fill();
  else await made.draw();
  if (made && !made.el.querySelector('.term-tab')) await made.start();
  made?.focus();
}
