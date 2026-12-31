// The page of one chat app: the steps to connect it, or how it is connected and what the team may do from there.
import { h } from '../../parts/element.js';
import { beta, betaNote } from '../../parts/beta.js';
import { brand } from '../../parts/brand.js';
import { button, copyButton, iconButton, submitForGood } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { note } from '../../parts/notice.js';
import { state } from '../../parts/state.js';
import { api } from '../../app/server.js';
import { act, address, backTo, line, notYet, part, redraw, source, titled, wrongAt } from './page.js';
import { addToTeam, command, everyMessage, toAdministrator } from './ms-steps.js';

export const channels = source('/api/channels');
const slack = source('/api/channels/slack/channels'); // the channels the app was invited to
const codes = {}; // by app: { code, url }, to link the person
const at = {}; // by app: what is being done now, such as "connect"

export const APPS = {
  slack: {
    name: 'Slack',
    about: 'Direct messages and private channels, with the answers in the thread',
    more: 'You write to OpenTeam in Slack, and your team answers in the thread.',
    what: 'tokens',
  },
  teams: {
    name: 'Microsoft Teams',
    about: 'A chat with your own bot. A preview, for a work or school account',
    more: 'You write to your own bot in a one-to-one chat. This is a preview of Microsoft: it needs a work or school account that may add apps, and what you write while this computer sleeps is lost.',
    what: 'values',
  },
  telegram: {
    name: 'Telegram',
    about: 'A private chat with your own bot',
    more: 'You write to your own bot in a private chat. These chats are not encrypted from end to end.',
    what: 'token',
  },
};

// How it is, as a sign and a word.
export const standing = (s) =>
  !s.sdk || !s.configured
    ? state('next', 'Not connected')
    : s.problem || !s.on || !s.running
      ? state('failed', 'Not listening')
      : !s.linked
        ? state('yours', 'Waits for your code')
        : state('done', s.who ? `Connected as ${s.who}` : 'Connected');

const out = (href, text, more = {}) => h('a', { href, target: '_blank', rel: 'noopener noreferrer', ...more }, text);

async function send(name, path, body = {}) {
  at[name] = path;
  redraw();
  await act(name, async () => {
    try {
      const reply = await api(`/api/channels/${name}/${path}`, body);
      channels.data = reply.apps ?? reply;
      if (reply.code) codes[name] = { code: reply.code, url: reply.url };
      if (name === 'slack' && channels.data.slack.linked) slack.load();
    } finally {
      delete at[name];
    }
  });
}

/* ---------- connecting ---------- */

const step = (title, ...content) => h('li', {}, h('h3', {}, title), content);
const secret = (name, words, hint) =>
  field(
    words,
    h('input', {
      type: 'password',
      name,
      class: 'mono',
      autocomplete: 'new-password',
      spellcheck: 'false',
      placeholder: hint,
      required: true,
    }),
  );
const value = (name, words) =>
  field(words, h('input', { name, class: 'mono', autocomplete: 'off', spellcheck: 'false', required: true }));

function connect(name, ...fields) {
  const el = h(
    'form',
    {
      class: 'stacked',
      onsubmit: (e) => {
        e.preventDefault();
        if (!at[name]) send(name, 'connect', Object.fromEntries(new FormData(el)));
      },
    },
    fields,
    wrongAt(name),
    h(
      'div',
      { class: 'acts' },
      h('button', { type: 'submit', class: 'b main', 'aria-busy': at[name] === 'connect' ? 'true' : null }, 'Connect'),
      at[name] === 'connect'
        ? h(
            'span',
            { role: 'status' },
            state('doing', name === 'teams' ? 'Asking Microsoft, up to a minute' : `Asking ${APPS[name].name}`),
          )
        : '',
    ),
  );
  return el;
}

function steps(name, s) {
  const last = step(
    'Link yourself',
    h(
      'p',
      { class: 'quiet' },
      name === 'telegram'
        ? 'After this you get a link that opens your bot.'
        : `After this you get a code to send to OpenTeam in ${APPS[name].name}.`,
    ),
  );
  if (name === 'slack') {
    return h(
      'ol',
      { class: 'howto' },
      step(
        'Create the app',
        h('p', {}, 'Slack opens with everything filled in. Choose your workspace, then press Next and Create.'),
        h('p', {}, out(s.manifest_link, 'Create the Slack app', { class: 'b' })),
        h(
          'details',
          { class: 'more', 'data-key': 'manifest' },
          h('summary', {}, 'If the link does not work'),
          h(
            'div',
            { class: 'stacked' },
            h(
              'p',
              { class: 'quiet' },
              'At api.slack.com/apps press Create New App, From a manifest, JSON, and paste this.',
            ),
            command(JSON.stringify(s.manifest, null, 2)),
          ),
        ),
      ),
      step(
        'Copy the two tokens here',
        h(
          'p',
          {},
          'In Slack, under Basic Information, App-Level Tokens, generate one with the scope connections:write. Then under Install App install it, and copy the Bot User OAuth Token.',
        ),
        connect(name, secret('app_token', 'App-level token', 'xapp-…'), secret('bot_token', 'Bot token', 'xoxb-…')),
        h('p', { class: 'quiet small' }, 'They are kept on this computer and not shown again.'),
      ),
      last,
    );
  }
  if (name === 'teams') {
    return h(
      'ol',
      { class: 'howto' },
      step(
        'Create the bot',
        h(
          'p',
          {},
          'Run these in a terminal, one after the other. They need Node.js 22.12 or later. Sign in with your work or school account.',
        ),
        [
          'npm install -g "@microsoft/teams.cli@>=3.1.0"',
          'teams login',
          'teams app create --name OpenTeam --messaging-mode socket --sign-in-audience myOrg',
        ].map(command),
        h('p', {}, 'The last one prints three values and a link that adds the app to Microsoft Teams. Open the link.'),
        toAdministrator(),
      ),
      step(
        'Copy the three values here',
        connect(
          name,
          value('client_id', 'CLIENT_ID'),
          value('tenant_id', 'TENANT_ID'),
          secret('client_secret', 'CLIENT_SECRET'),
        ),
      ),
      last,
    );
  }
  return h(
    'ol',
    { class: 'howto' },
    step(
      'Make a bot',
      h(
        'p',
        {},
        'Open ',
        out('https://t.me/BotFather', '@BotFather'),
        ' in Telegram (it has a blue check mark), send /newbot and choose a name.',
      ),
    ),
    step(
      'Copy its token here',
      h('p', {}, 'BotFather shows it. Treat it like a password.'),
      connect(name, secret('token', 'Bot token', '123456:ABC…')),
    ),
    last,
  );
}

function linking(name, s) {
  const made = s.code_waiting ? codes[name] : null;
  return part(
    'Link yourself',
    null,
    made
      ? [
          h(
            'p',
            {},
            `Send this to OpenTeam in ${APPS[name].name} within ten minutes.${name === 'slack' ? ' You find OpenTeam there under Apps.' : ''}`,
          ),
          h(
            'div',
            { class: 'copyline' },
            h('code', { class: 'copied large' }, `link ${made.code}`),
            copyButton(`link ${made.code}`),
          ),
          made.url ? h('p', {}, out(made.url, 'Open Telegram and press Start', { class: 'b' })) : '',
          h('p', { role: 'status' }, state('doing', 'Waiting for your message')),
        ]
      : h(
          'p',
          { class: 'quiet' },
          s.code_waiting
            ? 'A code is waiting. If you no longer have it, make a new one.'
            : `Make a code and send it to OpenTeam in ${APPS[name].name}. Whoever sends it is the one person OpenTeam listens to.`,
        ),
    button(made || s.code_waiting ? 'New code' : 'Show a code', () => send(name, 'code')),
  );
}

/* ---------- connected ---------- */

function slackChannels() {
  const { data } = slack;
  const save = (one, change) =>
    act(
      'channels',
      () => api(`/api/channels/slack/channels/${one.id}`, { project: one.project, access: one.access, ...change }),
      slack.load,
    );
  const again = button('Look again', slack.load, { class: 'low' });
  return part(
    'Channels',
    data ? again : null,
    h(
      'p',
      { class: 'quiet' },
      'A private channel can belong to a project. Everyone there can read what is posted; only you can give your team work, by writing @team or the name of a member.',
    ),
    notYet(slack, 'Loading your channels') ?? [
      data.problem ? h('p', { class: 'error', role: 'alert' }, data.problem) : '',
      wrongAt('channels'),
      !data.channels.length && !data.problem
        ? h('p', {}, 'No channel yet. In a private channel in Slack send /invite @OpenTeam, then press Look again.')
        : '',
      !data.projects.length
        ? h('p', {}, h('a', { href: address('projects') }, 'Add a project'), ' first, then choose it here.')
        : '',
      h(
        'ul',
        { class: 'rows' },
        data.channels.map((one) => {
          const project = h(
            'select',
            { 'aria-label': `Project of ${one.name}`, onchange: (e) => save(one, { project: e.target.value || null }) },
            h('option', { value: '' }, 'Not used'),
            data.projects.map((p) => h('option', { value: p }, p)),
          );
          project.value = one.project ?? '';
          const { decide } = channels.data.slack;
          const access = h(
            'select',
            {
              'aria-label': `What your team may do in ${one.name}`,
              onchange: (e) => save(one, { access: e.target.value }),
            },
            h('option', { value: 'read' }, 'Read only'),
            h('option', { value: 'ask', disabled: !decide }, 'Ask before changes'),
          );
          access.value = one.access;
          return h(
            'li',
            { class: 'channel' },
            h(
              'div',
              { class: 'r bare' },
              h(
                'span',
                { class: 'what' },
                h('b', { dir: 'auto' }, `#${one.name}`),
                one.gone ? h('small', { class: 'error' }, 'OpenTeam is no longer in it') : '',
              ),
              project,
              one.project ? access : '',
            ),
          );
        }),
      ),
    ],
  );
}

const disconnect = (name) =>
  dialog(
    `Disconnect ${APPS[name].name}?`,
    form(
      async () => {
        close();
        await send(name, 'disconnect');
      },
      h(
        'p',
        {},
        `OpenTeam forgets the ${APPS[name].what} and stops listening there. The conversations stay on this page, and the messages stay in ${APPS[name].name}.`,
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Disconnect')),
    ),
  );

function connected(name, s) {
  const { name: called } = APPS[name];
  return [
    s.problem
      ? note(`${s.problem} If it stays like this, disconnect and connect again.`)
      : s.on && s.running
        ? ''
        : s.starts || !s.on
          ? note(
              `${called} is saved, but OpenTeam is not listening there.`,
              button('Start listening', () => send(name, 'start'), { class: 'low' }),
            )
          : [
              note(`${called} is saved, but nothing is listening. Run this in a terminal on this computer.`),
              command(`openteam ${name} run`),
            ],
    wrongAt(name),
    name === 'slack' && s.outdated
      ? h(
          'details',
          { class: 'more', 'data-key': 'outdated' },
          h('summary', {}, 'Your Slack app was made before buttons and files'),
          h(
            'div',
            { class: 'stacked' },
            h(
              'p',
              { class: 'quiet' },
              'At api.slack.com/apps open it, replace the App Manifest with this one, save, install the app again, and connect again.',
            ),
            command(JSON.stringify(s.manifest, null, 2)),
          ),
        )
      : '',
    s.linked
      ? line(
          `Say yes from ${called}`,
          `Your team may ask there to change files or run commands. You allow or deny each step with a button.`,
          toggle(`Say yes from ${called}`, s.decide, () => send(name, 'decide', { on: !s.decide })),
        )
      : '',
    s.linked
      ? line(
          `Also tell me in ${called} when something waits`,
          'Questions, things to allow and finished long work, also of conversations begun on this page. Your first answer counts, wherever you give it. One chat app at a time.',
          toggle(`Also tell me in ${called}`, s.tell, () => send(name, 'tell', { on: !s.tell })),
        )
      : '',
    !s.linked || (codes[name] && s.code_waiting) ? linking(name, s) : name === 'slack' ? slackChannels() : '',
    name === 'teams' && s.linked
      ? part(
          'In a team or a group chat',
          null,
          h(
            'p',
            { class: 'quiet' },
            'Write @OpenTeam project and its name in a channel to connect it to a project. A ',
            h('a', { href: address('channel-agents') }, 'channel agent'),
            ' can answer other people there.',
          ),
          addToTeam(),
          everyMessage(),
        )
      : '',
  ];
}

const installing = (name, s) => [
  h(
    'p',
    {},
    `${APPS[name].name} needs one more package from the Python package index. Nothing is installed until you press the button.`,
  ),
  s.install?.state === 'running'
    ? h(
        'div',
        { role: 'status', class: 'stacked' },
        state('doing', `Installing what ${APPS[name].name} needs`),
        h('p', { class: 'quiet small' }, s.install.line),
      )
    : button(`Install what ${APPS[name].name} needs`, () => send(name, 'install')),
  s.install?.state === 'failed'
    ? h(
        'p',
        { class: 'error', role: 'alert' },
        `It could not be installed. Look at your network and try again. ${s.install.error}`,
      )
    : '',
  wrongAt(name),
];

export function drawApp(name) {
  const s = channels.data?.[name];
  if (name === 'slack' && s?.linked && !slack.data && !slack.error) slack.load();
  const more = s?.configured
    ? iconButton(
        'more',
        `More for ${APPS[name].name}`,
        () =>
          pick(more, `More for ${APPS[name].name}`, [
            s.linked && { title: 'Link another account', act: () => send(name, 'code') },
            { title: 'Disconnect…', bad: true, act: () => disconnect(name) },
          ]),
        { title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
      )
    : '';
  return [
    backTo('chat', 'Phone and chat apps'),
    titled([brand(name), APPS[name].name, beta()], s ? standing(s) : '', more),
    h('p', { class: 'quiet' }, APPS[name].more),
    betaNote(APPS[name].name),
    notYet(channels, 'Loading') ?? (!s.sdk ? installing(name, s) : !s.configured ? steps(name, s) : connected(name, s)),
  ];
}
