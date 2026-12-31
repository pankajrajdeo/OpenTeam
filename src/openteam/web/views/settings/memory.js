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
import { act, address, dropUndo, line, notYet, only, part, redraw, source, titled, undo, wrongAt } from './page.js';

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
};

let about = ''; // the project it is about, '' for all
let written = null; // what is written while the whole is edited as text: { seen, text }
const query = () => (about ? `?project=${encodeURIComponent(about)}` : '');
const memory = source(() => `/api/memory${query()}`);

export const openMemory = (project) => {
  turnTo(project ?? '');
  location.hash = address('memory');
};
function turnTo(project) {
  if (project === about) return;
  about = project;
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
    h('a', { href: '#settings=memory', onclick: () => turnTo(project ?? '') }, 'See the memory'),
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
};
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
export function enter() {
  if (about && !app.me.projects.some((p) => p.name === about)) turnTo('');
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
    ? `From ${who}${p.project ? '' : ', for every project'}${whyWaits(p)}`
    : `From ${who}, ${p.project ? `for ${p.project}` : 'for every project'}${whyWaits(p)}`;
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
  const project = about || null;
  if (!(await send(row, '/api/memory/take-out', { project, line: row }))) return;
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
        await api('/api/memory/erase', { project: about || null, ...what });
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
          if (
            await send('text', '/api/memory', { project: about || null, text: text.value, seen: written.seen ?? seen })
          )
            leave();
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
          await api('/api/memory/add', { project: about, text: box.value });
        close();
        await read();
      },
      h(
        'p',
        {},
        `Claude Code keeps a memory of its own for the folder of ${about}. It stays as it is. What you choose here is then known to every member.`,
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
    location.hash = `room=${encodeURIComponent((await api('/api/memory/tidy', { project: about })).room)}`;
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
          `This is longer than the ${letters.format(found.most)} characters that members read, so its end is cut off. Take something out${about ? ', or let a member shorten it' : ''}.`,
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
          if (text && (await send('fresh', '/api/memory/add', { project: about || null, text }))) {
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
          send('inside', '/api/memory/inside', { project: about, on: !on }),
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

export function draw() {
  const found = memory.data;
  const here = !app.me.device && about;
  const from = h(
    'select',
    { id: 'memory-about', onchange: (e) => turnTo(e.target.value) },
    h('option', { value: '' }, 'Every project'),
    app.me.projects.map((p) => h('option', { value: p.name }, p.name)),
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
              about &&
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
      'What every member knows when it begins. In a conversation you can also write “remember: …”.',
    ),
    h('div', { class: 'f narrow' }, h('label', { for: 'memory-about' }, 'About'), from),
    wrongAt('memory'),
    notYet(memory, 'Reading the memory') ?? [
      found.proposals.length
        ? part('Waits for you', null, h('ul', { class: 'rows' }, found.proposals.map(proposal)))
        : '',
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
                  button('Take it over', () => send('changed', '/api/memory/inside', { project: about, take: true })),
                  plainButton('Keep mine', () =>
                    send('changed', '/api/memory/inside', { project: about, take: false }),
                  ),
                )
              : h('p', { class: 'quiet small' }, 'This is decided on the computer that OpenTeam runs on.'),
            wrongAt('changed'),
          )
        : '',
      written ? asText(found) : lineList(found),
      written ? '' : howTheyDo(found),
      about && !written && !app.me.device ? copyInFolder(found) : '',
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
