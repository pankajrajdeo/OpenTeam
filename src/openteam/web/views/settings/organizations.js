// Settings > Organizations: projects that work toward one goal, and what the team remembers for all of them. One of them is
// #settings=organizations&of=NAME, a new one &do=new. What is remembered is shown and changed on the page Memory.
import { h } from '../../parts/element.js';
import { count, label, list } from '../../parts/words.js';
import { button, iconButton, mainButton, submit, submitForGood } from '../../parts/button.js';
import { field, form, wrong } from '../../parts/field.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { pick } from '../../parts/menu.js';
import { empty } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { openMemory } from './memory.js';
import { address, backTo, go, only, part, titled } from './page.js';

const GOAL = 400;
const letters = new Intl.NumberFormat();
const mine = () => app.me.organizations ?? [];
const find = (name) => mine().find((o) => o.name === name);
const begun = new Map(); // the form of each one, kept while it is open, so that what is ticked and typed stays
const leave = (more = {}) => {
  begun.clear();
  go('organizations', more);
};

export const live = true;
export const title = (at) => (at.do === 'new' ? 'New organization' : (at.of ?? 'Organizations'));

function remove(org) {
  dialog(
    `Delete ${org.name}?`,
    form(
      async () => {
        await api(`/api/organizations/${encodeURIComponent(org.name)}/delete`, {});
        close();
        await hooks.reload();
        leave();
      },
      h(
        'p',
        { dir: 'auto' },
        org.projects.length
          ? org.projects.length === 1
            ? 'Its project stays and belongs to no organization. '
            : `Its ${org.projects.length} projects stay and belong to no organization. `
          : 'It holds no project. ',
        org.groups.length
          ? `${list(org.groups.map(label))} then ${org.groups.length === 1 ? 'works' : 'work'} in any project. `
          : '',
        org.lines
          ? `What the team remembers for all of it, ${count(org.lines, 'line')}, is deleted and cannot be put back.`
          : '',
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Delete organization')),
    ),
  );
}

// One line of the list: name, goal, how much belongs to it, and what waits for a yes.
function line(org) {
  const more = iconButton(
    'more',
    `More for ${org.name}`,
    () => pick(more, `More for ${org.name}`, [{ title: 'Delete…', bad: true, act: () => remove(org) }]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  const parts = [count(org.projects.length, 'project'), org.groups.length && count(org.groups.length, 'group')];
  return row({
    title: org.name,
    about: [
      org.goal ? h('span', { class: 'goal', dir: 'auto', title: org.goal }, org.goal) : '',
      h('span', {}, parts.filter(Boolean).join(', ')),
      org.waits ? state('yours', `${count(org.waits, 'thing')} to decide`) : '',
    ],
    end: h(
      'span',
      { class: 'acts' },
      h(
        'a',
        { class: 'b plain low', href: address('organizations', { of: org.name }), 'aria-label': `Open ${org.name}` },
        'Open',
      ),
      app.me.device ? '' : more,
    ),
  });
}

// The form of one: its name, its goal and which projects belong to it. A project of another organization moves after a question.
function made(org) {
  const key = org?.name ?? '';
  if (!begun.has(key)) begun.set(key, build(org));
  return begun.get(key);
}

function build(org) {
  const name = h('input', {
    name: 'name',
    required: true,
    maxlength: 60,
    autocomplete: 'off',
    dir: 'auto',
    value: org?.name ?? '',
    placeholder: 'Lung atlas',
  });
  const goal = h('textarea', { name: 'goal', rows: 3, dir: 'auto', placeholder: 'What all its projects work toward' });
  goal.value = org?.goal ?? '';
  const full = h('span', { class: 'num' });
  const counted = () => {
    const n = [...goal.value.trim()].length;
    full.textContent =
      n > GOAL
        ? `${letters.format(n - GOAL)} characters too many`
        : `${letters.format(n)} of ${letters.format(GOAL)} characters`;
    full.classList.toggle('error', n > GOAL);
    goal.setCustomValidity(n > GOAL ? `A goal may have ${GOAL} characters. Shorten it a little.` : '');
  };
  goal.addEventListener('input', counted);
  counted();
  const ticks = app.me.projects.map((p) => {
    const elsewhere = p.organization && p.organization !== org?.name ? p.organization : null;
    return h(
      'label',
      { class: 'pick' },
      h('input', {
        type: 'checkbox',
        name: 'projects',
        value: p.name,
        checked: !!org && p.organization === org.name,
        'data-elsewhere': elsewhere ?? '',
      }),
      h('span', { dir: 'auto' }, p.name),
      elsewhere ? h('small', { dir: 'auto' }, `In ${elsewhere}. Ticked, it moves here.`) : '',
    );
  });
  const send = async (data) => {
    const words = data.get('goal').trim();
    if ([...words].length > GOAL) throw wrong('goal', `A goal may have ${GOAL} characters. Shorten it a little.`);
    const projects = data.getAll('projects');
    const moving = ticks
      .map((t) => t.querySelector('input'))
      .filter((box) => box.checked && box.dataset.elsewhere)
      .map((box) => `${box.value} from ${box.dataset.elsewhere}`);
    const save = async () => {
      const done = await api('/api/organizations', {
        name: data.get('name').trim(),
        goal: words,
        projects,
        was: org?.name,
      });
      await hooks.reload();
      leave(org ? {} : { of: done.name });
    };
    if (!moving.length) return save();
    dialog(
      `Move ${list(moving.map((m) => m.split(' from ')[0]))} to ${data.get('name').trim()}?`,
      form(
        async () => {
          await save();
          close();
        },
        h(
          'p',
          { dir: 'auto' },
          `It leaves ${list([...new Set(moving.map((m) => m.split(' from ')[1]))])}. Members who work in it are then given what is remembered for ${data.get('name').trim()} instead.`,
        ),
        h('div', { class: 'acts' }, cancel(), submit(moving.length === 1 ? 'Move project' : 'Move projects')),
      ),
    );
  };
  return form(
    send,
    field('Name', name),
    field('Goal', goal, ['One or two sentences. Every member in its projects reads it before it begins. ', full]),
    h(
      'fieldset',
      { class: 'ticks' },
      h('legend', {}, 'Projects'),
      ticks.length
        ? ticks
        : h(
            'p',
            { class: 'quiet' },
            'There is no project yet. ',
            h('a', { href: address('projects') }, 'Add a project'),
          ),
    ),
    h(
      'div',
      { class: 'acts foot' },
      button('Cancel', () => leave(), { class: 'plain' }),
      submit(org ? 'Save' : 'Add organization'),
    ),
  );
}

function one(org) {
  const groups = org.groups.length
    ? rows(
        org.groups.map((g) =>
          row({ title: label(g), about: 'Works only in its projects', href: address('groups', { of: g }) }),
        ),
      )
    : h(
        'p',
        { class: 'quiet' },
        'No group is tied to it. A group that is tied to it works only in its projects, so what it learns stays here.',
      );
  return h(
    'div',
    { class: 'long-form' },
    backTo('organizations', 'Organizations'),
    titled(org.name),
    app.me.device ? only('Organizations are changed') : made(org),
    part(
      'Remembered',
      button('Open', () => openMemory(`o:${org.name}`), {
        class: 'low',
        'aria-label': `Open what is remembered for ${org.name}`,
      }),
      h(
        'p',
        { class: 'quiet' },
        org.lines
          ? `${count(org.lines, 'line')} for all of ${org.name}.`
          : `Nothing is remembered for all of ${org.name} yet. Lines a member proposes, or that you move up from a project, appear here.`,
        org.waits ? [' ', state('yours', `${count(org.waits, 'thing')} to decide`)] : '',
      ),
    ),
    part('Groups', null, groups),
  );
}

export function draw(at) {
  const { device } = app.me;
  if (at.do === 'new' && !device)
    return [
      h(
        'div',
        { class: 'long-form' },
        backTo('organizations', 'Organizations'),
        titled('New organization'),
        made(null),
      ),
    ];
  if (at.of) {
    const org = find(at.of);
    if (org) return [one(org)];
    return [
      backTo('organizations', 'Organizations'),
      titled(at.of),
      h('p', {}, 'There is no organization with this name any more.'),
    ];
  }
  const add = () => mainButton('New organization', () => go('organizations', { do: 'new' }));
  return [
    titled('Organizations', device || !mine().length ? '' : add()),
    device ? only('Organizations are changed') : '',
    mine().length
      ? [
          h('p', { class: 'quiet' }, 'Projects that work toward one goal. The team remembers things for all of them.'),
          rows(mine().map(line)),
        ]
      : empty(
          'No organizations yet',
          'An organization holds projects that work toward one goal, and what the team remembers for all of them.',
          device ? '' : add(),
        ),
  ];
}
