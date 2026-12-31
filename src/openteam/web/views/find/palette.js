// Cmd-K: go to a conversation, a project or a setting, or start something. An extra way, never the only one: everything in it
// can also be reached by looking.
import { h, icon } from '../../parts/element.js';
import { count, label } from '../../parts/words.js';
import { dialogOpen } from '../../parts/dialog.js';
import { app } from '../../app/state.js';
import { hrefOf, panelId } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { STATES } from '../conversation/talk.js';
import { fits, found } from '../settings/finds.js';
import { GROUPS } from '../settings/map.js';
import { address } from '../settings/page.js';
import { fileIcon, fileKey, projectFiles } from '../project/files.js';
import { talks, waitsForYou } from '../talks.js';
import { lettersOn, NEXT, showKeys, toNextWaiting } from './keys.js';
import { earlierHref } from '../project/past.js';
import { brand } from '../../parts/brand.js';

const WAIT = 140;
let box = null;
let input;
let list;
let said;
let items = []; // what is shown, in order: { key, title, about, glyph, act }
let chosen = ''; // the key of the one that Enter takes
const NONE = { words: '', all: [], files: [], earlier: [], problem: false };
let hits = NONE; // what the server found in the texts of conversations and in the names of files
let due = 0;

const to = (hash) => () => {
  location.hash = hash;
};
const talk = (t) => ({
  key: `talk ${t.id}`,
  glyph: 'say',
  title: t.name,
  about: [t.project, waitsForYou(t) ? 'Waits for you' : STATES[t.state]?.[1]].filter(Boolean).join(' · '),
  act: to(hrefOf(t.id)),
});

function starts() {
  const here = !app.me?.device;
  const setting = (title, page, words) => ({
    key: title,
    glyph: 'plus',
    title,
    words,
    act: to(address(page, { do: 'new' })),
  });
  return [
    { key: 'new', glyph: 'plus', title: 'New conversation', words: 'start write ask task chat', act: to('#new') },
    ...(talks().some(waitsForYou)
      ? [
          {
            key: 'next',
            glyph: 'hand',
            title: 'Next conversation that waits',
            words: 'jump answer allow for you',
            kbd: NEXT,
            act: toNextWaiting,
          },
        ]
      : []),
    ...(app.me?.projects ?? []).map((p) => ({
      key: `new ${p.name}`,
      glyph: 'plus',
      title: `New conversation in ${p.name}`,
      words: 'start write ask task',
      act: () => {
        hooks.choose(p.name);
        location.hash = 'new';
      },
    })),
    ...(here
      ? [
          setting('New routine', 'routines', 'schedule add every day'),
          setting('New member', 'members', 'agent add'),
          setting('New group', 'groups', 'add team'),
          setting('Add a project', 'projects', 'folder new'),
          {
            key: 'terminal',
            glyph: 'command',
            title: 'Open a terminal',
            words: 'shell console command line',
            kbd: '⌃\u202f`',
            act: () => hooks.floatTerminal?.(),
          },
        ]
      : []),
    { key: 'archived', glyph: 'archive', title: 'Archived conversations', words: 'old hidden', act: to('#archived') },
    ...(here
      ? [
          {
            key: 'earlier',
            glyph: 'terminal',
            title: 'Earlier sessions',
            words: 'terminal claude code codex antigravity continue resume import history',
            act: to('#earlier'),
          },
        ]
      : []),
    {
      key: 'keys',
      glyph: 'command',
      title: 'Keys',
      words: 'keyboard shortcuts help',
      kbd: lettersOn() ? '?' : '',
      act: showKeys,
    },
  ];
}

// A file opens in the conversation that has it, beside what was said about it.
const file = (f) => ({
  key: `file ${fileKey(f)}`,
  glyph: fileIcon(f),
  title: f.name,
  about: [f.project, f.conversation].filter(Boolean).join(' · '),
  act: () => {
    const panel = f.id ? panelId('stored', f.id) : panelId('file', f.room, f.path, ''); // '' is no line: as files.js names it
    location.hash = `${hrefOf(f.room)}&${new URLSearchParams({ panel })}`;
  },
});

// The newest of all projects. A project that cannot answer is left out.
async function filesNamed(words) {
  if (words.length < 2) return [];
  const answers = await Promise.allSettled(
    (app.me?.projects ?? []).map(async (p) =>
      (await projectFiles(p.name, words)).files.map((f) => ({ ...f, project: p.name })),
    ),
  );
  return answers
    .flatMap((a) => (a.status === 'fulfilled' ? a.value : []))
    .sort((a, b) => b.at - a.at)
    .slice(0, 6);
}

const ranked = (all, typed, most) =>
  all
    .map((i) => [fits(typed, i.title, i.words), i])
    .filter(([r]) => r !== null)
    .sort((a, b) => a[0] - b[0])
    .slice(0, most)
    .map(([, i]) => i);

function groups(typed) {
  const known = talks();
  if (!typed) {
    return [
      ['Conversations', known.slice(0, 6).map(talk)],
      ['Start something', starts().filter((s) => ['new', 'next', 'keys'].includes(s.key))],
      [
        'Settings',
        GROUPS.filter((g) => !(g.here && app.me?.device)).map((g) => ({
          key: g.id,
          glyph: 'settings',
          title: (app.me?.device && g.away) || g.title,
          act: to(address(g.id)),
        })),
      ],
    ];
  }
  const named = ranked(
    known.map((t) => ({ ...talk(t), words: t.project })),
    typed,
    6,
  );
  const there = new Set(named.map((n) => n.key));
  // What was said in a conversation counts as well; the server looks for that, and its answer comes a moment later.
  const inside = hits.all
    .filter((f) => !there.has(`talk ${f.room}`))
    .slice(0, 8 - named.length)
    .map((f) => ({
      key: `talk ${f.room}`,
      glyph: 'say',
      title: f.name,
      about: f.line.length
        ? `${label(f.sender)}: ${f.line.map(([text]) => text).join('')}`
        : f.archived
          ? 'Archived'
          : '',
      act: to(hrefOf(f.room, f.seq)),
    }));
  return [
    ['Start something', ranked(starts(), typed, 4)],
    ['Conversations', [...named, ...inside]],
    ['Files', hits.files.map(file)],
    [
      'Earlier sessions',
      [
        ...hits.earlier.slice(0, 4).map((s) => ({
          key: `earlier ${s.key}`,
          mark: s.agent,
          title: s.title,
          about: [s.label, s.project ?? s.folder].filter(Boolean).join(' · '),
          act: to(earlierHref(s.key, { q: '', project: '' })),
        })),
        ...(hits.earlier.length > 4
          ? [
              {
                key: 'earlier all',
                glyph: 'terminal',
                title: `All earlier sessions with “${typed}”`,
                act: to(earlierHref(null, { q: typed, project: '' })),
              },
            ]
          : []),
      ],
    ],
    [
      'Projects',
      ranked(
        (app.me?.projects ?? []).map((p) => ({
          key: `project ${p.name}`,
          glyph: 'folder',
          title: p.name,
          words: `project ${p.folder ?? ''}`,
          act: to(`#project=${encodeURIComponent(p.name)}`),
        })),
        typed,
        4,
      ),
    ],
    [
      'Settings',
      found(typed)
        .slice(0, 6)
        .map((f) => ({
          key: `set ${f.title} ${f.href}`,
          glyph: 'settings',
          title: f.title,
          about: f.about,
          act: to(f.href),
        })),
    ],
  ];
}

const idOf = (i) => `go-${items.indexOf(i)}`;
function mark() {
  for (const el of list.querySelectorAll('[role="option"]'))
    el.setAttribute('aria-selected', String(el.dataset.key === chosen));
  const at = items.find((i) => i.key === chosen);
  if (at) input.setAttribute('aria-activedescendant', idOf(at));
  else input.removeAttribute('aria-activedescendant');
  list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
}

function draw() {
  const typed = input.value.trim();
  const parts = groups(typed).filter(([, own]) => own.length);
  items = parts.flatMap(([, own]) => own);
  if (!items.some((i) => i.key === chosen)) chosen = items[0]?.key ?? '';
  list.replaceChildren(
    ...parts.map(([title, own], n) =>
      h(
        'div',
        { role: 'group', 'aria-labelledby': `go-group-${n}` },
        h('h3', { id: `go-group-${n}`, role: 'presentation' }, title),
        own.map((i) =>
          h(
            'div',
            {
              role: 'option',
              id: idOf(i),
              'data-key': i.key,
              class: 'go',
              'aria-selected': 'false',
              onclick: () => take(i),
              onpointermove: () => {
                if (chosen !== i.key) {
                  chosen = i.key;
                  mark();
                }
              },
            },
            i.mark ? brand(i.mark) : icon(i.glyph),
            h(
              'span',
              { class: 'what' },
              h('span', { class: 'cut', dir: 'auto' }, i.title),
              i.about ? h('small', { class: 'cut', dir: 'auto' }, i.about) : '',
            ),
            i.kbd ? h('kbd', {}, i.kbd) : '',
          ),
        ),
      ),
    ),
  );
  const looking = typed && hits.words !== typed;
  said.textContent =
    hits.problem && typed
      ? 'The texts of the conversations could not be searched just now.'
      : items.length
        ? ''
        : looking
          ? 'Looking…'
          : `Nothing found for “${typed}”.`;
  said.hidden = !said.textContent;
  list.hidden = !items.length;
  if (typed && !looking)
    box.querySelector('.sr[role="status"]').textContent = items.length ? `${count(items.length, 'result')}` : '';
  mark();
}

async function look() {
  const words = input.value.trim();
  if (!words) return;
  let all = [];
  let problem = false;
  const named = filesNamed(words);
  // The sessions of the person's own programs, only on this computer and only when the person chose to see them.
  const earlier =
    app.me?.device || words.length < 2
      ? []
      : api(`/api/earlier?q=${encodeURIComponent(words)}`)
          .then((r) => r.sessions.slice(0, 5))
          .catch(() => []);
  try {
    all = await api(`/api/search?q=${encodeURIComponent(words)}`);
  } catch {
    problem = true;
  }
  const files = await named;
  if (!box.open || input.value.trim() !== words) return;
  hits = { words, all, files, earlier: [], problem };
  draw();
  // It may take longer: what was found already is not kept waiting for it.
  const before = await earlier;
  if (!box.open || input.value.trim() !== words || hits.words !== words || !before.length) return;
  hits = { ...hits, earlier: before };
  draw();
}

function take(i) {
  if (!i) return;
  box.close();
  document.activeElement?.blur(); // the view that opens takes the focus
  i.act();
}

function build() {
  input = h('input', {
    type: 'text',
    role: 'combobox',
    'aria-label': 'Go to a conversation, a project or a setting, or start something',
    'aria-expanded': 'true',
    'aria-controls': 'go-list',
    'aria-autocomplete': 'list',
    placeholder: 'Go to… or start something',
    autocomplete: 'off',
    spellcheck: 'false',
    enterkeyhint: 'go',
  });
  list = h('div', { id: 'go-list', role: 'listbox', 'aria-label': 'What fits' });
  said = h('p', { class: 'quiet', role: 'status' });
  box = h(
    'dialog',
    { class: 'palette', 'aria-label': 'Go to' },
    h('div', { class: 'with-i' }, icon('search', 's'), input),
    list,
    said,
    h('p', { class: 'sr', role: 'status' }),
    h('p', { class: 'foot quiet', 'aria-hidden': 'true' }, '↑↓ choose · ↵ open · Esc close'),
  );
  input.addEventListener('input', () => {
    chosen = '';
    const typed = input.value.trim();
    if (!typed || !typed.startsWith(hits.words) || !hits.words) hits = NONE;
    clearTimeout(due);
    due = setTimeout(look, WAIT);
    draw();
  });
  box.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    const at = items.findIndex((i) => i.key === chosen);
    const next = { ArrowDown: at + 1, ArrowUp: at - 1 }[e.key];
    if (next !== undefined && items.length) {
      e.preventDefault();
      chosen = items.at(next % items.length).key;
      mark();
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      take(items[at]);
    }
  });
  box.addEventListener('click', (e) => {
    if (e.target === box) box.close();
  }); // beside it
  box.addEventListener('close', () => clearTimeout(due));
  document.body.append(box);
}

function openPalette() {
  if (!box) build();
  if (box.open) {
    box.close();
    return;
  }
  if (dialogOpen()) return;
  document.querySelectorAll(':popover-open').forEach((p) => p.hidePopover());
  input.value = '';
  chosen = '';
  hits = NONE;
  box.showModal();
  draw();
}

document.addEventListener('keydown', (e) => {
  if (
    e.key.toLowerCase() !== 'k' ||
    !(e.metaKey || e.ctrlKey) ||
    e.shiftKey ||
    e.altKey ||
    !app.me ||
    document.getElementById('app').hidden
  )
    return;
  e.preventDefault();
  openPalette();
});
