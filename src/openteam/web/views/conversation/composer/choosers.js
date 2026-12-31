// Everything that can be chosen for a message: under Plus and /, at the sentence, and at the two words below the box.
import { $, h } from '../../../parts/element.js';
import { clock, count, label, list, who } from '../../../parts/words.js';
import { face } from '../../../parts/face.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { caution } from '../../../parts/notice.js';
import { form } from '../../../parts/field.js';
import { pick } from '../../../parts/menu.js';
import { app, mayLead, named, ready } from '../../../app/state.js';
import { sendsWith } from '../../../app/send-key.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { addProject, allowChanges, branches, branchesNow, endChanges } from '../../project/projects.js';
import { changesPanel } from '../../panel/changes.js';
import { MOST, addressed, choice, choose, fail, mine, projectNow, setting, stoppable, write } from '../compose.js';
import { handle, leadRoom, mentioned, people, working } from '../talk.js';
import { talks } from '../../talks.js';
import { brand } from '../../../parts/brand.js';
import { running, stop } from '../../head.js';
import { WAYS, figure, inOrder } from './ways.js';
import { second } from './second.js';
import { looser } from './looser.js';

export const ACCESS = {
  read: ['Read only', 'eye'],
  ask: ['Ask before changes', 'asks'],
  edits: ['Auto-accept edits', 'edits'],
  auto: ['Auto', 'auto'],
  write: ['Work without asking', 'edit'],
};
const members = () => people().filter((p) => p.name !== 'crew' && !p.team && !p.seat);

/* ---------- names in the text ---------- */

// The text without these names, and the space each leaves behind.
const without = (text, names) =>
  names.reduce(
    (t, n) =>
      t.replace(new RegExp(`(^|[^\\w@./-])@${n === 'crew' ? '(?:team|crew)' : n}(?![\\w/@-]|\\.\\w)[ ]?`, 'gi'), '$1'),
    text,
  );
export function address(names) {
  const text = $('text').value;
  const written = (n) => people().find((p) => p.name.toLowerCase() === n.toLowerCase())?.name ?? n;
  write(names.map((n) => `@${handle(written(n))} `).join('') + without(text, mentioned(text)));
}
export function put(words) {
  const box = $('text');
  const before = box.value.slice(0, box.selectionStart);
  box.setRangeText(
    `${before && !/[\s(]$/.test(before) ? ' ' : ''}${words}`,
    box.selectionStart,
    box.selectionEnd,
    'end',
  );
  box.focus();
  box.dispatchEvent(new Event('input', { bubbles: true }));
}

/* ---------- how several work together ---------- */

// Nobody named yet: the first members that can work, as many as the way needs.
function work(way) {
  if (way === 'deliberation' && !mentioned($('text').value).length) {
    second();
    $('text').focus();
    return;
  }
  mine().pair = false;
  if (way === 'share') {
    address(leadRoom() && !leadRoom().room.lead ? ['crew'] : []);
    return;
  }
  const { to, team } = addressed();
  const names = team || to[0] === 'crew' ? [] : [...to];
  const able = members().filter((p) => app.me?.harnesses[p.harness]?.ok && !names.includes(p.name.toLowerCase()));
  const own = able.filter((p) => named().some((m) => m.name === p.name)).length; // a program without a name only where members are missing
  while (names.length < 2 && able.length) names.push(able.shift().name);
  if (way === 'relay' && !to.length && own > 2) names.push(able.shift().name);
  mine().way = way;
  address(names);
}

function ways() {
  const { to, team, way } = addressed();
  const now = team ? null : to.length > 1 ? (way ?? 'parallel') : !to.length || to[0] === 'crew' ? 'share' : null;
  const teams = app.me?.teams ?? [];
  return [
    ...Object.entries(WAYS).map(([key, [title, about]]) => ({
      title,
      about,
      face: figure(key),
      checked: now === key,
      act: () => work(key),
    })),
    teams.length ? { heading: 'Your groups' } : null,
    ...teams.map((t) => ({
      title: label(t.name),
      about: t.problem ?? list(inOrder(t.members).map((m) => label(m.name))),
      face: figure(t.way),
      off: !!t.problem,
      checked: team?.name === t.name,
      act: () => address([t.name]),
    })),
  ];
}
export const pickWay = (button) => pick(button, 'How they work on it', ways());

/* ---------- when a working member gets it ---------- */

function whens() {
  const { now } = mine();
  const set = (value) => () => {
    mine().now = value;
    hooks.redraw();
    $('text').focus();
  };
  return [
    {
      title: 'After this step',
      about: 'They finish what they are doing, then read it.',
      checked: !now,
      act: set(false),
    },
    {
      title: 'Now',
      about: 'Stops the step they are on. They keep what they know and go on with your message.',
      checked: now,
      act: set(true),
    },
    { heading: `${otherKey()} does the other once` },
  ];
}
// The key that sends with the other moment.
const otherKey = () => {
  const mac = /Mac|iP/.test(navigator.platform);
  if (sendsWith() === 'mod') return mac ? '⌘\u202f⇧\u202fEnter' : 'Ctrl Shift Enter';
  return mac ? '⌘\u202fEnter' : 'Ctrl Enter';
};
export const pickWhen = (button) => pick(button, 'When they get your message', whens());

/* ---------- the team lead of a new conversation: who answers when nobody is named ---------- */

export const leadWords = (lead) =>
  !lead ? '' : typeof lead === 'string' ? label(lead) : [label(lead.harness), lead.model].filter(Boolean).join(' ');

// The one from the settings, or the program that OpenTeam takes.
const usual = () => {
  const { member, harness } = app.me?.leads?.[projectNow()] ?? {};
  return member ?? harness;
};
export const leadName = () => leadWords(choice.lead) || label(usual()) || 'Chosen for you';

export function leads() {
  const { lead } = choice;
  const one = (name, about) => ({
    title: label(name),
    about,
    face: face(name),
    checked: (lead ?? usual()) === name,
    act: () => choose({ lead: name === usual() ? null : name }),
  });
  return [
    { text: 'Answers when you name nobody. Does the work, or shares it among the team.' },
    ...named()
      .filter((m) => mayLead(m.harness))
      .map((m) => one(m.name, label(m.harness))),
    ...ready()
      .filter(mayLead)
      .map((n) => one(n)),
    typeof lead === 'object' && lead
      ? { title: leadWords(lead), about: lead.effort ? `${lead.effort} effort` : '', checked: true }
      : null,
  ];
}

/* ---------- the project, and where in it ---------- */

export function pickPlace(button) {
  if (!app.id) {
    const project = projectNow();
    if (project) branches(project, true).then(() => button.menu?.again());
    return pick(button, 'Where your team works', () => [
      ...projects(project),
      project && branchesNow(project)?.git !== false ? { ...where(project), foot: true } : null,
      ...(project ? gitHub(project).map((i) => ({ ...i, foot: true })) : []),
      app.me?.device
        ? null
        : {
            title: 'Choose a folder…',
            icon: 'plus',
            foot: true,
            act: () => addProject((name) => choose({ project: name })),
          },
    ]);
  }
  const { room } = setting();
  if (room?.project) branches(room.project, true).then(() => button.menu?.again());
  pick(button, 'Where your team works', () => [
    {
      heading: !room?.project
        ? 'Without a project, your team reads no files'
        : room.copy
          ? `A separate copy of ${room.project}, made from ${room.base}`
          : `The folder of ${room.project} itself`,
    },
    room?.project ? { title: 'See what changed', icon: 'panel', act: () => changesPanel(room.id) } : null,
    ...(room?.copy && !room.copy_gone
      ? [
          {
            title: 'Save on the branch',
            about: `Commits everything in the copy on ${room.branch}`,
            icon: 'branch',
            act: () => copyWork(room, 'save'),
          },
          {
            title: 'Remove the copy',
            about: 'The branch and what is saved on it stay',
            icon: 'trash',
            act: () => copyWork(room, 'remove'),
          },
        ]
      : []),
    ...(room?.project
      ? [copyName(room.copy ? room.branch : branchesNow(room.project)?.current), ...gitHub(room.project)]
      : []),
    { line: true },
    {
      title: 'New conversation in another project',
      icon: 'compose',
      act: () => {
        location.hash = 'new';
      },
    },
  ]);
}

const copyName = (branch) => (branch ? { title: 'Copy branch name', about: branch, icon: 'copy', copy: branch } : null);
// Only where the server read an address on GitHub from the repository's `origin`.
function gitHub(project) {
  const web = branchesNow(project)?.web;
  return web
    ? [{ title: 'Open on GitHub', face: brand('github'), act: () => window.open(web, '_blank', 'noopener,noreferrer') }]
    : [];
}

// The item of the branch: the same places, without the projects.
export function pickBranch(button) {
  if (app.id) return pickPlace(button);
  const project = projectNow();
  pick(
    button,
    `Where in ${project}`,
    branches(project, true).then(
      (found) => places(project, found),
      (error) => [{ heading: error.message }],
    ),
  );
}

const LONG = 8; // a longer list has a search field

const RECENT = 3; // with more projects than this and one, the first list has only the last used

// The folder, as a quiet second word: the one that the project lies in, or its own where the project is named otherwise.
function place(p) {
  const parts = String(p.folder ?? '')
    .split('/')
    .filter(Boolean);
  return parts.at(-1) === p.name ? parts.at(-2) : parts.at(-1);
}

function projects(project) {
  const all = app.me?.projects ?? [];
  const apart = new Set(all.map(place)).size > 1; // the folder around it helps only where they differ
  const one = (p) => ({
    title: p.name,
    icon: 'folder',
    about: p.blocked ? (p.allow ? 'macOS does not let OpenTeam read it' : 'This folder cannot be read') : null,
    quiet: apart ? place(p) : null,
    tip: p.folder,
    checked: p.name === project,
    act: () => choose({ project: p.name }),
  });
  const none = {
    title: 'No project',
    icon: 'say',
    about: 'Your team only talks',
    checked: !project,
    act: () => choose({ project: '' }),
  };
  if (all.length <= RECENT + 1) return [...all.map(one), none];
  const used = [project, ...[...talks()].sort((a, b) => b.at - a.at).map((t) => t.project), ...all.map((p) => p.name)];
  const recent = [...new Set(used)]
    .map((name) => all.find((p) => p.name === name))
    .filter(Boolean)
    .slice(0, RECENT);
  return [
    ...recent.map(one),
    {
      title: 'All projects',
      icon: 'list',
      more: () => [all.length > LONG ? { find: 'Search projects' } : null, ...all.map(one)],
    },
    none,
  ];
}

function where(project) {
  const found = branchesNow(project);
  return {
    title: 'Work in',
    value: !choice.copy ? 'My files' : choice.branch ? `Copy of ${choice.branch}` : 'A copy',
    icon: choice.copy ? 'sheets' : 'branch',
    more: () => (found ? places(project, found) : [{ text: 'Reading its branches…' }]),
  };
}

function places(project, found) {
  const now = found.current ?? 'the current state';
  const others = found.branches.filter((b) => b !== found.current);
  return [
    others.length > LONG ? { find: 'Search branches' } : null,
    {
      title: 'My files',
      icon: 'folder',
      about: found.git
        ? `On ${now}${found.changed ? `, ${count(found.changed, 'file', 'files')} not committed` : ''}`
        : 'It is not a git repository, so there are no copies.',
      checked: !choice.copy,
      act: () => choose({ copy: false, branch: null }),
    },
    found.git
      ? {
          title: 'A copy; my files stay as they are',
          icon: 'sheets',
          about: `A new branch from ${now}.`,
          checked: choice.copy && !choice.branch,
          act: () => choose({ copy: true, branch: null }),
        }
      : null,
    ...(others.length
      ? [
          { heading: 'A separate copy of' },
          ...others.slice(0, 200).map((b) => ({
            title: b,
            icon: 'branch',
            checked: choice.copy && choice.branch === b,
            act: () => choose({ copy: true, branch: b }),
          })),
        ]
      : []),
    ...[copyName(choice.branch ?? found.current), ...(app.id ? [] : gitHub(project))]
      .filter(Boolean)
      .map((i) => ({ ...i, foot: true })),
  ];
}

function copyWork(room, what) {
  dialog(
    what === 'save' ? 'Save the work on its branch?' : 'Remove the separate copy?',
    form(
      async (data) => {
        await api(`/api/rooms/${encodeURIComponent(room.id)}/copy`, {
          do: what,
          message: data.get('message')?.trim() || undefined,
        });
        close();
        hooks.refresh();
      },
      what === 'save'
        ? h('p', {}, `All changes in the copy are committed on ${room.branch}. Nothing is sent anywhere.`)
        : caution(
            'The copied folder is deleted. The branch keeps what is saved on it. You cannot go on in this conversation afterwards.',
          ),
      what === 'save'
        ? h(
            'label',
            { class: 'f' },
            'Message of the commit (optional)',
            h('input', { name: 'message', maxlength: 200, autocomplete: 'off' }),
          )
        : '',
      h(
        'div',
        { class: 'acts' },
        cancel(),
        h(
          'button',
          { type: 'submit', class: what === 'save' ? 'b main' : 'b main bad' },
          what === 'save' ? 'Save on the branch' : 'Remove the copy',
        ),
      ),
    ),
  );
}

/* ---------- what the team may do ---------- */

// In an open conversation it counts from now on, in a new one from its start.
async function set(what, body, change) {
  if (!app.id) return choose(change);
  fail('');
  try {
    await api(`/api/conversations/${encodeURIComponent(app.id)}/${what}`, body);
  } catch (error) {
    fail(error.message);
  }
  hooks.refresh();
}
const setAccess = (access) => set('access', { access }, { access });

function web() {
  const on = !!setting().web;
  return {
    title: 'Read the web',
    about: 'Search and open pages',
    value: on ? 'On' : 'Off',
    tip: 'Your team may search and open pages. Off for a project whose text must not get out: an address can carry it.',
    icon: 'web',
    stay: true,
    act: () => set('web', { on: !on }, { web: !on }),
  };
}

function access() {
  const { project, access: now } = setting();
  if (!project) return [{ heading: 'Without a project, your team only talks' }, web()];
  const asks = app.me?.asks ?? [];
  const cannot = ready().filter((n) => !asks.includes(n));
  const until = project.until ? clock.format(project.until * 1000) : '';
  return [
    { heading: 'How far may your team go?' },
    {
      title: 'Read only',
      about: 'Reads the project and changes nothing',
      icon: 'eye',
      checked: now === 'read',
      act: () => setAccess('read'),
    },
    {
      title: 'Ask before changes',
      about: !asks.length
        ? 'No program on this computer can wait for a yes'
        : `Each change and command waits for your yes${cannot.length ? `. ${list(cannot.map(label))} only ${cannot.length > 1 ? 'read' : 'reads'}` : ''}`,
      icon: 'asks',
      off: !asks.length,
      checked: now === 'ask',
      act: () => setAccess('ask'),
    },
    ...looser(now, setAccess),
    project.write
      ? {
          title: 'Work without asking',
          about: `${until ? `Until ${until}. ` : ''}Commands stay inside the project or ask first`,
          icon: 'edit',
          far: true,
          checked: now === 'write',
          act: () => setAccess('write'),
        }
      : app.me?.device
        ? null
        : {
            title: 'Work without asking…',
            about: 'For some hours. Commands stay inside the project or ask first',
            icon: 'edit',
            far: true,
            act: () => allowChanges(project.name, () => setAccess('write')),
          },
    project.write && project.until && !app.me?.device
      ? { title: 'End that permission now', icon: 'close', act: () => endChanges(project.name) }
      : null,
    { line: true },
    web(),
    ...advanced(),
  ];
}
export const pickAccess = (button) => pick(button, 'How far your team may go', access);

// Work in a separate copy and shared work goes on for hours. A run that does so says until when.
const HOURS = [1, 2, 4, 8, 12, 24];
const USUAL_HOURS = 4; // the default of `hours` in system/config.py
const spoken = (n) => count(n, 'hour', 'hours');

// Out of the way while it is the usual number.
function advanced() {
  const item = hours();
  if (!item) return [];
  return setting().room.hours === USUAL_HOURS
    ? [{ title: 'Advanced', about: 'How long they work without you', icon: 'clock', more: () => [item] }]
    : [item];
}

function hours() {
  const { room } = setting();
  if (!room?.hours) return null;
  const until = Math.max(0, ...running().map((r) => r.runs.at(-1).until ?? 0));
  return {
    title: 'Works without you for',
    value: spoken(room.hours),
    icon: 'clock',
    more: () => [
      {
        text: `In a separate copy, and for shared work. Each message of yours starts the time again.${until ? ` Now until ${clock.format(until * 1000)}.` : ''}`,
      },
      ...HOURS.map((n) => ({ title: spoken(n), checked: n === room.hours, act: () => set('hours', { hours: n }) })),
    ],
  };
}

/* ---------- Plus and / ---------- */

const files = () => ({
  title: 'Add files',
  about: 'Pictures, documents or code',
  tip: `Up to ${MOST}, each up to 50 MB`,
  icon: 'clip',
  act: () => $('file').click(),
});
export const together = () => members().length > 1;

// After / one can also name a way directly.
export const commands = () => [
  files(),
  ...(together()
    ? ['relay', 'review', 'deliberation', 'parallel'].map((way) => ({
        title: WAYS[way][0],
        about: WAYS[way][1],
        way,
        act: () => work(way),
      }))
    : []),
  ...(app.id
    ? []
    : [{ title: 'Team lead', about: leadName(), icon: 'say', act: () => pick($('plus'), 'Team lead', leads()) }]),
  {
    title: setting().web ? 'Do not read the web' : 'Read the web',
    about: 'Whether your team may open addresses',
    icon: 'web',
    act: web().act,
  },
];

const more = () => {
  const { to, team, way } = addressed();
  const stops = stoppable();
  const shown = $('ground').checkVisibility();
  return [
    files(),
    { title: 'Write to someone', about: 'Only they answer', icon: 'agent', keys: '@', act: () => put('@') },
    { line: true },
    together()
      ? {
          title: 'How they work',
          about: 'Together or in turns',
          value: team ? label(team.name) : WAYS[to.length > 1 ? (way ?? 'parallel') : 'share'][0],
          icon: 'people',
          more: ways,
        }
      : null,
    app.id || !ready().length || $('model').checkVisibility()
      ? null
      : { title: 'Team lead', about: 'Answers when you name nobody', value: leadName(), icon: 'say', more: leads },
    working().length && app.id
      ? {
          title: 'When they get it',
          about: 'While they are at work',
          value: mine().now ? 'Now' : 'After this step',
          icon: 'after',
          more: whens,
        }
      : null,
    shown
      ? null
      : {
          title: 'Project',
          about: 'Where your team works',
          value: setting().project?.name ?? 'None',
          icon: 'folder',
          act: () => pickPlace($('plus')),
        },
    shown
      ? null
      : {
          title: 'How far they go',
          about: 'What they may change',
          value: ACCESS[setting().access][0],
          icon: ACCESS[setting().access][1],
          more: access,
        },
    $('access').checkVisibility() ? null : web(),
    ...(stops.length
      ? [
          { line: true },
          {
            title: stops.length > 1 ? 'Stop all work here' : 'Stop the work',
            about: 'Ends what runs now',
            icon: 'stop',
            act: () => stops.forEach((s) => stop(s.room, s.run)),
          },
        ]
      : []),
  ];
};
export const pickMore = () => pick($('plus'), 'Add files and more', more);

/* ---------- a member that works or waits ---------- */

export function pickMember(member, tile) {
  const { on, name, title, room, run } = member;
  const { to } = addressed();
  const named = to.includes(name.toLowerCase());
  pick(tile, title, [
    on && !named
      ? null
      : {
          title: `${named ? 'Do not write' : 'Write'} to ${who(name, 'your team')}`,
          icon: 'say',
          act: () => toggle(name),
        },
    room ? { title: 'See the work', icon: 'read', act: () => hooks.panels.member?.(room, member.seat) } : null,
    run
      ? {
          title: name === 'crew' ? 'Stop all work here' : `Stop ${title}`,
          icon: 'stop',
          act: () => stop(room, run, name === 'crew' ? undefined : member.seat),
        }
      : null,
  ]);
}

// A press on a tile: the tile of the team takes the names out, a member goes in or out.
export function toggle(name) {
  const { to, team, question } = addressed();
  if (mine().pair) Object.assign(mine(), { pair: false, way: 'deliberation' }); // from now on the names in the text say who
  if (name === 'crew') return address(!question && leadRoom() && !leadRoom().room.lead ? ['crew'] : []);
  const now = team || to[0] === 'crew' ? [] : to;
  address(now.includes(name.toLowerCase()) ? now.filter((n) => n !== name.toLowerCase()) : [...now, name]);
}
