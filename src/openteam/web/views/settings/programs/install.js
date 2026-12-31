// Getting a program that is not on this computer: says from whom it is downloaded and what is checked, installs it after a yes, and goes on
// to its sign-in. The server decides what is fetched and checked and only says it; what is sent back is the name of the program.
import { h } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { button, mainButton, submit } from '../../../parts/button.js';
import { form } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { size } from '../../../parts/words.js';
import { logins } from '../limits.js';
import { changed, post, signAgain } from '../login.js';

export const missing = () => logins.data?.missing ?? [];
export const signedOut = (name) => {
  const own = logins.data?.harnesses.find((a) => a.name === name)?.logins ?? [];
  return own.length > 0 && own.every((l) => l.identity?.signed_in === false);
};
// The account a program has in the Terminal too. `done` is called when the page knows more.
export const signIn = (name) =>
  signAgain(
    logins.data.harnesses.find((a) => a.name === name),
    { account: null },
  );

// What the page says of each stage, as the server names it. The figures of a download are apart from it: they change at every poll.
const STAGES = {
  looking: (p) => `Looking up the newest version of ${p.label}`,
  downloading: (p) => `Downloading ${p.label}`,
  checking: (p) => `Checking that it is the file of ${p.maker}`,
  installing: (p) => `Putting ${p.label} in place`,
};

async function follow(p) {
  const began = Date.now() / 1000;
  const words = document.createTextNode('');
  const said = h('p', { role: 'status' }, state('doing', words)); // written only when the stage changes, so that it is read once
  const figures = h('span', { class: 'figs', 'aria-hidden': 'true' });
  const bar = h('progress', { max: 1, 'aria-label': `Downloading ${p.label}`, hidden: true });
  let stage = '';
  const show = (now = { stage: 'looking' }) => {
    if (now.stage !== stage) {
      stage = now.stage;
      words.data = (STAGES[stage] ?? STAGES.looking)(p);
    }
    const loading = stage === 'downloading' && now.total;
    bar.hidden = !loading;
    if (loading) bar.value = now.received / now.total;
    figures.textContent =
      stage === 'downloading' ? `${size(now.received)}${now.total ? ` of ${size(now.total)}` : ''}. ` : '';
  };
  show();
  const view = dialog(
    [brand(p.name), `Install ${p.label}`],
    h(
      'div',
      { class: 'stacked' },
      said,
      bar,
      h(
        'p',
        { class: 'quiet small' },
        figures,
        'Running for ',
        h('span', { 'data-since': began }, '0 s'),
        '. Stop leaves nothing installed.',
      ),
      h('div', { class: 'acts' }, button('Stop', close)),
    ),
  );
  view.querySelector('.acts button')?.focus();
  let done = false;
  view.addEventListener(
    'close',
    async () => {
      if (!done) {
        done = true;
        await post('/api/programs/cancel').catch(() => {});
      }
    },
    { once: true },
  );
  while (view.open && !done) {
    const now = await api('/api/programs/flow').catch(() => null); // a moment without an answer ends nothing
    if (!view.open || done) return;
    if (now && now.state !== 'working') {
      done = true;
      await changed();
      if (view.open) end(p, now);
      return;
    }
    if (now) show(now);
    await new Promise((r) => {
      setTimeout(r, 800);
    });
  }
}

function end(p, now) {
  // The row that began it is drawn again meanwhile: when the question is closed the focus goes back to its button, if it is still there.
  const back = () => {
    if (!document.activeElement || document.activeElement === document.body || box.contains(document.activeElement))
      document.querySelector(`button[aria-label="Install ${p.label}"]`)?.focus();
  };
  const next =
    now.state === 'done' && signedOut(p.name)
      ? mainButton('Sign in', () => signIn(p.name))
      : now.state === 'done'
        ? mainButton('Close', close)
        : mainButton('Try again', () => ask(p));
  const box = dialog(
    [brand(p.name), now.state === 'done' ? `${p.label} is installed` : `${p.label} was not installed`],
    h(
      'div',
      { class: 'stacked' },
      now.state === 'done'
        ? h(
            'p',
            { role: 'status' },
            signedOut(p.name)
              ? `Now sign in once with your ${p.plan} account. The sign-in page is that of ${p.maker}.`
              : 'It is ready.',
          )
        : h('p', { class: 'error', role: 'alert' }, now.message || 'The installation was stopped.'),
      now.state === 'done'
        ? ''
        : h(
            'p',
            {},
            h('a', { href: p.page, target: '_blank', rel: 'noopener noreferrer' }, `What ${p.maker} says about it`),
          ),
      h('div', { class: 'acts' }, now.state === 'done' && !signedOut(p.name) ? '' : button('Later', close), next),
    ),
  );
  box.addEventListener('close', () => setTimeout(back), { once: true });
  next.focus();
}

export function ask(p) {
  const no = cancel();
  dialog(
    [brand(p.name), `Install ${p.label}?`],
    form(
      async () => {
        await post('/api/programs/install', { harness: p.name });
        follow(p);
      },
      h(
        'p',
        {},
        `${p.label} is the program of ${p.maker} for a ${p.plan} subscription. OpenTeam downloads it, checks it and only then puts it into your home folder. It needs no administrator password.`,
      ),
      h(
        'dl',
        { class: 'facts' },
        h('dt', {}, 'Downloaded from'),
        h('dd', { class: 'mono small' }, p.host),
        h('dt', {}, 'Checked'),
        h('dd', {}, p.checks),
      ),
      h(
        'p',
        { class: 'small' },
        h('a', { href: p.page, target: '_blank', rel: 'noopener noreferrer' }, `What ${p.maker} says about it`),
      ),
      h('div', { class: 'acts' }, no, submit(`Install ${p.label}`)),
    ),
  );
  no.focus();
}
