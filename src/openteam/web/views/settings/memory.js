// What the team remembers: Settings > Memory, and "remember: …" in the message box.
import { $, h } from '../../parts/element.js';
import { capital, count, date, label, when, who } from '../../parts/words.js';
import { button, copyButton, iconButton, plainButton, submit, submitForGood } from '../../parts/button.js';
import { choices, toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { caution, note } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import {
  act,
  address,
  dropUndo,
  line,
  notYet,
  only,
  part,
  redraw,
  source,
  stay,
  titled,
  undo,
  wrongAt,
} from './page.js';

const DAY = /\s*\((\d{4}-\d\d-\d\d)(?:, ([^()]{1,60}))?\)$/;
const OLD = 180 * 86400000;
const DID = {
  added: 'Added',
  learned: 'Remembered by a member',
  accepted: 'Proposed, and you said yes',
  replaced: 'Corrected',
  removed: 'Taken out',
  edited: 'Edited',
  tidied: 'Tidied',
  'put back': 'Put back',
  'taken from the project': 'Taken over from the folder of the project',
  'moved here': 'Moved here',
  'moved away': 'Moved to hold more widely',
};

// What it is about: '' for every project, 'p:NAME' a project, 'o:NAME' an organization, 'g:NAME' a group.
let about = '';
let written = null; // what is written while the whole is edited as text: { seen, text }
const LEVELS = { p: 'project', o: 'organization', g: 'group' };
const where = () => (about ? { [LEVELS[about[0]]]: about.slice(2) } : { project: null });
const project = () => (about.startsWith('p:') ? about.slice(2) : '');
const query = () => (about ? `?${new URLSearchParams(where())}` : '');
// Where a line goes up to: the organization of the project that is open.
const above = () => app.me.projects.find((p) => p.name === project())?.organization;
const memory = source(() => `/api/memory${query()}`);

// The place is in the address (&of=o:NAME), so that a link, a reload and Back lead to the same list.
const placeHref = (place) => address('memory', place ? { of: place } : {});
export const openMemory = (place) => {
  turnTo(!place || /^[pog]:/.test(place) ? (place ?? '') : `p:${place}`);
  location.hash = placeHref(about);
};
function turnTo(place) {
  if (place === about) return;
  about = place;
  written = null;
  memory.data = null;
  memory.load();
}

/* ---------- "remember: …" in the message box ---------- */

const ASKED = /^remember(?:\s*:\s*|\s+that\s+)(\S[\s\S]*)$/i;
export const toRemember = (text) => text.match(ASKED)?.[1].trim();

// Over the message box: what was kept just now, with the way back.
let gone = 0;
function kept(words, project, takeBack) {
  const box = $('kept');
  const undo = h(
    'button',
    {
      type: 'button',
      class: 'b plain low',
      onclick: async () => {
        try {
          await takeBack();
          box.hidden = true;
          $('announce').textContent = 'Not remembered.';
        } catch (error) {
          box.replaceChildren(h('span', { class: 'error', role: 'alert' }, error.message));
        }
      },
    },
    'Undo',
  );
  box.replaceChildren(
    h('span', {}, words),
    undo,
    h(
      'a',
      { href: placeHref(project ? `p:${project}` : ''), onclick: () => turnTo(project ? `p:${project}` : '') },
      'See the memory',
    ),
  );
  box.hidden = false;
  clearTimeout(gone);
  gone = setTimeout(() => {
    if (!box.contains(document.activeElement)) box.hidden = true;
  }, 12000);
}

export async function remember(text, project) {
  const done = await api('/api/memory/add', { project: project ?? null, text });
  kept(`Remembered for ${project ?? 'every project'}.`, project, () =>
    api('/api/memory/take-out', { project: project ?? null, line: done.line }),
  );
}

// A member saved something by itself in the conversation that is open: `data` is the event of the server.
export const memberRemembered = (data) =>
  kept(`${capital(who(data.who))} remembered something for ${data.project ?? 'every project'}.`, data.project, () =>
    api(`/api/memory/history/${data.change}`, {}),
  );

// Why something waits for a yes, to stand behind "From Ada".
const WHY = {
  others: 'in a conversation with other people’s words',
  web: 'after it had read the web',
  tools: 'after it had used other services',
  'own agent': 'after your own coding agent had a part',
  many: 'after it had saved five things already',
  asked: 'as you chose to be asked each time',
  wide: 'as it reaches more than one project',
};
// For whom it would hold.
export const forWhom = (p) =>
  p.level === 'organization'
    ? `for all of ${p.place}`
    : p.level === 'group'
      ? `for the group ${label(p.place)}`
      : p.project
        ? `for ${p.project}`
        : 'for every project';
export const whyWaits = (p) =>
  [
    p.by === 'your own agent' && p.reason === 'own agent'
      ? ''
      : (WHY[p.reason] ??
        [p.read_web && 'after it had read the web', p.used_tools && 'after it had used other services']
          .filter(Boolean)
          .join(', ')),
    p.cleaned && 'something that looked like a secret was taken out',
  ]
    .filter(Boolean)
    .map((words) => `, ${words}`)
    .join('');

/* ---------- the settings page ---------- */

export const live = true;
export function enter(at) {
  const want = at?.of ?? '';
  const there = { p: app.me.projects, o: app.me.organizations ?? [], g: app.me.teams ?? [] }[want[0]];
  turnTo(want && !there?.some((x) => x.name === want.slice(2)) ? '' : want);
  memory.load();
}

const read = async () => {
  await Promise.all([memory.load(), hooks.reload()]);
};
const send = (key, path, body) => act(key, () => api(path, body), read);
const letters = new Intl.NumberFormat('en');
const long = (text) => [...text].length;
const filled = (text, most) => `${letters.format(long(text))} of ${letters.format(most)} characters`;
const plain = (row) => row.replace(DAY, '').replace(/^- /, '');

const changes = (lines) =>
  h(
    'ul',
    { class: 'gone-new' },
    lines
      .filter(([, row]) => row.trim())
      .map(([sign, row]) =>
        h(
          'li',
          { class: sign === '+' ? 'plus' : sign === '-' ? 'minus' : null, dir: 'auto' },
          sign === ' ' ? '' : h('span', { class: 'sr' }, sign === '+' ? 'New: ' : 'Gone: '),
          row.replace(/^- /, ''),
        ),
      ),
  );

// `answer(keep, text)` and `elsewhere`: the same card under "Waits for you", which answers by itself and says where a phone cannot.
export function proposal(p, { answer = null, elsewhere = null } = {}) {
  const key = `proposal ${p.id}`;
  const text = h(
    'textarea',
    {
      rows: p.note ? 8 : 2,
      maxlength: p.note ? null : 400,
      dir: 'auto',
      'aria-label': p.note ? `The note ${p.title || p.note}` : 'What to remember',
      'data-key': key,
    },
    p.text,
  );
  // Under "Waits for you" the project and the conversation are said over the card.
  const who = p.by === 'your own agent' ? p.by : label(p.by);
  const from = answer
    ? `From ${who}${p.project ? '' : `, ${forWhom(p)}`}${whyWaits(p)}`
    : `From ${who}, ${forWhom(p)}${whyWaits(p)}`;
  return h(
    'li',
    { class: 'awaits' },
    p.rewrite
      ? [h('b', {}, `A shorter memory for ${p.project}`), p.why ? h('p', {}, p.why) : '', changes(p.difference)]
      : [p.note ? h('b', { dir: 'auto' }, `Note: ${p.title || p.note}`) : '', text],
    !p.rewrite && p.replaces
      ? h('p', { class: 'quiet small' }, 'Instead of: ', h('s', {}, p.replaces.replace(/^- /, '')))
      : '',
    !p.rewrite && p.why ? h('p', { class: 'quiet small' }, `Why: ${p.why}`) : '',
    h(
      'p',
      { class: 'quiet small' },
      `${from}. `,
      p.room && !answer ? h('a', { href: `#room=${encodeURIComponent(p.room)}` }, 'See the conversation') : '',
    ),
    elsewhere ??
      h(
        'div',
        { class: 'acts' },
        button('Do not keep it', () => (answer ? answer(false) : refuse(key, p)), {
          'aria-label': `Do not keep it: ${p.text.slice(0, 60)}`,
        }),
        button(
          p.rewrite ? 'Use the shorter one' : 'Remember it',
          () => {
            const words = p.rewrite ? undefined : text.value;
            if (answer) answer(true, words);
            else send(key, `/api/memory/${p.id}`, { keep: true, text: words });
          },
          {
            class: 'main',
            'aria-label': `${p.rewrite ? 'Use the shorter one' : 'Remember it'}: ${p.text.slice(0, 60)}`,
          },
        ),
      ),
    wrongAt(key),
  );
}

async function refuse(key, p) {
  if (await send(key, `/api/memory/${p.id}`, { keep: false }))
    undo('It is not kept.', async () => {
      await api(`/api/memory/${p.id}`, { back: true });
      await read();
    });
}

async function takeOut(row) {
  if (!(await send(row, '/api/memory/take-out', { ...where(), line: row }))) return;
  const [last] = memory.data?.history ?? [];
  if (last?.action === 'removed')
    undo('Taken out. It stays under “Earlier changes”.', async () => {
      await api(`/api/memory/history/${last.id}`, {});
      await read();
    });
}
const forGood = (words, what) =>
  dialog(
    'Delete this for good?',
    form(
      async () => {
        await api('/api/memory/erase', { ...where(), ...what });
        close();
        dropUndo();
        await read();
      },
      h('p', { dir: 'auto' }, words),
      caution(
        'It goes from the earlier changes too, and cannot be put back. What a conversation said about it stays there.',
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Delete for good')),
    ),
  );

function entry(row) {
  const [, day, by] = row.match(DAY) ?? [];
  const at = day && new Date(`${day}T12:00`);
  const text = plain(row);
  const more = iconButton(
    'more',
    `More for: ${text.slice(0, 60)}`,
    () =>
      pick(more, 'More for this', [
        above() && { title: `Applies to all of ${above()}`, act: () => moveUp(row, above()) },
        { title: 'Take out', act: () => takeOut(row) },
        { title: 'Delete for good…', bad: true, act: () => forGood(text, { line: row }) },
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  return h(
    'li',
    {},
    h(
      'div',
      { class: 'r bare' },
      h(
        'span',
        { class: 'what' },
        h('span', { dir: 'auto' }, text),
        at
          ? h(
              'small',
              {},
              [date.format(at), by && `from ${label(by)}`, Date.now() - at > OLD && 'is it still true?']
                .filter(Boolean)
                .join(', '),
            )
          : '',
      ),
      more,
    ),
    wrongAt(row),
  );
}

function asText({ text: seen, most }) {
  // No maxlength: it would cut what is pasted without saying so. OpenTeam refuses a text that is too long.
  const full = h('span', { class: 'num' }, filled(written.text, most));
  const text = h('textarea', {
    class: 'memo',
    rows: 14,
    spellcheck: 'true',
    dir: 'auto',
    oninput: () => {
      written.text = text.value;
      full.textContent = filled(text.value.trim(), most);
    },
  });
  text.value = written.text;
  const leave = () => {
    written = null;
    redraw();
  };
  return h(
    'div',
    { class: 'stacked' },
    field(
      'The whole memory as text',
      text,
      'One line for each thing, beginning with “- ”. A new line gets the date of today.',
    ),
    h('p', { class: 'quiet small' }, full),
    wrongAt('text'),
    h(
      'div',
      { class: 'acts' },
      button('Cancel', leave, { class: 'plain' }),
      button(
        'Save',
        async () => {
          if (await send('text', '/api/memory', { ...where(), text: text.value, seen: written.seen ?? seen })) leave();
        },
        { class: 'main' },
      ),
    ),
  );
}

async function bring() {
  const list = h('div', { class: 'picklist', role: 'status' }, h('p', { class: 'quiet' }, 'Looking…'));
  const add = submit('Add the chosen ones');
  add.disabled = true;
  dialog(
    'What Claude Code remembers',
    form(
      async () => {
        for (const box of list.querySelectorAll('input:checked'))
          await api('/api/memory/add', { project: project(), text: box.value });
        close();
        await read();
      },
      h(
        'p',
        {},
        `Claude Code keeps a memory of its own for the folder of ${project()}. It stays as it is. What you choose here is then known to every member.`,
      ),
      list,
      h('div', { class: 'acts' }, cancel(), add),
    ),
  );
  try {
    const { found } = await api(`/api/memory/found${query()}`);
    list.replaceChildren(
      ...(found.length
        ? found.map((f) =>
            h(
              'label',
              { class: 'pick' },
              h('input', { type: 'checkbox', value: f.text }),
              h('span', { dir: 'auto' }, f.text),
            ),
          )
        : [h('p', { class: 'quiet' }, 'Nothing that is not here already.')]),
    );
    list.addEventListener('change', () => {
      add.disabled = !list.querySelector('input:checked');
    });
  } catch (error) {
    list.replaceChildren(h('p', { class: 'error' }, error.message));
  }
}

const tidy = () =>
  act('memory', async () => {
    location.hash = `room=${encodeURIComponent((await api('/api/memory/tidy', { project: project() })).room)}`;
  });

// Why a line is there, and where it came from.
const why = (c) => [
  c.why ? h('p', { class: 'quiet small', dir: 'auto' }, `Why: ${c.why}`) : '',
  c.room
    ? h(
        'p',
        { class: 'small' },
        'From ',
        h('a', { href: `#room=${encodeURIComponent(c.room)}${c.seq ? `&at=${c.seq}` : ''}` }, h('bdi', {}, c.name)),
      )
    : '',
];

function lineList(found) {
  const rows = found.text.split('\n').filter((row) => row.trim());
  const near = long(found.text) > found.most * 0.8;
  const fresh = h('input', {
    name: 'fresh',
    maxlength: 400,
    autocomplete: 'off',
    dir: 'auto',
    placeholder: 'Prices are kept in cents…',
    'aria-label': 'Something to remember',
  });
  return [
    long(found.text) > found.most
      ? note(
          `This is longer than the ${letters.format(found.most)} characters that members read, so its end is cut off. Take something out${project() ? ', or let a member shorten it' : ''}.`,
        )
      : '',
    rows.length
      ? h('ul', { class: 'rows' }, rows.map(entry))
      : h(
          'p',
          { class: 'quiet' },
          'Nothing yet. Write the first thing that every member should know, such as a rule of your project.',
        ),
    h(
      'form',
      {
        class: 'pair',
        onsubmit: async (e) => {
          e.preventDefault();
          const text = fresh.value.trim();
          if (text && (await send('fresh', '/api/memory/add', { ...where(), text }))) {
            const now = $('settings-body').querySelector('[name=fresh]');
            if (now) {
              now.value = '';
              now.focus();
            }
          }
        },
      },
      fresh,
      h('button', { type: 'submit', class: 'b' }, 'Add'),
    ),
    wrongAt('fresh'),
    near ? h('p', { class: 'quiet small' }, `Nearly full: ${filled(found.text, found.most)}`) : '',
  ];
}

// How members remember, for every project.
function howTheyDo(found) {
  if (app.me.device) return part('How members remember', null, only('This is set'));
  const set = (key, body) => send(key, '/api/memory/settings', body);
  return part(
    'How members remember',
    null,
    h('p', { 'aria-hidden': 'true' }, 'When a member wants to remember something:'),
    choices(
      'When a member wants to remember something',
      [
        [
          'auto',
          'It remembers by itself',
          'It asks you where text of others was involved, such as a web page or a colleague’s words.',
        ],
        ['ask', 'Ask me each time'],
        ['off', 'Members remember nothing'],
      ],
      found.saves,
      (saves) => set('saves', { saves }),
    ),
    wrongAt('saves'),
    line(
      'Shorten it when it is nearly full',
      'At most once a week. You see the change before anything happens.',
      toggle('Shorten it when it is nearly full', found.tidy, () => set('tidy', { tidy: !found.tidy })),
    ),
    wrongAt('tidy'),
  );
}

function copyInFolder(found) {
  const on = found.inside;
  return h(
    'details',
    { class: 'more', 'data-key': 'advanced', open: on },
    h('summary', {}, 'Advanced'),
    part(
      'The folder of the project',
      null,
      line(
        'Keep a copy there',
        'In .openteam/memory, for others who use the same repository. Put nothing private in it.',
        toggle('Keep a copy in the folder of the project', on, () =>
          send('inside', '/api/memory/inside', { project: project(), on: !on }),
        ),
      ),
      wrongAt('inside'),
      found.paste
        ? [
            h(
              'p',
              { class: 'small quiet' },
              `So that your own coding agent reads it too, add this line to ${found.paste.file}:`,
            ),
            h('p', { class: 'paste' }, h('code', {}, found.paste.text), copyButton(found.paste.text)),
          ]
        : '',
    ),
  );
}

const earlier = (c) => [DID[c.action] ?? c.action, c.note && `note ${c.note}`].filter(Boolean).join(', ');

// With organizations the projects stand under theirs, so that lines of two organizations are never in one list.
function options() {
  const orgs = app.me.organizations ?? [];
  const of = (name) => app.me.projects.filter((p) => (p.organization ?? '') === name);
  const one = (p) => h('option', { value: `p:${p.name}` }, p.name);
  if (!orgs.length) return [h('option', { value: '' }, 'Every project'), app.me.projects.map(one)];
  return [
    h('option', { value: '' }, 'Everywhere: about you, in every organization'),
    orgs.map((o) =>
      h('optgroup', { label: o.name }, h('option', { value: `o:${o.name}` }, `All of ${o.name}`), of(o.name).map(one)),
    ),
    app.me.teams?.length
      ? h(
          'optgroup',
          { label: 'Groups' },
          app.me.teams.map((t) => h('option', { value: `g:${t.name}` }, `The group ${label(t.name)}`)),
        )
      : '',
    of('').length ? h('optgroup', { label: 'In no organization' }, of('').map(one)) : '',
  ];
}

const SAID = {
  o: (name) => `What every member knows when it begins in a project of ${name}.`,
  g: (name) => `What the members of the group ${label(name)} know, wherever it works.`,
};

async function moveUp(row, org) {
  const done = await act(
    row,
    async () => {
      moved = (await api('/api/memory/move', { project: project(), line: row, to: 'organization' })).changes;
    },
    read,
  );
  if (done)
    undo(`It now holds for all of ${org}.`, async () => {
      for (const change of moved) await api(`/api/memory/history/${change}`, {});
      await read();
    });
}
let moved = [];
// With organizations only what would be kept in the place that is open: lines of two of them never stand in one list.
const waits = (found) =>
  app.me.organizations?.length
    ? found.proposals.filter((p) => (p.key ?? null) === (found.key ?? null))
    : found.proposals;

export function draw() {
  const found = memory.data;
  const here = !app.me.device && project();
  const from = h(
    'select',
    {
      id: 'memory-about',
      onchange: (e) => {
        turnTo(e.target.value);
        stay(placeHref(e.target.value));
      },
    },
    options(),
  );
  from.value = about;
  const more =
    found && !written
      ? iconButton(
          'more',
          'More for the memory',
          () =>
            pick(more, 'More for the memory', [
              {
                title: 'Edit as text',
                act: () => {
                  written = { seen: found.text, text: found.text };
                  redraw();
                  $('settings-body').querySelector('.memo')?.focus();
                },
              },
              here && {
                title: 'Bring in from Claude Code…',
                about: 'What it remembers about this project',
                act: bring,
              },
              project() &&
                found.text && {
                  title: 'Tidy now',
                  about: 'A member proposes a shorter text, and you decide',
                  act: tidy,
                },
            ]),
          { title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
        )
      : '';
  return [
    titled('Memory', more),
    h(
      'p',
      { class: 'quiet' },
      SAID[about[0]]?.(about.slice(2)) ??
        'What every member knows when it begins. In a conversation you can also write “remember: …”.',
    ),
    h('div', { class: 'f narrow' }, h('label', { for: 'memory-about' }, 'About'), from),
    wrongAt('memory'),
    notYet(memory, 'Reading the memory') ?? [
      waits(found).length ? part('Waits for you', null, h('ul', { class: 'rows' }, waits(found).map(proposal))) : '',
      found.changed_inside
        ? h(
            'div',
            { class: 'awaits' },
            h('b', {}, 'Somebody else changed the copy in the folder of the project'),
            changes(found.changed_inside),
            here
              ? h(
                  'div',
                  { class: 'acts' },
                  button('Take it over', () =>
                    send('changed', '/api/memory/inside', { project: project(), take: true }),
                  ),
                  plainButton('Keep mine', () =>
                    send('changed', '/api/memory/inside', { project: project(), take: false }),
                  ),
                )
              : h('p', { class: 'quiet small' }, 'This is decided on the computer that OpenTeam runs on.'),
            wrongAt('changed'),
          )
        : '',
      written ? asText(found) : lineList(found),
      written ? '' : howTheyDo(found),
      project() && !written && !app.me.device ? copyInFolder(found) : '',
      found.history.length
        ? h(
            'details',
            { class: 'more', 'data-key': 'history' },
            h('summary', {}, `Earlier changes (${count(found.history.length, 'change')})`),
            h(
              'ul',
              { class: 'rows' },
              found.history.map((c) =>
                h(
                  'li',
                  { class: 'awaits' },
                  h(
                    'p',
                    {},
                    h('b', {}, earlier(c)),
                    h('span', { class: 'quiet' }, ', ', when(c.at), c.by === 'you' ? '' : `, by ${label(c.by)}`),
                  ),
                  changes(c.lines),
                  why(c),
                  h(
                    'div',
                    { class: 'acts' },
                    plainButton('Undo this', () => send(`history ${c.id}`, `/api/memory/history/${c.id}`, {}), {
                      class: 'low',
                      'aria-label': `Undo: ${earlier(c)}, ${plain(c.lines[0]?.[1] ?? '').slice(0, 50)}`,
                    }),
                    c.note
                      ? plainButton('Delete for good…', () => forGood(`The note ${c.note}`, { note: c.note }), {
                          class: 'low',
                        })
                      : '',
                  ),
                  wrongAt(`history ${c.id}`),
                ),
              ),
            ),
          )
        : '',
    ],
  ];
}
