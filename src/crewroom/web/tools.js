// Settings > Tools: tool servers (MCP) of the person, which members can be given. Only on the computer that Crewroom runs on.
import { h } from './text.js';
import { addSection } from './settings.js';
import { api, app, cancel, close, dialog, form, hooks } from './ui.js';

let all = null;
let problem = '';
let root = null;

async function load() {
  try { all = await api('/api/tools'); problem = ''; } catch (error) { problem = error.message; }
  paint();
}

// "a 'b c' d" as a shell reads it, without anything a shell would do.
const split = (text) => [...text.matchAll(/"([^"]*)"|'([^']*)'|(\S+)/g)].map((m) => m[1] ?? m[2] ?? m[3]);

function edit(tool) {
  const far = h('input', { type: 'radio', name: 'where', value: 'url' });
  const near = h('input', { type: 'radio', name: 'where', value: 'command' });
  (tool?.command ? near : far).checked = true;
  const url = h('input', { name: 'url', type: 'url', value: tool?.url ?? '', placeholder: 'https://tracker.example.com/mcp', autocomplete: 'off', spellcheck: 'false' });
  const command = h('input', { name: 'command', value: tool?.command ?? '', placeholder: 'npx -y @example/tracker-mcp', autocomplete: 'off', spellcheck: 'false' });
  const urlField = h('label', { class: 'field' }, 'Address', url);
  const commandField = h('label', { class: 'field' }, 'Command that starts it', command, h('small', {}, 'It runs on this computer with your rights. Add only what you trust.'));
  const rows = h('div', { class: 'stack' });
  const hint = h('small', {});
  const row = (name = '', kept = false) => {
    const el = h('div', { class: 'keyrow' }, h('input', { 'aria-label': 'Name of the key', value: name, placeholder: near.checked ? 'TRACKER_TOKEN' : 'Authorization', autocomplete: 'off', spellcheck: 'false' }),
      h('input', { type: 'password', 'aria-label': 'Value of the key', placeholder: kept ? 'Saved. Leave empty to keep it.' : near.checked ? 'Value' : 'Bearer …', autocomplete: 'new-password' }),
      h('button', { type: 'button', class: 'quiet', 'aria-label': 'Remove this key', onclick: () => el.remove() }, 'Remove'));
    rows.append(el);
  };
  for (const key of tool?.keys ?? []) row(key, true);
  const show = () => {
    urlField.hidden = near.checked;
    commandField.hidden = !near.checked;
    url.required = !near.checked;
    command.required = near.checked;
    hint.textContent = near.checked ? 'Keys are given to the command as environment variables.' : 'Keys are sent as headers. For most services: the name Authorization and the value Bearer, a space and your key.';
  };
  for (const el of [far, near]) el.addEventListener('change', show);
  show();
  const free = h('input', { type: 'checkbox' });
  free.checked = Boolean(tool?.free);
  const button = h('button', { type: 'submit', class: 'primary' }, 'Try and save');
  dialog(tool ? `Change ${tool.name}` : 'Add a tool server', form(async (data) => {
    const keys = Object.fromEntries([...rows.children].map((el) => [...el.querySelectorAll('input')].map((i) => i.value.trim())).filter(([k]) => k));
    const [program, ...args] = split(command.value.trim());
    button.textContent = 'Trying it…';
    try {
      const saved = await api('/api/tools', { name: data.get('name') ?? tool.name, was: tool?.name, about: data.get('about'), free: free.checked, ...(near.checked ? { command: program, args, env: keys } : { url: url.value.trim(), headers: keys }) });
      close();
      found(saved.name, saved.tools);
    } finally { button.textContent = 'Try and save'; }
    await Promise.all([load(), hooks.reload()]);
  }, h('label', { class: 'field' }, 'Name', h('input', { name: 'name', value: tool?.name ?? '', disabled: Boolean(tool), required: true, maxlength: 24, pattern: '[a-z][a-z0-9_\\-]*', title: 'Small letters, digits, - and _, beginning with a letter', placeholder: 'tracker', autocomplete: 'off' })),
  h('label', { class: 'field' }, 'What it is for (optional)', h('input', { name: 'about', value: tool?.about ?? '', maxlength: 200, placeholder: 'Our issues and releases', autocomplete: 'off' })),
  h('fieldset', {}, h('legend', {}, 'Where it is'), h('label', { class: 'check' }, far, 'At an address'), h('label', { class: 'check' }, near, 'A program on this computer'), urlField, commandField),
  h('fieldset', {}, h('legend', {}, 'Keys'), hint, rows, h('button', { type: 'button', class: 'add', onclick: () => row() }, 'Add a key')),
  h('label', { class: 'check' }, free, h('span', {}, 'It only looks things up', h('small', {}, ' · its tools are then used without asking, also in read-only conversations and chat apps'))),
  h('div', { class: 'row' }, cancel(), button)));
}

function found(name, tools) {
  dialog(`${name} works`, h('div', {}, h('p', {}, tools.length ? `It has ${tools.length} ${tools.length === 1 ? 'tool' : 'tools'}. Give it to a member under Crew.` : 'It answered, but it has no tools.'),
    h('ul', { class: 'picks' }, tools.map((t) => h('li', {}, h('strong', {}, t.name), t.about ? h('small', {}, t.about) : ''))), h('div', { class: 'row' }, h('button', { type: 'button', class: 'primary', onclick: close }, 'Done'))));
}

async function attempt(tool, e) {
  const button = e.currentTarget;
  button.disabled = true;
  button.textContent = 'Trying…';
  try { found(tool.name, (await api(`/api/tools/${tool.name}/try`, {})).tools); problem = ''; } catch (error) { problem = `${tool.name}: ${error.message}`; }
  paint();
}

function remove(tool) {
  dialog(`Remove ${tool.name}?`, form(async () => {
    await api(`/api/tools/${tool.name}/delete`, {});
    close();
    await Promise.all([load(), hooks.reload()]);
  }, h('p', {}, 'Members lose it from their next step on. Its keys are deleted here.'), h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Remove'))));
}

function paint() {
  if (!root?.isConnected) return;
  root.replaceChildren(...[
    h('h2', {}, 'Tools'),
    h('p', {}, 'Connect your own tool servers (MCP), such as an issue tracker or a database, and give them to members under Crew. Where the crew asks you first, it also asks before it uses one.'),
    problem ? h('p', { class: 'error', role: 'alert' }, problem) : '',
    ...(all ?? []).map((t) => h('div', { class: 'member plain' },
      h('div', {}, h('strong', {}, t.name), t.about ? h('p', {}, t.about) : '', h('p', { class: 'path' }, t.url ?? t.command), h('p', {}, [t.free ? 'Only looks things up, used without asking' : 'Used where changes are possible', t.keys.length ? `keys: ${t.keys.join(', ')}` : '', t.own ? '' : 'from config.toml'].filter(Boolean).join(' · '))),
      h('div', { class: 'acts' }, h('button', { type: 'button', class: 'quiet', 'aria-label': `Try ${t.name}`, onclick: (e) => attempt(t, e) }, 'Try'),
        ...(t.own ? [h('button', { type: 'button', class: 'quiet', 'aria-label': `Change ${t.name}`, onclick: () => edit(t) }, 'Change'), h('button', { type: 'button', class: 'quiet bad', 'aria-label': `Remove ${t.name}`, onclick: () => remove(t) }, 'Remove')] : [])))),
    all && !all.length ? h('p', { class: 'note' }, 'None yet.') : '',
    h('button', { type: 'button', class: 'add', onclick: () => edit(null) }, 'Add a tool server'),
  ]);
}

addSection({ id: 'tools', title: 'Tools', order: 13, live: false, draw(box) {
  if (app.me.device) return box.append(h('h2', {}, 'Tools'), h('p', {}, 'Tool servers are connected on the computer that Crewroom runs on.'));
  root = h('div', {});
  box.append(root);
  paint();
  load();
} });
