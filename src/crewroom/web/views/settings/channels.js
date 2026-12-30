// Settings > Chat apps: connect Slack, Teams and Telegram. Only on the computer that Crewroom runs on.
import { h } from '../../parts/element.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { addSection } from './settings.js';

const NAMES = { slack: 'Slack', teams: 'Teams', telegram: 'Telegram' };
const ABOUT = {
  slack: 'Write to your crew in direct messages and in private channels, with progress and answers in the thread.',
  teams: 'A preview: a one-to-one chat with your own bot, and channel agents in teams and group chats. It needs a work or school account that may add apps. What you write to the bot while this computer sleeps is lost.',
  telegram: 'Your own bot in a private chat. These chats are not end-to-end encrypted.',
};

let data = null, channels = null, problem = {}, busy = {}, codes = {}, root = null, timer = 0, drawn = '';
const typed = {};       // what is half filled in, kept while the cards are redrawn; never stored

const copy = (text, what) => h('button', { type: 'button', class: 'b plain', 'aria-label': `Copy ${what}`, onclick: async (e) => {
  const button = e.currentTarget;
  try { await navigator.clipboard.writeText(text); button.textContent = 'Copied'; } catch { button.textContent = 'Select the text to copy it'; }
  setTimeout(() => { button.textContent = 'Copy'; }, 2000);
} }, 'Copy');
const command = (text, what) => h('div', { class: 'command' }, h('pre', { tabindex: '0', 'aria-label': what }, text), copy(text, what));
const out = (href, text, kind = null) => h('a', { href, target: '_blank', rel: 'noopener noreferrer', class: kind }, text);

async function load() {
  try { data = await api('/api/channels'); delete problem.page; } catch (error) { problem.page = error.message; }
  if (data?.slack.linked && !channels) await loadChannels();
  paint();
}

async function loadChannels() {
  try { channels = await api('/api/channels/slack/channels'); } catch (error) { channels = { channels: [], projects: [], problem: error.message }; }
}

async function send(name, path, body = {}) {
  busy[name] = path;
  delete problem[name];
  paint(true);
  try {
    const reply = await api(`/api/channels/${name}/${path}`, body);
    data = reply.apps ?? reply;
    if (reply.code) codes[name] = { code: reply.code, url: reply.url };
    if (path === 'connect') for (const key of Object.keys(typed)) if (key.startsWith(name)) delete typed[key];
    if (name === 'slack') { channels = null; if (data.slack.linked) await loadChannels(); }
  } catch (error) { problem[name] = error.message; }
  delete busy[name];
  paint(true);
}

function field(name, key, text, secret, hint) {
  const id = `${name} ${key}`;
  const input = h('input', { type: secret ? 'password' : 'text', name: key, 'aria-label': text, autocomplete: secret ? 'new-password' : 'off', spellcheck: 'false', autocapitalize: 'off', placeholder: hint ?? null, required: true, oninput: (e) => { typed[id] = e.target.value; } });
  input.value = typed[id] ?? '';
  return h('label', { class: 'f' }, text, input);
}

function connectForm(name, fields) {
  return h('form', { class: 'connect', onsubmit: (e) => {
    e.preventDefault();
    send(name, 'connect', Object.fromEntries(new FormData(e.target)));
  } }, fields,
  h('div', {}, h('button', { type: 'submit', class: 'b main', disabled: !!busy[name] }, busy[name] === 'connect' ? `Checking with ${name === 'teams' ? 'Microsoft, up to a minute' : NAMES[name]}…` : 'Connect')));
}

function setup(name, state) {
  if (name === 'slack') {
    return h('ol', { class: 'guide' },
      h('li', {}, h('h4', {}, 'Create the app'),
        h('p', {}, 'The link opens Slack with everything filled in. Choose your workspace, then press Next and Create.'),
        out(state.manifest_link, 'Create the Slack app', 'button'),
        h('details', {}, h('summary', {}, 'If the link does not work'),
          h('p', {}, 'At api.slack.com/apps press Create New App, From a manifest, JSON, and paste this.'),
          command(JSON.stringify(state.manifest, null, 2), 'the app manifest'))),
      h('li', {}, h('h4', {}, 'Paste the two tokens'),
        h('p', {}, 'In Basic Information, under App-Level Tokens, generate a token with the scope connections:write. Then in Install App, install it and copy the Bot User OAuth Token. They are kept on this computer and not shown again.'),
        connectForm(name, [field(name, 'app_token', 'App-level token', true, 'xapp-…'), field(name, 'bot_token', 'Bot token', true, 'xoxb-…')])),
      h('li', { class: 'later' }, h('h4', {}, 'Link yourself'), h('p', {}, 'After Connect you get a code to send to Crewroom in Slack.')));
  }
  if (name === 'teams') {
    return h('ol', { class: 'guide' },
      h('li', {}, h('h4', {}, 'Create the bot'),
        h('p', {}, 'In a terminal on this computer, with Node.js 22.12 or later. Sign in with your work or school account.'),
        command('npm install -g "@microsoft/teams.cli@>=3.1.0"\nteams login\nteams app create --name Crewroom --messaging-mode socket --sign-in-audience myOrg', 'the commands'),
        h('p', {}, 'It prints three values and a link that adds the app to Teams. If you may not upload custom apps, ask your administrator; docs/TEAMS.md has the text to send.')),
      h('li', {}, h('h4', {}, 'Paste the three values'),
        connectForm(name, [field(name, 'client_id', 'CLIENT_ID', false), field(name, 'tenant_id', 'TENANT_ID', false), field(name, 'client_secret', 'CLIENT_SECRET', true)])),
      h('li', { class: 'later' }, h('h4', {}, 'Link yourself'), h('p', {}, 'After Connect you get a code to send to Crewroom in Teams.')));
  }
  return h('ol', { class: 'guide' },
    h('li', {}, h('h4', {}, 'Make a bot'), h('p', {}, 'Open ', out('https://t.me/BotFather', '@BotFather'), ' in Telegram (it has a blue check mark), send /newbot and choose a name.')),
    h('li', {}, h('h4', {}, 'Paste its token'), h('p', {}, 'BotFather shows it. Treat it like a password.'),
      connectForm(name, [field(name, 'token', 'Bot token', true, '123456:ABC…')])),
    h('li', { class: 'later' }, h('h4', {}, 'Link yourself'), h('p', {}, 'After Connect you get a link that opens your bot.')));
}

function linking(name, state) {
  const made = state.code_waiting ? codes[name] : null;
  return h('div', { class: 'link' },
    h('h4', {}, `Link yourself`),
    made ? [h('p', {}, `Send this code to Crewroom in ${NAMES[name]} within ten minutes.`, name === 'slack' ? ' Find Crewroom in Slack under Apps.' : ''),
      h('div', { class: 'linkcode' }, h('code', {}, `link ${made.code}`), copy(`link ${made.code}`, 'the code')),
      made.url ? h('p', {}, out(made.url, 'Open Telegram and press Start', 'button')) : '',
      h('p', { role: 'status' }, 'Waiting for your message…')]
      : h('p', {}, state.code_waiting ? 'A code is waiting. If you no longer have it, make a new one.' : `Make a code, then send it to Crewroom in ${NAMES[name]}. Whoever sends it is the one person Crewroom listens to.`),
    h('button', { type: 'button', class: 'b', disabled: !!busy[name], onclick: () => send(name, 'code') }, made || state.code_waiting ? 'New code' : 'Show a code'));
}

function channelList() {
  if (!channels) return h('p', {}, 'Loading your channels…');
  const decide = data.slack.decide;
  const save = async (one, change) => {
    delete problem.slack;
    try {
      await api(`/api/channels/slack/channels/${one.id}`, { project: one.project, access: one.access, ...change });
    } catch (error) { problem.slack = error.message; }
    await loadChannels();
    paint(true);
  };
  return h('div', { class: 'channels' },
    channels.problem ? h('p', { class: 'error', role: 'alert' }, channels.problem) : '',
    !channels.channels.length && !channels.problem ? h('p', {}, 'No channel yet. In a private channel in Slack, send /invite @Crewroom, then press Look again.') : '',
    h('ul', {}, channels.channels.map((one) => {
      const project = h('select', { 'aria-label': `Project of ${one.name}`, onchange: (e) => save(one, { project: e.target.value || null }) },
        h('option', { value: '' }, 'Not used'), channels.projects.map((p) => h('option', { value: p }, p)));
      project.value = one.project ?? '';
      const access = h('select', { 'aria-label': `Access in ${one.name}`, disabled: !one.project, onchange: (e) => save(one, { access: e.target.value }) },
        h('option', { value: 'read' }, 'Read only'), h('option', { value: 'ask', disabled: !decide }, decide ? 'Ask me first' : 'Ask me first (turn on Decide from here)'));
      access.value = one.access;
      return h('li', {}, h('strong', {}, `#${one.name}`, one.gone ? h('span', { class: 'gone' }, ' Crewroom is no longer in it') : ''), project, access);
    })),
    !channels.projects.length ? h('p', {}, 'Add a project first, under the message box of a new conversation or in config.toml.') : '',
    h('p', {}, 'Everyone in a channel can read what is posted there. Only you can give the crew work, by writing @crew or a member’s name.'),
    h('button', { type: 'button', class: 'b', onclick: async () => { channels = null; paint(true); await loadChannels(); paint(true); } }, 'Look again'));
}

function disconnect(name) {
  dialog(`Disconnect ${NAMES[name]}?`, h('p', {}, `Crewroom forgets the ${name === 'teams' ? 'values' : name === 'slack' ? 'tokens' : 'token'} and stops listening there. Conversations stay on this page. Messages already in ${NAMES[name]} stay there.`),
    form(async () => { close(); await send(name, 'disconnect'); }, h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Disconnect'))));
}

function card(name) {
  const state = data[name];
  const trouble = state.configured && (state.problem || !state.on || !state.running);
  const [kind, word] = !state.sdk ? ['off', 'Not connected'] : !state.configured ? ['off', 'Not connected']
    : trouble ? ['bad', 'Connection problem'] : !state.linked ? ['wait', 'Waiting for your code']
      : ['good', state.who ? `Connected as ${state.who}` : 'Connected'];
  const install = state.install;
  const body = [];
  if (!state.sdk) {
    body.push(h('p', {}, `${NAMES[name]} needs one more package from the Python package index. Nothing is installed until you press the button.`),
      install?.state === 'running' ? h('div', { class: 'installing' }, h('progress', { 'aria-label': `Installing ${NAMES[name]} support` }), h('p', { class: 'quiet small', role: 'status' }, install.line))
        : h('button', { type: 'button', class: 'b', disabled: !!busy[name], onclick: () => send(name, 'install') }, `Install ${NAMES[name]} support`),
      install?.state === 'failed' ? h('p', { class: 'error', role: 'alert' }, `It could not be installed. Look at your network and press the button again. ${install.error}`) : '');
  } else if (!state.configured) {
    body.push(setup(name, state));
  } else {
    if (state.problem) body.push(h('p', { class: 'error', role: 'alert' }, `${state.problem} If it stays, disconnect and connect again.`));
    else if (!state.on || !state.running) {
      body.push(state.starts || !state.on ? h('div', { class: 'stopped' }, h('p', { class: 'error' }, `${NAMES[name]} is saved, but Crewroom is not listening there.`), h('button', { type: 'button', class: 'b', disabled: !!busy[name], onclick: () => send(name, 'start') }, 'Start listening'))
        : h('div', {}, h('p', { class: 'error' }, `${NAMES[name]} is saved, but nothing is listening. In a terminal on this computer, run:`), command(`crewroom ${name} run`, 'the command')));
    }
    if (name === 'slack' && state.outdated) {
      body.push(h('div', { class: 'notice' }, h('p', {}, 'Your Slack app was made before buttons and files. At api.slack.com/apps open it, replace the App Manifest with this one, save, reinstall the app, and connect again.'), command(JSON.stringify(state.manifest, null, 2), 'the app manifest')));
    }
    if (!state.linked) body.push(linking(name, state));
    else {
      body.push(h('p', {}, `Only you can give the crew work from ${NAMES[name]}.`),
        h('div', { class: 'decide' },
          h('div', {}, h('strong', {}, 'Decide from here'), h('p', { id: `decide-${name}` }, `When on, the crew may ask in ${NAMES[name]} to change files or run commands, and you allow or refuse each one with a button there.`)),
          h('button', { type: 'button', role: 'switch', class: 'sw', 'aria-checked': String(state.decide), 'aria-label': `Decide from ${NAMES[name]}`, 'aria-describedby': `decide-${name}`, onclick: () => send(name, 'decide', { on: !state.decide }) })));
      if (name === 'slack') body.push(h('h4', {}, 'Channels'), channelList());
    }
    body.push(h('div', { class: 'foot' },
      state.linked ? h('button', { type: 'button', class: 'b plain', onclick: () => send(name, 'code') }, 'Link another account') : '',
      h('button', { type: 'button', class: 'b plain bad', 'aria-label': `Disconnect ${NAMES[name]}`, onclick: () => disconnect(name) }, 'Disconnect')));
    if (state.linked && codes[name] && state.code_waiting) body.push(linking(name, state));
  }
  if (problem[name]) body.push(h('p', { class: 'error', role: 'alert' }, problem[name]));
  return h('section', { class: 'chatapp', 'aria-labelledby': `chat-${name}` },
    h('header', {}, h('h3', { id: `chat-${name}` }, NAMES[name]), h('p', { class: `state ${kind}` }, word)),
    h('p', {}, ABOUT[name]), body);
}

function paint(force) {
  if (!root?.isConnected) return;
  const now = JSON.stringify([data, channels, problem, busy, codes]);
  if (!force && now === drawn) return;
  drawn = now;
  const spot = root.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : null;
  const open = [...root.querySelectorAll('details')].map((d) => d.open);
  root.replaceChildren(...[
    problem.page ? h('p', { class: 'error', role: 'alert' }, problem.page) : '',
    data ? [card('slack'), card('teams'), card('telegram'),
      h('section', { class: 'chatapp', 'aria-labelledby': 'chat-whatsapp' }, h('header', {}, h('h3', { id: 'chat-whatsapp' }, 'WhatsApp'), h('p', { class: 'state off' }, 'Not offered')),
        h('p', {}, 'WhatsApp would need a public web address for this computer, and Meta’s terms do not allow general AI assistants there.'))]
      : problem.page ? '' : h('p', { class: 'quiet small' }, 'Loading…'),
  ].flat().filter(Boolean));
  root.querySelectorAll('details').forEach((d, i) => { d.open = !!open[i]; });
  if (spot) root.querySelector(`[aria-label="${CSS.escape(spot)}"]`)?.focus();
}

addSection({ id: 'chat', title: 'Chat apps', order: 20, live: false, draw(box) {
  box.append(h('h2', {}, 'Chat apps'), h('p', {}, 'Talk to your crew from a chat app. Messages go out from this computer, so it needs no public address, and it answers while the computer is on.'));
  if (app.me.device) { box.append(h('p', { class: 'quiet small' }, 'Chat apps can only be connected on the computer that Crewroom runs on.')); return; }
  root = h('div', { class: 'chatapps' });
  drawn = '';
  box.append(root);
  queueMicrotask(load);
  clearInterval(timer);
  // the code being used, an install going on, a process coming up
  timer = setInterval(() => { if (!root.isConnected) clearInterval(timer); else if (!busy.slack && !busy.teams && !busy.telegram && !root.contains(document.activeElement?.closest('input, select') ?? null)) load(); }, 3000);
} });
