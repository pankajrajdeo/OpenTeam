// One tool server: how it is, who has it, and what each of its tools may do.
import { h } from '../../../parts/element.js';
import { visible } from '../../../parts/words.js';
import { button, linkButton, plainButton, submitForGood } from '../../../parts/button.js';
import { form, search } from '../../../parts/field.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { pick } from '../../../parts/menu.js';
import { api } from '../../../app/server.js';
import { backTo, titled } from '../page.js';
import { giving } from '../giving.js';
import { attempt, changed, markOf, nameOf, show, tools } from './data.js';
import { edit } from './form.js';
import { signIn } from './signin.js';
import { health } from './health.js';
import { byHand } from '../../said.js';

const USES = [
  ['ask', 'Asks first'],
  ['free', 'Only looks things up'],
  ['off', 'Off'],
];
const asSaid = (t) => (t.reads === true ? 'free' : 'ask');

function remove(tool) {
  dialog(
    `Remove ${tool.name}?`,
    form(
      async () => {
        await api(`/api/tools/${tool.name}/delete`, {});
        close();
        show();
        await changed();
      },
      h(
        'p',
        {},
        'Members lose it from their next step on. Its keys and its sign-in are deleted here. At the service itself nothing changes.',
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Remove')),
    ),
  );
}

function about(t) {
  const text = visible(t.about);
  return text.length < 170
    ? h('small', {}, text || 'No description')
    : h('details', {}, h('summary', {}, h('small', {}, `${text.slice(0, 150)}…`)), h('small', {}, text));
}

function choices(tool) {
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const list = h('ul', { class: 'uses' });
  let last = Promise.resolve();
  const save = (uses) => {
    last = last.then(async () => {
      problem.hidden = true;
      try {
        const now = await api(`/api/tools/${tool.name}/use`, { tools: uses });
        Object.assign(tool, now);
      } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
      }
      draw();
    });
  };
  const finder = tool.tools.length > 12 ? search('Find a tool', 'Find a tool', { oninput: () => draw() }) : null;
  const find = finder?.querySelector('input');
  const draw = () => {
    const words = (find?.value ?? '').trim().toLowerCase();
    const shown = tool.tools.filter((t) => `${t.name} ${t.about}`.toLowerCase().includes(words));
    const spot = list.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : null;
    list.replaceChildren(
      ...shown.map((t) => {
        const use = h(
          'select',
          { 'aria-label': `What ${t.name} may do`, disabled: !tool.own, onchange: () => save({ [t.name]: use.value }) },
          USES.map(([value, words_]) => h('option', { value }, words_)),
        );
        use.value = t.use;
        return h(
          'li',
          { class: t.use === 'off' ? 'off' : '' },
          h(
            'div',
            {},
            h('b', { class: 'mono' }, visible(t.name)),
            about(t),
            t.reads == null
              ? ''
              : h(
                  'small',
                  {},
                  t.reads ? 'The server says: only looks things up' : 'The server says: can change things',
                ),
          ),
          use,
        );
      }),
      ...(shown.length
        ? []
        : [
            h(
              'li',
              {},
              h('p', { class: 'quiet' }, 'No tool fits.'),
              linkButton('Show all', () => {
                find.value = '';
                draw();
                find.focus();
              }),
            ),
          ]),
    );
    if (spot) list.querySelector(`[aria-label="${CSS.escape(spot)}"]`)?.focus({ preventScroll: true });
  };
  draw();
  const all = plainButton(
    'Set all',
    (e) =>
      pick(e.currentTarget, 'Set all tools', [
        {
          title: 'As the server says',
          about: 'What only looks things up is used without asking. The rest asks first.',
          act: () => save(Object.fromEntries(tool.tools.map((t) => [t.name, asSaid(t)]))),
        },
        { title: 'All ask first', act: () => save(Object.fromEntries(tool.tools.map((t) => [t.name, 'ask']))) },
        { title: 'All off', act: () => save(Object.fromEntries(tool.tools.map((t) => [t.name, 'off']))) },
      ]),
    { 'aria-haspopup': 'menu' },
  );
  return [
    h('div', { class: 'sechead' }, h('h3', {}, 'What its tools may do'), tool.own ? all : ''),
    h(
      'details',
      { class: 'more', 'data-key': 'terms' },
      h('summary', {}, 'What the choices mean'),
      h(
        'dl',
        { class: 'facts terms' },
        h('dt', {}, 'Asks first'),
        h(
          'dd',
          {},
          'You are asked each time, where the crew asks you. In conversations that only read, members do not have it.',
        ),
        h('dt', {}, 'Only looks things up'),
        h('dd', {}, 'Used without asking, in every conversation.'),
        h('dt', {}, 'Off'),
        h('dd', {}, 'Members do not get it.'),
      ),
      h(
        'p',
        { class: 'small quiet' },
        'What the server says about a tool is only a hint. A tool that it adds later asks first.',
      ),
    ),
    tool.own ? '' : byHand(),
    problem,
    finder ?? '',
    list,
  ];
}

export function paintServer(box, name) {
  const tool = tools.all.find((t) => t.name === name);
  if (!tool) {
    box.append(backTo('tools', 'Tools'), titled(name), h('p', {}, 'Nothing is connected under this name any more.'));
    return;
  }
  const again = button(tool.state ? 'Try again' : 'Try', async () => {
    again.disabled = true;
    again.textContent = 'Trying';
    await attempt(name);
  });
  const more = tool.own
    ? [plainButton('Change', () => edit(tool)), plainButton('Remove', () => remove(tool), { class: 'bad' })]
    : [];
  box.append(
    backTo('tools', 'Tools'),
    titled([markOf(tool), nameOf(tool)]),
    tool.about ? h('p', {}, tool.about) : '',
    h(
      'dl',
      { class: 'facts' },
      h('dt', {}, 'State'),
      h('dd', {}, health(tool), tool.state !== 'works' && tool.why ? h('p', { class: 'small' }, tool.why) : ''),
      h('dt', {}, tool.url ? 'Address' : 'Starts'),
      h('dd', { class: 'mono' }, tool.url ?? tool.command),
      tool.signed === 'in' || tool.keys.length || tool.veiled
        ? [
            h('dt', {}, 'Access'),
            h(
              'dd',
              {},
              tool.signed === 'in'
                ? 'Signed in'
                : tool.keys.length
                  ? `Has a value for ${tool.keys.join(', ')}`
                  : 'The key is part of it and is not shown',
            ),
          ]
        : '',
    ),
    h(
      'div',
      { class: 'acts under left' },
      tool.state === 'sign_in'
        ? button('Sign in', () => signIn(tool))
        : [tool.offers ? button('Sign in', () => signIn(tool)) : '', again],
      more,
    ),
    tool.offers && tool.state === 'works'
      ? h(
          'p',
          { class: 'small quiet' },
          'It answers without a sign-in. What is yours, and most of what writes, needs one.',
        )
      : '',
    h('h3', {}, 'Who has it'),
    giving('tools', name),
  );
  if (tool.tools.length) box.append(...choices(tool).filter(Boolean));
  else
    box.append(
      h('h3', {}, 'What its tools may do'),
      h(
        'p',
        { class: 'small quiet' },
        tool.state === 'works' ? 'It answered, but it has no tools.' : 'This is known once it has answered.',
      ),
    );
}
