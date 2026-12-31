// Everything that can be chosen for a message: under Plus and /, at the sentence, and at the two words below the box.
import { $, h } from '../../../parts/element.js';
import { clock, count, label, list, who } from '../../../parts/words.js';
import { face } from '../../../parts/face.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { form } from '../../../parts/field.js';
import { pick } from '../../../parts/menu.js';
import { app, named, ready } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { addProject, allowChanges, branches, endChanges } from '../../project/projects.js';
import { engine } from '../../settings/fields.js';
import { changesPanel } from '../../panel/changes.js';
import { MOST, addressed, choice, choose, fail, mine, projectNow, setting, stoppable, write } from '../compose.js';
import { handle, leadRoom, mentioned, people, working } from '../talk.js';
import { running, stop } from '../../head.js';
import { WAYS, figure, inOrder } from './ways.js';

export const ACCESS = { read: ['Only reads', 'eye'], ask: ['Asks first', 'asks'], write: ['Changes files', 'edit'] };
const members = () => people().filter((p) => p.name !== 'crew' && !p.team && !p.seat);

/* ---------- names in the text ---------- */

// The text without these names, and the space each leaves behind.
const without = (text, names) => names.reduce((t, n) => t.replace(new RegExp(`(^|[^\\w@./-])@${n === 'crew' ? '(?:team|crew)' : n}(?![\\w/@-]|\\.\\w)[ ]?`, 'gi'), '$1'), text);
function address(names) {
  const text = $('text').value;
  const written = (n) => people().find((p) => p.name.toLowerCase() === n.toLowerCase())?.name ?? n;
  write(names.map((n) => `@${handle(written(n))} `).join('') + without(text, mentioned(text)));
}
export function put(words) {
  const box = $('text');
  const before = box.value.slice(0, box.selectionStart);
  box.setRangeText(`${before && !/[\s(]$/.test(before) ? ' ' : ''}${words}`, box.selectionStart, box.selectionEnd, 'end');
  box.focus();
  box.dispatchEvent(new Event('input', { bubbles: true }));
}

/* ---------- how several work together ---------- */

// Nobody named yet: the first members that can work, as many as the way needs.
function work(way) {
  if (way === 'share') { address(leadRoom() && !leadRoom().room.lead ? ['crew'] : []); return; }
  const { to, team } = addressed();
  const names = team || to[0] === 'crew' ? [] : [...to];
  const able = members().filter((p) => app.me?.harnesses[p.harness]?.ok && !names.includes(p.name.toLowerCase()));
  const own = able.filter((p) => named().some((m) => m.name === p.name)).length;           // a program without a name only where members are missing
  while (names.length < 2 && able.length) names.push(able.shift().name);
  if (way === 'relay' && !to.length && own > 2) names.push(able.shift().name);
  mine().way = way;
  address(names);
}

export function pickWay(button) {
  const { to, team, way } = addressed();
  const now = team ? null : to.length > 1 ? way ?? 'parallel' : !to.length || to[0] === 'crew' ? 'share' : null;
  const teams = app.me?.teams ?? [];
  pick(button, 'How they work on it', [
    { heading: 'How they work on it' },
    ...Object.entries(WAYS).map(([key, [title, about]]) => ({ title, about, face: figure(key), checked: now === key, act: () => work(key) })),
    teams.length ? { heading: 'Your groups' } : null,
    ...teams.map((t) => ({ title: label(t.name), about: t.problem ?? list(inOrder(t.members).map((m) => label(m.name))), face: figure(t.way), off: !!t.problem, checked: team?.name === t.name, act: () => address([t.name]) })),
  ]);
}

/* ---------- when a working member gets it ---------- */

export function pickWhen(button) {
  const { now } = mine();
  const set = (value) => () => { mine().now = value; hooks.redraw(); $('text').focus(); };
  pick(button, 'When they get your message', [
    { title: 'After this step', about: 'They finish what they are doing, then read it.', checked: !now, act: set(false) },
    { title: 'Now', about: 'Stops the step they are on. They keep what they know and go on with your message.', checked: now, act: set(true) },
    { heading: `${/Mac|iP/.test(navigator.platform) ? 'Cmd' : 'Ctrl'}+Enter does the other once` },
  ]);
}

/* ---------- who leads a new conversation ---------- */

export const leadWords = (lead) => (!lead ? '' : typeof lead === 'string' ? label(lead) : [label(lead.harness), lead.model].filter(Boolean).join(' '));

function pickLead(button) {
  const usual = app.me?.lead;
  const { lead } = choice;
  const one = (name, about) => ({ title: label(name), about, face: face(name), checked: lead === name, act: () => choose({ lead: name }) });
  pick(button, 'Who leads this conversation', [
    { heading: 'Who leads this conversation' },
    { title: 'The usual lead', about: usual ? `${label(usual)}, as chosen in the settings` : 'OpenTeam chooses one that is ready', checked: !lead, act: () => choose({ lead: null }) },
    ...named().map((m) => one(m.name, label(m.harness))), ...ready().map((n) => one(n)),
    typeof lead === 'object' && lead ? { title: leadWords(lead), about: lead.effort ? `${lead.effort} effort` : '', checked: true } : null,
    { title: 'Choose a model and effort…', icon: 'settings', act: () => {
      const fields = engine(typeof lead === 'object' && lead ? lead : { harness: ready()[0] });
      dialog('Who leads this conversation', form(async (data) => {
        choose({ lead: Object.fromEntries([...data].filter(([, v]) => v)) });
        close();
      }, h('p', {}, 'The lead reads your messages and answers, or forms a team.'), ...fields.all, h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Use this'))));
    } },
  ]);
}

/* ---------- the project, and where in it ---------- */

export function pickPlace(button) {
  if (!app.id) {
    const project = projectNow();
    return pick(button, 'Where your team works', project ? branches(project, true).then((found) => [...projects(project), ...places(project, found, button)], (error) => [{ heading: error.message }]) : projects(''));
  }
  const { room } = setting();
  pick(button, 'Where your team works', [
    { heading: !room?.project ? 'Without a project, your team reads no files' : room.copy ? `A separate copy of ${room.project}, made from ${room.base}` : `The folder of ${room.project} itself` },
    room?.project ? { title: 'See what changed in the files', icon: 'panel', act: () => changesPanel(room.id) } : null,
    ...(room?.copy && !room.copy_gone ? [{ title: 'Save on the branch', about: `Commits everything in the copy on ${room.branch}`, icon: 'branch', act: () => copyWork(room, 'save') },
      { title: 'Remove the copy', about: 'The branch and what is saved on it stay', icon: 'close', act: () => copyWork(room, 'remove') }] : []),
    { title: 'New conversation in another project', about: 'A conversation stays in its project', icon: 'plus', act: () => { location.hash = 'new'; } },
  ]);
}

// The item of the branch: the same places, without the projects.
export function pickBranch(button) {
  if (app.id) return pickPlace(button);
  const project = projectNow();
  pick(button, `Where in ${project}`, branches(project, true).then((found) => places(project, found, button), (error) => [{ heading: error.message }]));
}

const projects = (project) => [
  { heading: 'Project' },
  ...(app.me?.projects ?? []).map((p) => ({ title: p.name, icon: 'folder', about: p.blocked ? 'macOS does not let OpenTeam read it' : p.folder, checked: p.name === project, act: () => choose({ project: p.name }) })),
  { title: 'No project', icon: 'folder', about: 'Your team answers but reads no files', checked: !project, act: () => choose({ project: '' }) },
  app.me?.device ? null : { title: 'Add a project…', icon: 'plus', act: () => addProject((name) => choose({ project: name })) },
];

function places(project, found, button) {
  const now = found.current ?? 'the current state';
  const others = found.branches.filter((b) => b !== found.current);
  return [
    { heading: `Where in ${project}` },
    { title: 'The folder itself', icon: 'folder', about: found.git ? `On ${now}.${found.changed ? ` ${count(found.changed, 'file is', 'files are')} changed and not committed.` : ''}` : 'It is not a git repository, so there are no separate copies.', checked: !choice.copy, act: () => choose({ copy: false, branch: null }) },
    found.git ? { title: 'A separate copy', icon: 'sheets', about: `A new branch from ${now}. Your folder stays as it is.`, checked: choice.copy && !choice.branch, act: () => choose({ copy: true, branch: null }) } : null,
    others.length ? { title: 'A separate copy of another branch…', icon: 'sheets', about: choice.branch, checked: choice.branch ? true : undefined, act: () => pick(button, 'A separate copy of', [{ heading: 'A separate copy of' }, ...others.slice(0, 40).map((b) => ({ title: b, icon: 'branch', checked: choice.copy && choice.branch === b, act: () => choose({ copy: true, branch: b }) }))]) } : null,
  ];
}

function copyWork(room, what) {
  dialog(what === 'save' ? 'Save the work on its branch?' : 'Remove the separate copy?', form(async (data) => {
    await api(`/api/rooms/${encodeURIComponent(room.id)}/copy`, { do: what, message: data.get('message')?.trim() || undefined });
    close();
    hooks.refresh();
  }, what === 'save' ? h('p', {}, `All changes in the copy are committed on ${room.branch}. Nothing is sent anywhere.`) : h('p', {}, 'The copied folder is deleted. The branch keeps what is saved on it. You cannot go on in this conversation afterwards.'),
  what === 'save' ? h('label', { class: 'f' }, 'Message of the commit (optional)', h('input', { name: 'message', maxlength: 200, autocomplete: 'off' })) : '',
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: what === 'save' ? 'b main' : 'b main bad' }, what === 'save' ? 'Save on the branch' : 'Remove the copy'))));
}

/* ---------- what the team may do ---------- */

// In an open conversation it counts from now on, in a new one from its start.
async function set(what, body, change) {
  if (!app.id) return choose(change);
  fail('');
  try { await api(`/api/conversations/${encodeURIComponent(app.id)}/${what}`, body); } catch (error) { fail(error.message); }
  hooks.refresh();
}
const setAccess = (access) => set('access', { access }, { access });

function web() {
  const on = setting().web;
  return { title: on ? 'Do not read the web' : 'Let your team read the web', about: on ? 'Your team may read the web here. An address can carry out what an agent has read.' : 'Your team does not read the web here.', icon: 'web', act: () => set('web', { on: !on }, { web: !on }) };
}

export function pickAccess(button) {
  const { project, access } = setting();
  if (!project) return pick(button, 'What your team may do', [{ heading: 'Without a project, your team only talks' }, web()]);
  const asks = app.me?.asks ?? [];
  pick(button, 'What your team may do', [
    { heading: 'What your team may do' },
    { title: 'Only read', about: 'Reads the project and changes nothing.', icon: 'eye', checked: access === 'read', act: () => setAccess('read') },
    { title: 'Ask first', about: asks.length ? `${list(asks.map(label))} ${asks.length > 1 ? 'wait' : 'waits'} for your yes before each change, and before each command that does more than look. Others only read.` : 'No program on this computer can wait for a yes.', icon: 'asks', off: !asks.length, checked: access === 'ask', act: () => setAccess('ask') },
    project.write ? { title: `Change files without asking${project.until ? `, until ${clock.format(project.until * 1000)}` : ''}`, about: 'Codex works without asking, in its sandbox. Claude changes files of the project without asking, and asks before commands.', icon: 'edit', checked: access === 'write', act: () => setAccess('write') }
      : app.me?.device ? null : { title: 'Change files without asking…', about: 'For some hours. Claude still asks before it runs a command.', icon: 'edit', act: () => allowChanges(project.name, () => setAccess('write')) },
    project.write && project.until && !app.me?.device ? { title: 'End that permission now', icon: 'close', act: () => endChanges(project.name) } : null,
    { line: true }, web(), hours(button),
  ]);
}

// Work in a separate copy and shared work goes on for hours. A run that does so says until when.
const HOURS = [1, 2, 4, 8, 12, 24];
const spoken = (n) => count(n, 'hour', 'hours');

function hours(button) {
  const { room } = setting();
  if (!room?.hours) return null;
  const until = Math.max(0, ...running().map((r) => r.runs.at(-1).until ?? 0));
  return { title: 'How long work goes on without you…', about: `${spoken(room.hours)}${until ? `, now until ${clock.format(until * 1000)}` : ''}. Each message of yours starts the time again.`, icon: 'after', act: () => pick(button, 'How long work goes on without you', [
    { heading: 'In a separate copy, and for shared work' },
    ...HOURS.map((n) => ({ title: spoken(n), checked: n === room.hours, act: () => set('hours', { hours: n }) })),
  ]) };
}

/* ---------- Plus and / ---------- */

const files = () => ({ title: 'Add files', about: `Up to ${MOST}, each up to 50 MB`, icon: 'clip', act: () => $('file').click() });
export const together = () => members().length > 1;

// After / one can also name a way directly.
export const commands = () => [files(), ...(together() ? ['relay', 'review', 'deliberation', 'parallel'].map((way) => ({ title: WAYS[way][0], about: WAYS[way][1], way, act: () => work(way) })) : []),
  ...(app.id ? [] : [{ title: 'Who leads', about: leadWords(choice.lead) || 'The usual lead', icon: 'say', act: () => pickLead($('plus')) }]), web()];

export function pickMore() {
  const plus = $('plus');
  const { to, team, way } = addressed();
  const stops = stoppable();
  const shown = $('ground').checkVisibility();
  pick(plus, 'Add files and more', [
    files(),
    { title: 'Write to someone', about: 'A member, a group or a program', icon: 'agent', keys: '@', act: () => put('@') },
    together() ? { title: 'How they work…', about: team ? label(team.name) : WAYS[to.length > 1 ? way ?? 'parallel' : 'share'][0], icon: 'crew', keys: '/', act: () => pickWay(plus) } : null,
    app.id || !ready().length ? null : { title: 'Who leads…', about: leadWords(choice.lead) || 'The usual lead', icon: 'say', act: () => pickLead(plus) },
    working().length && app.id ? { title: 'When they get it…', about: mine().now ? 'Now' : 'After this step', icon: 'after', act: () => pickWhen(plus) } : null,
    web(),
    shown ? null : { title: 'Where your team works…', about: setting().project?.name ?? 'No project', icon: 'folder', act: () => pickPlace(plus) },
    shown ? null : { title: 'What your team may do…', about: ACCESS[setting().access][0], icon: ACCESS[setting().access][1], act: () => pickAccess(plus) },
    stops.length ? { title: stops.length > 1 ? 'Stop all work here' : 'Stop the work', icon: 'stop', act: () => stops.forEach((s) => stop(s.room, s.run)) } : null,
  ]);
}

/* ---------- a member that works or waits ---------- */

export function pickMember(member, tile) {
  const { on, name, title, room, run } = member;
  const { to } = addressed();
  const named = to.includes(name.toLowerCase());
  pick(tile, title, [
    on && !named ? null : { title: `${named ? 'Do not write' : 'Write'} to ${who(name, 'your team')}`, icon: 'say', act: () => toggle(name) },
    room ? { title: 'See the work', icon: 'read', act: () => hooks.panels.member?.(room, member.seat) } : null,
    run ? { title: name === 'crew' ? 'Stop all work here' : `Stop ${title}`, icon: 'stop', act: () => stop(room, run, name === 'crew' ? undefined : member.seat) } : null,
  ]);
}

// A press on a tile: the tile of the team takes the names out, a member goes in or out.
export function toggle(name) {
  const { to, team, question } = addressed();
  if (name === 'crew') return address(!question && leadRoom() && !leadRoom().room.lead ? ['crew'] : []);
  const now = team || to[0] === 'crew' ? [] : to;
  address(now.includes(name.toLowerCase()) ? now.filter((n) => n !== name.toLowerCase()) : [...now, name]);
}
