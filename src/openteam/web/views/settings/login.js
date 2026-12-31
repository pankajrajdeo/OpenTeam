// The dialogs of an account: signing in, adding one, removing one.
import { h } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { label, list } from '../../parts/words.js';
import { button, submit, submitForGood } from '../../parts/button.js';
import { field, form } from '../../parts/field.js';
import { choices } from '../../parts/choice.js';
import { state } from '../../parts/state.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { logins, readUsage, usage } from './limits.js';
import { referenceLine } from './reference.js';

export const post = (path, body) => api(path, body ?? {});
export async function changed() {
  await Promise.all([readUsage(), logins.load()]);
  await hooks.reload();
}

const input = (name, props = {}) => h('input', { name, autocomplete: 'off', spellcheck: 'false', ...props });
// A key field. A reference to 1Password or AWS Secrets Manager can stand in it, and can be checked.
const keyField = (words, name, hint = '') => {
  const control = input(`key:${name}`, { type: 'password', autocomplete: 'new-password' });
  const el = field(words, control, hint);
  el.append(referenceLine(control));
  return el;
};
const kept = () =>
  ({ keychain: 'in the Keychain of this Mac', 'secret-service': 'in the keyring of this computer' })[
    logins.data?.keys?.how
  ] ?? 'in a file that only you can read';

// Follows the sign-in that runs: its link, its code, and the way to a terminal when the program wants a code.
async function follow(agent) {
  const said = h('p', { role: 'status' }, state('doing', 'Starting'));
  const link = h('p', {});
  const code = h('p', { class: 'code-shown', hidden: true });
  const wants = h(
    'div',
    { class: 'stacked', hidden: true },
    h(
      'p',
      { class: 'quiet small' },
      `Does that page show a code? Give it to ${agent} itself: a Terminal window opens, and it signs in there.`,
    ),
    h(
      'div',
      {},
      button('Finish in Terminal', () =>
        post('/api/logins/terminal').catch((error) =>
          said.replaceChildren(h('span', { class: 'error' }, error.message)),
        ),
      ),
    ),
  );
  const end = h('div', { class: 'acts' }, cancel());
  const began = Date.now();
  const view = dialog(`Sign in to ${agent}`, h('div', { class: 'stacked' }, said, link, code, wants, end));
  let done = false;
  view.addEventListener(
    'close',
    async () => {
      if (!done) {
        done = true;
        await post('/api/logins/cancel').catch(() => {});
      }
    },
    { once: true },
  );
  while (view.open && !done) {
    const flow = await api('/api/logins/flow').catch((error) => ({ state: 'failed', message: error.message }));
    if (!view.open) return;
    if (flow.state === 'waiting') {
      said.replaceChildren(
        state(
          'doing',
          flow.terminal
            ? 'Finish in the Terminal window that opens'
            : flow.url
              ? 'Waiting for you to finish on the sign-in page'
              : Date.now() - began > 4000
                ? 'Finish in the browser window that opens'
                : 'Starting',
        ),
      );
      if (flow.url && !link.firstChild)
        link.append(
          h(
            'a',
            { href: flow.url, target: '_blank', rel: 'noopener noreferrer', class: 'b main' },
            'Go to the sign-in',
          ),
          h('span', { class: 'quiet small' }, ` ${new URL(flow.url).host}`),
        );
      code.replaceChildren(...(flow.code ? ['Write this code there: ', h('code', {}, flow.code)] : []));
      code.hidden = !flow.code;
      wants.hidden = !flow.paste;
      link.hidden = flow.terminal;
    } else {
      done = true;
      for (const el of [link, code, wants]) el.remove();
      said.replaceChildren(
        flow.state === 'done'
          ? state('done', 'You are signed in')
          : flow.state === 'cancelled'
            ? 'The sign-in was cancelled.'
            : h('span', { class: 'error' }, `The sign-in did not finish. ${flow.message}`),
      );
      end.replaceChildren(button('Close', close));
      end.firstChild.focus();
      await changed();
      return;
    }
    await new Promise((r) => {
      setTimeout(r, 700);
    });
  }
}

async function start(agent, path, body) {
  const answer = await post(path, body);
  if (answer.state === 'done') {
    close();
    await changed();
  } else follow(label(agent.name));
}
export const signAgain = (agent, login) =>
  start(agent, '/api/logins/again', { harness: agent.name, account: login.account });

/* ---------- a new one ---------- */

const HOW = {
  subscription: ['Claude subscription', 'Pro, Max, Team or Enterprise'],
  bedrock: ['Company account on AWS Bedrock'],
  api: ['Anthropic Console', 'Paid by use, with an API key or a sign-in'],
  vertex: ['Google Vertex'],
};
const MARK = { subscription: 'claude', bedrock: 'aws', api: 'anthropic', vertex: 'googlecloud' };

function cloud(k, take) {
  const bedrock = k === 'bedrock';
  const all = logins.data;
  const models = ['opus', 'sonnet', 'haiku'].map((f) =>
    input(`model:${f}`, { placeholder: bedrock ? `us.anthropic.claude-${f}-…` : `claude-${f}-…` }),
  );
  const more = [
    field(
      'Sign-in command (optional)',
      input('refresh', {
        placeholder: bedrock ? 'aws sso login --profile my-profile' : 'gcloud auth application-default login',
      }),
      'Claude Code runs it when the sign-in has expired.',
    ),
    ...(bedrock
      ? [
          field('Command that prints credentials', input('export')),
          field('Endpoint address', input('base_url', { placeholder: 'https://…' })),
          h('label', { class: 'pick' }, h('input', { type: 'checkbox', name: 'mantle' }), 'Use the Mantle endpoint'),
        ]
      : []),
  ];
  return [
    all.settings.length
      ? h(
          'div',
          { class: 'note' },
          h('p', {}, 'It works in the terminal already? Take the settings from there.'),
          all.settings.map((folder) => button(`From ${folder}`, () => take(folder))),
        )
      : '',
    field(
      'Region',
      input('region', { placeholder: bedrock ? 'us-east-1' : 'global', pattern: '[a-z0-9\\-]*' }),
      bedrock ? 'May stay empty when the profile names a region.' : 'global, eu, us, or a region such as us-east5.',
    ),
    bedrock
      ? [
          field(
            'AWS profile (optional)',
            input('profile', { list: 'aws-profiles' }),
            all.profiles.length ? '' : 'No AWS profile was found on this computer.',
          ),
          h(
            'datalist',
            { id: 'aws-profiles' },
            all.profiles.map((p) => h('option', { value: p })),
          ),
        ]
      : field('Google Cloud project', input('project', { placeholder: 'my-project' })),
    h(
      'fieldset',
      { class: 'stacked' },
      h('legend', {}, 'Models'),
      h(
        'p',
        { class: 'quiet small' },
        bedrock
          ? 'The ids or ARNs that your company allows. Fill in at least one. Haiku is used for small side jobs.'
          : 'The model ids that your project may use.',
      ),
      field('Opus', models[0]),
      field('Sonnet', models[1]),
      field('Haiku', models[2]),
    ),
    bedrock
      ? h(
          'details',
          {},
          h('summary', {}, 'A key instead of a profile'),
          h(
            'div',
            { class: 'stacked' },
            h(
              'p',
              { class: 'quiet small' },
              `A profile with single sign-on is safer: then nothing is saved. Keys are kept ${kept()} and are not shown again. A key can also be a reference, such as op://vault/item/field.`,
            ),
            keyField('Bedrock API key', 'AWS_BEARER_TOKEN_BEDROCK'),
            keyField('Or access key ID', 'AWS_ACCESS_KEY_ID'),
            keyField('Secret access key', 'AWS_SECRET_ACCESS_KEY'),
            keyField('Session token (if your key has one)', 'AWS_SESSION_TOKEN'),
          ),
        )
      : '',
    h('details', {}, h('summary', {}, 'More'), h('div', { class: 'stacked' }, more)),
    bedrock && !all.aws
      ? h(
          'p',
          { class: 'quiet small' },
          'The aws command is not installed here. Single sign-on needs it: ',
          h('code', {}, 'brew install awscli'),
        )
      : '',
  ]
    .flat(2)
    .filter(Boolean);
}

export function addLogin(agent, organization = false) {
  const several = agent.kinds.length > 1 && !organization;
  let kind = 'subscription';
  let taken = null; // the folder whose settings are taken over
  const inside = h('div', { class: 'stacked' });
  const said = h('p', { class: 'small', role: 'status', hidden: true });

  async function take(folder) {
    try {
      const found = await post('/api/logins/takeover', { folder });
      if (found.kind !== kind) {
        how.querySelectorAll('input')[agent.kinds.indexOf(found.kind)]?.click();
      }
      const set = (n, v) => {
        const el = inside.querySelector(`[name="${n}"]`);
        if (el && v) el.value = v;
      };
      for (const key of ['region', 'profile', 'refresh', 'export', 'project', 'base_url']) set(key, found[key]);
      for (const [family, model] of Object.entries(found.models)) set(`model:${family}`, model);
      taken = folder;
      said.textContent = `Taken from ${folder}.${found.keys.length ? ` Its saved keys (${found.keys.join(', ')}) are copied when you add the account, and are not shown.` : ''}`;
    } catch (error) {
      said.textContent = error.message;
    }
    said.hidden = false;
  }

  const draw = () => {
    taken = null;
    said.hidden = true;
    const ways = agent.ways.filter((w) => w.id !== 'console');
    const way = h('input', { type: 'hidden', name: 'way', value: ways[0]?.id });
    inside.replaceChildren(
      ...(kind === 'api'
        ? [
            keyField(
              'API key (optional)',
              'ANTHROPIC_API_KEY',
              `Leave it empty to sign in on the page of the Console. A key is kept ${kept()} and is not shown again. It can also be a reference, such as op://vault/item/field.`,
            ),
          ]
        : kind !== 'subscription'
          ? cloud(kind, take)
          : [
              ways.length > 1
                ? h(
                    'fieldset',
                    {},
                    h('legend', {}, 'How to sign in'),
                    way,
                    choices(
                      'How to sign in',
                      ways.map((w) => [w.id, w.label]),
                      way.value,
                      (v) => {
                        way.value = v;
                      },
                    ),
                  )
                : '',
              agent.organizations
                ? field(
                    'Email (optional)',
                    input('email', { type: 'email', autocomplete: 'email' }),
                    'Filled in on the sign-in page for you.',
                  )
                : '',
              organization
                ? h(
                    'p',
                    {},
                    'The sign-in page asks which organization to use. Choose the other one there. Both accounts then stay, side by side.',
                  )
                : '',
            ].filter(Boolean)),
    );
  };
  const how = several
    ? h(
        'details',
        { class: 'more' },
        h('summary', {}, 'My company pays another way'),
        h(
          'fieldset',
          {},
          h('legend', {}, 'How do you pay for Claude?'),
          choices(
            'How do you pay for Claude?',
            agent.kinds.map((k) => [k, [brand(MARK[k], 'in'), HOW[k][0]], HOW[k][1]]),
            kind,
            (k) => {
              kind = k;
              draw();
            },
          ),
        ),
      )
    : '';
  draw();
  dialog(
    [brand(agent.name), organization ? 'Use another organization' : `Add a ${label(agent.name)} account`],
    form(
      async (values) => {
        const body = { harness: agent.name, kind, models: {}, keys: {} };
        for (const [key, value] of values) {
          const [group, rest] = key.split(':');
          if (!value.trim() || key.startsWith('choice-')) continue;
          if (rest) body[group === 'key' ? 'keys' : 'models'][rest] = value.trim();
          else body[key] = value.trim();
        }
        if (taken) body.takeover = taken;
        await start(agent, '/api/logins', body);
      },
      how,
      field(
        'Name of this account',
        input('name', {
          required: true,
          maxlength: 24,
          pattern: '[a-z][a-z0-9\\-]*',
          placeholder: organization ? 'lab…' : 'work…',
          title: 'Small letters, digits and hyphens, beginning with a letter',
        }),
        'Your own short word for it, in small letters.',
      ),
      said,
      inside,
      h('div', { class: 'acts' }, cancel(), submit('Go on')),
    ),
  );
}

export function removeLogin(agent, login) {
  const members =
    usage.data?.harnesses.find((a) => a.name === agent.name)?.logins.find((l) => l.account === login.account)
      ?.members ?? [];
  dialog(
    `Remove the account ${login.name}?`,
    form(
      async () => {
        await post('/api/logins/remove', { harness: agent.name, account: login.account });
        close();
        await changed();
      },
      h(
        'p',
        {},
        login.own
          ? 'OpenTeam deletes the folder it made for it, with the sessions kept there. To use the account again, you sign in again.'
          : 'OpenTeam forgets it. Its folder was made elsewhere and stays as it is.',
      ),
      members.length
        ? h(
            'p',
            {},
            `${list(members.map(label))} ${members.length === 1 ? 'goes' : 'go'} on with the account your team uses.`,
          )
        : '',
      h('div', { class: 'acts' }, cancel(), submitForGood('Remove account')),
    ),
  );
}
