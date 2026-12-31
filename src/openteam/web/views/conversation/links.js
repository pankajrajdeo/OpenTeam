// An issue or a pull request from GitHub: a pasted address becomes a card at the message box, and a review can go back.
import { $, h, icon } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { visible } from '../../parts/words.js';
import { cancel, dialog } from '../../parts/dialog.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { choose, drawBox, projectNow, write } from './compose.js';

const ADDRESS = /https:\/\/[^\s/]+\/[^\s/]+\/[^\s/]+\/(?:issues|pull)\/\d+(?![\w-])/gi;
const known = new Map(); // address: what GitHub says about it, or why it cannot be read
const refused = new Set(); // addresses that the person wants as plain text
let timer = null;

// Commands stand between backquotes in what the server says.
export const spoken = (text) => text.split('`').map((part, i) => (i % 2 ? h('code', {}, part) : part));

/* ---------- at the message box ---------- */

// The address in the text decides, so there is nothing else to keep. Two addresses are ordinary text.
function address() {
  if (app.id) return null;
  const found = [...new Set($('text').value.match(ADDRESS) ?? [])];
  return found.length === 1 && !refused.has(found[0]) ? found[0] : null;
}

const now = () => {
  const url = address();
  return url ? (known.get(url) ?? { url }) : null;
};
const inProject = (link) => link.projects.includes(projectNow());

// For the message: what goes along, and whether it still has to be read.
export function linked() {
  const link = now();
  if (!link || link.error) return null;
  return link.id
    ? { id: link.id, copy: link.kind === 'pull' && inProject(link), textOnly: link.kind === 'pull' && !inProject(link) }
    : { reading: true };
}

// What was shown is too old: read it again.
export function readAgain() {
  const url = address();
  if (url) known.delete(url);
}

async function read(url) {
  const link = { url, pending: true };
  known.set(url, link);
  try {
    Object.assign(link, await api(`/api/link?url=${encodeURIComponent(url)}`), { url });
  } catch (error) {
    link.error = error.message;
  }
  link.pending = false;
  if (address() !== url) return;
  if (link.projects?.length && !inProject(link)) choose({ project: link.projects[0] });
  drawBox();
  $('announce').textContent = link.error ?? `${nameOf(link)}: ${link.title}`;
}

const nameOf = (link) => `${link.kind === 'pull' ? 'Pull request' : 'Issue'} #${link.number}`;
const STARTS = {
  pull: [
    ['Review it', 'Review'],
    ['Explain it', 'Explain'],
  ],
  issue: [
    ['Repair it', 'Repair'],
    ['Explain it', 'Explain'],
  ],
};

function goesAlong(link) {
  if (link.kind === 'issue') return 'Its text and comments go along with your message.';
  if (inProject(link))
    return `It opens in a separate copy of ${projectNow()}. You are asked before anything there is changed.`;
  return link.projects.length
    ? `Only its text goes along. Choose the project ${link.projects[0]} to work on its files.`
    : `Only its text goes along, because no project here is ${link.repo}.`;
}

export function drawLink() {
  const box = $('link');
  for (const gone of refused) if (!$('text').value.includes(gone)) refused.delete(gone); // pasted again, it is read again
  const url = address();
  const link = now();
  if (url && !known.has(url)) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (address() === url && !known.has(url)) read(url);
    }, 400);
  }
  box.hidden = !link;
  const sign = JSON.stringify([link, projectNow(), $('text').value.trim() === url]);
  if (box.dataset.sign === sign) return;
  box.dataset.sign = sign;
  if (!link) return box.replaceChildren();
  const drop = h(
    'button',
    {
      type: 'button',
      class: 'b plain only',
      'aria-label': 'Send only the address',
      title: 'Send only the address',
      onclick: () => {
        refused.add(url);
        drawBox();
        $('text').focus();
      },
    },
    icon('close'),
  );
  if (link.error)
    return box.replaceChildren(
      h(
        'div',
        {},
        h('p', { class: 'error' }, spoken(link.error)),
        h('p', { class: 'quiet small' }, 'The message can still be sent, with the address only.'),
        h(
          'button',
          {
            type: 'button',
            class: 'linkish',
            onclick: () => {
              known.delete(url);
              drawBox();
            },
          },
          'Try again',
        ),
      ),
      drop,
    );
  if (!link.id) return box.replaceChildren(h('p', { class: 'quiet small' }, 'Reading it on GitHub…'), drop);
  const starts =
    $('text').value.trim() === url && !link.room
      ? h(
          'div',
          { class: 'link-starts' },
          STARTS[link.kind].map(([words, text]) =>
            h(
              'button',
              { type: 'button', class: 'b', onclick: () => write(`${text} ${nameOf(link).toLowerCase()}: ${url}`) },
              words,
            ),
          ),
        )
      : '';
  box.replaceChildren(
    h(
      'div',
      {},
      h('p', { class: 'link-title', dir: 'auto' }, visible(link.title)),
      h(
        'p',
        { class: 'quiet small' },
        brand('github', 'in'),
        [
          nameOf(link),
          link.repo,
          link.draft && link.state === 'open' ? 'draft' : link.state,
          link.author && `by ${link.author}`,
          link.comments ? `${link.comments} ${link.comments === 1 ? 'comment' : 'comments'}` : '',
        ]
          .filter(Boolean)
          .join(' · '),
      ),
      link.room
        ? h('p', {}, 'There is a conversation with it already. ', h('a', { href: `#room=${link.room}` }, 'Open it'))
        : h('p', { class: 'quiet small' }, goesAlong(link)),
      starts,
    ),
    drop,
  );
}

/* ---------- a review that goes back ---------- */

const kept = new Map(); // pull request: what was changed in the dialog and not sent yet

const wordsOf = (f) => [f.title, f.why, f.fix && `Suggested repair: ${f.fix}`].filter(Boolean).join('\n\n');

export async function openReview(p) {
  const heading = `Review of #${p.number}`;
  const note = h('p', { class: 'quiet small', role: 'status' }, 'Looking at the findings and at GitHub…');
  const box = dialog(heading, note, h('div', { class: 'acts' }, cancel()));
  let seen;
  try {
    seen = await api(`/api/pulls/${p.id}/review`);
  } catch (error) {
    if (box.open && note.isConnected)
      dialog(
        heading,
        h('p', { class: 'error', role: 'alert' }, spoken(error.message)),
        h(
          'div',
          { class: 'acts' },
          h('button', { type: 'button', class: 'b main', onclick: () => openReview(p) }, 'Try again'),
        ),
      );
    return;
  }
  if (!box.open || !note.isConnected) return;
  const typed = kept.get(p.id) ?? { text: seen.text, words: new Map(), off: new Set() };
  kept.set(p.id, typed);
  const request = crypto.randomUUID();
  const stale = !seen.current
    ? 'This is for an earlier commit. Start a new conversation from the pull request to review its new state.'
    : !seen.open
      ? 'The pull request is closed. A review can still be sent.'
      : '';
  const send = h('button', { type: 'submit', class: 'b main' }, `Send as ${seen.login}`);
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const text = h('textarea', {
    name: 'text',
    rows: 3,
    maxlength: 20000,
    dir: 'auto',
    oninput: () => {
      typed.text = text.value;
      count();
    },
  });
  text.value = typed.text;
  const rows = seen.findings.map((f, i) => {
    const on = h('input', {
      type: 'checkbox',
      checked: !typed.off.has(f.id),
      'aria-labelledby': `place-${i}`,
      onchange: () => {
        on.checked ? typed.off.delete(f.id) : typed.off.add(f.id);
        words.disabled = !on.checked;
        count();
      },
    });
    const words = h('textarea', {
      rows: 6,
      maxlength: 20000,
      dir: 'auto',
      disabled: !on.checked,
      'aria-labelledby': `place-${i}`,
      oninput: () => {
        typed.words.set(f.id, words.value);
        count();
      },
    });
    words.value = typed.words.get(f.id) ?? wordsOf(f);
    return {
      f,
      on,
      words,
      el: h(
        'li',
        {},
        h(
          'label',
          { class: 'pick' },
          on,
          h(
            'span',
            { id: `place-${i}`, class: 'mono' },
            f.path ? visible(`${f.path}${f.line ? `:${f.line}` : ''}`) : 'No place named',
          ),
        ),
        words,
        f.inside
          ? ''
          : h(
              'p',
              { class: 'quiet small' },
              'GitHub takes no remark there, because the pull request does not change that line. It goes into the text.',
            ),
      ),
    };
  });
  const picked = () => rows.filter((r) => r.on.checked && r.words.value.trim());
  const count = () => {
    send.disabled = !seen.current || !(text.value.trim() || picked().length);
  };
  const form = h(
    'form',
    { method: 'dialog', class: 'pull-form review-form' },
    stale ? h('p', { class: 'pull-careful' }, stale) : '',
    h('label', { class: 'f' }, 'Text', text),
    rows.length
      ? h(
          'section',
          {},
          h('h3', {}, rows.length === 1 ? 'One finding' : `${rows.length} findings`),
          h(
            'ul',
            { class: 'review-found' },
            rows.map((r) => r.el),
          ),
        )
      : h(
          'p',
          { class: 'quiet small' },
          'There are no open findings in this conversation. Write the review yourself, or ask the crew to check the pull request first.',
        ),
    h(
      'div',
      { class: 'pull-end' },
      h(
        'p',
        {},
        `This posts one review on ${seen.repo}, as `,
        h('strong', {}, seen.login),
        ', with the words above. People there are told.',
      ),
      h('p', { class: 'quiet small' }, 'It is a comment. It never approves the pull request or asks for changes.'),
    ),
    error,
    h('div', { class: 'acts' }, cancel(), send),
  );
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (send.disabled) return;
    send.disabled = true;
    error.hidden = true;
    try {
      const done = await api(`/api/pulls/${p.id}/review`, {
        head: seen.head,
        text: text.value,
        findings: picked().map(({ f, words }) => ({ path: f.path, line: f.line, end: f.end, text: words.value })),
        request_id: request,
      });
      kept.delete(p.id);
      hooks.refresh();
      dialog(
        'The review is sent',
        h('p', {}, `It stands on pull request #${done.number}.`),
        h(
          'div',
          { class: 'acts' },
          h('a', { class: 'b', href: done.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open on GitHub'),
        ),
      );
    } catch (problem) {
      error.replaceChildren(...spoken(problem.message));
      error.hidden = false;
      error.scrollIntoView({ block: 'nearest' });
      count();
    }
  });
  count();
  dialog([brand('github'), heading], form);
  text.focus();
}
