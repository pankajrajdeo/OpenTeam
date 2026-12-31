// The form of a channel agent: where it answers, with which program and account, what it may read, and who decides.
import { h } from '../../../parts/element.js';
import { label } from '../../../parts/words.js';
import { button, iconButton, linkButton, submit } from '../../../parts/button.js';
import { choices, segments } from '../../../parts/choice.js';
import { field, form, group } from '../../../parts/field.js';
import { app, ready } from '../../../app/state.js';
import { api } from '../../../app/server.js';
import { upload } from '../../panel/viewer.js';
import { engine } from '../fields.js';
import { addToTeam, everyMessage } from '../ms-steps.js';
import { address, backTo, go, titled } from '../page.js';
import { APPS, desk, load, personName, shownName } from './data.js';

const NEW = {
  name: '',
  app: 'slack',
  channel: '',
  trigger: 'every',
  task: 'answer',
  member: '',
  harness: '',
  model: null,
  effort: null,
  account: null,
  sources: [],
  core: '',
  deciders: [],
  review: 'always',
  per_person: 5,
  per_day: 40,
  remind_hours: 4,
  give_up_hours: 24,
  keep_days: 180,
  tell_waiting: true,
  second_look: true,
};
const CLOSED =
  'Microsoft says that a bot cannot post in a private channel. Choose a group chat, a shared channel, or a channel of a small team.';

const select = (name, options, value) => {
  const box = h(
    'select',
    { name },
    options.map(([v, words]) => h('option', { value: v }, words)),
  );
  box.value = value;
  return box;
};
const check = (name, words, on, about = '') => {
  const box = h('input', { type: 'checkbox', name });
  box.checked = on;
  return [h('label', { class: 'pick' }, box, h('span', {}, words), about ? h('small', {}, about) : ''), box];
};

// A form that was begun stays as it is when the person looks at another page meanwhile.
const begun = new Map();
export function agentForm(agent) {
  const key = agent?.id ?? '';
  if (!begun.has(key))
    begun.set(
      key,
      build(agent, () => {
        begun.delete(key);
        if (agent) go('channel-agents', { of: agent.id });
        else go('channel-agents');
      }),
    );
  return begun.get(key);
}

/* ---------- where it answers, and who decides ---------- */

// The channels and the people depend on the app, so both parts are drawn again when another one is chosen.
function places(a, now) {
  const kind = select(
    'app',
    Object.entries(APPS).map(([id, one]) => [id, one.option ?? one.name]),
    a.app,
  );
  const [where, team] = [h('div', { class: 'stacked' }), h('div', { class: 'stacked' })];
  let channel;
  let core;
  let people = [];
  let others;
  const here = () => desk.data.apps[kind.value];
  const at = (box) => (kind.value === 'teams' ? here().channels.find((c) => c.id === box.value) : null);

  // Microsoft Teams gives a bot every message only with a permission, and Microsoft's own pages disagree about private channels.
  const heard = h('div', { class: 'stacked', role: 'status' });
  const teamHeard = h('p', { class: 'quiet small', role: 'status' });
  function hear() {
    const [asks, ours] = [at(channel), at(core)];
    const words = !asks
      ? ''
      : asks.kind === 'private'
        ? CLOSED
        : asks.every
          ? 'Every message that a person writes there arrives here.'
          : now.trigger === 'every'
            ? 'So far only messages that mention OpenTeam arrive from there.'
            : 'What is written while this computer sleeps is lost, unless the app may read every message there.';
    heard.replaceChildren(
      ...[
        words ? h('p', { class: 'quiet small' }, words) : '',
        asks && asks.kind !== 'private' && !asks.every ? everyMessage() : '',
      ].filter(Boolean),
    );
    heard.hidden = !words;
    teamHeard.textContent = !ours
      ? ''
      : ours.kind === 'private'
        ? CLOSED
        : ours.every
          ? ''
          : 'Replies there have to mention OpenTeam. The buttons work without that.';
    teamHeard.hidden = !teamHeard.textContent;
  }
  function who() {
    const deciders = kind.value === a.app ? a.deciders : [];
    const seen = here().channels.find((c) => c.id === core.value)?.people ?? {};
    const { me } = here();
    const all = [...new Set([...(me ? [me] : []), ...Object.keys(seen)])];
    people = all.map((id) => [
      id,
      ...check(
        'decider',
        id === me ? 'You' : personName(kind.value, id, seen[id]),
        deciders.includes(id) || (!deciders.length && id === me),
      ),
    ]);
    others = h('input', {
      name: 'deciders',
      autocomplete: 'off',
      spellcheck: 'false',
      value: deciders.filter((d) => !all.includes(d)).join(', '),
    });
    const one = APPS[kind.value];
    team.replaceChildren(
      field(
        'Where they are asked',
        core,
        core.value ? '' : `Or choose a channel, so that others can decide too. ${one.team}`,
      ),
      teamHeard,
      core.value
        ? h(
            'fieldset',
            {},
            h('legend', {}, 'Who may decide'),
            people.map(([, el]) => el),
            field(
              kind.value === 'teams'
                ? 'More object IDs, with commas between them'
                : 'More member IDs, with commas between them',
              others,
              one.ids,
            ),
          )
        : '',
    );
  }
  function draw() {
    const found = here();
    const one = APPS[kind.value];
    const saved = kind.value === a.app ? a : { channel: '', core: '' }; // another app has other channels
    const options = (value, none) => [
      ['', none],
      ...found.channels.map((c) => [c.id, shownName(kind.value, c)]),
      ...(value && !found.channels.some((c) => c.id === value) ? [[value, value]] : []),
    ];
    channel = select('channel', options(saved.channel, 'Choose a channel'), channel?.value || saved.channel);
    core = select('core', options(saved.core, 'On this page, only you'), core?.value || saved.core);
    for (const box of [channel, core]) if (box.selectedIndex < 0) box.value = '';
    core.addEventListener('change', () => {
      who();
      hear();
      core.focus();
    });
    channel.addEventListener('change', hear);
    where.replaceChildren(
      found.configured
        ? ''
        : h(
            'p',
            {},
            'First ',
            h('a', { href: address('chat', { of: kind.value }) }, `connect ${one.name}`),
            '. What you write here stays.',
          ),
      field('Channel it answers in', channel, one.where),
      linkButton('Look for new channels', async () => {
        await load();
        draw();
      }),
      found.problem ? h('p', { class: 'error' }, found.problem) : '',
      kind.value === 'teams' ? addToTeam() : '',
    );
    who();
    hear();
  }
  kind.addEventListener('change', () => {
    channel = core = null;
    draw();
  });
  draw();
  return {
    kind,
    where,
    team,
    heard,
    hear,
    value: () => ({
      app: kind.value,
      channel: channel.value,
      core: core.value,
      deciders: core.value
        ? [...people.filter(([, , box]) => box.checked).map(([id]) => id), ...others.value.split(',')]
        : [],
    }),
  };
}

/* ---------- with which program and account ---------- */

function answering(a) {
  const { coding, members, logins } = desk.data;
  const fine = coding.filter((c) => !c.why).map((c) => c.name);
  const member = select(
    'member',
    [['', 'No, only for this'], ...members.map((m) => [m.name, `${label(m.name)}, with ${label(m.harness)}`])],
    a.member,
  );
  const picked = engine(
    { harness: a.harness || fine.find((n) => ready().includes(n)) || fine[0], model: a.model, effort: a.effort },
    { onAgent: () => draw() },
  );
  for (const option of [...picked.harness.options]) if (!fine.includes(option.value)) option.remove();
  const account = h('select', { name: 'account' });
  const accountField = field('Account', account);
  const why = h('p', { class: 'quiet small', role: 'status' });
  const [sure, confirm] = check('confirm', '', false);
  const own = h('div', { class: 'stacked' }, picked.all);
  const of = () => members.find((m) => m.name === member.value);
  const agent = () => of()?.harness ?? picked.harness.value;
  const drawAccount = () => {
    const found = (logins[agent()] ?? []).find(
      (l) => l.account === (member.value ? (of()?.account ?? '') : account.value),
    );
    why.textContent = found?.why ?? '';
    why.hidden = !why.textContent;
    sure.hidden = !found?.confirm;
    confirm.checked = !!found?.ok && !!found.confirm;
    sure.querySelector('span').textContent =
      `My organization${found?.org ? ` (${found.org})` : ''} allows this account to answer other people`;
  };
  function draw() {
    own.hidden = accountField.hidden = !!member.value;
    const all = logins[agent()] ?? [];
    account.replaceChildren(...all.map((l) => h('option', { value: l.account }, l.name)));
    account.value = all.some((l) => l.account === (a.account ?? ''))
      ? (a.account ?? '')
      : ((all.find((l) => l.ok) ?? all[0])?.account ?? '');
    drawAccount();
  }
  member.addEventListener('change', draw);
  account.addEventListener('change', drawAccount);
  draw();
  // Only what is installed here is worth a word; what is not is said where the coding agents stand.
  const cannot = coding.filter((c) => c.why && app.me.harnesses[c.name]?.ok);
  return {
    box: [
      members.length ? field('Is it a member of your team?', member) : '',
      own,
      accountField,
      why,
      sure,
      cannot.length
        ? h(
            'details',
            { class: 'more' },
            h(
              'summary',
              {},
              `Why not ${new Intl.ListFormat('en-GB', { type: 'disjunction' }).format(cannot.map((c) => label(c.name)))}?`,
            ),
            cannot.map((c) => h('p', { class: 'quiet small' }, `${label(c.name)}: ${c.why}`)),
          )
        : '',
    ],
    value: () => ({
      member: member.value,
      account: account.value || null,
      confirm: confirm.checked,
      ...(member.value
        ? {}
        : {
            harness: picked.harness.value,
            model: picked.model.disabled ? null : picked.model.value || null,
            effort: picked.effort.value || null,
          }),
    }),
  };
}

/* ---------- what it may read ---------- */

function reading(a) {
  const { projects } = desk.data;
  const chosen = a.sources.map((s) => ({ ...s }));
  const list = h('ul', { class: 'rows' });
  const said = h('p', { class: 'error', role: 'alert', hidden: true });
  const input = (name, key, s, more) =>
    h('input', {
      'aria-label': name,
      value: s[key] ?? '',
      autocomplete: 'off',
      spellcheck: 'false',
      oninput: (e) => {
        s[key] = e.target.value;
      },
      ...more,
    });
  const one = (s, i) => {
    let control;
    if ('project' in s) {
      const project = select(
        'project',
        projects.map((p) => [p, p]),
        s.project,
      );
      project.setAttribute('aria-label', `Project ${i + 1}`);
      project.addEventListener('change', () => {
        s.project = project.value;
      });
      control = [
        project,
        input(`Folder inside project ${i + 1}`, 'sub', s, { placeholder: 'All of it, or a folder such as docs…' }),
      ];
    } else
      control = s.upload
        ? h('span', { class: 'mono' }, s.name)
        : input(`Path of file ${i + 1}`, 'path', s, { class: 'mono', placeholder: '/Users/you/notes/faq.md…' });
    const [row, box] = check('public', 'It may be quoted in the channel', s.public);
    box.addEventListener('change', () => {
      s.public = box.checked;
    });
    return h(
      'li',
      { class: 'may-read' },
      h('div', { class: 'where' }, control),
      iconButton('close', `Take out file or folder ${i + 1}`, () => {
        chosen.splice(i, 1);
        draw();
      }),
      row,
    );
  };
  const draw = () => {
    list.replaceChildren(...chosen.map(one));
  };
  const add = (s) => {
    chosen.push(s);
    draw();
    list.lastElementChild.querySelector('input:not([type=checkbox]), select')?.focus();
  };
  const file = h('input', {
    type: 'file',
    multiple: true,
    hidden: true,
    onchange: async () => {
      said.hidden = true;
      for (const each of [...file.files]) {
        try {
          const found = await upload(each);
          add({ upload: found.id, name: found.name, public: false });
        } catch (error) {
          said.textContent = error.message;
          said.hidden = false;
        }
      }
      file.value = '';
    },
  });
  draw();
  return {
    box: [
      h(
        'p',
        { class: 'quiet' },
        'It reads a copy of these and nothing else. What may not be quoted is only used for drafts that you or your colleagues check.',
      ),
      list,
      said,
      h(
        'div',
        { class: 'acts' },
        projects.length
          ? button('Folder of a project', () => add({ project: projects[0], sub: '', public: false }), { class: 'low' })
          : '',
        button('File on this computer', () => add({ path: '', public: false }), { class: 'low' }),
        button('Upload a file', () => file.click(), { class: 'low' }),
        file,
      ),
    ],
    value: () => chosen.map(({ name: _, ...s }) => s),
  };
}

/* ---------- the whole form ---------- */

function build(agent, leave) {
  const a = agent ?? NEW;
  const now = { trigger: a.trigger, task: a.task, review: a.review };
  const name = h('input', {
    name: 'name',
    required: true,
    maxlength: 40,
    autocomplete: 'off',
    value: a.name,
    placeholder: 'Product helper…',
  });
  const at = places(a, now);
  const who = answering(a);
  const may = reading(a);
  const [lookRow, look] = check(
    'second_look',
    'Check every sentence against the files once more',
    a.second_look,
    'Each answer takes a little longer and uses a little more of the account.',
  );
  const [tellRow, tell] = check('tell_waiting', 'Tell the person who asked that somebody looks at it', a.tell_waiting);
  const alone = () => {
    lookRow.hidden = now.review !== 'sure' || now.task !== 'answer';
  };
  const pick = (key, then) => (value) => {
    now[key] = value;
    then();
  };
  alone();
  const numbers = [
    ['per_person', 'Questions of one person each day'],
    ['per_day', 'Questions each day'],
    ['remind_hours', 'Remind after hours', '0 is never'],
    ['give_up_hours', 'Give up after hours'],
    ['keep_days', 'Keep answers for days'],
  ].map(([key, words, hint]) => [
    key,
    h('input', {
      type: 'number',
      name: key,
      min: key === 'remind_hours' ? 0 : 1,
      required: true,
      inputmode: 'numeric',
      value: a[key],
    }),
    words,
    hint,
  ]);
  const part = (title, ...content) => h('section', { class: 'stacked' }, titled(title), content);

  return h(
    'div',
    { class: 'long-form' },
    backTo('channel-agents', 'Channel agents'),
    titled(agent ? `Change ${a.name}` : 'New channel agent'),
    form(
      async () => {
        await api(agent ? `/api/desk/agents/${a.id}` : '/api/desk/agents', {
          name: name.value,
          ...at.value(),
          ...now,
          ...who.value(),
          tell_waiting: tell.checked,
          second_look: look.checked,
          sources: may.value(),
          ...Object.fromEntries(numbers.map(([key, input]) => [key, Number(input.value)])),
        });
        await load();
        leave();
      },
      h('div', { class: 'two-up' }, field('Name', name, 'It signs with it.'), field('Chat app', at.kind)),
      at.where,
      group(
        'It looks at',
        segments(
          'It looks at',
          [
            ['every', 'Every new message'],
            ['mention', 'Only when mentioned'],
          ],
          a.trigger,
          pick('trigger', at.hear),
        ),
      ),
      at.heard,
      h(
        'fieldset',
        {},
        h('legend', {}, 'What it does'),
        choices(
          'What it does',
          [
            ['answer', 'Answers the question'],
            [
              'sort',
              'Tells your colleagues what kind of problem it is',
              'And who should look at it. It does not answer.',
            ],
          ],
          a.task,
          pick('task', alone),
        ),
      ),
      part('What it may read', may.box),
      part(
        'Who decides when it is not sure',
        at.team,
        h(
          'fieldset',
          {},
          h('legend', {}, 'Before an answer is posted'),
          choices(
            'Before an answer is posted',
            [
              ['always', 'They look at each answer first'],
              ['sure', 'It answers alone when it is sure'],
            ],
            a.review,
            pick('review', alone),
          ),
          lookRow,
          tellRow,
        ),
      ),
      part('What it works with', who.box),
      h(
        'details',
        { class: 'more' },
        h('summary', {}, 'Limits and times'),
        h(
          'div',
          { class: 'two-up' },
          numbers.map(([, input, words, hint]) => field(words, input, hint)),
        ),
      ),
      h(
        'div',
        { class: 'acts foot' },
        button('Cancel', leave, { class: 'plain' }),
        submit(agent ? 'Save channel agent' : 'Add channel agent'),
      ),
    ),
  );
}
