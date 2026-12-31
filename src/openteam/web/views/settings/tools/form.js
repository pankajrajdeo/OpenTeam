// Adding a tool server or changing one. It is tried before it is kept.
import { h } from '../../../parts/element.js';
import { button, linkButton, plainButton, submit } from '../../../parts/button.js';
import { field, form, wrong } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { changed, known, markOf, nameOf, show } from './data.js';
import { isReference, referenceLine } from '../reference.js';
import { clientFields, opens, signIn } from './signin.js';

// tool: the one that is changed. from: what the form begins with, { name, url | command, about, keys, key, veiled, source }; with
// `source` the server takes what is left empty from where it was found.
export function edit(tool, from = {}) {
  const now = tool ?? from;
  const service = !tool && from.title; // one of the list: only what it needs is asked, the rest is filled in and folded away
  const near = h('input', { type: 'radio', name: 'where', value: 'command' });
  const far = h('input', { type: 'radio', name: 'where', value: 'url' });
  (now.command ? near : far).checked = true;
  const name = h('input', {
    name: 'name',
    value: now.name ?? '',
    disabled: Boolean(tool),
    required: true,
    maxlength: 24,
    pattern: '[a-z][a-z0-9_\\-]*',
    title: 'Small letters, digits, - and _, beginning with a letter',
    placeholder: 'tracker',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const about = h('input', {
    name: 'about',
    value: now.about ?? '',
    maxlength: 200,
    placeholder: 'Our issues and releases',
    autocomplete: 'off',
  });
  const url = h('input', {
    name: 'url',
    type: 'url',
    value: now.url ?? '',
    placeholder: 'https://tracker.example.com/mcp',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const command = h('input', {
    name: 'command',
    value: now.command ?? '',
    placeholder: 'npx -y @example/tracker-mcp',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const places = [
    field('Address', url),
    field('Command that starts it', command, 'It runs on this computer with your rights. Add only what you trust.'),
  ];

  // An address or a command with a key in it is shown without the key, and stays as it is until another one is written.
  let kept = Boolean(now.veiled);
  if (kept) {
    const [input, place] = now.command ? [command, places[1]] : [url, places[0]];
    input.type = 'text';
    input.disabled = true;
    place.append(
      h('small', {}, 'It holds a key, which is not shown. '),
      linkButton('Write another one', (e) => {
        kept = false;
        input.type = now.command ? 'text' : 'url';
        input.disabled = false;
        input.value = '';
        e.currentTarget.previousSibling.remove();
        e.currentTarget.remove();
        input.focus();
      }),
    );
  }

  const keys = h('div', { class: 'stacked' });
  const hint = h('small', { class: 'quiet small' });
  const key = (called = '', saved = false) => {
    const value = h('input', {
      type: 'password',
      'aria-label': `Value of ${called || 'the key'}`,
      placeholder: saved
        ? from.source
          ? 'Taken from there'
          : 'Saved'
        : near.checked
          ? 'Value or reference'
          : service
            ? 'Token'
            : 'Bearer …',
      autocomplete: 'new-password',
    });
    const line = referenceLine(value);
    const el = h(
      'div',
      { class: 'keyline' },
      h(
        'div',
        { class: 'keyrow' },
        h('input', {
          'aria-label': 'Name of the key',
          value: called,
          placeholder: near.checked ? 'TRACKER_TOKEN' : 'Authorization',
          autocomplete: 'off',
          spellcheck: 'false',
        }),
        value,
        plainButton(
          'Remove',
          () => {
            el.remove();
            more.focus();
          },
          { 'aria-label': `Remove ${called || 'this key'}` },
        ),
      ),
      line,
    );
    keys.append(el);
    return el;
  };
  const more = plainButton('Add a key', () => key().querySelector('input').focus());
  for (const one of now.keys ?? []) key(one, !(from.needs ?? []).includes(one));
  if (from.key) {
    key('Authorization');
    more.hidden = Boolean(service);
  }

  // GitHub can use the sign-in that `gh` has on this computer. Then no key is written here.
  let gh = Boolean(tool?.gh);
  const byKey = h(
    'div',
    { class: 'stacked' },
    hint,
    service && from.key && from.at ? h('div', {}, opens(`${service} to make one`, from.at)) : '',
    keys,
    more,
  );
  const ghSaid = h(
    'p',
    { class: 'small' },
    'Uses the sign-in of gh on this computer. Members then have all rights that gh has. Tools that write ask you first. The token is read when work begins and is not stored.',
  );
  const ghSwitch = button(
    '',
    () => {
      gh = !gh;
      draw();
    },
    { class: 'low' },
  );
  const ghBox = h('div', { class: 'stacked', hidden: !(from.gh || tool?.gh) }, ghSaid, h('div', {}, ghSwitch));

  const client = clientFields(now, from);
  const own = from.steps
    ? h(
        'div',
        { class: 'stacked' },
        h('p', {}, `${from.title} lets in only apps that you register there yourself. You do this once.`),
        client.box,
      )
    : h(
        'details',
        { open: Boolean(now.client) },
        h('summary', {}, 'Sign in with a client of my own'),
        h('div', { class: 'stacked' }, client.box),
      );
  const draw = () => {
    [byKey.hidden, ghSaid.hidden, ghSwitch.textContent] = [gh, !gh, gh ? 'Use a key instead' : 'Use my gh sign-in'];
    [places[0].hidden, places[1].hidden, own.hidden] = [near.checked, far.checked, near.checked || gh];
    url.required = far.checked && !kept;
    command.required = near.checked && !kept;
    hint.textContent = near.checked
      ? 'The command gets them as environment variables.'
      : from.steps
        ? 'Not needed: you sign in in the browser.'
        : (from.key ??
          'Leave this empty to sign in in the browser. Else a key is sent as a header: for most services with the name Authorization and the value Bearer, a space and your key.');
    if (!from.steps && !gh)
      hint.textContent +=
        ' A value can also be a reference to 1Password or AWS Secrets Manager, such as op://vault/item/field. It is read when work begins and is not stored here.';
    if ((now.keys ?? []).length) hint.textContent += ' What is saved already stays if you leave its field empty.';
  };
  for (const el of [far, near]) el.addEventListener('change', draw);
  draw();

  const called = [
    field('Name', name, tool ? '' : 'Members see the tools under this name.'),
    field('What it is for (optional)', about),
  ];
  const where = h(
    'fieldset',
    {},
    h('legend', {}, 'Where it is'),
    h(
      'div',
      { class: 'stacked' },
      h(
        'div',
        {},
        h('div', { class: 'seg' }, h('label', {}, far, 'At an address'), h('label', {}, near, 'On this computer')),
      ),
      places,
    ),
  );
  const byKeys = h(
    'fieldset',
    {},
    h('legend', {}, tool?.gh || from.gh ? 'Sign-in' : 'Keys'),
    h('div', { class: 'stacked' }, ghBox, byKey),
  );
  // What a known service needs stands open; a mistake in the folded part opens it.
  const asked = () => {
    const first = from.steps
      ? [own]
      : from.how === 'key'
        ? [byKeys]
        : from.how === 'local'
          ? [h('p', {}, 'It runs on this computer with your rights.')]
          : [];
    const rest = h(
      'details',
      {},
      h('summary', {}, 'Name, address and more'),
      h(
        'div',
        { class: 'stacked' },
        called,
        where,
        first.includes(byKeys) ? '' : byKeys,
        first.includes(own) ? '' : own,
      ),
    );
    rest.addEventListener(
      'invalid',
      () => {
        rest.open = true;
      },
      true,
    );
    return first.length ? [...first, rest] : [...called, where, byKeys, own];
  };
  const wait = h('div', { role: 'status' });
  const el = form(
    async () => {
      const values = {};
      for (const line of keys.children) {
        const [called, value] = [...line.querySelectorAll('input')].map((i) => i.value.trim());
        if (called)
          values[called] =
            /^authorization$/i.test(called) && value && !/\s/.test(value) && !isReference(value)
              ? `Bearer ${value}`
              : value;
        else if (value) throw new Error('One of the keys has a value and no name.');
      }
      const place = near.checked
        ? { ...(kept ? {} : { line: command.value.trim() }), env: values }
        : {
            ...(kept ? {} : { url: url.value.trim() }),
            ...(gh ? { gh: true } : { headers: values, client: client.value() }),
          };
      if (!tool && known(name.value.trim()))
        throw wrong('name', `There is a tool server ${name.value.trim()} already. Choose another name.`);
      wait.replaceChildren(
        state('doing', near.checked ? 'Starting it. The first time can take a minute.' : 'Asking what it can do'),
      );
      let saved;
      try {
        saved = await api(from.source ? '/api/tools/bring' : '/api/tools', {
          name: tool?.name ?? name.value.trim(),
          was: tool?.name,
          about: about.value.trim(),
          free: Boolean(tool?.free),
          source: from.source,
          ...place,
        });
      } finally {
        wait.replaceChildren();
      }
      await changed();
      if (!el.isConnected || !el.closest('dialog').open) return; // the person has closed it meanwhile
      close();
      // Opened from somewhere else (a member asked for it): the person stays there.
      if (saved.state === 'sign_in' || (saved.offers && ['browser', 'app'].includes(from.how)))
        signIn(saved, from.then);
      else (from.then ?? show)(saved.name);
    },
    service ? asked() : [...called, where, byKeys, own],
    wait,
    h(
      'div',
      { class: 'acts' },
      cancel(),
      submit(from.steps ? 'Save and sign in' : service ? 'Connect' : 'Try and save'),
    ),
  );
  dialog(
    tool
      ? [markOf(tool), `Change ${nameOf(tool)}`]
      : from.title
        ? [markOf(from), `Connect ${from.title}`]
        : 'Custom connector',
    el,
  );
}
