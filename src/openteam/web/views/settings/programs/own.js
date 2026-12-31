// An agent of the person: a command on this computer that speaks the Agent Client Protocol, or an address that speaks A2A.
import { h } from '../../../parts/element.js';
import { plainButton, submit } from '../../../parts/button.js';
import { field, form, wrong } from '../../../parts/field.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { changed, look, show } from './data.js';

// A line as one types it in a terminal: words, and quotes around those with a space.
function words(line) {
  const out = [];
  let [now, quote, any] = ['', '', false];
  for (let i = 0; i < line.length; i += 1) {
    const c = line[i];
    if (quote ? c === quote : c === '"' || c === "'") {
      quote = quote ? '' : c;
      any = true;
    } else if (c === '\\' && quote !== "'" && i + 1 < line.length) {
      i += 1;
      now += line[i];
      any = true;
    } else if (!quote && /\s/.test(c)) {
      if (any) out.push(now);
      [now, any] = ['', false];
    } else {
      now += c;
      any = true;
    }
  }
  if (quote) throw wrong('command', 'A quotation mark is not closed.');
  return any ? [...out, now] : out;
}

function values(names) {
  const list = h('div', { class: 'stacked' });
  const add = (name = '') => {
    const el = h(
      'div',
      { class: 'keyrow' },
      h('input', {
        'aria-label': 'Name',
        name: 'env',
        value: name,
        placeholder: 'OPENAI_API_KEY',
        autocomplete: 'off',
        spellcheck: 'false',
      }),
      h('input', {
        type: 'password',
        'aria-label': `Value of ${name || 'the new one'}`,
        placeholder: name ? 'Saved' : 'Value',
        autocomplete: 'new-password',
      }),
      plainButton(
        'Remove',
        () => {
          el.remove();
          more.focus();
        },
        { 'aria-label': `Remove ${name || 'the new one'}` },
      ),
    );
    list.append(el);
    return el;
  };
  const more = plainButton('Add a key', () => add().querySelector('input').focus());
  names.forEach(add);
  const read = () =>
    Object.fromEntries(
      [...list.children]
        .map((el) => [...el.querySelectorAll('input')].map((i) => i.value.trim()))
        .filter(([name, value]) => {
          if (!name && value) throw wrong('env', 'One of the keys has a value and no name.');
          return name;
        }),
    );
  return {
    box: h(
      'fieldset',
      {},
      h('legend', {}, 'Keys and settings it needs (optional)'),
      h('div', { class: 'stacked' }, list, h('div', {}, more)),
    ),
    read,
  };
}

// The keys of an agent that OpenTeam knows by name.
export function keys(a) {
  const env = values(a.env ?? []);
  dialog(
    `Keys for ${a.label}`,
    form(
      async () => {
        await api('/api/agents', { id: a.id, env: env.read() });
        close();
        await changed();
        look(a.id);
      },
      h('p', {}, `Only ${a.label} gets them. They stay on this computer, and the page never shows them again.`),
      env.box,
      h('div', { class: 'acts' }, cancel(), submit('Save and try')),
    ),
  );
}

// kind: "command" or "url". now: the one that is changed.
export function edit(kind, now) {
  const plain = { autocomplete: 'off', spellcheck: 'false' };
  const far = kind === 'url';
  const label = h('input', {
    name: 'label',
    value: now?.label ?? '',
    required: true,
    maxlength: 40,
    placeholder: far ? 'Research agent' : 'My agent',
    ...plain,
  });
  const url = h('input', {
    name: 'url',
    type: 'url',
    required: true,
    value: now?.url ?? '',
    placeholder: 'https://my-agent.example.com',
    ...plain,
  });
  const header = h('input', {
    name: 'header',
    value: now ? (now.header ?? '') : 'X-Api-Key',
    placeholder: 'X-Api-Key',
    ...plain,
  });
  const secret = h('input', {
    name: 'secret',
    type: 'password',
    placeholder: now?.header ? 'Saved. Leave empty to keep it.' : '',
    autocomplete: 'new-password',
  });
  const command = h('input', {
    name: 'command',
    required: true,
    value: now?.command ?? '',
    placeholder: 'my-agent --acp',
    class: 'mono',
    ...plain,
  });
  const env = values(now?.env ?? []);
  const place = far
    ? [
        field(
          'Address',
          url,
          'Of an agent that speaks A2A. For LangSmith and LangGraph: the address of the deployment, then /a2a/ and the id of the assistant.',
        ),
        h(
          'div',
          { class: 'two-up' },
          field('Key (if it needs one)', secret),
          field('Sent in the header', header, 'LangSmith: X-Api-Key. Others often: Authorization.'),
        ),
        h(
          'p',
          { class: 'small quiet' },
          'What you write to it goes to that address. It gets no files from this computer.',
        ),
      ]
    : [
        field(
          'Command that starts it',
          command,
          'A program that speaks the Agent Client Protocol (ACP). It runs on this computer. Add only what you trust.',
        ),
        env.box,
      ];
  dialog(
    now ? `Change ${now.label}` : far ? 'An agent at an address' : 'An agent on this computer',
    form(
      async () => {
        const key = secret.value.trim();
        const saved = await api('/api/agents', {
          kind,
          label: label.value.trim(),
          was: now?.id,
          ...(far
            ? { url: url.value.trim(), header: key || now?.header ? header.value.trim() : '', secret: key }
            : { command: words(command.value.trim()), env: env.read() }),
        });
        close();
        show(saved.id);
        await changed();
        look(saved.id);
      },
      field('Name', label),
      ...place,
      h('div', { class: 'acts' }, cancel(), submit(now ? 'Save and try' : 'Add and try')),
    ),
  );
}
