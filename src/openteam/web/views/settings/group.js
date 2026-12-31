// The form of a group: who takes part, how they work together and where they ask the person.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { button, iconButton, linkButton, submit } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';
import { choices, toggle } from '../../parts/choice.js';
import { field, form } from '../../parts/field.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { accountField, engine, extras, helpers, models, skills } from './fields.js';
import { openMemory } from './memory.js';
import { backTo, go, line, titled } from './page.js';

export const WAYS = {
  share: [
    'One leads and splits it up',
    'The lead gives each of them tasks. What does not wait for something else goes on at the same time.',
  ],
  review: [
    'One builds, the others review',
    'The reviewers get the changed files. What they find is repaired and checked again.',
  ],
  relay: ['One after another', 'Plan, then the work, then the check. Each one gets what was written before.'],
  deliberation: ['Check each other', 'Everyone answers alone, then checks the answers of the others.'],
  parallel: ['Each on their own', 'Everyone answers alone. You see where they differ.'],
};
const PARTS = {
  share: { plans: 'Leads', works: 'Does tasks', checks: 'Checks' },
  review: { works: 'Builds', checks: 'Reviews' },
  relay: { plans: 'Plans', works: 'Does the work', checks: 'Checks' },
  deliberation: { checks: 'Answers', works: 'Answers, may change files' },
  parallel: { checks: 'Answers', works: 'Answers, may change files' },
};

// `who` is filled with the agents that are ready, one after another.
const STARTS = [
  [
    'Build and review',
    {
      name: 'build',
      about: 'Makes a change and has it reviewed',
      way: 'review',
      ask_me: { result: true },
      who: [
        { part: 'works' },
        { part: 'checks', role: 'Looks for mistakes and missing cases, not for matters of taste' },
      ],
    },
  ],
  [
    'Research',
    {
      name: 'research',
      about: 'Looks into a question from several sides',
      way: 'parallel',
      who: [
        { part: 'checks', role: 'Collects the facts, each with its source' },
        { part: 'checks', role: 'Looks for what speaks against the obvious answer' },
        { part: 'checks', role: 'Looks at cost, risk and what happens later' },
      ],
    },
  ],
  [
    'Second opinion',
    {
      name: 'opinions',
      about: 'Two answers that check each other',
      way: 'deliberation',
      who: [{ part: 'checks' }, { part: 'checks' }],
    },
  ],
  [
    'Plan then build',
    {
      name: 'planned',
      about: 'Shows you a plan before anything is changed',
      way: 'relay',
      ask_me: { plan: true, result: true },
      who: [{ part: 'plans' }, { part: 'works' }, { part: 'checks' }],
    },
  ],
  [
    'Share the work',
    {
      name: 'together',
      about: 'Splits larger work and does it at the same time',
      way: 'share',
      who: [
        { part: 'plans' },
        { part: 'works' },
        { part: 'works' },
        { part: 'checks', role: 'Checks what the others hand in' },
      ],
    },
  ],
  ['Empty', { way: 'review', who: [{ part: 'works' }, { part: 'checks' }] }],
];

// A form that was begun stays as it is when the person looks at another page meanwhile.
const begun = new Map();
export const drop = (key) => begun.delete(key);
export function teamForm(team) {
  const key = team.copied ? `copy ${team.copied}` : (team.name ?? '');
  if (!begun.has(key)) begun.set(key, build(team, key));
  return begun.get(key);
}

const SUB = { depth: 2, at_once: 3, model: 'same' };
const HELD = ['harness', 'model', 'effort', 'role', 'name', 'account', 'skills', 'tools', 'web'];

const choose = (title, value, list, change) => {
  const el = h(
    'select',
    { onchange: (e) => change(e.target.value) },
    list.map(([v, words]) => h('option', { value: v }, words)),
  );
  el.value = String(value ?? '');
  return field(title, el);
};
const number = (title, name, value, max, hint, change) =>
  field(
    title,
    h('input', {
      type: 'number',
      name,
      min: 1,
      max,
      value: value ?? '',
      placeholder: String(max),
      inputmode: 'numeric',
      oninput: (e) => change(e.target.value ? Number(e.target.value) : null),
    }),
    hint,
  );
const turn = (title, about, on, change) => {
  const el = toggle(title, on, () => {
    const next = el.getAttribute('aria-checked') !== 'true';
    el.setAttribute('aria-checked', String(next));
    change(next);
  });
  return line(title, about, el);
};

// The fields of one that is no member: which model, what it looks at, what it may use. `row` is written into as they change.
function details(row, agents, i) {
  const fields = engine(row.member ? { harness: agents[0] } : row);
  const keep = () => {
    if (!row.member) Object.assign(row, { model: fields.model.value || null, effort: fields.effort.value || null });
  };
  fields.model.addEventListener('change', keep);
  fields.effort.addEventListener('change', keep);
  if (row.sub === undefined) row.sub = { ...SUB };
  const account = h('div', {
    onchange: (e) => {
      if (e.target.name === 'account') row.account = e.target.value || null;
    },
  });
  const kit = h('div', { class: 'stacked' });
  const box = h(
    'details',
    {
      open: row.open,
      ontoggle: () => {
        row.open = box.open;
      },
    },
    h('summary', {}, 'Model, task and what it may use'),
    h(
      'div',
      { class: 'stacked' },
      h(
        'div',
        { class: 'two-up' },
        fields.modelField,
        fields.effortField,
        field(
          'Name in the group',
          h('input', {
            value: row.name ?? '',
            maxlength: 24,
            pattern: '[A-Za-z0-9][A-Za-z0-9_\\-]*',
            autocomplete: 'off',
            placeholder: 'Chosen for you',
            'aria-label': `Name of member ${i + 1} in the group`,
            oninput: (e) => {
              row.name = e.target.value.trim() || null;
            },
          }),
        ),
        account,
      ),
      field(
        'What this one looks at (optional)',
        h(
          'textarea',
          {
            maxlength: 1000,
            rows: 2,
            dir: 'auto',
            oninput: (e) => {
              row.role = e.target.value.trim() || null;
            },
          },
          row.role ?? '',
        ),
      ),
      kit,
    ),
  );
  const draw = () => {
    box.hidden = !!row.member;
    account.replaceChildren(row.member ? '' : accountField(row.harness, row.account));
    if (row.member) {
      kit.replaceChildren();
      return;
    }
    if (fields.harness.value !== row.harness) {
      fields.harness.value = row.harness;
      fields.harness.dispatchEvent(new Event('change'));
    }
    const [may, own, use] = [helpers(row.sub), skills(row.skills ?? []), extras(row)];
    may.draw(row.harness);
    use.draw(row.harness);
    kit.replaceChildren(use.box, may.box, own.box);
    kit.onchange = () => Object.assign(row, { sub: may.value(), skills: own.value() }, use.value());
  };
  draw();
  return { box, draw };
}

function build(given, key) {
  const old = given.name && !given.copied ? given.name : null;
  const team = structuredClone({ name: '', about: '', way: 'review', ask_me: {}, limits: {}, members: [], ...given });
  team.rounds ??= 2;
  const agents = ready().length ? ready() : Object.keys(app.me.harnesses);
  let rows = team.members.map((m) => ({ ...m }));
  const leave = () => {
    drop(key);
    go('groups');
  };

  const name = h('input', {
    name: 'name',
    value: team.name,
    required: true,
    maxlength: 24,
    pattern: '[A-Za-z][A-Za-z0-9_\\-]*',
    title: 'Letters, digits, - and _, beginning with a letter',
    autocomplete: 'off',
    spellcheck: 'false',
    placeholder: 'build…',
    oninput: () => {
      team.name = name.value;
    },
  });
  const about = h('input', {
    name: 'about',
    value: team.about ?? '',
    maxlength: 200,
    autocomplete: 'off',
    dir: 'auto',
    placeholder: 'Makes a change and has it reviewed…',
    oninput: () => {
      team.about = about.value;
    },
  });
  const who = h('ul', { class: 'rows' });
  const alike = h('p', { class: 'quiet small', role: 'status' });
  const [ways, asks, more] = [h('div', {}), h('div', {}), h('div', { class: 'two-up' })];

  function drawAlike() {
    const used = new Set(rows.map((r) => (r.member ? named().find((m) => m.name === r.member)?.harness : r.harness)));
    alike.textContent =
      rows.length > 1 && used.size === 1
        ? `All work with ${label([...used][0])}. They share its limit, and they may miss the same mistakes.`
        : '';
    alike.hidden = !alike.textContent;
  }

  // Each way has its own parts, and only one member may change files.
  function fitParts() {
    const offered = PARTS[team.way];
    for (const row of rows) if (!offered[row.part]) row.part = 'checks';
    // Shared work: one leads, any number do tasks. Everywhere else only one changes files.
    if (team.way === 'share') {
      rows
        .filter((r) => r.part === 'plans')
        .slice(1)
        .forEach((r) => {
          r.part = 'works';
        });
      if (rows.length && !rows.some((r) => r.part === 'works'))
        (rows.findLast((r) => r.part !== 'plans') ?? rows[0]).part = 'works';
      return;
    }
    let works = false;
    for (const row of rows) {
      if (row.part === 'works' && works) row.part = 'checks';
      works ||= row.part === 'works';
    }
    if (
      !works &&
      rows.length &&
      (team.way === 'review' || (team.way === 'relay' && !rows.some((r) => r.part === 'plans')))
    )
      rows[0].part = 'works';
  }

  function mate(row, i) {
    const part = choose('Part', row.part, Object.entries(PARTS[team.way]), (value) => {
      const single = team.way === 'share' ? 'plans' : 'works'; // the part that only one can have changes places
      if (value === single) for (const other of rows) if (other !== row && other.part === single) other.part = row.part;
      row.part = value;
      fitParts();
      drawRows();
      who.children[i]?.querySelector('select')?.focus();
    });
    const inside = details(row, agents, i);
    const said = h('small', { class: 'quiet', dir: 'auto' });
    const drawSaid = () => {
      const member = row.member && named().find((m) => m.name === row.member);
      said.textContent = member
        ? [[label(member.harness), member.model].filter(Boolean).join(', '), member.role].filter(Boolean).join('. ')
        : '';
      said.hidden = !said.textContent;
    };
    const person = h(
      'select',
      {
        onchange: () => {
          const [kind, value] = [person.value[0], person.value.slice(2)];
          if (kind === 'm') row.member = value;
          else
            Object.assign(row, {
              member: null,
              harness: value,
              model: null,
              effort: null,
              account: null,
              sub: { ...SUB },
            });
          inside.draw();
          drawSaid();
          drawAlike();
        },
      },
      named().length
        ? h(
            'optgroup',
            { label: 'Members' },
            named().map((m) => h('option', { value: `m:${m.name}` }, label(m.name))),
          )
        : '',
      row.member && !named().some((m) => m.name === row.member)
        ? h('option', { value: `m:${row.member}`, disabled: true }, `${label(row.member)} (removed)`)
        : '',
      h(
        'optgroup',
        { label: 'Without a name' },
        Object.entries(app.me.harnesses).map(([n, s]) =>
          h('option', { value: `a:${n}` }, label(n), s.ok ? '' : ' (not ready)'),
        ),
      ),
    );
    person.value = row.member ? `m:${row.member}` : `a:${row.harness}`;
    drawSaid();
    return h(
      'li',
      {},
      h(
        'div',
        { class: 'mate', role: 'group', 'aria-label': `Member ${i + 1}` },
        field('Who', person),
        part,
        iconButton(
          'close',
          `Take out member ${i + 1}`,
          () => {
            rows.splice(i, 1);
            fitParts();
            drawRows();
            who.children[Math.min(i, rows.length - 1)]?.querySelector('select')?.focus();
          },
          { disabled: rows.length < 2 },
        ),
        said,
        inside.box,
      ),
    );
  }
  function drawRows() {
    who.replaceChildren(...rows.map(mate));
    drawAlike();
  }

  // Everyone with one program, each with another of its models as far as there are any; or one program after another.
  async function refill(agent) {
    const offered = agent ? await models(agent) : [];
    rows = rows.map((row, i) => ({
      part: row.part,
      role: row.role,
      name: row.name,
      open: row.open,
      harness: agent || agents[i % agents.length],
      model: offered.length > 1 ? offered[i % offered.length].id : null,
    }));
    drawRows();
  }
  const fill = button(
    'Fill with…',
    () =>
      pick(fill, 'Fill the group with', [
        ...agents.map((n) => ({
          title: `Only ${label(n)}`,
          about: 'With different models, where there are some',
          act: () => refill(n),
        })),
        agents.length > 1 && { title: 'One program after another', act: () => refill('') },
      ]),
    { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );

  const drawWays = () =>
    ways.replaceChildren(
      choices(
        'How they work',
        Object.entries(WAYS).map(([id, [title, words]]) => [id, title, words]),
        team.way,
        (id) => {
          team.way = id;
          fitParts();
          drawRows();
          drawAsks();
          drawMore();
        },
      ),
    );
  const drawAsks = () =>
    asks.replaceChildren(
      turn(
        'Show me the plan first',
        'You say yes, no or what to change. Nothing is changed before that.',
        team.ask_me.plan,
        (on) => {
          team.ask_me.plan = on;
        },
      ),
      team.way === 'share'
        ? ''
        : turn(
            'Ask me about the result',
            'When files were changed, you keep them or send them back with your words.',
            team.ask_me.result,
            (on) => {
              team.ask_me.result = on;
            },
          ),
    );
  function drawMore() {
    if (team.way === 'share') {
      more.replaceChildren(
        h('p', { class: 'quiet small' }, 'Shared work has no limits of its own. Those of every conversation count.'),
      );
      return;
    }
    more.replaceChildren(
      team.way === 'review'
        ? choose(
            'Repairs at most',
            team.rounds,
            [
              [1, '1'],
              [2, '2'],
              [3, '3'],
            ],
            (v) => {
              team.rounds = Number(v);
            },
          )
        : '',
      number(
        'Steps at most',
        'turns',
        team.limits.turns,
        app.me.limits.turns,
        'Then the group asks you whether to go on.',
        (v) => {
          team.limits.turns = v;
        },
      ),
      number(
        'Minutes at most',
        'minutes',
        team.limits.minutes,
        app.me.limits.minutes,
        'Waiting for you does not count.',
        (v) => {
          team.limits.minutes = v;
        },
      ),
    );
  }

  function begin({ who: mates, ...rest }) {
    Object.assign(team, { about: '', ask_me: {}, name: '' }, structuredClone(rest));
    name.value = team.name;
    about.value = team.about;
    rows = mates.map((s, i) => ({ ...s, harness: agents[i % agents.length] }));
    fitParts();
    drawWays();
    drawAsks();
    drawMore();
    drawRows();
  }
  const starts = h(
    'div',
    { class: 'acts', role: 'group', 'aria-label': 'Start from' },
    h('span', { class: 'quiet' }, 'Start from'),
    STARTS.map(([title, start]) =>
      button(
        title,
        (e) => {
          for (const b of starts.querySelectorAll('button'))
            b.setAttribute('aria-pressed', String(b === e.currentTarget));
          begin(start);
        },
        { class: 'low', 'aria-pressed': 'false' },
      ),
    ),
  );

  if (rows.length) {
    drawWays();
    drawAsks();
    drawMore();
    drawRows();
  } else {
    starts.querySelector('button').setAttribute('aria-pressed', 'true');
    begin(STARTS[0][1]);
  }
  // Tied to an organization, a group works only in its projects, and what it learns stays there.
  const orgs = app.me.organizations ?? [];
  const tied = h('select', { name: 'organization' }, h('option', { value: '' }, 'None, it works in every project'));
  tied.append(...orgs.map((o) => h('option', { value: o.name }, o.name)));
  tied.value = orgs.some((o) => o.name === team.organization) ? team.organization : '';
  const belongs = field('Belongs to', tied, 'Then it is started only in the projects of that organization.');
  const kept = old
    ? h(
        'p',
        {},
        linkButton('What the group remembers', () => openMemory(`g:${old}`)),
      )
    : '';
  const send = async () => {
    const members = rows.map((r) =>
      r.member
        ? { member: r.member, part: r.part }
        : {
            part: r.part,
            ...Object.fromEntries(HELD.filter((k) => r[k] === true || r[k]?.length).map((k) => [k, r[k]])),
            sub: app.me.harnesses[r.harness]?.subs?.ok ? r.sub : null,
          },
    );
    await api('/api/groups', {
      name: name.value.trim(),
      about: about.value.trim() || null,
      members,
      way: team.way,
      rounds: team.rounds,
      ask_me: team.ask_me,
      limits: team.limits,
      was: old ?? undefined,
      ...(orgs.length && { organization: tied.value }),
    });
    await hooks.reload();
    leave();
  };
  return h(
    'div',
    { class: 'long-form' },
    backTo('groups', 'Groups'),
    titled(old ? `Change ${label(old)}` : 'New group'),
    form(
      send,
      old || given.copied ? '' : starts,
      h(
        'div',
        { class: 'two-up' },
        field('Name', name, 'One word of up to 24 letters'),
        field('What it is for (optional)', about, 'The lead reads it when it chooses a group.'),
      ),
      h(
        'section',
        {},
        titled('Members', fill),
        who,
        alike,
        button(
          'Add a member',
          () => {
            rows.push({ part: 'checks', harness: agents[rows.length % agents.length] });
            drawRows();
            who.lastElementChild.querySelector('select').focus();
          },
          { class: 'low' },
        ),
      ),
      h('section', {}, titled('How they work'), ways),
      orgs.length ? h('section', {}, titled('Organization'), belongs, kept) : '',
      h('section', {}, titled('When they ask you'), asks),
      h('details', { class: 'more' }, h('summary', {}, 'Limits'), more),
      h('p', { class: 'quiet small' }, 'Members change files only as far as the conversation allows it.'),
      h(
        'div',
        { class: 'acts foot' },
        button('Cancel', leave, { class: 'plain' }),
        submit(old ? 'Save group' : 'Add group'),
      ),
    ),
  );
}
