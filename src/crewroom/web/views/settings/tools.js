// Settings > Tools: tool servers (MCP) of the person, which members can be given. Only on the computer that Crewroom runs on.
import { h } from '../../parts/element.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection } from './settings.js';

// Services with a tool server of their own. All but GitHub let you sign in in the browser.
const KNOWN = [
  ['Linear', 'linear', 'https://mcp.linear.app/mcp', 'Issues and projects'],
  ['Notion', 'notion', 'https://mcp.notion.com/mcp', 'Pages and databases'],
  ['Atlassian', 'atlassian', 'https://mcp.atlassian.com/v1/mcp', 'Jira and Confluence'],
  ['Sentry', 'sentry', 'https://mcp.sentry.dev/mcp', 'Errors of our apps'],
  ['Supabase', 'supabase', 'https://mcp.supabase.com/mcp', 'Databases'],
  ['Cloudflare', 'cloudflare', 'https://bindings.mcp.cloudflare.com/mcp', 'Workers and storage'],
  ['Vercel', 'vercel', 'https://mcp.vercel.com', 'Deployments'],
  ['Hugging Face', 'huggingface', 'https://huggingface.co/mcp?login', 'Models, data sets and papers'],
  ['GitHub', 'github', 'https://api.githubcopilot.com/mcp/', 'Issues and pull requests', 'GitHub needs a personal access token: make one in GitHub under Settings, Developer settings, and write it here after “Bearer ”.'],
];

let all = null;
let problem = '';
let root = null;

async function load() {
  try { all = await api('/api/tools'); problem = ''; } catch (error) { problem = error.message; }
  paint();
}

// "a 'b c' d" as a shell reads it, without anything a shell would do.
const split = (text) => [...text.matchAll(/"([^"]*)"|'([^']*)'|(\S+)/g)].map((m) => m[1] ?? m[2] ?? m[3]);

function edit(tool, from) {
  const far = h('input', { type: 'radio', name: 'where', value: 'url' });
  const near = h('input', { type: 'radio', name: 'where', value: 'command' });
  (tool?.command ? near : far).checked = true;
  const url = h('input', { name: 'url', type: 'url', value: tool?.url ?? from?.[2] ?? '', placeholder: 'https://tracker.example.com/mcp', autocomplete: 'off', spellcheck: 'false' });
  const command = h('input', { name: 'command', value: tool?.command ?? '', placeholder: 'npx -y @example/tracker-mcp', autocomplete: 'off', spellcheck: 'false' });
  const urlField = h('label', { class: 'f' }, 'Address', url);
  const commandField = h('label', { class: 'f' }, 'Command that starts it', command, h('small', {}, 'It runs on this computer with your rights. Add only what you trust.'));
  const rows = h('div', { class: 'stack' });
  const hint = h('small', {});
  const row = (name = '', kept = false) => {
    const el = h('div', { class: 'keyrow' }, h('input', { 'aria-label': 'Name of the key', value: name, placeholder: near.checked ? 'TRACKER_TOKEN' : 'Authorization', autocomplete: 'off', spellcheck: 'false' }),
      h('input', { type: 'password', 'aria-label': 'Value of the key', placeholder: kept ? 'Saved. Leave empty to keep it.' : near.checked ? 'Value' : 'Bearer …', autocomplete: 'new-password' }),
      h('button', { type: 'button', class: 'b plain', 'aria-label': 'Remove this key', onclick: () => el.remove() }, 'Remove'));
    rows.append(el);
  };
  for (const key of tool?.keys ?? []) row(key, true);
  if (from?.[4]) row('Authorization');
  const show = () => {
    urlField.hidden = near.checked;
    commandField.hidden = !near.checked;
    url.required = !near.checked;
    command.required = near.checked;
    hint.textContent = near.checked ? 'Keys are given to the command as environment variables.' : from?.[4] ?? 'Leave this empty to sign in in the browser. Else a key is sent as a header: for most services the name Authorization and the value Bearer, a space and your key.';
  };
  for (const el of [far, near]) el.addEventListener('change', show);
  show();
  const free = h('input', { type: 'checkbox' });
  free.checked = Boolean(tool?.free);
  const button = h('button', { type: 'submit', class: 'b main' }, 'Try and save');
  dialog(tool ? `Change ${tool.name}` : from ? `Connect ${from[0]}` : 'Add a tool server', form(async (data) => {
    const keys = Object.fromEntries([...rows.children].map((el) => [...el.querySelectorAll('input')].map((i) => i.value.trim())).filter(([k]) => k));
    const [program, ...args] = split(command.value.trim());
    button.textContent = 'Trying it…';
    try {
      const saved = await api('/api/tools', { name: data.get('name') ?? tool.name, was: tool?.name, about: data.get('about'), free: free.checked, ...(near.checked ? { command: program, args, env: keys } : { url: url.value.trim(), headers: keys }) });
      close();
      if (saved.tools) found(saved.name, saved.tools); else signIn(saved.name);
    } finally { button.textContent = 'Try and save'; }
    await Promise.all([load(), hooks.reload()]);
  }, h('label', { class: 'f' }, 'Name', h('input', { name: 'name', value: tool?.name ?? from?.[1] ?? '', disabled: Boolean(tool), required: true, maxlength: 24, pattern: '[a-z][a-z0-9_\\-]*', title: 'Small letters, digits, - and _, beginning with a letter', placeholder: 'tracker', autocomplete: 'off' })),
  h('label', { class: 'f' }, 'What it is for (optional)', h('input', { name: 'about', value: tool?.about ?? from?.[3] ?? '', maxlength: 200, placeholder: 'Our issues and releases', autocomplete: 'off' })),
  h('fieldset', {}, h('legend', {}, 'Where it is'), h('label', { class: 'check' }, far, 'At an address'), h('label', { class: 'check' }, near, 'A program on this computer'), urlField, commandField),
  h('fieldset', {}, h('legend', {}, 'Keys'), hint, rows, h('button', { type: 'button', class: 'b add', onclick: () => row() }, 'Add a key')),
  h('label', { class: 'check' }, free, h('span', {}, 'It only looks things up', h('small', {}, ' · its tools are then used without asking, also in read-only conversations and chat apps'))),
  h('div', { class: 'acts' }, cancel(), button)));
}

function found(name, tools) {
  dialog(`${name} works`, h('div', {}, h('p', {}, tools.length ? `It has ${tools.length} ${tools.length === 1 ? 'tool' : 'tools'}. Give it to a member under Crew.` : 'It answered, but it has no tools.'),
    h('ul', { class: 'picks' }, tools.map((t) => h('li', {}, h('strong', {}, t.name), t.about ? h('small', {}, t.about) : ''))), h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b main', onclick: close }, 'Done'))));
}

// The person signs in on the page of the service, in another tab. This dialog waits for it.
async function signIn(name) {
  const box = h('div', {}, h('p', { role: 'status' }, 'Asking the service how to sign in…'));
  dialog(`Sign in to ${name}`, box);
  let way;
  try { way = await api(`/api/tools/${name}/signin`, {}); } catch (error) {
    if (box.isConnected) box.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message), h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b', onclick: close }, 'Close')));
    return;
  }
  if (!box.isConnected || !/^https:\/\/|^http:\/\/(127\.0\.0\.1|localhost)[:/]/.test(way.open)) return;
  const wait = h('p', { class: 'quiet small', role: 'status' });
  box.replaceChildren(h('p', {}, 'You sign in on the page of the service, at ', h('strong', {}, way.at), '. Go on only if that is the service you expect. Crewroom does not see your password.'), wait,
    h('div', { class: 'acts' }, cancel(), h('a', { class: 'b main', href: way.open, target: '_blank', rel: 'noopener noreferrer', onclick: () => { wait.textContent = 'Waiting for you to finish there…'; } }, 'Go to the sign-in')));
  while (box.isConnected) {
    await new Promise((done) => { setTimeout(done, 1500); });
    const now = await api('/api/tools').catch(() => null);
    if (box.isConnected && now?.find((t) => t.name === name)?.signed === 'in') {
      wait.textContent = 'Signed in. Looking at its tools…';
      try { found(name, (await api(`/api/tools/${name}/try`, {})).tools); } catch (error) { wait.textContent = error.message; }
      await Promise.all([load(), hooks.reload()]);
      return;
    }
  }
  load();
}

async function attempt(tool, e) {
  const button = e.currentTarget;
  button.disabled = true;
  button.textContent = 'Trying…';
  try { found(tool.name, (await api(`/api/tools/${tool.name}/try`, {})).tools); problem = ''; } catch (error) {
    if (error.code === 'sign_in') { paint(); signIn(tool.name); return; }
    problem = `${tool.name}: ${error.message}`;
  }
  paint();
}

function remove(tool) {
  dialog(`Remove ${tool.name}?`, form(async () => {
    await api(`/api/tools/${tool.name}/delete`, {});
    close();
    await Promise.all([load(), hooks.reload()]);
  }, h('p', {}, 'Members lose it from their next step on. Its keys are deleted here.'), h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Remove'))));
}

function paint() {
  if (!root?.isConnected) return;
  root.replaceChildren(...[
    h('h2', {}, 'Tools'),
    h('p', {}, 'Connect your own tool servers (MCP), such as an issue tracker or a database, and give them to members under Crew. Where the crew asks you first, it also asks before it uses one.'),
    problem ? h('p', { class: 'error', role: 'alert' }, problem) : '',
    ...(all ?? []).map((t) => h('div', { class: 'member plain' },
      h('div', {}, h('strong', {}, t.name), t.about ? h('p', {}, t.about) : '', h('p', { class: 'path' }, t.url ?? t.command), h('p', {}, [t.free ? 'Only looks things up, used without asking' : 'Used where changes are possible', t.signed === 'in' ? 'signed in' : t.keys.length ? `keys: ${t.keys.join(', ')}` : '', t.own ? '' : 'from config.toml'].filter(Boolean).join(' · ')), t.signed === 'again' ? h('p', { class: 'error' }, 'The sign-in has ended. Members do not have it until you sign in again.') : ''),
      h('div', { class: 'acts' }, t.signed === 'again' ? h('button', { type: 'button', class: 'b plain', onclick: () => signIn(t.name) }, 'Sign in') : h('button', { type: 'button', class: 'b plain', 'aria-label': `Try ${t.name}`, onclick: (e) => attempt(t, e) }, 'Try'),
        ...(t.own ? [h('button', { type: 'button', class: 'b plain', 'aria-label': `Change ${t.name}`, onclick: () => edit(t) }, 'Change'), h('button', { type: 'button', class: 'b plain bad', 'aria-label': `Remove ${t.name}`, onclick: () => remove(t) }, 'Remove')] : [])))),
    all && !all.length ? h('p', { class: 'quiet small' }, 'None yet.') : '',
    h('h3', {}, 'Connect a service'),
    h('div', { class: 'services' }, KNOWN.filter((k) => !(all ?? []).some((t) => t.url === k[2])).map((k) => h('button', { type: 'button', class: 'b', onclick: () => edit(null, k) }, k[0]))),
    h('button', { type: 'button', class: 'b add', onclick: () => edit(null) }, 'Add another tool server'),
  ]);
}

addSection({ id: 'tools', title: 'Tools', order: 13, live: false, draw(box) {
  if (app.me.device) return box.append(h('h2', {}, 'Tools'), h('p', {}, 'Tool servers are connected on the computer that Crewroom runs on.'));
  root = h('div', {});
  box.append(root);
  paint();
  load();
} });
