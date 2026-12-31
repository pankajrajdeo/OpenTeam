// Pull requests: a dialog that shows everything that would leave this computer, and one button that sends it.
import { $, h, icon } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button, busy, linkButton, plainButton } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form as plainForm } from '../../parts/field.js';
import { bones, failed } from '../../parts/notice.js';
import { named, path as shownPath } from '../../parts/path.js';
import { count, label, visible, when } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { diffView, plusMinus } from '../../parts/diff.js';
import { active, rooms } from '../conversation/talk.js';
import { tagOf } from './file-change.js';
import { checkWords, olderWords, sign } from './checks.js';
import { openReview, spoken } from '../conversation/links.js';

const kept = new Map(); // what was typed for a branch, also when its dialog was closed
const WHY = {
  workflow: 'runs on GitHub with the rights of the repository',
  guarded: 'is hidden, tells agents what to do, or runs by itself later',
  unread: 'could not be looked through for keys: it is no text, or too long',
};
const wait = (ms) =>
  new Promise((done) => {
    setTimeout(done, ms);
  });
const out = (url, words) => h('a', { class: 'b', href: url, target: '_blank', rel: 'noopener noreferrer' }, words);

export const pullOf = () => (app.talk?.pulls ?? []).find((p) => p.state === 'open' && p.kind === 'own');

/* ---------- opening one ---------- */

export async function openPull(room, base) {
  const path = `/api/rooms/${encodeURIComponent(room)}/pull`;
  const heading = pullOf() ? `Send new commits to #${pullOf().number}` : 'Open a pull request';
  const note = h('p', { class: 'quiet small', role: 'status' }, 'Looking at the branch and at GitHub…');
  const box = dialog(heading, note, h('div', { class: 'acts' }, cancel()));
  const here = () => box.open && note.isConnected;
  let seen;
  try {
    for (let text = await api(`${path}/text`); text?.state === 'working'; text = await api(`${path}/text`)) {
      note.textContent = `${label(text.seat)} writes the title and the text…`;
      await wait(1500);
      if (!here()) return;
    }
    note.textContent = 'Looking at the branch and at GitHub…';
    seen = await api(`${path}${base ? `?base=${encodeURIComponent(base)}` : ''}`);
  } catch (error) {
    if (here())
      dialog(
        heading,
        h('p', { class: 'error', role: 'alert' }, spoken(error.message)),
        h(
          'div',
          { class: 'acts' },
          button('Try again', () => openPull(room, base)),
        ),
      );
    return;
  }
  if (here()) draw(room, path, seen);
}

function draw(room, path, seen) {
  const { pull } = seen;
  const typed = kept.get(seen.branch) ?? { title: seen.title, text: seen.text, draft: true };
  if (seen.written?.state === 'done' && typed.run !== seen.written.run) Object.assign(typed, seen.written);
  kept.set(seen.branch, typed);
  const request = crypto.randomUUID();
  const loose = seen.commits.length && seen.commits[0].startsWith('What is not');
  const title = h('input', {
    name: 'title',
    required: true,
    maxlength: 256,
    value: pull ? 'More work on this' : typed.title,
    autocomplete: 'off',
    oninput: () => {
      if (!pull) typed.title = title.value;
    },
  });
  const text = h('textarea', {
    name: 'text',
    rows: 7,
    maxlength: 60000,
    oninput: () => {
      typed.text = text.value;
    },
  });
  text.value = typed.text;
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const fail = (words) => {
    error.replaceChildren(...spoken(words));
    error.hidden = !words;
    if (words) error.scrollIntoView({ block: 'nearest' });
  };

  const writing = h(
    'span',
    { class: 'quiet small', role: 'status' },
    seen.written?.state === 'failed'
      ? `${label(seen.written.seat)} did not give a title and a text. Write them yourself, or ask again.`
      : '',
  );
  const ask = seen.writer
    ? linkButton(`Let ${label(seen.writer)} write it${typed.run ? ' again' : ''}`, () =>
        busy(ask, async () => {
          fail('');
          try {
            await api(`${path}/write`, { request_id: crypto.randomUUID() });
          } catch (problem) {
            fail(problem.message);
            return;
          }
          openPull(room, seen.base);
        }),
      )
    : '';

  const bases = h(
    'select',
    { name: 'base', onchange: () => openPull(room, bases.value) },
    seen.bases.map((b) => h('option', { value: b, selected: b === seen.base }, b)),
  );
  const draft = h('input', {
    type: 'checkbox',
    name: 'draft',
    checked: typed.draft,
    onchange: () => {
      typed.draft = draft.checked;
      words();
    },
  });
  const looked = h('input', { type: 'checkbox', required: true });
  const send = h('button', { type: 'submit', class: 'b main', disabled: seen.secrets.length > 0 });
  const sentence = h('p', {});
  const words = () => {
    const what = pull
      ? `to pull request #${pull.number}`
      : `and opens ${draft.checked ? 'a draft' : 'a pull request'} there`;
    sentence.replaceChildren(
      'This sends ',
      named('branch', h('code', {}, seen.branch)),
      ` to ${seen.repo} ${what}, as `,
      h('strong', {}, seen.login),
      '.',
      seen.public ? ' Everyone can read it there.' : '',
    );
    send.textContent = pull ? 'Send the new commits' : draft.checked ? 'Send and open the draft' : 'Send and open it';
  };
  words();

  const form = h(
    'form',
    { method: 'dialog', class: 'pull-form' },
    pull && !loose ? '' : field(pull ? 'What changed, for the commit' : 'Title', title),
    pull ? '' : h('div', {}, field('Text', text), h('div', { class: 'under' }, ask, writing)),
    pull
      ? ''
      : h(
          'div',
          { class: 'pull-line' },
          field('Goes into', bases),
          h(
            'label',
            { class: 'pick' },
            draft,
            h('span', {}, 'Draft'),
            h('small', {}, 'Nobody is asked for a review yet'),
          ),
        ),
    h(
      'section',
      { class: 'pull-files' },
      h('h3', {}, `${count(seen.files.length, 'file')} in ${count(seen.commits.length, 'commit')}`),
      seen.files.map(fileRow),
    ),
    seen.checks.length
      ? h(
          'section',
          {},
          h('h3', {}, 'Checks'),
          h(
            'ul',
            {},
            seen.checks.map(({ name, last }) =>
              h(
                'li',
                { class: 'checkup check-line' },
                sign(olderWords(last) ? 'old' : (last?.state ?? 'none')),
                h('b', {}, name),
                h(
                  'span',
                  { class: 'came' },
                  [checkWords(last), olderWords(last).toLowerCase()].filter(Boolean).join(', '),
                ),
              ),
            ),
          ),
        )
      : '',
    seen.secrets.length
      ? h(
          'div',
          { class: 'note bad look', role: 'alert' },
          icon('warn'),
          h('h3', {}, 'This cannot be sent'),
          h(
            'ul',
            {},
            seen.secrets.map((s) =>
              h(
                'li',
                {},
                h('code', {}, visible(s.file)),
                ` holds something that looks like a ${s.kind}`,
                s.commit
                  ? [', in the commit ', h('code', {}, s.commit), '. Taking it out of the file now is not enough']
                  : '',
                '.',
              ),
            ),
          ),
          h(
            'p',
            { class: 'quiet small' },
            'Take it out, then open this again. If it was ever real, replace it where it was made.',
          ),
        )
      : '',
    seen.careful.length
      ? h(
          'div',
          { class: 'note warn look' },
          icon('warn'),
          h('h3', {}, 'Look twice'),
          h(
            'ul',
            {},
            seen.careful.map((c) => h('li', {}, h('code', {}, visible(c.name)), ` ${WHY[c.why]}`)),
          ),
          h(
            'label',
            { class: 'pick' },
            looked,
            h('span', {}, seen.careful.length === 1 ? 'I looked at this file' : 'I looked at these files'),
          ),
        )
      : '',
    h(
      'div',
      { class: 'pull-end' },
      sentence,
      seen.address
        ? h('p', { class: 'quiet small' }, 'Your git settings send it to ', h('code', {}, visible(seen.address)), '.')
        : '',
      seen.ssh ? h('p', { class: 'quiet small' }, 'The branch goes over SSH, so with the key of this computer.') : '',
      h('p', { class: 'quiet small' }, 'OpenTeam does not run the git hooks of this repository.'),
    ),
    error,
    h('div', { class: 'acts' }, cancel(), send),
  );
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (send.disabled) return;
    fail('');
    await busy(send, async () => {
      try {
        const done = await api(path, {
          head: seen.head,
          tree: seen.tree,
          title: title.value,
          text: text.value,
          base: seen.base,
          draft: draft.checked,
          careful: looked.checked,
          pull: pull?.number,
          request_id: request,
        });
        if (!pull) kept.delete(seen.branch);
        hooks.refresh();
        dialog(
          done.new ? `${done.draft ? 'Draft' : 'Pull request'} #${done.number} is open` : `Sent to #${done.number}`,
          h(
            'p',
            {},
            done.new
              ? done.draft
                ? `It is on ${seen.repo} as a draft. Mark it as ready there when others should look at it.`
                : `It is on ${seen.repo}.`
              : 'The new commits are in the pull request.',
          ),
          h('div', { class: 'acts' }, out(done.url, 'Open on GitHub')),
        );
      } catch (problem) {
        fail(problem.message);
      }
    });
  });
  dialog([brand('github'), pull ? `Send new commits to #${pull.number}` : 'Open a pull request'], form);
  (pull ? send : title).focus();
}

function fileRow(f) {
  const body = h('div', {});
  const row = h(
    'details',
    { class: 'sent-file' },
    h('summary', {}, icon('right', 's'), shownPath(f.name), tagOf(f), plusMinus(f)),
    body,
  );
  row.addEventListener('toggle', () => {
    if (!body.childElementCount)
      body.append(
        f.patch
          ? diffView(f.patch, false, f.name)
          : h('p', { class: 'quiet small' }, 'Its lines are not shown: it is not a text file, or too long.'),
      );
  });
  return row;
}

/* ---------- what came back ---------- */

const name = (p) => `${p.draft && p.state === 'open' ? 'Draft ' : ''}#${p.number}`;
const post = (p, what, body = {}) => api(`/api/pulls/${p.id}/${what}`, body);

// In the list of conversations.
export const pullWord = (p) =>
  p ? h('span', { class: `pull-word ${p.tone}` }, [`#${p.number}`, p.word].filter(Boolean).join(', ')) : '';

// One line under the title, with the one step that comes next.
export function drawStrip() {
  const box = $('strip');
  const p = app.view === 'talk' ? app.talk?.pulls?.[0] : null;
  const at = rooms().some(active);
  const now = JSON.stringify([p, at]);
  box.hidden = !p;
  if (box.dataset.sign === now) return;
  box.dataset.sign = now;
  if (!p) return box.replaceChildren();
  const held = box.contains(document.activeElement);
  const act = (words, go) => button(words, go, { class: 'low' });
  const wrong = h('p', { class: 'error', role: 'alert', hidden: true });
  const sent = (go) => (e) =>
    busy(e.currentTarget, async () => {
      wrong.hidden = true;
      try {
        await go();
        hooks.refresh();
      } catch (error) {
        wrong.textContent = error.message;
        wrong.hidden = false;
      }
    });
  const here = !app.me?.device;
  const step = at
    ? ''
    : p.next === 'send'
      ? here
        ? act('Send the new work…', () => openPull(p.room))
        : ''
      : p.next === 'repair'
        ? act(
            'Ask for a repair',
            sent(() => post(p, 'ask', { what: 'repair' })),
          )
        : p.next === 'read'
          ? act(p.comments_new === 1 ? 'Read the comment' : 'Read the comments', () => pullPanel(p.id))
          : p.next === 'review' && here
            ? act('Send as a review…', () => openReview(p))
            : p.next === 'ready' && here
              ? act('Mark as ready…', () => ready(p))
              : out(p.url, 'Open on GitHub');
  const said = [...p.parts, p.next === 'send' ? 'New work here is not sent yet' : ''].filter(Boolean);
  box.replaceChildren(
    h(
      'button',
      {
        type: 'button',
        class: 'strip-what',
        'aria-label': `See pull request #${p.number}: ${said.join(', ')}`,
        onclick: () => pullPanel(p.id),
      },
      brand('github', 'in'),
      h('strong', {}, name(p)),
      h(
        'span',
        {},
        p.note
          ? 'GitHub cannot be read'
          : said.length
            ? said.flatMap((x, i) => [i ? ' · ' : '', h('span', { class: i ? '' : p.tone }, x)])
            : p.kind === 'review'
              ? 'A pull request to look through'
              : 'Sent',
      ),
    ),
    step,
    wrong,
  );
  if (held) box.querySelector('button').focus();
}

function ready(p) {
  dialog(
    `Mark #${p.number} as ready?`,
    plainForm(
      async () => {
        await post(p, 'ready', { head: p.head });
        close();
        hooks.refresh();
      },
      h(
        'p',
        {},
        `It stops being a draft on ${p.repo}${p.login ? `, as ${p.login}` : ''}. People may be asked to review it, and they are told.`,
      ),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Mark as ready')),
    ),
  );
}

const STATE = {
  passed: 'Passed',
  failed: 'Failed',
  running: 'Runs now',
  skipped: 'Skipped',
  stopped: 'Did not finish',
};

function comment(c, ask) {
  return h(
    'article',
    {},
    h(
      'header',
      {},
      h('b', {}, visible(c.who)),
      c.path ? h('code', {}, visible(`${c.path}${c.line ? `:${c.line}` : ''}`)) : '',
      when(c.written),
      c.new && c.counts ? h('span', { class: 'tag' }, 'new') : '',
    ),
    h('p', { class: 'words', dir: 'auto' }, visible(c.text)),
    c.counts
      ? ''
      : h('p', { class: 'quiet small' }, 'Not from somebody of this project, so it starts nothing by itself.'),
    h(
      'div',
      { class: 'acts' },
      ask,
      c.url ? h('a', { href: c.url, target: '_blank', rel: 'noopener noreferrer' }, 'On GitHub') : '',
    ),
  );
}

function pullPanel(id) {
  let shown = '';
  const draw = async (box) => {
    const known = app.talk?.pulls?.find((p) => p.id === id);
    const now = JSON.stringify([known, rooms().some(active)]);
    if (box.childElementCount && shown === now) return;
    shown = now;
    if (!box.childElementCount) box.append(bones('Loading the pull request', 5));
    let p;
    try {
      p = await api(`/api/pulls/${id}`);
    } catch (error) {
      box.replaceChildren(
        failed(error, () => {
          shown = '';
          draw(box);
        }),
      );
      return;
    }
    fill(box, p);
    if (p.comments_new) post(p, 'seen').catch(() => {});
  };
  const fill = (box, p) => {
    const error = h('p', { class: 'error', role: 'alert', hidden: true });
    const say = (words) => {
      error.textContent = words;
      error.hidden = !words;
      if (words) error.scrollIntoView({ block: 'nearest' });
    };
    const act = (go) => (e) =>
      busy(e.currentTarget, async () => {
        say('');
        try {
          await go();
          hooks.refresh();
        } catch (problem) {
          say(problem.message);
        }
      });
    const at = rooms().some(active);
    const who = p.who ? label(p.who) : '';
    const here = !app.me?.device;
    const auto = toggle(
      'Go on by itself when checks fail or somebody comments',
      p.auto,
      act(async () => {
        await post(p, 'auto', { on: !p.auto });
        p.auto = !p.auto;
        auto.setAttribute('aria-checked', String(p.auto));
      }),
      { disabled: !here },
    );
    const held = box.contains(document.activeElement) ? document.activeElement.textContent : null;
    const scroll = box.closest('.fill');
    const top = scroll?.scrollTop;
    box.replaceChildren(
      h(
        'div',
        {},
        h('h3', { dir: 'auto' }, visible(p.title ?? p.branch)),
        h('p', { class: 'quiet small' }, [p.repo, p.base && `into ${p.base}`, ...p.parts].filter(Boolean).join(', ')),
      ),
      p.note ? h('p', { class: 'error' }, spoken(p.note)) : '',
      h(
        'div',
        { class: 'acts' },
        out(p.url, 'Open on GitHub'),
        button(
          'Look again',
          act(async () => {
            fill(box, await post(p, 'look'));
          }),
        ),
        p.kind === 'review' && here ? button('Send as a review…', () => openReview(p)) : '',
      ),
      error,
      p.state === 'open' && p.kind === 'own'
        ? h(
            'div',
            { class: 'pull-auto' },
            h(
              'div',
              {},
              h('b', {}, 'Go on by itself when checks fail or somebody comments'),
              h(
                'p',
                { class: 'quiet small' },
                `${who || 'Your team'} then repairs it here. It is sent only when you press the button.${here ? '' : ' This is switched on the computer.'}`,
              ),
            ),
            auto,
          )
        : '',
      p.checks.length
        ? h(
            'section',
            {},
            h('h3', {}, 'Checks on GitHub'),
            h(
              'ul',
              {},
              p.checks.map((c) =>
                h(
                  'li',
                  { class: 'checkup check-line' },
                  sign(c.state),
                  c.url
                    ? h('a', { href: c.url, target: '_blank', rel: 'noopener noreferrer' }, visible(c.name))
                    : h('b', {}, visible(c.name)),
                  h('span', { class: 'came' }, STATE[c.state]),
                  c.event && who && !at
                    ? plainButton(
                        'Ask why',
                        act(() => post(p, 'ask', { what: 'why', event: c.event })),
                        { class: 'low', 'aria-label': `Ask ${who} why ${c.name} failed` },
                      )
                    : '',
                ),
              ),
            ),
          )
        : p.checked
          ? h('p', { class: 'quiet small' }, 'No checks run on GitHub for this.')
          : '',
      p.kind === 'own'
        ? h(
            'section',
            { class: 'pull-comments' },
            h('h3', {}, 'Comments'),
            p.comments.length
              ? p.comments.map((c) =>
                  comment(
                    c,
                    who && !at && p.state === 'open'
                      ? button(
                          `Ask ${who} to look at it`,
                          act(() => post(p, 'ask', { what: 'comment', event: c.id })),
                          { class: 'low' },
                        )
                      : '',
                  ),
                )
              : h('p', { class: 'quiet small' }, 'Nobody has written anything yet.'),
          )
        : '',
      p.checked
        ? h(
            'p',
            { class: 'quiet small' },
            'Read ',
            when(p.checked),
            p.watched ? '.' : '. Nothing happened for three days, so it is not read by itself any more.',
          )
        : h('p', { class: 'quiet small' }, 'GitHub is asked in a moment.'),
    );
    if (scroll) scroll.scrollTop = top;
    if (held && !box.contains(document.activeElement))
      (
        [...box.querySelectorAll('button, a')].find((x) => x.textContent === held) ?? box.querySelector('button, a')
      )?.focus({ preventScroll: true });
  };
  hooks.showPanel({ id: panelId('pull', id), title: 'Pull request', tab: 'changes', under: true, draw, update: draw });
}
hooks.panels.pull = (id) => pullPanel(Number(id));
