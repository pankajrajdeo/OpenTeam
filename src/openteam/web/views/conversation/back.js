// Going back: to an answer, or to a message of the person that is sent again, changed or as it was. One form says what will happen before
// it does, and a row in the conversation says that it did, with the way to undo it.
import { $, h } from '../../parts/element.js';
import { copied, iconButton, linkButton, submit } from '../../parts/button.js';
import { choices } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { face } from '../../parts/face.js';
import { field, form, wrong } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { bones, failed, note } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { markdown } from '../../parts/text.js';
import { clock, count, date, label, list, when, who } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { fileContext } from '../panel/viewer.js';
import { beside, toolsActs } from '../project/blocked.js';
import { announce } from '../notices.js';
import { fail, write } from './compose.js';
import { fold, repeatable, said } from './message.js';
import { doAgain } from '../talk-actions.js';
import { branchFrom } from './branches.js';

const whole = (words) => words.replaceAll(' ', '\u00a0'); // a time is never broken over two lines
const at = (t) =>
  (new Date(t * 1000).toDateString() === new Date().toDateString() ? '' : `${whole(date.format(t * 1000))}, `) +
  whole(clock.format(t * 1000));
const whose = (name) => `${who(name)}’s`;
const place = ({ sender, at: t }) =>
  sender === 'human' ? `your message of ${at(t)}` : `${whose(sender)} answer of ${at(t)}`;

/* ---------- the menu of a message ---------- */

const copy = async (m) =>
  (await copied(said(m)))
    ? announce('Copied.')
    : fail('This browser does not let the page copy. Select the text instead.');

// What can be done with a message: trying the newest answer again is an icon of its own, the rest is behind "More". A phone shows what happened. It is done on the computer, where the files are.
export function moreOf(m, held, last) {
  const mine = m.sender === 'human';
  if (app.me?.device || held || !m.text || m.kind !== (mine ? 'ask' : 'answer')) return '';
  const asked =
    !mine &&
    last &&
    m.home.messages.findLast((x) => x.kind === 'ask' && x.sender === 'human' && x.run === m.run && x.seq < m.seq);
  const ended = () => !mine && last && m.home.runs.some((x) => x.id === m.run && repeatable({ ...x, home: m.home })); // asked when the menu opens: the work may still go on when this is drawn
  const button = iconButton(
    'more',
    `More for ${place(m)}`,
    () =>
      pick(button, 'This message', [
        { title: 'Copy', icon: 'copy', act: () => copy(m) },
        m.copied < 0 // brought in from a session of another program: OpenTeam cannot begin anew at a place in it
          ? null
          : {
              title: 'Branch from here',
              about: mine
                ? 'Say it another way in a new conversation'
                : 'A new conversation with its own copy of the files',
              icon: 'branch',
              act: () => branchFrom(m, button),
            },
        ...(m.copied
          ? []
          : [
              mine ? { title: 'Edit…', icon: 'edit', act: () => goBack(m, 'edit') } : null,
              mine ? null : { title: 'Go back to here…', icon: 'back-up', act: () => goBack(m, 'back') },
            ]),
        ended()
          ? {
              title: 'Repeat on a schedule…',
              about: 'The same work by itself, for example every Monday',
              icon: 'repeat',
              act: () => doAgain(m.home.room.id),
            }
          : null,
      ]),
    { class: 'low more', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  return [
    asked && !m.copied
      ? iconButton('again', 'Try again', () => goBack({ ...asked, home: m.home }, 'again'), { class: 'low' })
      : '',
    button,
  ];
}

/* ---------- the form ---------- */

const FORMS = {
  back: { title: (m) => `Go back to ${place(m)}`, does: 'Go back', stops: 'Stop the work and go back' },
  edit: { title: (m) => `Edit ${place(m)}`, does: 'Send again', stops: 'Stop the work and send again' },
  step: {
    title: (m) => `Put the files back to after “${m.step.title}”`,
    does: 'Put the files back',
    stops: 'Stop the work and put the files back',
  },
  again: { title: () => 'Try again', does: 'Try again', stops: 'Stop the work and try again' },
};
const WAYS = {
  both: ['Conversation and files', 'What was said and done since then does not count any more.'],
  talk: ['Only the conversation', 'The files stay as they are now.'],
  files: ['Only the files', 'The conversation goes on. Everyone is told that the files changed.'],
};
const MOVES = {
  copy: () => 'Goes back and remembers everything up to here',
  fresh: (m) => `Starts fresh and reads the conversation up to here, because ${m.why}`,
  new: () => 'Had not answered yet, so it starts fresh',
  told: () => 'Keeps what it knows, and is told that the files changed',
};
const HOW = { restored: 'as it was', removed: 'removed', 'brought back': 'comes back' };

function members(all) {
  const still = [...new Set(all.filter((m) => m.move === 'keep').map((m) => label(m.name)))];
  return [
    h('h3', {}, 'Members'),
    rows(
      ...all
        .filter((m) => m.move !== 'keep')
        .map((m) =>
          row({
            front: face(m.name),
            title: [
              label(m.name),
              h('span', { class: 'of' }, [m.cli, m.model].filter((x) => x && x !== label(m.name)).join(' · ')),
            ],
            about: `${m.in ? `In “${m.in}”. ` : ''}${MOVES[m.move](m)}.`,
          }),
        ),
    ),
    still.length
      ? h(
          'p',
          { class: 'low' },
          `${list(still)} did nothing since then and ${still.length > 1 ? 'stay as they are' : 'stays as it is'}.`,
        )
      : '',
  ];
}

function names(files) {
  const many = new Set(files.map((f) => f.in)).size > 1; // the same name in the project and in a separate copy
  return h(
    'ul',
    { class: 'left-files' },
    files.map((f) =>
      h(
        'li',
        {},
        h('code', {}, f.name),
        h(
          'span',
          { class: 'quiet' },
          [HOW[f.how], f.why, many && f.in ? `in “${f.in}”` : ''].filter(Boolean).join(' '),
        ),
      ),
    ),
  );
}
const few = (key, words, ...inside) => h('div', { class: 'few' }, fold(key, words, ...inside));

// Those that are named as staying: the same lines were changed again, or no copy of them was ever kept. `why` is the reason of each, by name.
export const staying = (stays, why = {}) => {
  const again = stays.filter((n) => !why[n]);
  const never = stays.filter((n) => why[n]);
  const be = (n) => (n.length === 1 ? 'stays as it is' : 'stay as they are');
  return [
    again.length
      ? [`${count(again.length, 'file')} ${be(again)}, because the same place was changed again since:`, again]
      : null,
    never.length
      ? [
          `${count(never.length, 'file')} ${be(never)}, because OpenTeam keeps no copy of ${never.length === 1 ? 'it' : 'them'}:`,
          never,
        ]
      : null,
  ].filter(Boolean);
};

function files(found) {
  const { length: n } = found.files;
  const { length: stay } = found.stays;
  const words = `${count(n, 'file')} ${n === 1 ? 'goes' : 'go'} back`;
  return [
    h('h3', {}, 'Files'),
    n > 3
      ? few('back-files', words, names(found.files))
      : n
        ? h('div', {}, h('p', {}, `${words}:`), names(found.files))
        : stay
          ? ''
          : h('p', { class: 'low' }, 'They are already as they were then.'),
    ...staying(
      found.stays.map((f) => f.name),
      Object.fromEntries(found.stays.filter((f) => f.why).map((f) => [f.name, f.why])),
    ).map(([words, some]) => h('div', {}, h('p', {}, words), names(found.stays.filter((f) => some.includes(f.name))))),
  ];
}

function rest({ rest: left, count: n }) {
  const stays = [
    left.sent ? `${count(left.sent, 'message')} sent to a chat app` : '',
    left.commands ? `${count(left.commands, 'command')} that ran` : '',
    left.brought ? 'what was brought into the project' : '',
    left.branches.length ? `the ${left.branches.length === 1 ? 'branch' : 'branches'} ${list(left.branches)}` : '',
  ].filter(Boolean);
  if (!n && !stays.length) return [];
  return [
    h('h3', {}, 'What else'),
    n
      ? h(
          'p',
          {},
          `${count(n, 'message')} ${n === 1 ? 'is' : 'are'} set aside. You can still read ${n === 1 ? 'it' : 'them'} here.`,
        )
      : '',
    !stays.length
      ? ''
      : left.some.length
        ? few(
            'back-rest',
            `Not undone: ${list(stays)}`,
            h(
              'ul',
              { class: 'left-files' },
              left.some.map((c) => h('li', {}, h('code', {}, c))),
            ),
          )
        : h('p', {}, `Not undone: ${list(stays)}.`),
  ];
}

// Inside an answer only the files go back. What the member knows cannot be cut there, so it is told.
export const backToStep = (step, home) => goBack({ step, home, sender: step.seat, at: step.ended }, 'step');

// `m` is the answer to go back to, or the message of the person that is sent again.
function goBack(m, kind) {
  const url = `/api/rooms/${encodeURIComponent(m.home.room.id)}/back`;
  const words = FORMS[kind];
  const inside = kind === 'step';
  const again = !inside && kind !== 'back';
  const point = inside ? { step: m.step.id } : again ? { before: m.seq } : { seq: m.seq };
  const text = kind === 'edit' ? h('textarea', { name: 'text', rows: 4, dir: 'auto' }, said(m)) : null;
  const id = crypto.randomUUID();
  let what = null;
  let who = '';
  let found = null;
  let asked = 0;
  const send = submit(words.does);
  const ways = h('div', {});
  const about = h('div', { class: 'about' }, bones('Looking at what would go back…', 4));

  function drawWays() {
    if (inside || !found.changed) return ways.replaceChildren(); // no file changed since: there is nothing to choose
    if (ways.childElementCount) return undefined; // never rebuilt under somebody's hands
    const all = choices(
      'What goes back',
      Object.entries(WAYS)
        .filter(([key]) => !again || key !== 'files')
        .map(([key, about]) => [key, ...about]),
      what,
      (now) => {
        what = now;
        read();
      },
    );
    ways.replaceChildren(h('h3', { 'aria-hidden': 'true' }, 'What goes back'), all);
    if (!found.why) return undefined;
    for (const input of all.querySelectorAll('input:not([value=talk])')) input.disabled = true;
    return ways.append(h('p', { class: 'why' }, beside(found.why)), toolsActs());
  }

  // What would happen, for the present choice. An answer to an earlier choice is passed over.
  async function read() {
    const mine = ++asked;
    send.disabled = true;
    about.setAttribute('aria-busy', 'true');
    let now;
    try {
      now = await api(
        `${url}?${new URLSearchParams({ ...point, ...(what && { what }), ...(what === 'files' && who && { who }) })}`,
      );
    } catch (error) {
      if (mine === asked) about.replaceChildren(failed(error, read));
      return undefined;
    } finally {
      if (mine === asked) about.removeAttribute('aria-busy');
    }
    if (mine !== asked) return undefined;
    const first = !found;
    found = now;
    if (what && what !== 'talk' && found.why) ways.replaceChildren(); // it became impossible meanwhile
    if (inside && (found.why || !found.files.length))
      return about.replaceChildren(...(found.why ? [h('p', {}, beside(found.why)), toolsActs()] : files(found)));
    what = found.why ? 'talk' : (what ?? found.what);
    if (what !== found.what) return read();
    drawWays();
    const by =
      what === 'files' && found.who.length > 1
        ? h(
            'select',
            {
              onchange: (e) => {
                who = e.target.value;
                read();
              },
            },
            h('option', { value: '' }, 'Everyone'),
            found.who.map((n) => h('option', { value: n, selected: n === who }, label(n))),
          )
        : null;
    const hold = by && !!document.activeElement?.closest('.by');
    about.replaceChildren(
      ...[
        found.work.length
          ? note(
              `${list(found.work.map((n) => (n === 'The lead' ? 'The team' : n)))} ${found.work.length > 1 ? 'are' : 'is'} at work here. That is stopped first.`,
            )
          : '',
        by ? h('div', { class: 'by' }, field('Changed by', by)) : '',
        ...(what === 'talk' ? [] : files(found)),
        ...members(found.members),
        ...rest(found),
      ].filter(Boolean),
    );
    if (hold) by.focus();
    send.textContent = found.work.length ? words.stops : words.does;
    send.disabled = false;
    if (first && !text && (document.activeElement === document.body || document.activeElement?.closest('dialog')))
      (ways.querySelector('input:checked') ?? send).focus();
    return undefined;
  }

  async function go() {
    const say = text ? text.value.trim() : said(m);
    if (again && !say) throw wrong('text', 'Write what you want to say.');
    let done;
    try {
      done = await api(url, {
        ...point,
        what,
        ...(what === 'files' && who && { who }),
        stop: !!found.work.length,
        seen: found.seen,
        ...(again && { say: { text: say } }),
        request_id: `${id}-${found.seen}`,
      });
    } catch (error) {
      read();
      throw error;
    }
    close();
    announce(
      `${inside ? 'The files were put back.' : `Went back to ${place(m)}.`}${done.files ? ` ${count(done.files, 'file')} went back.` : ''}`,
    );
    if (done.refused) {
      write(say);
      fail(`You went back, but the message was not sent: ${done.refused} It stands in the box below.`);
    }
    if (again) {
      app.pinned = true;
      $('text').focus();
    } else fresh = done.seq;
    hooks.refresh();
  }

  const kept = again ? (m.files ?? []).map((f) => f.name) : [];
  dialog(
    words.title(m),
    h(
      'div',
      { class: 'back-form' },
      form(
        go,
        kind === 'again' ? h('p', { class: 'go-again', dir: 'auto' }, said(m)) : '',
        text ? field('Your message', text) : '',
        kept.length ? h('p', { class: 'low' }, `${list(kept)} ${kept.length > 1 ? 'go' : 'goes'} along again.`) : '',
        ways,
        about,
        h('div', { class: 'acts' }, cancel(), send),
      ),
    ),
  );
  if (text) {
    text.focus();
    text.setSelectionRange(text.value.length, text.value.length);
  }
  read();
}

/* ---------- the row in the conversation ---------- */

let fresh = null; // the row that gets the focus when it is drawn: what had it may be gone
export const lookAt = (seq) => {
  fresh = seq;
};

const old = (m) =>
  h(
    'li',
    {},
    h('p', { class: 'by' }, h('b', {}, m.sender === 'human' ? (m.who ?? 'You') : label(m.sender)), when(m.at)),
    h('div', { class: 'prose', dir: 'auto' }, ...markdown(said(m), fileContext(m.room, m.files ?? []))),
  );

function aside(back) {
  const box = h('div', { class: 'aside' });
  const load = async () => {
    box.replaceChildren(bones('Loading…'));
    try {
      box.replaceChildren(h('ol', {}, (await api(`/api/backs/${back.id}/messages`)).map(old)));
    } catch (error) {
      box.replaceChildren(failed(error, load));
    }
  };
  const el = fold(`b${back.id}`, `${count(back.count, 'message')} set aside`, box);
  const open = () => {
    if (el.open && !box.childElementCount) load();
  };
  el.addEventListener('toggle', open);
  open();
  return el;
}

export function backRow({ back }) {
  const undone = back.state === 'undone';
  const n = back.files.length;
  const words =
    back.kind === 'keep'
      ? `You kept “${back.with.name}”`
      : back.point.step
        ? `You put the files back to after “${back.point.step}”, a step of ${label(back.point.sender)}`
        : back.kind === 'files'
          ? `You took back ${back.who ? whose(back.who) : 'the'} changes since ${place(back.point)}`
          : `You went back to ${place(back.point)}`;
  const problem = h('span', { class: 'error', role: 'alert' });
  const undo = linkButton('Undo', async () => {
    if (undo.getAttribute('aria-busy')) return;
    undo.setAttribute('aria-busy', 'true');
    problem.textContent = '';
    try {
      const { stays } = await api(`/api/backs/${back.id}/undo`, {});
      announce(back.kind === 'keep' ? 'The files are as they were before.' : 'Going back was undone.');
      if (stays.length)
        fail(
          `${list(stays)} ${stays.length > 1 ? 'stay as they are' : 'stays as it is'}, because the same lines were changed since.`,
        );
      $('text').focus();
    } catch (error) {
      problem.textContent = error.message;
    } finally {
      undo.removeAttribute('aria-busy');
    }
    hooks.refresh();
  });
  const el = h(
    'li',
    { class: 'line back' },
    h(
      'p',
      {},
      h(
        'span',
        {},
        undone
          ? `${words}, and undid it.`
          : `${words}.${n ? ` ${count(n, 'file')} ${back.kind === 'keep' ? 'changed here' : 'went back'}.` : ''}`,
      ),
      !back.can_undo ? '' : app.me?.device ? h('span', {}, 'It can be undone on the computer.') : undo,
      problem,
    ),
    ...(undone
      ? []
      : staying(back.stays, back.apart).map(([words, some]) =>
          h('p', {}, `${words} ${list(some.map((n) => (back.apart?.[n] ? `${n} (${back.apart[n]})` : n)))}.`),
        )),
    !undone && back.count ? aside(back) : '',
  );
  if (fresh === back.seq) {
    fresh = null;
    el.tabIndex = -1;
    requestAnimationFrame(() => {
      app.pinned = false;
      el.scrollIntoView({ block: 'center' });
      el.focus({ preventScroll: true });
    });
  }
  return el;
}
