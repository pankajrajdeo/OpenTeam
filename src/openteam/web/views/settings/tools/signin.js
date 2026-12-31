// Signing in to a tool server. The person does it on the page of the service, in another tab, and this dialog waits for it.
import { h, icon } from '../../../parts/element.js';
import { button, copyButton, submit } from '../../../parts/button.js';
import { field, form } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { attempt, changed, known, markOf, nameOf, show } from './data.js';

const safe = (url) => /^https:\/\/|^http:\/\/(127\.0\.0\.1|localhost)[:/]/.test(url);

// Client ID and secret, for a service that does not know OpenTeam by itself.
export const opens = (title, at) =>
  h('a', { class: 'b', href: at, target: '_blank', rel: 'noopener noreferrer' }, `Open ${title}`, icon('right', 's'));

export function clientFields(now, { steps, scope: asked, url, title, at } = {}) {
  const back = h('code', { class: 'copied' }, '…');
  const line = h('div', { class: 'copyline' }, back);
  api(`/api/tools/return-address?url=${encodeURIComponent(url ?? now?.url ?? '')}`).then(
    ({ url }) => {
      back.textContent = url;
      line.append(copyButton(url));
    },
    (error) => {
      back.textContent = error.message;
    },
  );
  const id = h('input', { name: 'client-id', value: now?.client ?? '', autocomplete: 'off', spellcheck: 'false' });
  const secret = h('input', {
    name: 'client-secret',
    type: 'password',
    autocomplete: 'new-password',
    placeholder: now?.client ? 'Saved. Leave empty to keep it.' : '',
  });
  const scope = h(
    'textarea',
    { name: 'client-scope', rows: 3, autocomplete: 'off', spellcheck: 'false', class: 'mono' },
    now?.scope ?? asked ?? '',
  );
  return {
    box: [
      at ? h('div', {}, opens(title, at)) : '',
      steps
        ? h(
            'ol',
            { class: 'small clientsteps' },
            steps.map((s) => h('li', {}, s)),
          )
        : h(
            'p',
            { class: 'small quiet' },
            'Register an app at the service. Most have it in their settings under Developer, Apps or OAuth. Give it this return address, then copy the client ID and the secret from there.',
          ),
      h('div', { class: 'f' }, h('span', { class: 'label' }, 'Return address'), line),
      field('Client ID', id),
      field('Client secret (if the service gave you one)', secret),
      h(
        'details',
        {},
        h('summary', {}, 'What members may do there'),
        field('Scopes', scope, 'At most this, with a space between two. Empty asks for everything the service has.'),
      ),
    ],
    value: () =>
      id.value.trim() || secret.value
        ? { id: id.value.trim(), secret: secret.value.trim(), scope: scope.value.trim().split(/\s+/).join(' ') }
        : {},
  };
}

function ownClient(tool, why, then) {
  const fields = clientFields(tool);
  dialog(
    headOf(tool),
    form(
      async () => {
        const client = fields.value();
        await api('/api/tools', {
          name: tool.name,
          was: tool.name,
          about: tool.about,
          free: tool.free,
          headers: Object.fromEntries(tool.keys.map((k) => [k, ''])),
          client,
        });
        await changed();
        signIn(known(tool.name) ?? tool, then);
      },
      h('p', {}, why),
      ...fields.box,
      h('div', { class: 'acts' }, cancel(), submit('Save and sign in')),
    ),
  );
}

const headOf = (tool) => [markOf(tool), `Sign in to ${nameOf(tool)}`];

// `then` gets its name when the sign-in is done; else its page is shown.
export async function signIn(tool, then = show) {
  const box = h(
    'div',
    { class: 'stacked' },
    h('p', { role: 'status' }, state('doing', 'Asking the service how to sign in')),
    h('div', { class: 'acts' }, cancel()),
  );
  dialog(headOf(tool), box);
  const stop = (message) =>
    box.replaceChildren(
      h('p', { class: 'error', role: 'alert' }, message),
      h(
        'div',
        { class: 'acts' },
        button('Try again', () => signIn(tool, then)),
      ),
    );
  const here = () => box.isConnected && box.closest('dialog').open;
  let way;
  try {
    way = await api(`/api/tools/${tool.name}/signin`, {});
  } catch (error) {
    if (!here()) return;
    if (error.code === 'own_client') ownClient(tool, error.message, then);
    else stop(error.message);
    return;
  }
  if (!here()) return;
  if (!safe(way.open)) {
    stop('The service gave an address for the sign-in that is not safe to open. OpenTeam did not open it.');
    return;
  }
  const wait = h('p', { class: 'quiet small', role: 'status' });
  const go = h(
    'a',
    {
      class: 'b main',
      href: way.open,
      target: '_blank',
      rel: 'noopener noreferrer',
      onclick: () => {
        wait.replaceChildren(state('doing', 'Waiting for you to finish there'));
      },
    },
    [`Continue to ${way.at}`, icon('right', 's')],
  );
  box.replaceChildren(
    h(
      'p',
      {},
      'You sign in on the service’s own page and come back here. OpenTeam does not see your password. Go on only if ',
      h('strong', {}, way.at),
      ' is the page you expect.',
    ),
    wait,
    h('div', { class: 'acts' }, cancel(), go),
  );
  go.focus();
  while (here()) {
    await new Promise((done) => {
      setTimeout(done, 1500);
    });
    const now = await api('/api/tools').catch(() => null);
    if (!here()) return;
    if (now?.find((t) => t.name === tool.name)?.signed !== 'in') continue;
    wait.replaceChildren(state('doing', 'Signed in. Asking what it can do'));
    await attempt(tool.name);
    if (here()) {
      close();
      then(tool.name);
    }
    return;
  }
}
