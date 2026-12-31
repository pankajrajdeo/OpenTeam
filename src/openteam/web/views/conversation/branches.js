// Two ways from one point: a branch of the conversation, the two beside each other, and which of them is kept.
import { h, icon } from '../../parts/element.js';
import { button, busy, linkButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { diffView, plusMinus } from '../../parts/diff.js';
import { face } from '../../parts/face.js';
import { form } from '../../parts/field.js';
import { bones, failed } from '../../parts/notice.js';
import { path } from '../../parts/path.js';
import { markdown } from '../../parts/text.js';
import { clock, count, label, list, when, who, everyone } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { drafts } from '../../app/store.js';
import { hrefOf } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { archive } from '../talk-actions.js';
import { talkOf } from '../talks.js';
import { fileContext } from '../panel/viewer.js';
import { announce } from '../notices.js';
import { lookAt } from './back.js';
import { bring, fail } from './compose.js';
import { said } from './message.js';

const room = (id) => `/api/rooms/${encodeURIComponent(id)}`;
const sum = (files, side, what) => files.reduce((n, f) => n + (f[side]?.[what] ?? 0), 0);

/* ---------- a new branch ---------- */

// After an answer it begins with that answer. At a message of the person it begins before it, and the message waits in the box to be changed.
export function branchFrom(m, anchor) {
  const mine = m.sender === 'human';
  const from = app.id;
  return busy(anchor, async () => {
    fail('');
    const slow = setTimeout(() => announce('Making the branch, with its copy of the files…'), 600);
    try {
      const made = await api(`${room(m.home.room.id)}/branch`, {
        [mine ? 'before' : 'seq']: m.seq,
        request_id: crypto.randomUUID(),
      });
      if (mine) {
        drafts.set(made.room, said(m));
        bring(
          (m.files ?? []).filter((f) => f.source === 'person'),
          made.room,
        );
      }
      if (app.id !== from) return; // the person is elsewhere by now: the row at this place leads to it
      location.hash = hrefOf(made.room);
      announce(`“${made.name}” is open.`);
    } catch (error) {
      fail(`The branch was not made: ${error.message}`);
    } finally {
      clearTimeout(slow);
    }
  });
}

const compareLink = (id, words) => (app.me?.device ? '' : linkButton(words, () => compare(id)));

export const branchedRow = (b) =>
  h(
    'li',
    { class: 'line branched' },
    h(
      'p',
      {},
      h(
        'span',
        {},
        icon('branch', 's'),
        b.archived ? 'A branch began here, and is archived: ' : 'A branch began here: ',
        h('a', { href: hrefOf(b.room), dir: 'auto' }, b.name),
      ),
      b.files ? compareLink(b.room, 'Compare') : '',
    ),
  );

export function beganRow(m) {
  const { branch } = app.talk;
  const words = m.text
    .split(' What was handed out')[0]
    .replace('the person’s', 'your')
    .replaceAll('he lead', 'he team')
    .replace(
      /(begun [^.]*?)(\d\d):(\d\d)\./,
      (_, from, hour, minute) => `${from}${clock.format(new Date(2000, 0, 1, hour, minute))}.`,
    ); // the clock of this browser
  return h(
    'li',
    { class: 'line branched' },
    h(
      'p',
      {},
      h('span', { dir: 'auto' }, icon('branch', 's'), words),
      h('a', { href: hrefOf(branch.of) }, 'Open the original'),
      branch.files ? compareLink(m.home.room.id, 'Compare the two') : '',
    ),
  );
}

// In the menu of the open conversation.
export function compareItems() {
  const { branch, branches = [] } = app.talk ?? {};
  return [
    branch?.files ? { title: 'Compare with the original…', icon: 'branch', act: () => compare(app.id) } : null,
    ...branches
      .filter((b) => b.files && !b.archived)
      .slice(0, 4)
      .map((b) => ({ title: `Compare with “${b.name}”…`, icon: 'branch', act: () => compare(b.room) })),
  ];
}
export const compareButton = () => button('Compare and keep…', () => compare(app.id));

/* ---------- the two beside each other ---------- */

function side(found, which, act) {
  const it = found[which];
  const files = found.files.filter((f) => f[which]);
  return h(
    'section',
    { class: 'way', 'aria-label': which === 'original' ? 'The original' : 'The branch' },
    h(
      'header',
      {},
      h('p', { class: 'quiet' }, which === 'original' ? 'The original, since then' : 'The branch'),
      h('h3', {}, h('a', { href: hrefOf(it.room), dir: 'auto', onclick: close }, it.name)),
    ),
    h(
      'p',
      { class: 'low num' },
      files.length
        ? [
            `${count(files.length, 'file')} changed `,
            plusMinus({ added: sum(files, which, 'added'), removed: sum(files, which, 'removed') }),
          ]
        : 'No files changed',
      it.who.length ? `, by ${everyone(it.who)}` : '',
    ),
    it.last
      ? h(
          'div',
          { class: 'way-said' },
          h('p', { class: 'by' }, face(it.last.sender, 'tiny'), h('b', {}, label(it.last.sender)), when(it.last.at)),
          h(
            'div',
            {
              class: 'prose',
              dir: 'auto',
              tabindex: 0,
              role: 'group',
              'aria-label': `Last answer of ${who(it.last.sender)}`,
            },
            ...markdown(it.last.cut ? `${it.last.text} …` : it.last.text, fileContext(null)),
          ),
        )
      : h(
          'p',
          { class: 'low' },
          which === 'original' ? 'Nobody has answered there since.' : 'Nobody has answered here yet.',
        ),
    act,
  );
}

// Which side has the file, in a word. Opened, it shows how the file of the branch differs from the one of the original.
function fileRow(id, f) {
  const [there, here] = [f.original, f.branch];
  const word = f.stuck
    ? 'does not fit'
    : f.same
      ? 'the same in both'
      : there && here
        ? 'different'
        : here
          ? 'only in the branch'
          : 'only in the original';
  const body = h('div', {});
  const read = async () => {
    body.replaceChildren(bones('Loading the lines'));
    try {
      const { patch } = await api(`${room(id)}/compare?${new URLSearchParams({ file: f.name })}`);
      body.replaceChildren(
        patch.includes('\n@@')
          ? diffView(patch, false, f.name)
          : h('p', { class: 'low' }, 'Its lines are not shown: it is not a text file, or too long.'),
      );
    } catch (error) {
      body.replaceChildren(failed(error, read));
    }
  };
  const head = [path(f.name), h('span', { class: `word${f.stuck ? ' bad' : ''}` }, word)];
  if (f.same) return h('li', { class: 'flat' }, head);
  const el = h('details', {}, h('summary', {}, icon('right', 's chev'), head), body);
  el.addEventListener('toggle', () => {
    if (el.open && !body.childElementCount) read();
  });
  return h('li', {}, el);
}

async function compare(id) {
  const box = h('div', { class: 'ways-form' }, bones('Comparing the two', 6));
  dialog('Compare the two ways', box);
  let found;
  try {
    found = await api(`${room(id)}/compare`);
  } catch (error) {
    box.replaceChildren(
      failed(error, () => compare(id)),
      h('div', { class: 'acts' }, cancel()),
    );
    return;
  }
  if (!box.isConnected) return;
  const { original, branch, files } = found;
  const work = [...original.work, ...branch.work];
  const mine = files.filter((f) => f.branch);
  const lost = files.filter((f) => f.original && !f.same);
  const why =
    found.why ??
    (work.length
      ? `${list([...new Set(work.map((n) => (n === 'The lead' ? 'The team' : n)))])} ${work.length > 1 ? 'are' : 'is'} at work. The branch can be kept when the work has ended.`
      : found.stuck.length
        ? `The branch cannot be kept as it is: in ${list(found.stuck)} somebody changed the same lines of the original in another way since.`
        : mine.length
          ? ''
          : 'The branch has changed no files, so there is nothing to keep. You can simply go on in either.');
  const effect = why
    ? h('p', { class: 'low', id: 'keep-why' }, why)
    : h(
        'p',
        { class: 'low', id: 'keep-why' },
        `“Keep the branch” puts its ${count(mine.length, 'file')} into the original${lost.length ? `, and takes back what the original changed in ${count(lost.length, 'file')} since then` : ''}. You can undo it there. “Keep the original” archives the branch.`,
      );
  const request = crypto.randomUUID();
  const send = h(
    'button',
    { type: 'submit', class: 'b', disabled: !!why, 'aria-describedby': 'keep-why' },
    'Keep the branch',
  );
  const other = button(
    'Keep the original',
    () =>
      busy(other, async () => {
        const t = talkOf(branch.room);
        if (t) await archive([t], true);
        else await api(`/api/conversations/${encodeURIComponent(branch.room)}/shelf`, { archived: true });
        close();
        location.hash = hrefOf(original.room);
      }),
    { disabled: work.length > 0, 'aria-describedby': 'keep-why' },
  );
  box.replaceChildren(
    form(
      async () => {
        const done = await api(`${room(id)}/keep`, { seen: found.seen, request_id: request });
        close();
        lookAt(done.seq);
        announce(`The branch is kept. ${count(done.files.length, 'file')} changed in “${done.name}”.`);
        if (app.id === done.room) hooks.refresh();
        else location.hash = hrefOf(done.room);
      },
      h('div', { class: 'ways' }, side(found, 'original', ''), side(found, 'branch', '')),
      files.length
        ? h(
            'div',
            {},
            h('h3', {}, 'Files'),
            h(
              'ul',
              { class: 'way-files' },
              files.map((f) => fileRow(id, f)),
            ),
          )
        : '',
      effect,
      h('div', { class: 'acts' }, other, send),
    ),
  );
}
