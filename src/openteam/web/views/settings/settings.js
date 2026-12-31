// The settings, and Team, Routines and Tools, which are drawn in the same way: the menu of four groups or the tabs, the search over all of them, and the page that is open. The pages are in map.js.
import { $, h } from '../../parts/element.js';
import { bones, failed } from '../../parts/notice.js';
import { count } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { found, stands } from './finds.js';
import { announce } from '../notices.js';
import { tabs } from '../../parts/tabs.js';
import { GROUPS, PAGES, PLACES } from './map.js';
import { address, dropUndo, forgetWrongs, painter, place, quieter, repaint, undone } from './page.js';

const body = $('settings-body');
const find = $('settings-find');
const ready = {}; // id: the module of a page that was opened
let open = { key: '' }; // { key, id, me }: what is shown
let drawn = false; // the first view after loading does not take the focus

const at = () => {
  const now = place();
  return PAGES[now.page] ? now : { page: 'page', of: null, do: null };
};
const placeOf = (now) => PLACES[PAGES[now.page].group];
export const sectionName = () => {
  const now = at();
  return ready[now.page]?.title?.(now) ?? PAGES[now.page].title;
};
// The place in the list that is open, or null in the settings.
export const placeId = () => (app.view === 'settings' && placeOf(at()) ? PAGES[at().page].group : null);
export const placeName = () => placeOf(at())?.title ?? 'Settings';
const groups = () => GROUPS.filter((g) => !(g.here && app.me?.device));
const nameOf = (g) => (app.me?.device && g.away) || g.title;

function drawTabs(now) {
  const mine = placeOf(now);
  const box = $('settings-tabs');
  $('settings').firstElementChild.classList.toggle('placed', !!mine);
  box.hidden = !mine || mine.tabs.length < 2;
  const sign = box.hidden ? '' : now.page;
  if (box.dataset.sign === sign) return;
  box.dataset.sign = sign;
  box.replaceChildren(
    sign
      ? tabs(
          `Parts of ${mine.title}`,
          mine.tabs.map((id) => ({ id, words: PAGES[id].title })),
          now.page,
          (id) => {
            location.hash = address(id);
          },
          'settings-body',
        )
      : '',
  );
}

function drawMenu(now) {
  drawTabs(now);
  const nav = $('settings-nav');
  const sign = groups().map(nameOf).join();
  if (nav.dataset.sign !== sign) {
    nav.dataset.sign = sign;
    nav.replaceChildren(
      ...groups().map((g) =>
        h('li', {}, h('a', { href: address(g.id), 'data-id': g.id, onclick: endFind }, nameOf(g))),
      ),
    );
  }
  for (const link of nav.querySelectorAll('a')) {
    // they stay, so that the focus does
    if (!find.value.trim() && link.dataset.id === PAGES[now.page].group) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  // On a phone the menu steps aside once one is inside a page.
  $('settings').classList.toggle(
    'deeper',
    !!find.value.trim() || now.page !== PAGES[now.page].group || !!now.of || !!now.do,
  );
}

function paint() {
  if (app.view !== 'settings' || !app.me) return;
  if (find.value.trim()) {
    paintFound();
    return;
  }
  const page = ready[open.id];
  if (page) repaint(body, [page.draw(at()), undone()]);
}
painter(paint);
quieter((to) => {
  history.replaceState(history.state, '', to);
  open.key = to;
});

function enter(now, lost, before) {
  open.me = app.me;
  paint();
  $('settings').scrollTop = 0;
  const spot = document.getElementById(`set-${now.page}`);
  spot?.scrollIntoView({ block: 'start' });
  // Back from a page the focus is on the row that led to it, else on the heading.
  const row = before
    ? [...body.querySelectorAll('a[href]:not(.way-back)')].find((a) => a.getAttribute('href') === before)
    : null;
  if (lost || spot) (row ?? (spot ?? body).querySelector('h2'))?.focus({ preventScroll: !row });
  // An address such as "&do=new" is used once: it opens a dialog, and then the page is where one is.
  const to = ready[now.page].enter?.(now);
  if (typeof to === 'string') {
    history.replaceState(history.state, '', to);
    open.key = to;
  }
}

async function bring(now, lost, before) {
  const { key } = open;
  repaint(body, [bones('Loading the settings')]);
  try {
    ready[now.page] = await PAGES[now.page].load();
  } catch {
    if (open.key !== key) return;
    open.broken = app.online === false;
    repaint(body, [
      failed(new Error('This page could not be loaded.'), () => {
        open.key = '';
        drawSettings();
      }),
    ]);
    return;
  }
  if (open.key !== key || app.view !== 'settings') return;
  enter(now, lost, before);
  hooks.redraw(); // the title of the window may be another now
}

export function drawSettings() {
  const view = $('settings');
  view.hidden = app.view !== 'settings';
  $('scroll').hidden = ['settings', 'project', 'work', 'earlier'].includes(app.view);
  $('dock').hidden = $('scroll').hidden || (!!app.id && !app.talk && app.talkError?.status === 404); // no box for a conversation that is not there
  if (view.hidden) {
    open = { key: '' };
    find.value = '';
    drawn = true;
    return;
  }
  const now = at();
  drawMenu(now);
  const free = drawn && document.activeElement === document.body;
  drawn = true;
  if (!app.me) {
    open = { key: '' };
    repaint(body, [app.stateError ? failed(app.stateError, () => hooks.reload()) : bones('Loading the settings')]);
    return;
  }
  const key = address(now.page, { ...(now.of && { of: now.of }), ...(now.do && { do: now.do }) });
  if (open.broken && app.online) open.key = ''; // the connection is back: once more, by itself
  if (key === open.key) {
    if (find.value.trim() || (ready[now.page]?.live && open.me !== app.me)) {
      open.me = app.me;
      paint();
    }
    return;
  }
  const lost = free || body.contains(document.activeElement);
  const before = open.key;
  open = { key, id: now.page, me: app.me };
  if (find.value.trim() && before) {
    find.value = '';
    drawMenu(now);
  }
  forgetWrongs();
  dropUndo();
  if (ready[now.page]) enter(now, lost, before);
  else bring(now, lost, before);
}

// A page that waits for something from outside looks again by itself.
setInterval(() => {
  if (app.view === 'settings' && !document.hidden && !find.value.trim()) ready[open.id]?.tick?.(at());
}, 3000);

/* ---------- the search ---------- */

function endFind() {
  if (!find.value) return;
  find.value = '';
  open.key = '';
  queueMicrotask(drawSettings);
}

function paintFound() {
  const words = find.value.trim();
  const all = found(words);
  const by = [
    ...Object.entries(PLACES)
      .map(([id, p]) => ({ id, ...p }))
      .filter((p) => !(p.here && app.me?.device)),
    ...groups(),
  ]
    .map((g) => [g, all.filter((f) => PAGES[f.page].group === g.id)])
    .filter(([, own]) => own.length);
  const heading = all.length ? `${count(all.length, 'setting')} for “${words}”` : `No setting for “${words}”`;
  announce(heading);
  repaint(body, [
    h('h2', { tabindex: '-1' }, heading),
    all.length
      ? by.map(([g, own]) =>
          h(
            'section',
            { class: 'hits' },
            h('h3', {}, nameOf(g)),
            h(
              'ul',
              { class: 'rows' },
              own.map((f) => stands(f, endFind)),
            ),
          ),
        )
      : [
          h('p', { class: 'quiet' }, 'Try another word, such as “colour”, “login” or “phone”.'),
          h(
            'button',
            {
              type: 'button',
              class: 'b',
              onclick: () => {
                endFind();
                find.focus();
              },
            },
            'Show all settings',
          ),
        ],
  ]);
}

find.addEventListener('input', () => {
  drawMenu(at());
  if (find.value.trim()) paintFound();
  else {
    open.key = '';
    drawSettings();
  }
});
find.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && find.value) {
    e.preventDefault();
    endFind();
  }
  if (e.key === 'ArrowDown') {
    const first = body.querySelector('.hits a, .hits button, .hits input');
    if (first) {
      e.preventDefault();
      first.focus();
    }
  }
});
