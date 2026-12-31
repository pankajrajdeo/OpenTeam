// What others ask for and nobody has said yes to: a colleague's message in a project channel, a comment or label on GitHub.
// Shown under "At work" and on the tab "Work" of its project. Nothing starts before "Run".
import { h, icon } from '../parts/element.js';
import { brand } from '../parts/brand.js';
import { busy, button, submit } from '../parts/button.js';
import { cancel, close, dialog } from '../parts/dialog.js';
import { form } from '../parts/field.js';
import { keyed } from '../parts/keyed.js';
import { row } from '../parts/row.js';
import { clamped } from '../parts/clamped.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { hooks } from '../app/hooks.js';
import { hrefOf } from '../app/address.js';
import { say, sayBad } from './said.js';
import { CHAT } from './conversation/talk.js';

// Those that want something from the person: to be run or ignored, or an answer to GitHub that was not sent.
export const forYou = (project) =>
  (app.waiting ?? []).filter(
    (w) => (w.state === 'waiting' || (w.kind === 'github' && !w.replied)) && (!project || w.project === project),
  );

async function decide(el, item, choice, leave) {
  await busy(el, async () => {
    const gone = choice === 'back' ? null : leave?.();
    let done = true;
    try {
      await api(`/api/waiting/${item.id}`, { do: choice });
    } catch (error) {
      done = false;
      if (gone) gone.back(error.message);
      else sayBad(error.message);
    }
    if (gone && done) await gone.done();
    else await hooks.reload();
    if (!done) return;
    if (choice === 'ignore') say(`What ${item.who} asked is ignored.`, () => decide(el, item, 'back'));
    else if (choice === 'run') say(`The team works on what ${item.who} asked.`);
  });
}

async function answer(item) {
  let found;
  try {
    found = await api(`/api/waiting/${item.id}/reply`);
  } catch (error) {
    sayBad(error.message);
    return;
  }
  const id = crypto.randomUUID();
  dialog(
    `Send the answer to #${found.number}`,
    form(
      async () => {
        await api(`/api/waiting/${item.id}/reply`, { text: found.text, request_id: id });
        close();
        await hooks.reload();
      },
      h(
        'p',
        {},
        `This is posted as a comment on ${found.repo}, under your GitHub account. Whoever can read the issue can read it.`,
      ),
      h('pre', { class: 'skill-text', tabindex: '0', 'aria-label': 'The comment', dir: 'auto' }, found.text),
      h('div', { class: 'acts' }, cancel(), submit('Send comment')),
    ),
  );
}

// What is asked, who asks, and the two answers. `title` is said in one line, `about` is the text with its link, `acts` the buttons.
export function asked(item, leave = null) {
  const github = item.kind === 'github';
  const where = github ? `on GitHub, #${item.number}` : `in ${CHAT[item.door]}`;
  const run = button('Run', (e) => decide(e.currentTarget, item, 'run', leave), {
    class: 'low',
    'aria-label': `Run what ${item.who} asked`,
  });
  const drop = button('Ignore', (e) => decide(e.currentTarget, item, 'ignore', leave), {
    class: 'low',
    'aria-label': `Ignore what ${item.who} asked`,
  });
  const after = [
    item.room ? h('a', { class: 'b low', href: hrefOf(item.room) }, 'Open') : '',
    item.replied
      ? ''
      : app.me?.device
        ? h('span', { class: 'small quiet' }, 'Send the answer from the computer.')
        : button('Send the answer…', () => answer(item), { class: 'low' }),
  ];
  return {
    github,
    title: `${item.who} asks ${where}`,
    about: [
      clamped(`asked-${item.id}`, item.text),
      item.notes?.length
        ? h('span', { class: 'care' }, icon('warn'), `Read this one with care. ${item.notes.join(' ')}`)
        : '',
      item.url ? h('a', { href: item.url, target: '_blank', rel: 'noopener noreferrer' }, item.title || item.url) : '',
    ],
    acts:
      item.state !== 'waiting'
        ? after
        : app.me?.device
          ? h('span', { class: 'small quiet' }, 'Decide this on your computer.')
          : [drop, run],
  };
}

export function line(item) {
  const { github, title, about, acts } = asked(item);
  return row({
    front: brand(github ? 'github' : item.door),
    title: `${title} · ${item.project}`,
    about,
    end: h('span', { class: 'acts' }, acts),
  });
}

// A section with its rows; `update` takes the items.
export function waitingPart(title = 'Asked by others') {
  const list = h('ul', { class: 'rows waiting-rows' });
  const el = h(
    'section',
    {},
    h('h2', {}, title),
    h(
      'p',
      { class: 'quiet small' },
      'Nothing here runs until you say so. It then runs with your rights in that place.',
    ),
    list,
  );
  el.update = (items) => {
    el.hidden = !items.length;
    keyed(
      list,
      items.map((w) => ({ key: String(w.id), sign: `${w.state}${w.replied}`, make: () => line(w) })),
    );
  };
  return el;
}
