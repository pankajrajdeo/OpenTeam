// Limits of each coding agent (the gauge at the upper right), Settings > Usage and accounts, and the choice of a login for a member.
import { h } from '../../parts/text.js';
import { $, api, app, cancel, clock, close, compact, date, dialog, form, hooks, label } from '../../parts/ui.js';
import { addSection } from './settings.js';

let data = null;      // GET /api/usage
let logins = null;    // GET /api/logins, only on the computer itself
let elsewhere = false;
let problem = '';
let box = null;       // the settings section, while it is shown

const SHORT = { claude: 'Cl', codex: 'Cx', antigravity: 'Ag' };
const weekday = new Intl.DateTimeFormat(undefined, { weekday: 'long' });
const money = new Intl.NumberFormat('en', { style: 'currency', currency: 'USD' });

function moment(t) {
  const at = new Date(t * 1000);
  const time = clock.format(at);
  if (at.toDateString() === new Date().toDateString()) return time;
  return Math.abs(at - Date.now()) < 6 * 86400000 ? `${weekday.format(at)} ${time}` : `${date.format(at)}, ${time}`;
}
const resets = (t) => `resets ${new Date(t * 1000).toDateString() === new Date().toDateString() ? 'at ' : ''}${moment(t)}`;
const names = (list, agent) => (list.length ? list.map(label).join(', ') : agent);
const post = (path, body) => api(path, body ?? {});

async function load() {
  try { data = await api('/api/usage'); problem = ''; } catch (error) { problem = error.message; }
  head();
  render();
  if (data?.refreshing) later(2500);
}

async function loadLogins() {
  try { logins = await api('/api/logins'); elsewhere = false; } catch (error) {
    if (error.code === 'only_here') elsewhere = true; else problem = error.message;
  }
  render();
}

let timer = 0;
function later(ms) { clearTimeout(timer); timer = setTimeout(load, ms); }

// The page gets its state again after each run: then the numbers are read again, and at least once a minute.
let state = null;
let read = 0;
setInterval(() => {
  if (!app.me || document.hidden) return;
  if (app.me !== state && Date.now() - read > 3000 || Date.now() - read > 60000) { state = app.me; read = Date.now(); load(); }
}, 500);

/* ---------- the gauge ---------- */

function ring(agent) {
  const NS = 'http://www.w3.org/2000/svg';
  const make = (tag, props) => { const el = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) el.setAttribute(k, v); return el; };
  const used = agent.hit ? 100 : agent.tight?.used;
  const level = used >= 100 ? 'full' : used >= 80 ? 'warn' : '';
  const svg = make('svg', { viewBox: '0 0 30 30', 'aria-hidden': 'true', class: `ring ${level}${agent.paid ? ' paid' : ''}` });
  svg.append(make('circle', { class: 'track', cx: 15, cy: 15, r: 12.5 }));
  if (used && !agent.paid) svg.append(make('circle', { class: 'fill', cx: 15, cy: 15, r: 12.5, transform: 'rotate(-90 15 15)', 'stroke-dasharray': `${(78.54 * used) / 100} 78.54` }));
  const text = make('text', { x: 15, y: 15.5, 'text-anchor': 'middle', 'dominant-baseline': 'middle' });
  text.textContent = SHORT[agent.name] ?? agent.label.slice(0, 2);
  svg.append(text);
  return svg;
}

const shown = () => (data?.harnesses ?? []).filter((a) => a.ok);

function words(agent) {
  if (agent.paid) return `${agent.label}: paid by use`;
  if (agent.hit) return `${agent.label}: limit reached${agent.hit.until ? `, ${resets(agent.hit.until)}` : ''}`;
  return agent.tight ? `${agent.label}: ${agent.tight.used} percent used, ${agent.tight.name}` : `${agent.label}: limits not known`;
}

function head() {
  const agents = shown();
  const host = $('usage');
  host.hidden = !agents.length;
  if (!agents.length) return;
  let button = $('usage-open');
  if (!button) {
    button = h('button', { type: 'button', id: 'usage-open', class: 'quiet gauges', popovertarget: 'usage-pop' });
    host.replaceChildren(button);
  }
  const weight = (a) => (a.hit ? 101 : a.tight?.used ?? -1);
  const tightest = agents.reduce((a, b) => (weight(b) > weight(a) ? b : a));
  button.replaceChildren(...agents.map((a) => h('span', { class: `gauge${a === tightest ? ' tightest' : ''}` }, ring(a))));
  button.setAttribute('aria-label', `Usage limits. ${agents.map(words).join('. ')}`);
  button.title = 'Usage limits';
  if ($('usage-pop').matches(':popover-open')) popover();
}

function meter(window) {
  const used = window.used;
  const fill = h('i');
  fill.style.width = `${used ?? 0}%`;
  return h('div', { class: 'window' },
    h('div', { class: 'name' }, window.name),
    h('div', { class: `bar${used >= 100 ? ' full' : used >= 80 ? ' warn' : ''}`, 'aria-hidden': 'true' }, fill),
    h('div', { class: 'said' }, used == null ? 'Has reset since it was read' : `${used} % used${window.resets_at ? `, ${resets(window.resets_at)}` : ''}`));
}

const amount = (s) => `${s.turns} ${s.turns === 1 ? 'turn' : 'turns'}, ${compact.format(s.input + s.output)} tokens${s.cost_usd ? `, about ${money.format(s.cost_usd)}` : ''}`;

// Another login of the same agent that the crew could use instead.
function swap(agent, login) {
  const others = agent.logins.filter((l) => l.account !== login.account);
  if (!others.length) return '';
  const select = h('select', { name: 'account' }, others.map((l) => h('option', { value: l.account ?? '' }, l.name)));
  return h('button', { type: 'button', class: 'swap', onclick: () => {
    $('usage-pop').hidePopover();
    dialog(`Use another ${agent.label} login`, form(async (values) => {
      await post('/api/logins/default', { harness: agent.name, account: values.get('account') || null });
      close();
      await changed();
    }, h('label', { class: 'field' }, 'Login for the crew', select),
    h('p', { class: 'note' }, 'Members that name a login of their own keep it. A conversation that goes on starts a new session under the new login.'),
    h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Use it'))));
  } }, 'Use another account');
}

function limitsOf(agent, login, here) {
  if (login.kind !== 'subscription') {
    return [h('p', { class: 'paid-line' }, 'Paid by use, so there is no plan limit.'),
      h('dl', { class: 'spent' }, h('dt', {}, 'Today'), h('dd', {}, amount(login.spent.today)), h('dt', {}, 'Last 30 days'), h('dd', {}, amount(login.spent.month))),
      login.spent.month.cost_usd ? h('p', { class: 'note' }, 'The cost is the estimate of Claude Code for work done through Crewroom. Your cloud bill decides.') : ''];
  }
  const limits = login.limits;
  if (!limits) return [h('p', { class: 'note' }, agent.ok ? 'Not read yet.' : agent.reason ?? 'Not available.')];
  const hit = limits.hit;
  return [
    hit ? h('p', { class: 'reached', role: here ? null : 'status' }, `Limit reached. ${names(login.members, agent.label)} cannot work ${hit.until ? `until ${moment(hit.until)}` : 'for now'}.`) : '',
    hit && login.default ? swap(agent, login) : '',
    limits.windows.map(meter),
    limits.note ? h('p', { class: 'note' }, limits.note) : '',
    limits.at ? h('p', { class: 'note' }, `Read ${new Date(limits.at * 1000).toDateString() === new Date().toDateString() ? 'at ' : ''}${moment(limits.at)}`) : '',
  ];
}

function popover() {
  const agents = shown();
  $('usage-pop').replaceChildren(h('h2', {}, 'Usage limits'),
    ...agents.map((agent) => {
      const used = agent.logins.filter((l) => l.default || l.members.length || l.limits?.hit);
      return h('section', {}, h('h3', {}, agent.label),
        used.map((l) => h('div', {}, agent.logins.length > 1 ? h('p', { class: 'login-name' }, l.name) : '', ...limitsOf(agent, l))));
    }),
    h('a', { class: 'all', href: '#settings=usage', onclick: () => $('usage-pop').hidePopover() }, 'Usage and accounts'));
}
window.addEventListener('hashchange', () => $('usage-pop').matches(':popover-open') && $('usage-pop').hidePopover());
$('usage-pop').addEventListener('toggle', (e) => { if (e.newState === 'open') { popover(); load(); } });

/* ---------- logins ---------- */

async function changed() {
  await load();
  if (logins) await loadLogins();
  await hooks.reload();
}

const field = (text, control, help) => h('label', { class: 'field' }, text, control, help ? h('small', {}, help) : '');
const input = (name, props = {}) => h('input', { name, autocomplete: 'off', spellcheck: 'false', ...props });

// Follows the login that runs: its link, its code, and a field for a code to paste.
async function follow(agent) {
  const status = h('p', { role: 'status' }, 'Starting…');
  const link = h('p', {});
  const code = h('p', { class: 'code-shown' });
  const paste = input('code', { id: 'paste-code' });
  const send = h('button', { type: 'button', class: 'primary', onclick: async () => {
    try { await post('/api/logins/code', { code: paste.value }); paste.value = ''; status.textContent = 'Checking the code…'; } catch (error) { status.textContent = error.message; }
  } }, 'Send code');
  const pasted = h('div', { class: 'paste', hidden: true }, field('Code from the page, if it shows one', paste), send);
  const end = h('button', { type: 'button', onclick: () => close() }, 'Cancel');
  const view = dialog(`Signing in to ${agent}`, h('div', { class: 'flow' }, status, link, code, pasted, h('div', { class: 'row' }, end)));
  let done = false;
  view.addEventListener('close', async () => { if (!done) { done = true; await post('/api/logins/cancel').catch(() => {}); } }, { once: true });
  while (view.open && !done) {
    const flow = await api('/api/logins/flow').catch((error) => ({ state: 'failed', message: error.message }));
    if (!view.open) return;
    if (flow.state === 'waiting') {
      status.textContent = flow.url ? 'Waiting for you to finish on the sign-in page. It may have opened in your browser already.' : 'Starting…';
      if (flow.url && !link.firstChild) link.append(h('a', { href: flow.url, target: '_blank', rel: 'noopener noreferrer', class: 'button' }, 'Open the sign-in page'), h('span', { class: 'note' }, ` ${new URL(flow.url).host}`));
      code.textContent = flow.code ? `Type this code on that page: ${flow.code}` : '';
      pasted.hidden = !flow.paste;
    } else {
      done = true;
      link.replaceChildren();
      pasted.hidden = true;
      code.textContent = '';
      status.textContent = flow.state === 'done' ? 'You are signed in.' : flow.state === 'cancelled' ? 'The sign-in was cancelled.' : `The sign-in did not finish. ${flow.message} Try again.`;
      status.className = flow.state === 'done' ? '' : 'error';
      end.textContent = 'Close';
      await changed();
      return;
    }
    await new Promise((r) => setTimeout(r, 700));
  }
}

async function start(agent, path, body) {
  const answer = await post(path, body);
  if (answer.state === 'done') { close(); await changed(); } else follow(agent.label);
}

const HOW = { subscription: 'Claude subscription', bedrock: 'Company account on AWS Bedrock', api: 'Anthropic Console (API)', vertex: 'Google Vertex' };

function addLogin(agent, organization = false) {
  const several = agent.kinds.length > 1 && !organization;
  const kind = h('select', { name: 'kind' }, agent.kinds.map((k) => h('option', { value: k }, k === 'subscription' && agent.name !== 'claude' ? 'Your own account' : HOW[k])));
  const part = h('div', { class: 'kind' });
  const name = input('name', { required: true, maxlength: 24, pattern: '[a-z][a-z0-9\\-]*', placeholder: organization ? 'lab' : 'work', title: 'Small letters, digits and hyphens, beginning with a letter' });
  let taken = null;     // the folder whose settings are taken over

  const ways = (list) => h('select', { name: 'way' }, list.map((w) => h('option', { value: w.id }, w.label)));
  const draw = () => {
    const k = kind.value;
    taken = null;
    if (k === 'subscription') {
      const choices = agent.ways.filter((w) => w.id !== 'console');
      part.replaceChildren(
        choices.length > 1 ? field('How to sign in', ways(choices)) : '',
        agent.organizations ? field('Email (optional)', input('email', { type: 'email' }), 'Filled in on the sign-in page for you.') : '',
        agent.organizations ? h('p', { class: 'note' }, organization ? 'The sign-in page asks which organization to use. Choose the other one there. Both logins then stay, side by side.' : 'If your account belongs to more than one organization, the sign-in page asks which one.') : '');
    } else if (k === 'api') {
      part.replaceChildren(field('API key (leave empty to sign in on the Console page instead)', input('key:ANTHROPIC_API_KEY', { type: 'password' }), 'Saved on this computer in a file only you can read, and never shown again.'));
    } else part.replaceChildren(...cloud(k));
  };

  function cloud(k) {
    const bedrock = k === 'bedrock';
    const region = input('region', { placeholder: bedrock ? 'us-east-1' : 'global', pattern: '[a-z0-9\\-]*' });
    const profile = input('profile', { list: 'aws-profiles' });
    const refresh = input('refresh', { placeholder: bedrock ? 'aws sso login --profile my-profile' : 'gcloud auth application-default login' });
    const exported = input('export');
    const models = ['opus', 'sonnet', 'haiku'].map((f) => input(`model:${f}`, { placeholder: bedrock ? `us.anthropic.claude-${f}-…` : `claude-${f}-…` }));
    const project = input('project', { placeholder: 'my-project' });
    const note = h('p', { class: 'note', role: 'status' });
    const over = logins.settings.length ? h('div', { class: 'takeover' }, h('p', {}, h('strong', {}, 'Already working in the terminal?')),
      logins.settings.map((folder) => h('button', { type: 'button', onclick: async () => {
        try {
          const found = await post('/api/logins/takeover', { folder });
          kind.value = found.kind; draw();
          const set = (n, v) => { const el = part.querySelector(`[name="${n}"]`); if (el && v) el.value = v; };
          for (const key of ['region', 'profile', 'refresh', 'export', 'project', 'base_url']) set(key, found[key]);
          for (const [family, model] of Object.entries(found.models)) set(`model:${family}`, model);
          taken = folder;
          part.querySelector('.takeover + .taken').textContent = `Taken over from ${folder}.${found.keys.length ? ` Its saved keys (${found.keys.join(', ')}) are copied when you add the login and are not shown.` : ''}`;
        } catch (error) { part.querySelector('.takeover + .taken').textContent = error.message; }
      } }, `Take over from ${folder}`))) : '';
    const keys = bedrock ? h('details', {}, h('summary', {}, 'Use a key instead of a profile'),
      field('Bedrock API key', input('key:AWS_BEARER_TOKEN_BEDROCK', { type: 'password' })),
      field('Or access key id', input('key:AWS_ACCESS_KEY_ID', { type: 'password' })),
      field('Secret access key', input('key:AWS_SECRET_ACCESS_KEY', { type: 'password' })),
      field('Session token (if your key has one)', input('key:AWS_SESSION_TOKEN', { type: 'password' })),
      h('p', { class: 'note' }, 'A profile with single sign-on is safer: then nothing is saved. Keys go to a file that only you can read, and are never shown again.')) : '';
    return [over, h('p', { class: 'note taken', role: 'status' }),
      field('Region', region, bedrock ? 'May stay empty when the profile names a region.' : 'global, eu, us or a region such as us-east5.'),
      bedrock ? [field('AWS profile (optional)', profile, logins.profiles.length ? 'Choose one of the profiles on this computer.' : 'No AWS profile was found on this computer.'),
        h('datalist', { id: 'aws-profiles' }, logins.profiles.map((p) => h('option', { value: p })))] : field('Google Cloud project', project),
      h('fieldset', {}, h('legend', {}, 'Models'), h('p', { class: 'note' }, bedrock ? 'The inference profile ids or ARNs that your company allows. Haiku is used for small side jobs; fill in at least the one you want to use.' : 'The model ids that your project may use.'),
        field('Opus', models[0]), field('Sonnet', models[1]), field('Haiku', models[2])),
      field('Sign-in command (optional)', refresh, 'Claude Code runs it when the sign-in has expired.'),
      bedrock ? [h('details', {}, h('summary', {}, 'More settings'), field('Command that prints credentials', exported), field('Endpoint address', input('base_url', { placeholder: 'https://…' })),
        h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'mantle' }), 'Use the Mantle endpoint')), keys,
        !logins.aws ? h('p', { class: 'note' }, 'The aws command is not installed here. Single sign-on needs it: brew install awscli') : ''] : note].flat().filter(Boolean);
  }

  kind.addEventListener('change', draw);
  dialog(organization ? 'Use another organization' : `Add a ${agent.label} login`, form(async (values) => {
    const body = { harness: agent.name, kind: several ? kind.value : 'subscription', models: {}, keys: {} };
    for (const [key, value] of values) {
      const [group, rest] = key.split(':');
      if (rest) { if (value.trim()) body[group === 'key' ? 'keys' : 'models'][rest] = value.trim(); } else if (key !== 'kind' && value.trim()) body[key] = value.trim();
    }
    if (taken) body.takeover = taken;
    await start(agent, '/api/logins', body);
  }, several ? field('How do you pay for Claude?', kind) : '',
  field('Name for this login', name, 'Your own short word for it.'), part,
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Continue'))));
  kind.value = 'subscription';
  draw();
}

function removeLogin(agent, login) {
  const members = data?.harnesses.find((a) => a.name === agent.name)?.logins.find((l) => l.account === login.account)?.members ?? [];
  dialog(`Remove the login ${login.name}?`, form(async () => {
    await post('/api/logins/remove', { harness: agent.name, account: login.account });
    close();
    await changed();
  }, h('p', {}, login.own ? 'Crewroom forgets it and deletes the folder it made for it, with the sessions kept there.' : 'Crewroom forgets it. Its folder was made outside Crewroom and stays as it is.'),
  login.own && agent.name === 'claude' && login.kind === 'subscription' ? h('p', { class: 'note' }, 'Claude Code may keep the sign-in in the Mac keychain. It stays there unused.') : '',
  members.length ? h('p', {}, `${members.map(label).join(', ')} will use the crew's login from now on.`) : '',
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Remove login'))));
}

async function check(agent, login, out, button) {
  button.disabled = true;
  out.replaceChildren(h('p', { class: 'note' }, 'Checking with one very small turn…'));
  try {
    const found = await post('/api/logins/check', { harness: agent.name, account: login.account });
    out.replaceChildren(found.ok ? h('p', {}, `It works, with ${found.model}.`) : h('p', { class: 'error' }, found.words),
      found.problem === 'expired' && login.refresh ? h('button', { type: 'button', onclick: () => signAgain(agent, login, out) }, 'Sign in again') : '',
      found.said ? h('details', {}, h('summary', {}, 'What the service said'), h('p', { class: 'note' }, found.said)) : '');
  } catch (error) { out.replaceChildren(h('p', { class: 'error' }, error.message)); }
  button.disabled = false;
}

async function signAgain(agent, login, out) {
  try { await start(agent, '/api/logins/again', { harness: agent.name, account: login.account }); } catch (error) { out.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message)); }
}

function act(out, work) {
  return async () => {
    try { await work(); await changed(); } catch (error) { out.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message)); }
  };
}

function loginCard(agent, login) {
  const full = logins?.harnesses.find((a) => a.name === agent.name);
  const own = full?.logins.find((l) => l.account === login.account);
  const who = own?.identity;
  const out = h('div', { class: 'out' });
  const signed = who && (who.signed_in === false ? 'Not signed in' : [who.how, who.org, who.plan && `${who.plan} plan`, who.email].filter(Boolean).join(' · ') || 'Signed in');
  const cloud = own && own.kind !== 'subscription' ? [own.kind_label, own.region, own.profile && `profile ${own.profile}`, own.has_keys && 'saved key'].filter(Boolean).join(' · ') : '';
  const checkButton = h('button', { type: 'button', 'aria-label': `Check ${login.name}`, onclick: (e) => check(agent, own, out, e.currentTarget) }, 'Check');
  return h('div', { class: `login${login.default ? ' chosen' : ''}` },
    h('div', { class: 'top' }, h('h4', {}, login.name), login.default ? h('span', { class: 'badge' }, 'Used by the crew') : ''),
    signed || cloud ? h('p', { class: who?.signed_in === false ? 'error' : 'who' }, cloud || signed) : '',
    own?.folder && !own.own ? h('p', { class: 'note path' }, own.folder) : '',   // Crewroom's own folders tell nothing
    ...limitsOf(agent, login, true),
    login.members.length ? h('p', { class: 'note' }, `Members on this login: ${login.members.map(label).join(', ')}`) : '',
    own ? h('div', { class: 'acts' },
      !login.default && full.several ? h('button', { type: 'button', 'aria-label': `Use ${login.name} for the crew`, onclick: act(out, () => post('/api/logins/default', { harness: agent.name, account: login.account })) }, 'Use for the crew') : '',
      own.kind !== 'subscription' ? [checkButton, own.refresh ? h('button', { type: 'button', onclick: () => signAgain(agent, own, out) }, 'Sign in again') : '']
        : own.own ? h('button', { type: 'button', 'aria-label': `Log in again to ${login.name}`, onclick: () => signAgain(agent, own, out) }, 'Log in again') : '',
      login.account && !own.from_config ? h('button', { type: 'button', class: 'quiet bad', 'aria-label': `Remove the login ${login.name}`, onclick: () => removeLogin(full, own) }, 'Remove') : '',
      own.from_config ? h('span', { class: 'note' }, 'Set in config.toml') : '') : '',
    own?.kind !== 'subscription' && own ? h('p', { class: 'note' }, 'Check runs one very small turn and costs a fraction of a cent.') : '',
    out);
}

function agentPart(agent) {
  const full = logins?.harnesses.find((a) => a.name === agent.name);
  const out = h('div', { class: 'out' });
  return h('section', { class: 'agent' }, h('h3', {}, agent.label),
    !agent.ok ? h('p', { class: 'note' }, agent.reason ?? 'Not available') : '',
    agent.logins.map((l) => loginCard(agent, l)),
    full?.several ? h('div', { class: 'acts' },
      h('button', { type: 'button', 'aria-label': `Add a ${agent.label} login`, onclick: () => addLogin(full) }, 'Add a login'),
      full.organizations ? h('button', { type: 'button', onclick: () => addLogin(full, true) }, 'Use another organization') : '') : '',
    full?.found.length ? h('div', { class: 'found' }, h('h4', {}, 'Logins found on this computer'),
      h('ul', {}, full.found.map((f) => h('li', {}, h('span', {}, f.name, h('span', { class: 'note path' }, f.folder)),
        h('button', { type: 'button', 'aria-label': `Use the login ${f.name}`, onclick: act(out, () => post('/api/logins/use', { harness: agent.name, folder: f.folder })) }, 'Use this login')))),
      agent.name === 'claude' ? h('p', { class: 'note' }, 'A login in a folder of its own shares no settings or sessions with your usual one. Crewroom sends its own settings with each turn, so work goes on as before, in a new session.') : '') : '',
    full && !full.several && full.by_hand.length ? h('div', { class: 'by-hand' },
      h('p', {}, `${agent.label} holds one Google account at a time, for the app and the terminal together. To change it, run these two commands in the Terminal:`),
      h('pre', { tabindex: '0' }, full.by_hand.join('\n')),
      h('p', { class: 'warn' }, 'This stops work that is running in Antigravity. Do it when nothing is running.')) : '',
    out);
}

function history() {
  const { days, members } = data.history;
  const most = Math.max(1, ...days.map((d) => d.input + d.output));
  const day = (d) => date.format(new Date(`${d.day}T12:00:00`));
  const said = (d) => `${day(d)}: ${compact.format(d.input + d.output)} tokens, ${d.runs} ${d.runs === 1 ? 'task' : 'tasks'}`;
  const readout = h('p', { class: 'note readout', 'aria-hidden': 'true' }, said(days.at(-1)));
  const bars = days.map((d) => {
    const fill = h('i');
    fill.style.height = `${d.input + d.output ? Math.max(3, ((d.input + d.output) / most) * 100) : 0}%`;
    return h('li', { onpointerenter: () => { readout.textContent = said(d); }, onclick: () => { readout.textContent = said(d); } }, fill, h('span', { class: 'sr' }, said(d)));
  });
  return [h('h2', {}, 'What Crewroom used'), h('p', {}, 'Tokens per day over the last 14 days, in the conversations kept here.'),
    h('figure', { class: 'chart' }, h('figcaption', { class: 'note' }, `Highest day ${compact.format(most === 1 ? 0 : most)} tokens`), h('ol', {}, bars),
      h('div', { class: 'axis note', 'aria-hidden': 'true' }, h('span', {}, day(days[0])), h('span', {}, day(days.at(-1)))), readout),
    members.length ? h('div', { class: 'table', tabindex: '0', role: 'region', 'aria-label': 'Use by member' }, h('table', {},
      h('thead', {}, h('tr', {}, ['Member', 'Works with', 'Turns', 'Read', 'Written'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', {}, members.map((m) => h('tr', {}, h('td', {}, m.name === 'lead' ? 'Crew lead' : label(m.name)), h('td', {}, data.harnesses.find((a) => a.name === m.harness)?.label ?? label(m.harness)),
        h('td', {}, m.turns), h('td', {}, compact.format(m.input)), h('td', {}, compact.format(m.output)))))))
      : h('p', { class: 'note' }, 'Nothing used yet.')];
}

function render() {
  if (!box?.isConnected) return;
  const focus = box.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') ?? document.activeElement.textContent : null;
  // an open answer of a check, or an error, is kept
  const kept = [...box.querySelectorAll('.out')].map((el) => [...el.childNodes]);
  box.replaceChildren(...[
    h('h2', {}, 'Usage and accounts'),
    h('p', {}, 'The limits of each coding agent, and which login the crew uses. A member can name a login of its own on the Crew page.'),
    elsewhere ? h('p', { class: 'note' }, 'Logins can be changed on the computer that Crewroom runs on.') : '',
    problem ? h('p', { class: 'error', role: 'alert' }, problem) : '',
    data ? [data.harnesses.map(agentPart), history()] : h('p', { class: 'note' }, 'Loading…'),
  ].flat(3).filter(Boolean));
  box.querySelectorAll('.out').forEach((el, i) => el.append(...(kept[i] ?? [])));
  if (focus) [...box.querySelectorAll('button, a, summary')].find((el) => (el.getAttribute('aria-label') ?? el.textContent) === focus)?.focus({ preventScroll: true });
}

addSection({ id: 'usage', title: 'Usage and accounts', order: 20, live: false, draw(into) {
  box = into;
  queueMicrotask(() => { render(); load(); loadLogins(); });
} });

/* ---------- the member form ---------- */

// The choice of a login, shown when the coding agent has more than one. onPick gets what is known about the chosen one:
// {kind, models, note}, or null for the crew's usual choice and the usual login.
export function accountField(harness, value, onPick = () => {}) {
  const select = h('select', { name: 'account' }, h('option', { value: value ?? '' }, value ?? ''));
  const note = h('small', {});
  const wrap = h('label', { class: 'field account', hidden: true }, 'Account', select, note);
  api(`/api/models?harness=${encodeURIComponent(harness)}`).then((found) => {
    const choices = found[harness]?.logins ?? {};
    const all = Object.keys(choices);
    const used = data?.harnesses.find((a) => a.name === harness)?.default;
    select.replaceChildren(h('option', { value: '' }, `The crew's (${used ?? 'usual login'})`), h('option', { value: 'main' }, 'Usual login'),
      ...all.map((n) => h('option', { value: n }, n)));
    select.value = all.includes(value) || value === 'main' ? value : '';
    const pick = () => {
      const chosen = choices[select.value || used] ?? null;
      note.textContent = chosen?.note ?? '';
      onPick(chosen);
    };
    select.addEventListener('change', pick);
    wrap.hidden = !all.length;
    pick();
  }).catch(() => select.remove());
  return wrap;
}
