// The form of a routine: a task that runs by itself. The rarely used half of it is behind "More".
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { submit } from '../../parts/button.js';
import { choices, segments, toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form, group } from '../../parts/field.js';
import { app, named, ready } from '../../app/state.js';
import { branches } from '../project/projects.js';
import { api } from '../../app/server.js';
import { line } from './page.js';
import { CHAT } from '../conversation/talk.js';

export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const OFTEN = [
  ['minutes', 'Every few minutes'],
  ['hours', 'Every few hours'],
  ['day', 'Every day'],
  ['weekdays', 'Monday to Friday'],
  ['week', 'Every week'],
  ['once', 'Once'],
];
const LOOKS = [
  ['', 'Run each time'],
  ['files', 'Only when files changed', 'Nobody is woken while they stay as they are.'],
  ['git', 'Only when a branch has new commits', 'It fetches them first. Your files are not touched.'],
  [
    'command',
    'Only when a command says something new',
    'The command runs on this computer with your rights. Use one that only reads.',
  ],
];
const ENDS = [
  ['', 'It goes on until you pause it'],
  ['goal', 'Until a goal is reached', 'A member says when it is, and you decide. It stays in one conversation.'],
];

const select = (name, value, options, more = {}) => {
  const el = h(
    'select',
    { name, ...more },
    options.map(([v, words]) => h('option', { value: v }, words)),
  );
  el.value = String(value ?? '');
  return el;
};
const number = (name, value, min, max) =>
  h('input', { name, type: 'number', min, max, step: 1, value, inputmode: 'numeric' });
// What is out of sight is not sent and not checked.
const show = (el, on) => {
  el.hidden = !on;
  for (const x of el.querySelectorAll('input, textarea, select')) x.disabled = !on;
};

// Ready routines for a folder. All of them only read.
export const READY = [
  {
    name: 'Morning summary',
    about: 'What changed since yesterday, and what to look at first.',
    when: { every: 'weekdays', at: '08:30' },
    text: 'Look at what changed in this folder since yesterday. Tell me in a few plain sentences what is new and what I should look at first. If nothing changed, say so.',
  },
  {
    name: 'Weekly folder check',
    about: 'Files that look unfinished, out of date or saved twice.',
    when: { every: 'week', day: 0, at: '09:00' },
    text: 'Look through the files of this folder. List what looks unfinished, out of date or saved twice, and say why. Do not change anything.',
  },
  {
    name: 'Friday report',
    about: 'What was done this week, ready to send to a colleague.',
    when: { every: 'week', day: 4, at: '15:00' },
    text: 'Write a short report of what changed in this folder this week, in plain words that I can send to a colleague.',
  },
  {
    name: 'Open to-dos',
    about: 'What is still open, the oldest first.',
    when: { every: 'week', day: 2, at: '09:00' },
    text: 'Find the to-dos and questions in the files of this folder that are still open. List them with the file they are in, the oldest first.',
  },
];

// What is in `routine` fills the form: a saved routine (with its id), a ready one, or a conversation to be done again.
// `done` gets the routine once it is saved.
export function editRoutine(routine, done) {
  const r = {
    when: { every: 'weekdays', at: '09:00' },
    access: 'read',
    place: 'folder',
    web: true,
    project: app.me.projects[0]?.name,
    ...routine,
  };
  const now = {
    access: r.access,
    place: r.place,
    same: r.same ? '1' : '',
    look: r.look?.kind ?? '',
    ends: r.until ? 'goal' : '',
    web: r.web,
  };
  const people = [...new Set([...named().map((m) => m.name), ...ready(), ...(r.to ? [r.to] : [])])];
  const project = select('project', r.project, [['', 'No project'], ...app.me.projects.map((p) => [p.name, p.name])]);
  const every = select('every', r.when.every, OFTEN);
  const times = {
    minutes: field('Minutes', number('minutes', r.when.minutes ?? 15, 5, 59)),
    hours: field('Hours', number('hours', r.when.hours ?? 4, 1, 168)),
    day: field(
      'Day',
      select(
        'day',
        r.when.day ?? 0,
        DAYS.map((d, i) => [i, d]),
      ),
    ),
    date: field('Date', h('input', { name: 'date', type: 'date', value: r.when.date ?? '', required: true })),
    at: field('Time', h('input', { name: 'at', type: 'time', value: r.when.at ?? '09:00', required: true })),
  };
  const own = {
    files: field(
      'Files or folders of the project, one in each line',
      h('textarea', { name: 'paths', rows: 2, required: true, placeholder: 'docs…' }, (r.look?.paths ?? []).join('\n')),
    ),
    git: field(
      'Branch',
      h('input', {
        name: 'ref',
        required: true,
        value: r.look?.ref ?? '',
        autocomplete: 'off',
        spellcheck: 'false',
        placeholder: 'origin/main…',
      }),
    ),
    command: field(
      'Command',
      h('input', {
        name: 'run',
        class: 'mono',
        required: true,
        maxlength: 1000,
        value: r.look?.run ?? '',
        autocomplete: 'off',
        spellcheck: 'false',
        placeholder: 'gh pr list --json number,updatedAt…',
      }),
    ),
  };
  // The chats of the connected apps: the person's own, and the channels of the chosen project.
  const post = select('post', r.post ?? '', [['', 'Nowhere else'], ...(r.post ? [[r.post, 'As before']] : [])]);
  const postBox = field('Also post the result in', post);
  postBox.hidden = !r.post;
  let chats = [];
  const offer = () => {
    const kept = post.value;
    const fit = chats.filter((c) => !c.project || c.project === project.value);
    post.replaceChildren(
      h('option', { value: '' }, 'Nowhere else'),
      ...fit.map((c) =>
        h(
          'option',
          { value: c.id },
          c.project
            ? `The channel of ${c.project} in ${CHAT[c.app]} (${c.id.split(':')[1].slice(0, 12)})`
            : `Your chat in ${CHAT[c.app]}`,
        ),
      ),
    );
    post.value = fit.some((c) => c.id === kept) ? kept : '';
    postBox.hidden = !chats.length;
  };
  api('/api/chats').then(
    (found) => {
      chats = found;
      offer();
    },
    () => {},
  );
  const goal = h(
    'div',
    { class: 'stacked' },
    field(
      'It is reached when',
      h(
        'textarea',
        {
          name: 'done_when',
          rows: 2,
          required: true,
          minlength: 10,
          maxlength: 600,
          dir: 'auto',
          placeholder: 'All tests pass and the report lists every figure…',
        },
        r.until?.done_when ?? '',
      ),
    ),
    field('Runs at most', number('most', r.until?.most ?? 10, 1, 100), 'Then you are asked whether it goes on.'),
  );
  const change = (key) => (value) => {
    now[key] = value;
    draw();
  };
  const git = new Map(); // project: whether its folder uses git, once it was looked up
  const lasting = h(
    'fieldset',
    { class: 'stacked' },
    h('legend', {}, 'How long it goes on'),
    choices('How long it goes on', ENDS, now.ends, change('ends')),
    goal,
  );
  const looks = h(
    'fieldset',
    { class: 'stacked' },
    h('legend', {}, 'At each time'),
    choices('At each time', LOOKS, now.look, change('look')),
    Object.values(own),
  );
  const inProject = h(
    'div',
    { class: 'stacked' },
    group(
      'What it may do',
      segments(
        'What it may do',
        [
          ['read', 'Read only'],
          ['ask', 'Ask before changes'],
        ],
        now.access,
        change('access'),
      ),
    ),
  );
  const where = group(
    'Where it works',
    segments(
      'Where it works',
      [
        ['folder', 'Project folder'],
        ['copy', 'Separate copy'],
      ],
      now.place,
      change('place'),
    ),
  );
  const web = toggle('Read the web', now.web, () => {
    now.web = !now.web;
    web.setAttribute('aria-checked', String(now.web));
  });
  const talk = group(
    'Conversation',
    segments(
      'Conversation',
      [
        ['', 'A new one each time'],
        ['1', 'Always the same'],
      ],
      now.same,
      change('same'),
    ),
  );

  function draw() {
    const kind = every.value;
    const inside = !!project.value;
    inProject.hidden = !inside;
    // Looking at files or a command first, a goal and a copy are for folders with code. What a routine has already stays in sight.
    const code = inside && git.get(project.value) !== false;
    looks.hidden = !code && !(inside && now.look);
    where.hidden = !code && !(inside && now.place === 'copy');
    lasting.hidden = !code && !now.ends;
    const look = inside && !looks.hidden ? now.look : '';
    for (const [key, el] of Object.entries(own)) show(el, key === look);
    show(goal, now.ends === 'goal');
    // Every few minutes only when it looks first; once is no way to reach a goal.
    every.options[0].disabled = every.options[0].hidden = !look;
    every.options[5].disabled = !!look || !!now.ends;
    if (every.selectedOptions[0].disabled) {
      every.value = look ? 'minutes' : 'day';
      if (every.value !== kind) {
        draw();
        return;
      }
    }
    show(times.minutes, kind === 'minutes');
    show(times.hours, kind === 'hours');
    show(times.day, kind === 'week');
    show(times.date, kind === 'once');
    show(times.at, !['hours', 'minutes'].includes(kind));
    talk.hidden = now.ends === 'goal';
  }
  every.addEventListener('change', draw);
  project.addEventListener('change', () => {
    draw();
    offer();
    lookUp();
  });

  const more = h(
    'details',
    { open: !!(now.look || now.ends || now.same || now.place === 'copy' || !now.web) },
    h('summary', {}, 'Advanced'),
    h('div', { class: 'stacked' }, looks, lasting, where, talk, line('Read the web', '', web)),
  );
  const lookUp = () => {
    const name = project.value;
    if (name && !git.has(name))
      branches(name).then(
        (found) => {
          git.set(name, found.git);
          draw();
        },
        () => {},
      );
  };
  draw();
  lookUp();
  // An empty new one can start from a ready one. What it says stays to be changed.
  const fill = (ready, el) => {
    for (const [name, value] of Object.entries({
      name: ready.name,
      text: ready.text,
      every: ready.when.every,
      day: ready.when.day ?? 0,
      at: ready.when.at,
    }))
      el.elements[name].value = value;
    draw();
  };
  const start =
    !routine && app.me.projects.length
      ? field(
          'Start from',
          h(
            'select',
            {
              name: 'start',
              onchange: (e) => {
                if (e.target.value) fill(READY[e.target.value], e.target.form);
              },
            },
            h('option', { value: '' }, 'An empty routine'),
            READY.map((x, i) => h('option', { value: i }, x.name)),
          ),
        )
      : '';
  dialog(
    r.id ? `Change ${r.name}` : 'New routine',
    form(
      async (values) => {
        const get = (name) => values.get(name);
        const kind = get('every');
        const look = get('project') ? now.look : '';
        await api('/api/routines', {
          id: r.id,
          name: get('name'),
          text: get('text'),
          to: get('to') || null,
          project: get('project') || null,
          access: now.access,
          place: now.place,
          web: now.web,
          same: !!now.same,
          post: get('post') || null,
          when: ['hours', 'minutes'].includes(kind)
            ? { every: kind, [kind]: Number(get(kind)) }
            : {
                every: kind,
                at: get('at'),
                ...(kind === 'week' && { day: Number(get('day')) }),
                ...(kind === 'once' && { date: get('date') }),
              },
          look: look
            ? {
                kind: look,
                ...(look === 'files'
                  ? { paths: get('paths').split('\n') }
                  : look === 'git'
                    ? { ref: get('ref') }
                    : { run: get('run') }),
              }
            : null,
          until: now.ends ? { done_when: get('done_when'), most: Number(get('most')) } : null,
        });
        close();
        await done();
      },
      start,
      field(
        'Name',
        h('input', {
          name: 'name',
          value: r.name ?? '',
          required: true,
          maxlength: 60,
          autocomplete: 'off',
          dir: 'auto',
          placeholder: 'Morning check…',
        }),
      ),
      field(
        'What to do',
        h(
          'textarea',
          {
            name: 'text',
            required: true,
            rows: 3,
            maxlength: 20000,
            dir: 'auto',
            placeholder: 'Summarise what is new in this folder…',
          },
          r.text ?? '',
        ),
      ),
      h(
        'div',
        { class: 'two-up' },
        field('Who does it', select('to', r.to, [['', 'The team'], ...people.map((n) => [n, label(n)])])),
        field('Project', project),
      ),
      h('div', { class: 'two-up' }, field('How often', every), Object.values(times)),
      inProject,
      postBox,
      more,
      h(
        'p',
        { class: 'quiet small' },
        'It runs while this computer is on. When it needs your yes or an answer, it waits for you.',
      ),
      h('div', { class: 'acts' }, cancel(), submit(r.id ? 'Save routine' : 'Add routine')),
    ),
  );
}
