// The list at the left: what waits for the person, what is pinned, then the projects with their conversations; what is searched for;
// what is archived. Its sections fold, and the whole list can be hidden.
import { $, h, icon } from '../parts/element.js';
import { iconButton, plainButton } from '../parts/button.js';
import { ago, list, everyone, capital } from '../parts/words.js';
import { keyed } from '../parts/keyed.js';
import { pick } from '../parts/menu.js';
import { slide, unfold } from '../parts/move.js';
import { dialogOpen } from '../parts/dialog.js';
import { bones, failed } from '../parts/notice.js';
import { state } from '../parts/state.js';
import { app, named, ready } from '../app/state.js';
import { store } from '../app/store.js';
import { hrefOf, withArchived } from '../app/address.js';
import { readArchived, readRooms } from '../app/load.js';
import { hooks } from '../app/hooks.js';
import { CHAT, STATES } from './conversation/talk.js';
import { usage, waitsFor } from './settings/limits.js';
import { found as settingsFound } from './settings/finds.js';
import { pullWord } from './panel/pulls.js';
import { choosing, drawChoosing } from './choosing.js';
import { drawFound } from './search.js';
import { nameField, rename, talkMenu } from './talk-actions.js';
import { fresh, isOpen, itemsOf, newsWords, saw, talkOf, talks, unseen, waitsForYou } from './talks.js';
import { decisionRow, decisions, inTalks, waitCount } from './yours.js';
import { firstSteps } from './conversation/steps-to-begin.js';
import { drawUpdated } from './conversation/updated.js';

const SOME = 8; // conversations of a project that are in sight at once
const whole = new Set(); // projects of which all are shown

/* ---------- rows ---------- */

// What a conversation waits for, or how it ended: said in words under its name.
function says(t) {
  const n = itemsOf(t).length; // what the server counts here: the number at the top of the list is the sum of these
  if (n > 1) return state('yours', `${n} things wait for you`);
  if (t.asks) return state('yours', t.asks > 1 ? `${t.asks} things to allow` : 'Waits for your yes');
  if (t.state === 'needs_input') return state('yours', 'Waits for your answer');
  if (t.yours) return state('yours', t.yours > 1 ? `${t.yours} tasks wait for you` : 'A task waits for you');
  if (unseen(t)) {
    const [kind, how] = newsWords(t.news);
    return state(kind, `${how}, not looked at yet`);
  }
  if (itemsOf(t).some((i) => i.kind === 'tool')) return state('yours', 'Asks for a tool');
  if (t.paused) return state(itemsOf(t).some((i) => i.kind === 'limit') ? 'yours' : 'next', waitsFor(t.paused));
  return t.state !== 'running' && STATES[t.state] ? state(...STATES[t.state]) : null;
}

// Work going on is a ring, something not yet read is a dot: one of them at most, and no second sign for it.
function sign(t, words) {
  const who = `${capital(everyone(t.busy))} ${t.busy.length === 1 ? 'works' : 'work'}`;
  const [kind, said] = words
    ? []
    : t.state === 'running'
      ? ['ring', who]
      : fresh(t)
        ? ['unread', newsWords(t.news)?.[1] ?? 'New answer']
        : [];
  return kind ? h('span', { class: `newsign ${kind}`, title: said }, h('span', { class: 'sr' }, said)) : '';
}

const time = (at) => (at ? h('time', { datetime: new Date(at * 1000).toISOString() }, ago(at)) : '');

// A conversation in the list: a link with its menu, or with a box while several are chosen, or the field for its new name.
// `pin`: whether it says that it is pinned; the section of the pinned ones says it already.
function row({ id, title, sign = '', at, jump = null, words = title, under = null, mark = '', pin: says = true }) {
  const field = nameField(id, 'list');
  if (field) return { key: id, sign: 'naming', make: () => h('li', { class: 'item' }, field) };
  const t = talkOf(id) ?? { id, ids: [id], name: title, main: {}, at, state: '' };
  const current = isOpen(t);
  const pinned = says && t.pinned;
  if (choosing.on)
    return {
      key: id,
      sign: `box|${title}|${choosing.has(t)}`,
      make: () =>
        h(
          'li',
          { class: 'item' },
          h(
            'label',
            { class: 'talk' },
            h('input', {
              type: 'checkbox',
              checked: choosing.has(t),
              onchange: (e) => choosing.turn(t, e.target.checked),
            }),
            h('span', { class: 'fade', dir: 'auto', title }, words),
          ),
        ),
    };
  return {
    key: id,
    sign: [
      title,
      sign,
      at ? ago(at) : '',
      under?.textContent,
      under?.firstChild?.className,
      mark?.className,
      mark?.title,
      current,
      pinned,
      app.shelf,
    ].join('|'),
    make: () => {
      const menu = iconButton('more', `More for “${title}”`, () => talkMenu(menu, talkOf(id) ?? t, 'list'), {
        class: 'low',
        title: 'More',
        'aria-haspopup': 'menu',
        'aria-expanded': 'false',
      });
      // In a row with a second line the age stands at the end of that one, so that the title has the whole width.
      const age = mark?.classList?.contains('ring') ? '' : time(at);
      const below = age && under?.classList.contains('under');
      if (below) under.append(age);
      const link = h(
        'a',
        {
          class: 'talk',
          href: hrefOf(id, jump),
          'data-talk': id,
          'aria-current': current ? 'page' : null,
          onclick: () => {
            if (jump && location.hash === link.hash) {
              app.jump = jump;
              hooks.redraw();
            }
          },
        },
        h('span', { class: 'fade', dir: 'auto', title }, words),
        h(
          'span',
          { class: 'end' },
          pinned ? [icon('pin', 's'), h('span', { class: 'sr' }, 'pinned')] : '',
          mark,
          below ? '' : age,
        ),
        under ?? '',
      );
      return h(
        'li',
        {
          class: 'item',
          oncontextmenu: (e) => {
            if (e.shiftKey) return;
            e.preventDefault();
            talkMenu(menu, talkOf(id) ?? t, 'list', { x: e.clientX, y: e.clientY });
          },
        },
        link,
        menu,
      );
    },
  };
}

// What waits in a conversation that the list does not hold (it is older than the list reaches): it is still counted, so it has its row.
function strayRows(all) {
  const known = new Set(all.flatMap((t) => t.ids));
  const found = Map.groupBy(
    inTalks().filter((i) => !known.has(i.room)),
    (i) => i.talk,
  );
  return [...found].map(([id, items]) =>
    row({
      id,
      title: items[0].name || 'Untitled',
      at: Math.max(...items.map((i) => i.at ?? 0)),
      under: h(
        'span',
        { class: 'under' },
        state('yours', items.length > 1 ? `${items.length} things wait for you` : 'Waits for you'),
      ),
    }),
  );
}

function talkRow(t, more = {}) {
  const from = { ...CHAT, cli: 'Terminal' }[t.origin];
  const words = says(t);
  const also = [t.pull ? pullWord(t.pull) : '', from ? h('span', { class: 'quiet' }, from) : ''].filter(Boolean);
  return row({
    id: t.id,
    title: t.name,
    at: t.at,
    mark: sign(t, words),
    under: words || also.length ? h('span', { class: 'under' }, words ?? '', also) : null,
    ...more,
  });
}

/* ---------- sections that fold ---------- */

const folded = new Set(store.read('folded', Array.isArray, []));
function fold(key) {
  folded.has(key) ? folded.delete(key) : folded.add(key);
  store.write('folded', folded.size ? [...folded] : null);
  drawList();
}
const unfolds = (button, key) => button.setAttribute('aria-expanded', String(!folded.has(key)));

function projectBox(project) {
  const id = `in-${project}`;
  const key = `project:${project}`;
  const rows = h('ul', { 'aria-labelledby': id });
  const more = plainButton(
    '',
    () => {
      whole.has(id) ? whole.delete(id) : whole.add(id);
      drawList();
    },
    { class: 'low more' },
  );
  // The name of a project leads to it, so the folding has a button of its own.
  const toggle = h(
    'button',
    {
      type: 'button',
      class: `head-fold${project ? ' alone' : ''}`,
      'aria-label': project ? `Fold ${project}` : null,
      onclick: () => fold(key),
    },
    project ? '' : 'No project',
    icon('right', 's'),
  );
  const box = h(
    'section',
    {},
    h(
      'h2',
      { id },
      project
        ? h(
            'a',
            { href: `#project=${encodeURIComponent(project)}`, title: `What goes on in ${project}` },
            icon('folder', 's'),
            h('span', { class: 'cut' }, project),
          )
        : '',
      toggle,
    ),
    rows,
    more,
  );
  box.update = (all) => {
    const every = whole.has(id);
    keyed(
      rows,
      (every ? all : all.filter((t, i) => i < SOME || isOpen(t))).map((t) => talkRow(t)),
    );
    unfolds(toggle, key);
    unfold(rows, !folded.has(key));
    more.hidden = folded.has(key) || all.length <= SOME;
    more.textContent = every ? 'Show less' : `Show ${all.length - SOME} more`;
    more.setAttribute('aria-expanded', String(every));
  };
  return box;
}

/* ---------- settings that the field over the list finds ---------- */

const settingsRows = h('ul', { 'aria-labelledby': 'found-settings' });
const inSettings = h(
  'section',
  { class: 'found', hidden: true },
  h('h2', { id: 'found-settings' }, 'Settings'),
  settingsRows,
);
$('found').after(inSettings);

function drawSettingsFound() {
  const hits = app.find && app.me ? settingsFound(app.find).slice(0, 5) : [];
  inSettings.hidden = !hits.length;
  keyed(
    settingsRows,
    hits.map((f) => ({
      key: f.href + f.title,
      sign: f.about,
      make: () =>
        h(
          'li',
          { class: 'item' },
          h(
            'a',
            { class: 'talk', href: f.href },
            h('span', { class: 'fade', dir: 'auto', title: f.title }, f.title),
            h('span', { class: 'under' }, h('span', { class: 'quiet' }, f.about)),
          ),
        ),
    })),
  );
}

/* ---------- the list ---------- */

function note(all) {
  const [rooms, error, read] = app.shelf
    ? [app.archived, app.archivedError, readArchived]
    : [app.rooms, app.roomsError, readRooms];
  if (error && !rooms) return failed(error, () => read().then(drawList));
  if (!rooms) return bones('Loading conversations', 6);
  // Asked for every time: with the first conversation it notes that this person has begun.
  const steps = !app.shelf && firstSteps();
  if (all.length) return null;
  if (steps) return steps;
  return h(
    'p',
    { class: 'quiet small' },
    app.shelf
      ? 'Nothing is archived. A conversation that you archive leaves the list, and comes back with the next message in it.'
      : ['Your conversations appear here. ', h('a', { href: '#new' }, 'Start the first one')],
  );
}

export function drawList() {
  const all = talks(app.shelf ? (app.archived ?? []) : (app.rooms ?? []));
  if (!app.shelf) saw(all);
  const plain = !app.find;
  const waits = plain && !app.shelf ? all.filter(waitsForYou) : [];
  // What cannot go on without the person first, then what failed and they have not seen.
  const yours =
    plain && !app.shelf
      ? [
          ...waits.filter((t) => !unseen(t)).map((t) => talkRow(t)),
          ...strayRows(all),
          ...decisions().map(decisionRow),
          ...waits.filter(unseen).map((t) => talkRow(t)),
        ]
      : [];
  const pinned = plain && !app.shelf ? all.filter((t) => t.pinned && !waitsForYou(t)) : [];
  $('yours-count').textContent = waitCount();
  for (const [key, rows] of [
    ['yours', yours],
    ['pinned', pinned.map((t) => talkRow(t, { pin: false }))],
  ]) {
    $(key).hidden = !rows.length;
    unfolds($(key).querySelector('.head-fold'), key);
    unfold($(key).querySelector('ul'), !folded.has(key));
    keyed($(key).querySelector('ul'), rows);
  }
  const projects = Map.groupBy(
    plain ? all.filter((t) => app.shelf || (!waitsForYou(t) && !t.pinned)) : [],
    (t) => t.project,
  );
  const order = [...projects.keys()].sort((a, b) => !a - !b); // what belongs to no project comes last
  keyed(
    $('projects'),
    order.map((p) => ({ key: p, sign: '', make: () => projectBox(p) })),
  );
  for (const p of order) $('projects').kept.get(p).el.update(projects.get(p));
  const said = plain ? note(all) : null;
  const spot = $('list-note');
  if (spot.dataset.sign !== String(said?.textContent)) {
    spot.dataset.sign = String(said?.textContent);
    spot.replaceChildren(said ?? '');
  }
  $('list').setAttribute('aria-busy', String(!app.rooms && !app.roomsError));
  $('places').hidden = !plain || app.shelf;
  drawFound(row);
  drawSettingsFound();
  drawChoosing();
  $('older').hidden = !plain || app.shelf || (app.rooms?.length ?? 0) < app.limit || app.limit >= 500;
  $('shelf-head').hidden = !app.shelf || !plain;
  $('shelf-back').href = withArchived(false);
  const put = talks(app.archived ?? []).length;
  $('shelf').hidden = !plain || app.shelf || !put;
  $('shelf').href = withArchived(true);
  $('shelf-count').textContent = put || '';
  drawGauge();
  drawUpdated();
}

export function drawFoot() {
  const crew = [...named().map((m) => m.name), ...ready().filter((n) => !named().some((m) => m.harness === n))];
  $('settings-word').textContent =
    crew.length || !app.me || Object.values(app.me.harnesses).some((s) => s.looking)
      ? 'Settings'
      : 'Sign in to an agent';
  drawGauge();
}

// Beside "Settings", a small ring for the account that is closest to its limit, when a program has told one.
function drawGauge() {
  const used = (a) => (a.paid ? null : a.hit ? 100 : (a.tight?.used ?? null));
  const fullest = (usage.data?.harnesses ?? [])
    .filter((a) => a.ok && used(a) != null)
    .sort((a, b) => used(b) - used(a))[0];
  const gauge = $('gauge');
  gauge.toggleAttribute('hidden', !fullest);
  if (!fullest) {
    $('gauge-word').textContent = '';
    return;
  }
  const words = `${fullest.label}: ${used(fullest)}% of the limit used`;
  if ($('gauge-word').textContent === `, ${words}`) return;
  $('gauge-word').textContent = `, ${words}`;
  $('settings-link').title = words;
  $('gauge-part').setAttribute('stroke-dasharray', `${Math.min(100, used(fullest))} 100`);
  gauge.classList.toggle('near', used(fullest) >= 80);
}
setInterval(drawGauge, 1000); // the numbers come after the list is drawn

/* ---------- hiding the list ---------- */

const mac = /Mac|iP/.test(navigator.platform);
const keys = mac ? '⌘B' : 'Ctrl+B';
const phone = matchMedia('(max-width: 700px)');

// Remembered in this browser. On a phone the list is a page of its own, and nothing changes there.
function hideList(hide) {
  const inside = $('side').contains(document.activeElement);
  const onShow = document.activeElement === $('list-show');
  slide(() => $('app').classList.toggle('nolist', hide));
  store.set('side', hide ? 'hidden' : null);
  if (hide && inside) $('list-show').focus({ preventScroll: true });
  if (!hide && onShow) $('list-hide').focus({ preventScroll: true });
}
$('app').classList.toggle('nolist', store.get('side') === 'hidden');
for (const [id, name, hide] of [
  ['list-hide', 'Hide the list', true],
  ['list-show', 'Show the list', false],
]) {
  $(id).title = `${name} (${keys})`;
  $(id).setAttribute('aria-keyshortcuts', mac ? 'Meta+B' : 'Control+B');
  $(id).addEventListener('click', () => hideList(hide));
}
for (const button of document.querySelectorAll('.head-fold[data-fold]'))
  button.addEventListener('click', () => fold(button.dataset.fold));
document.addEventListener('keydown', (e) => {
  if (
    e.key.toLowerCase() !== 'b' ||
    !(mac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) ||
    e.shiftKey ||
    e.altKey ||
    e.defaultPrevented
  )
    return;
  const hidden = $('app').classList.contains('nolist');
  // Where the panel has taken the list's room, there is nothing to show or hide.
  if (phone.matches || !app.me || dialogOpen() || (!hidden && !$('side').checkVisibility())) return;
  e.preventDefault();
  hideList(!hidden);
});

$('older').addEventListener('click', () => {
  app.limit = 500;
  readRooms().then(drawList);
});
$('list-more').addEventListener('click', () =>
  pick($('list-more'), 'More for the list', [
    {
      title: 'Select conversations',
      icon: 'select',
      off: !app.rooms?.length && !app.archived?.length,
      act: () => choosing.begin(),
    },
    ...(app.me?.device
      ? []
      : [{ title: 'Earlier sessions', icon: 'terminal', act: () => (location.hash = 'earlier') }]),
    {
      title: app.shelf ? 'All conversations' : 'Archived conversations',
      icon: 'archive',
      act: () => {
        location.hash = app.shelf ? withArchived(false) : withArchived(true);
      },
    },
  ]),
);
$('list').addEventListener('keydown', (e) => {
  const link = document.activeElement.closest('.talk');
  if (!link) return;
  if (e.key === 'F2' && link.dataset.talk) {
    e.preventDefault();
    rename(talkOf(link.dataset.talk), 'list');
    return;
  }
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (!step) return;
  const links = [...$('list').querySelectorAll('.talk')].filter((x) => x.checkVisibility());
  const next = links[links.indexOf(link) + step] ?? (step < 0 ? $('find') : null);
  if (next) {
    e.preventDefault();
    (next.control ?? next).focus();
  }
});
$('find').addEventListener('keydown', (e) => {
  const first = [...$('list').querySelectorAll('a.talk')].find((x) => x.checkVisibility());
  if (e.key === 'ArrowDown' && first) {
    e.preventDefault();
    first.focus();
  }
  if (e.key === 'Enter' && app.find && first && !e.isComposing) first.click();
});
