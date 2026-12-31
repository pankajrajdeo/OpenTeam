// Tool servers that were found in other programs or in a pasted text: the person ticks which to take, and each is tried.
import { h } from '../../../parts/element.js';
import { count, list } from '../../../parts/words.js';
import { button, linkButton, mainButton } from '../../../parts/button.js';
import { badNote, empty } from '../../../parts/notice.js';
import { state } from '../../../parts/state.js';
import { app } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { address, backTo, titled } from '../page.js';
import { load } from './data.js';
import { edit } from './form.js';
import { signIn } from './signin.js';

const from = (one) =>
  [
    one.label ? list([one.label, ...one.also]) : '',
    one.of === 'project' ? 'in this project' : '',
    one.off ? 'switched off there' : '',
  ]
    .filter(Boolean)
    .join(', ');

// What the form begins with.
const filled = (one, source) => ({
  name: one.as,
  url: one.url,
  command: one.command,
  keys: [...new Set([...one.keys, ...(one.command ? one.needs : [])])],
  needs: one.needs,
  client: one.client,
  veiled: one.veiled,
  source,
});

// rows as the server gives them; source(row) says where the server finds one again; `said` tells how it went.
function found(all, source, said) {
  const take = mainButton('Bring in', () => bring());
  const items = all.map((one) => {
    const why = one.problem ?? (one.here ? `You have it already, as ${one.here}.` : '');
    const tick = h('input', { type: 'checkbox', disabled: Boolean(why || one.needs.length), 'aria-label': one.name });
    const result = h('div', { class: 'result', role: 'status' });
    const place = one.url ?? one.command;
    const el = h(
      'li',
      { class: 'foundrow' },
      tick,
      h(
        'div',
        {},
        h('b', { dir: 'auto' }, one.name),
        one.as !== one.name && !why ? h('small', {}, `Will be called ${one.as}`) : '',
        from(one) ? h('small', {}, from(one)) : '',
        place ? h('small', { class: 'mono' }, one.command ? `Starts ${place}` : place) : '',
        one.keys.length && !why
          ? h('small', {}, `With ${one.keys.length === 1 ? 'its key' : 'its keys'} ${list(one.keys)}`)
          : '',
        why
          ? h('small', { class: one.problem ? 'error' : '' }, why)
          : one.needs.length
            ? h('small', {}, `Needs a value for ${list(one.needs)}, which stands outside the file.`)
            : '',
        result,
      ),
      why
        ? ''
        : linkButton(one.needs.length ? 'Fill in' : 'Change first', () => edit(null, filled(one, source(one))), {
            'aria-label': `${one.needs.length ? 'Fill in what is missing for' : 'Change first:'} ${one.name}`,
          }),
    );
    tick.addEventListener('change', () => {
      said.textContent = '';
      draw();
    });
    return { one, tick, el, result };
  });
  const open = items.filter((i) => !i.tick.disabled);
  const every = linkButton('Choose all', () => {
    const on = items.some((i) => !i.tick.disabled && !i.tick.checked);
    for (const i of items) if (!i.tick.disabled) i.tick.checked = on;
    draw();
  });
  const draw = () => {
    const chosen = items.filter((i) => i.tick.checked && !i.tick.disabled);
    take.textContent = chosen.length ? `Bring in ${chosen.length}` : 'Bring in';
    take.disabled = !chosen.length;
    every.textContent = items.some((i) => !i.tick.disabled && !i.tick.checked) ? 'Choose all' : 'Choose none';
    every.hidden = items.filter((i) => !i.tick.disabled).length < 2;
  };
  async function bring() {
    const chosen = items.filter((i) => i.tick.checked && !i.tick.disabled);
    let good = 0;
    for (const i of chosen) i.tick.disabled = true;
    draw();
    for (const i of chosen) {
      i.el.querySelector('.linkish')?.remove();
      i.result.replaceChildren(
        state('doing', i.one.command ? 'Starting it. The first time can take a minute.' : 'Asking what it can do'),
      );
      try {
        const saved = await api('/api/tools/bring', { name: i.one.as, source: source(i.one) });
        good++;
        i.result.replaceChildren(
          ...(saved.state === 'sign_in'
            ? [
                state('yours', 'Kept. You still have to sign in.'),
                button('Sign in', () => signIn(saved), { 'aria-label': `Sign in to ${saved.name}` }),
              ]
            : [
                state('done', `Works, ${count(saved.tools.length, 'tool')}`),
                h('a', { href: address('tools', { of: saved.name }) }, 'What it may do'),
              ]),
        );
      } catch (error) {
        i.result.replaceChildren(h('p', { class: 'error' }, `Not kept. ${error.message}`));
        i.tick.disabled = i.tick.checked = false;
      }
      draw();
    }
    said.textContent = `${good} of ${chosen.length} brought in.${good ? ' Give them to members in the list of tools.' : ''}`;
    await Promise.all([load(), hooks.reload()]);
  }
  draw();
  said.textContent = `${all.length} found.`;
  return [
    h(
      'ul',
      { class: 'finds' },
      items.map((i) => i.el),
    ),
    open.length ? h('div', { class: 'acts under' }, take, every) : '',
  ];
}

// Both pages are built once and then stay: what was found and how it went must not go when something else is drawn.
const pages = new Map();
export function foundPage(what) {
  if (!pages.has(what)) {
    const box = h('div', {});
    pages.set(what, box);
    (what === 'bring' ? paintBring : paintPaste)(box);
  }
  return pages.get(what);
}

let wanted = false; // reading the files of other programs takes a click, not only an address
export function lookElsewhere() {
  wanted = true;
  pages.delete('bring');
  location.hash = address('tools', { do: 'bring' });
}

function paintBring(box) {
  const out = h('div', { class: 'stacked' });
  const said = h('p', { class: 'small quiet', role: 'status' });
  const project = h(
    'select',
    { id: 'bring-project' },
    h('option', { value: '' }, 'None'),
    app.me.projects.map((p) => h('option', { value: p.name }, p.name)),
  );
  const look = button('Look on this computer', async () => {
    look.disabled = true;
    out.replaceChildren();
    said.replaceChildren(state('doing', 'Looking'));
    const place = project.value;
    try {
      const all = await api(`/api/tools/elsewhere?project=${encodeURIComponent(place)}`);
      said.textContent = '';
      const good = all.filter((x) => x.name);
      out.replaceChildren(
        ...all.filter((x) => !x.name).map((x) => badNote(`${x.label}: ${x.problem}`)),
        ...(good.length
          ? found(good, (x) => ({ from: x.from, of: x.of, name: x.name, project: place || undefined }), said)
          : [
              empty(
                'None found',
                'None of the coding agents here has a tool server of its own. Add one by its address, or paste its configuration.',
              ),
            ]),
      );
    } catch (error) {
      said.textContent = '';
      out.replaceChildren(badNote(error.message));
    }
    look.disabled = false;
    look.textContent = 'Look again';
  });
  box.append(
    backTo('tools', 'Tools'),
    titled('Bring in from other programs'),
    h(
      'p',
      {},
      'OpenTeam reads which tool servers Claude Code, Codex and the other coding agents on this computer have. It takes over those you tick, with their keys. Nothing is changed in the other programs.',
    ),
    h(
      'p',
      { class: 'small' },
      'Connectors of claude.ai and servers that came with a plugin are not listed. Programs run on this computer with your rights.',
    ),
    h(
      'div',
      { class: 'lookline' },
      app.me.projects.length
        ? h('div', { class: 'f' }, h('label', { for: 'bring-project' }, 'Look in a project as well'), project)
        : '',
      look,
    ),
    out,
    said,
  );
  if (wanted) look.click();
  wanted = false;
}

function paintPaste(box) {
  const out = h('div', { class: 'stacked' });
  const said = h('p', { class: 'small quiet', role: 'status' });
  const text = h('textarea', {
    id: 'pasted',
    class: 'memo',
    rows: 8,
    spellcheck: 'false',
    autocomplete: 'off',
    placeholder: '{ "mcpServers": { "tracker": { "url": "https://tracker.example.com/mcp" } } }',
  });
  const read = mainButton('Read it', async () => {
    const pasted = text.value;
    if (!pasted.trim()) {
      out.replaceChildren(h('p', { class: 'error', role: 'alert' }, 'Paste something first.'));
      text.focus();
      return;
    }
    read.disabled = true;
    try {
      const all = await api('/api/tools/read', { text: pasted });
      const source = (x) => ({ pasted, name: x.name });
      const [one] = all;
      out.replaceChildren(...found(all, source, said));
      if (all.length === 1 && !one.problem && !one.here) edit(null, filled(one, source(one)));
      else out.scrollIntoView({ block: 'nearest' });
    } catch (error) {
      said.textContent = '';
      out.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message));
    }
    read.disabled = false;
  });
  box.append(
    backTo('tools', 'Tools'),
    titled('Paste a configuration'),
    h(
      'div',
      { class: 'f' },
      h('label', { for: 'pasted' }, 'From the instructions of the tool server'),
      h(
        'small',
        {},
        'JSON with mcpServers, an address, or a line that begins with claude mcp add or codex mcp add. It is only read, never run. You see what it holds before anything is kept.',
      ),
      text,
    ),
    h('div', { class: 'acts under' }, read),
    out,
    said,
  );
}
