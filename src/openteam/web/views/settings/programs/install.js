// Getting a program that is not on this computer: says what is run and from whom, runs it after a yes, and goes on to its sign-in.
// The address of the installer comes from the server and is only shown. What is sent back is the name of the program.
import { h } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { button, mainButton, submit } from '../../../parts/button.js';
import { form } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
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

async function follow(p) {
  const began = Date.now() / 1000;
  const said = h('p', { role: 'status' }, state('doing', `Installing ${p.label}`));
  const view = dialog(
    [brand(p.name), `Install ${p.label}`],
    h(
      'div',
      { class: 'stacked' },
      said,
      h(
        'p',
        { class: 'quiet small' },
        'It loads a few hundred megabytes, so this can take some minutes. Running for ',
        h('span', { 'data-since': began }, '0 s'),
        '.',
      ),
      h('div', { class: 'acts' }, button('Stop', close)),
    ),
  );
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
    await new Promise((r) => {
      setTimeout(r, 800);
    });
  }
}

function end(p, now) {
  const next =
    now.state === 'done' && signedOut(p.name)
      ? mainButton('Sign in', () => signIn(p.name))
      : now.state === 'done'
        ? mainButton('Close', close)
        : mainButton('Try again', () => ask(p));
  dialog(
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
  next.focus();
}

export function ask(p) {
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
        `${p.label} is the program of ${p.maker} for a ${p.plan} subscription. OpenTeam runs the installer that ${p.maker} publishes. It puts ${p.label} into your home folder and needs no administrator password.`,
      ),
      h(
        'dl',
        { class: 'facts' },
        h('dt', {}, 'From'),
        h('dd', {}, p.maker),
        h('dt', {}, 'What is run'),
        h('dd', { class: 'mono small' }, p.address),
      ),
      h(
        'p',
        { class: 'small' },
        h('a', { href: p.page, target: '_blank', rel: 'noopener noreferrer' }, `What ${p.maker} says about it`),
      ),
      h('div', { class: 'acts' }, cancel(), submit(`Install ${p.label}`)),
    ),
  );
}
