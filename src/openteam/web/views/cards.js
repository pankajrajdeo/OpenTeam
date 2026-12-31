// "Waits for you": one card for each thing that can be answered, the oldest first. A card is the one that the conversation or the
// settings show for the same thing, so that it looks and behaves the same. Answered, it is gone at once; refused, it comes back.
import { $, h, icon } from '../parts/element.js';
import { button, mainButton, plainButton } from '../parts/button.js';
import { keyed } from '../parts/keyed.js';
import { markdown } from '../parts/text.js';
import { label, visible } from '../parts/words.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { hooks } from '../app/hooks.js';
import { hrefOf, projectHref } from '../app/address.js';
import { approvalCard } from './conversation/approval.js';
import { connected, questionCard, toolCard } from './conversation/asks.js';
import { lettersOn } from './find/keys.js';
import { announce } from './notices.js';
import { say } from './said.js';
import { asked } from './waiting.js';
import { newsWords } from './talks.js';
import { moment, onOrAt } from './settings/limits.js';
import { proposal } from './settings/memory.js';
import { card as proposedCard } from './settings/proposed.js';
import { fields, stoppedWords, waiting as pausedRoutine } from './settings/routines.js';
import { pending } from './yours.js';

const SOME = 10;
let all = false;
const computer = () => h('p', { class: 'small quiet' }, 'Decide this on your computer.');

/* ---------- a card that is answered leaves at once ---------- */

let left = 0; // when the last one went: the card that moved up must not take the click that was meant for it

function leaver(key, li, problem) {
  return () => {
    const held = li.contains(document.activeElement);
    const list = li.parentElement;
    left = performance.now();
    problem.hidden = true;
    app.answered.add(key);
    hooks.redraw();
    if (held || document.activeElement === document.body) {
      const after = [...list.children].slice([...list.children].indexOf(li) + 1);
      const before = [...list.children].slice(0, [...list.children].indexOf(li)).reverse();
      const next = [...after, ...before].find((x) => !x.hidden && x.isConnected);
      (next?.querySelector('h2') ?? $('title')).focus();
    }
    return {
      async done(words) {
        await hooks.reload();
        app.answered.delete(key);
        if (words) announce(words);
        hooks.redraw();
      },
      back(message) {
        app.answered.delete(key);
        if (message) {
          problem.textContent = message;
          problem.hidden = false;
        }
        hooks.redraw();
        hooks.refresh();
        li.querySelector('h2')?.focus();
      },
    };
  };
}

// One call to the server with the card gone meanwhile.
const sends = (leave) => async (path, body, words) => {
  const gone = leave();
  try {
    await api(path, body);
  } catch (error) {
    gone.back(error.message);
    return false;
  }
  await gone.done(words);
  return true;
};

/* ---------- the frame of the cards that no conversation has ---------- */

const frame = (id, glyph, title, inner, acts = null) =>
  h(
    'section',
    { class: 'yours-card', 'aria-labelledby': id },
    h('header', {}, icon(glyph), h('h2', { id, tabindex: '-1' }, title)),
    h('div', { class: 'inner' }, inner),
    acts ? h('div', { class: 'acts' }, acts) : '',
  );

function task({ data: t }, { id, send }) {
  const said = h('textarea', {
    rows: 1,
    dir: 'auto',
    autocomplete: 'off',
    'aria-label': 'What came of it (optional)',
    placeholder: 'What came of it (optional)',
  });
  const done = h(
    'form',
    {
      class: 'task-row',
      onsubmit: (e) => {
        e.preventDefault();
        send(`/api/todo/${t.id}`, { do: 'done', result: said.value }, 'Done.');
      },
    },
    said,
    h('button', { type: 'submit', class: 'b main', 'aria-label': `Done: ${t.title}` }, 'Done'),
  );
  return frame(id, 'todo', `${t.who ? `A task for ${t.who}` : 'A task for you'}: ${t.title}`, [
    t.text ? h('div', { class: 'prose', dir: 'auto' }, markdown(t.text)) : '',
    t.done_when ? h('p', { class: 'quiet small', dir: 'auto' }, `Done when: ${t.done_when}`) : '',
    app.me.device ? computer() : done,
  ]);
}

function limit({ data }, { id, send }) {
  const { harness, instead, until, known, run, seat, turn, room } = data;
  const [was, other] = [label(harness), label(instead.name)];
  return frame(
    id,
    'clock',
    known ? `${was}’s limit is used up until ${moment(until)}` : `${was}’s limit is used up`,
    [
      h(
        'p',
        {},
        known ? '' : `It does not say until when. It is tried again ${onOrAt(until)}.`,
        `${known ? '' : ' '}${other} can go on with this conversation and the files as they are. It does not know what ${was} read or thought.`,
      ),
      app.me.device ? computer() : '',
    ],
    app.me.device
      ? null
      : [
          button('Wait', () => send('/api/yours/wait', { turn, until: Math.floor(until) }, 'It waits.')),
          mainButton(`Go on with ${other} instead`, () =>
            send(`/api/rooms/${encodeURIComponent(room)}/instead`, { run, seat }, `${other} goes on.`),
          ),
        ],
  );
}

function broke(item, { id, send }) {
  const { state, error } = item.data;
  const words = newsWords(state)?.[1] ?? 'Failed';
  return frame(
    id,
    'warn',
    item.name ? `${words}: ${item.name}` : words,
    error ? h('p', { dir: 'auto' }, visible(error)) : '',
    [
      button('Mark as read', () => send(`/api/conversations/${encodeURIComponent(item.talk)}/looked`, { on: true })),
      h('a', { class: 'b main', href: hrefOf(item.talk) }, 'Look at it'),
    ],
  );
}

function remember({ data: p }, { id, leave, send }) {
  const answer = async (keep, text) => {
    if (keep) return send(`/api/memory/${p.id}`, { keep, text }, 'Remembered.');
    if (await send(`/api/memory/${p.id}`, { keep }))
      say('It is not kept.', async () => {
        await api(`/api/memory/${p.id}`, { back: true });
        await hooks.reload();
      });
    return null;
  };
  return frame(
    id,
    'hand',
    'Something to remember',
    h('ul', { class: 'rows' }, proposal(p, { answer, elsewhere: app.me.device ? computer() : null })),
  );
}

function added({ kind, data: p }, { id, send }) {
  const about = h('div', {});
  if (kind === 'new_routine') about.append(...fields(p));
  // the first of them says what the file says again
  else import('./settings/skills/skills.js').then(({ inFull }) => about.append(...inFull(p).filter(Boolean).slice(1)));
  const answer = (keep) => send(`/api/proposals/${p.id}`, { keep }, keep ? 'Added.' : 'Not added.');
  return frame(id, 'hand', `${kind === 'new_routine' ? 'A routine to add' : 'A skill to add'}: ${p.name}`, [
    h(
      'ul',
      { class: 'rows' },
      proposedCard(p, () => about, null, answer),
    ),
    app.me.device ? computer() : '',
  ]);
}

function check({ data: w }, { id, send }) {
  const where = `/api/projects/${encodeURIComponent(w.project)}/checks`;
  const look = async () => (await import('./panel/checks.js')).editChecks(w.project, () => hooks.reload());
  return frame(
    id,
    'hand',
    `${label(w.by)} proposes the check “${w.name}”`,
    [h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(w.command))), app.me.device ? computer() : ''],
    app.me.device
      ? null
      : [button('Do not keep it', () => send(where, { forget: w.id })), mainButton('Look and add…', look)],
  );
}

function paused({ data: r }, { id, leave }) {
  const go = async (path, body) => {
    const gone = leave();
    try {
      await api(`/api/routines/${r.id}/${path}`, body ?? {});
    } catch (error) {
      return gone.back(error.message);
    }
    return gone.done();
  };
  return frame(id, 'hand', stoppedWords(r), pausedRoutine(r, go, true));
}

const desk = ({ data: q }, { id }) =>
  frame(
    id,
    'hand',
    `${q.who} asked something that the channel agent leaves to you`,
    [h('p', { dir: 'auto' }, visible(q.text)), app.me.device ? computer() : ''],
    app.me.device ? null : h('a', { class: 'b main', href: '#settings=channel-agents' }, 'Decide it'),
  );

function request({ data: w }, { id, leave }) {
  const { title, about, acts } = asked(w, leave);
  return frame(id, 'hand', title, about, acts);
}

const MAKE = {
  approval: ({ data }, { title, leave }) => approvalCard(data, 1, { place: data.place, title, leave }),
  question: ({ data }, { title, send }) =>
    questionCard({ ...data, room: { room: { id: data.room, cwd: data.cwd } } }, data.many, {
      title,
      answer: (text) =>
        send(
          `/api/rooms/${encodeURIComponent(data.room)}/say`,
          { text, to: data.to ?? undefined, request_id: crypto.randomUUID() },
          'Sent.',
        ),
    }),
  tool: ({ data }, { title, leave }) => toolCard(data, { title, leave }),
  task,
  limit,
  failed: broke,
  memory: remember,
  new_routine: added,
  new_skill: added,
  check,
  routine: paused,
  desk,
  request,
};

// In a card, under its title: the project and the conversation as one quiet line, and the way to where it was said.
function from(item) {
  const last = item.kind === 'routine' && item.data.history.find((one) => one.room);
  const project = item.project ? h('a', { href: projectHref(item.project) }, item.project) : '';
  const talk = item.talk
    ? { href: hrefOf(item.talk), words: 'Open the conversation' }
    : last && { href: `#room=${encodeURIComponent(last.room)}`, words: 'Open the last run' };
  if (!project && !talk) return '';
  return h(
    'p',
    { class: 'from' },
    project,
    item.talk ? h('span', { class: 'cut', dir: 'auto' }, item.name) : '',
    talk
      ? h(
          'a',
          { href: talk.href, 'aria-label': `${talk.words}: ${item.name || item.data.name || item.project}` },
          talk.words,
        )
      : '',
  );
}

function cardItem(item) {
  const make = () => {
    const problem = h('p', { class: 'error', role: 'alert', hidden: true });
    const li = h('li', { class: 'waits-card' });
    const id = `waits-${item.key.replace(/\W/g, '-')}`;
    const leave = leaver(item.key, li, problem);
    const card = MAKE[item.kind](item, { id, title: id, leave, send: sends(leave) });
    card.setAttribute('role', 'group'); // two that are headed alike are not two landmarks of the page
    card.querySelector(':scope > header')?.after(from(item));
    li.append(card, problem);
    return li;
  };
  const { at, data, name, project } = item;
  // How many questions stand behind this one is left out: a card is not made anew, with what is typed in it, for that.
  const { many, ...seen } = data;
  return {
    key: item.key,
    sign: JSON.stringify([seen, name, project, app.me.device, at, connected.get(data.id)]),
    make,
  };
}

// `list` is the box of the cards; `items` all that the server counts, the answered ones included.
export function drawCards(list, items) {
  if (!list.classList.contains('cards')) {
    list.className = 'cards';
    list.addEventListener(
      'click',
      (e) => {
        if (e.detail > 0 && performance.now() - left < 500) {
          e.preventDefault();
          e.stopPropagation();
        }
      },
      true,
    );
  }
  const open = pending();
  const shown = new Set((all ? open : open.slice(0, SOME)).map((i) => i.key));
  const kept = items.filter((i) => shown.has(i.key) || app.answered.has(i.key));
  const more = open.length - shown.size;
  keyed(list, [
    ...kept.map(cardItem),
    ...(more
      ? [
          {
            key: 'more',
            sign: String(more),
            make: () =>
              h(
                'li',
                {},
                plainButton(`Show ${more} more`, () => {
                  all = true;
                  hooks.redraw();
                }),
              ),
          },
        ]
      : []),
  ]);
  let first = true; // only the oldest card has the filled button: the next one takes it when this is answered
  for (const item of kept) {
    const li = list.kept.get(item.key).el;
    li.hidden = app.answered.has(item.key);
    li.classList.toggle('first', first && !li.hidden);
    first &&= li.hidden;
    li.classList.toggle(
      'keyed',
      lettersOn() && (item.kind === 'approval' || (item.kind === 'question' && item.data.many === 1)),
    );
  }
}
