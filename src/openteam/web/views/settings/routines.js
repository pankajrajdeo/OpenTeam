// Tasks that run by themselves: Settings > Routines, and the check-backs that wait in the open conversation.
import { $, h } from '../../parts/element.js';
import { clock, date, label } from '../../parts/words.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection, redraw } from './settings.js';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const OUTCOME = { done: 'Done', failed: 'Failed', timeout: 'Ran out of time', lost: 'Interrupted', cancelled: 'Stopped', deleted: 'Conversation deleted', running: 'Working', starting: 'Starting', looking: 'Looking', nothing: 'Nothing new', limit: 'Left out: the limit was used up' };
const WAITS = ['reached', 'blocked', 'circles', 'most'];
export const needsYou = (r) => r.paused === 'failures' || WAITS.includes(r.paused);
const weekday = new Intl.DateTimeFormat(undefined, { weekday: 'long' });

let data = null;
let problem = '';
let loaded = 0;
let loading = false;
const open = new Set();

// "today at 09:00", "tomorrow at 09:00", "Monday at 09:00", "Mar 3 at 09:00"
export function inWords(t) {
  const at = new Date(t * 1000);
  const days = Math.round((new Date(at).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  const day = days === 0 ? 'today' : days === 1 ? 'tomorrow' : days === -1 ? 'yesterday' : days > 1 && days < 7 ? weekday.format(at) : date.format(at);
  return `${day} at ${clock.format(at)}`;
}

const timeOf = (at) => clock.format(new Date(`2001-01-01T${at}`));

export function often(w) {
  if (w.every === 'minutes') return `Every ${w.minutes} minutes`;
  if (w.every === 'hours') return w.hours === 1 ? 'Every hour' : `Every ${w.hours} hours`;
  if (w.every === 'once') return `Once, on ${date.format(new Date(`${w.date}T12:00`))} at ${timeOf(w.at)}`;
  return `${w.every === 'day' ? 'Every day' : w.every === 'weekdays' ? 'Monday to Friday' : `Every ${DAYS[w.day]}`} at ${timeOf(w.at)}`;
}

async function load() {
  if (loading) return;
  loading = true;
  let found = data;
  let error = '';
  try { found = await api('/api/routines'); } catch (e) { error = e.message; }
  loading = false;
  loaded = Date.now();
  const changed = JSON.stringify([found, error]) !== JSON.stringify([data, problem]);
  data = found;
  problem = error;
  if (changed && app.view === 'settings' && app.page === 'routines') redraw();
}

async function act(path, button, body = {}) {
  if (button) button.disabled = true;
  let error = '';
  try { await api(path, body); } catch (e) { error = e.message; }
  await load();
  await hooks.reload();
  if (error) { problem = error; redraw(); }
  hooks.refresh();
}

function edit(routine) {
  const r = routine ?? { when: { every: 'weekdays', at: '09:00' }, access: 'read', place: 'folder', project: app.me.projects[0]?.name };
  const select = (name, value, options) => {
    const el = h('select', { name }, options.map(([v, words]) => h('option', { value: v }, words)));
    el.value = String(value ?? '');
    return el;
  };
  const field = (words, el, ...more) => h('label', { class: 'f' }, words, el, ...more);
  const people = [...new Set([...named().map((m) => m.name), ...ready(), ...(r.to ? [r.to] : [])])];
  const to = select('to', r.to ?? '', [['', 'The crew'], ...people.map((n) => [n, label(n)])]);
  const project = select('project', r.project ?? '', [['', 'No project'], ...app.me.projects.map((p) => [p.name, p.name])]);
  const access = select('access', r.access, [['read', 'Read only'], ['ask', 'Ask me before each change']]);
  const place = select('place', r.place, [['folder', 'Project folder'], ['copy', 'Separate copy']]);
  const same = select('same', r.same ? '1' : '', [['', 'A new conversation each time'], ['1', 'The same conversation every time']]);
  const every = select('every', r.when.every, [['minutes', 'Every few minutes'], ['hours', 'Every few hours'], ['day', 'Every day'], ['weekdays', 'Monday to Friday'], ['week', 'Every week'], ['once', 'Once']]);
  const hours = h('input', { name: 'hours', type: 'number', min: 1, max: 168, step: 1, value: r.when.hours ?? 4, inputmode: 'numeric' });
  const day = select('day', r.when.day ?? 0, DAYS.map((d, i) => [i, d]));
  const on = h('input', { name: 'date', type: 'date', value: r.when.date ?? '' });
  const at = h('input', { name: 'at', type: 'time', value: r.when.at ?? '09:00' });
  const minutes = h('input', { name: 'minutes', type: 'number', min: 5, max: 59, step: 1, value: r.when.minutes ?? 15, inputmode: 'numeric' });
  // What it looks at before anyone is woken, and whether it has an end. Each choice says what it does, and shows its own fields under it.
  const choices = (name, legend, value, options) => {
    const items = options.map(([v, words, about, ...fields]) => {
      const input = h('input', { type: 'radio', name, value: v, checked: v === value, 'aria-describedby': `${name}-${v}` });
      const more = fields.length ? h('div', { class: 'more' }, fields) : null;
      return { v, input, more, row: h('div', {}, h('label', {}, input, h('span', {}, words)), h('small', { id: `${name}-${v}` }, about), more ?? '') };
    });
    const box = h('fieldset', { class: 'routine-choices' }, h('legend', {}, legend), items.map((i) => i.row));
    const chosen = () => (box.hidden ? options[0][0] : items.find((i) => i.input.checked).v);
    const fit = () => items.forEach((i) => {
      if (!i.more) return;
      i.more.hidden = chosen() !== i.v;
      i.more.querySelectorAll('input, textarea').forEach((el) => { el.disabled = i.more.hidden; });
    });
    return { box, chosen, fit };
  };
  const paths = h('textarea', { name: 'paths', rows: 2, required: true, placeholder: 'docs' }, (r.look?.paths ?? []).join('\n'));
  const branch = h('input', { name: 'ref', required: true, value: r.look?.ref ?? '', autocomplete: 'off', spellcheck: false, placeholder: 'origin/main' });
  const command = h('input', { name: 'run', required: true, maxlength: 1000, value: r.look?.run ?? '', autocomplete: 'off', spellcheck: false, placeholder: 'gh pr list --json number,updatedAt' });
  const looks = choices('look', 'At each time', r.look?.kind ?? '', [
    ['', 'Always run', 'The member is woken at each time.'],
    ['files', 'Only when files changed', 'No one is woken while they stay as they are.', field('Files or folders of the project, one per line', paths)],
    ['git', 'Only when a branch has new commits', 'Fetches from the remote first. Your files are not touched.', field('Branch', branch)],
    ['command', 'Only when a command says something new', 'Runs on this computer as you, outside the members’ limits. Use one that only reads.', field('Command', command)],
  ]);
  const doneWhen = h('textarea', { name: 'done_when', rows: 2, required: true, minlength: 10, maxlength: 600, placeholder: 'All tests pass and the report lists every figure.' }, r.until?.done_when ?? '');
  const most = h('input', { name: 'most', type: 'number', min: 1, max: 100, step: 1, required: true, value: r.until?.most ?? 10, inputmode: 'numeric' });
  const ends = choices('ends', 'Ends', r.until ? 'goal' : '', [
    ['', 'Never', 'It runs until you pause it.'],
    ['goal', 'When a goal is reached', 'A member says when it is, and you decide. It works in one conversation.', field('Done when', doneWhen), field('At most this many runs', most)],
  ]);
  const conversation = field('Conversation', same);
  const parts = { minutes: field('Minutes between looks', minutes), hours: field('Hours between runs', hours), day: field('Day', day), date: field('Date', on), at: field('Time', at) };
  const inProject = h('div', { class: 'routine-pair' }, field('What they may do', access), field('Where', place));
  const show = () => {
    looks.box.hidden = !project.value;
    looks.fit();
    ends.fit();
    const first = !!looks.chosen(), goal = !!ends.chosen();
    every.options[0].disabled = every.options[0].hidden = !first;
    every.options[every.options.length - 1].disabled = first || goal;
    if (every.selectedOptions[0].disabled) every.value = first ? 'minutes' : 'day';
    conversation.hidden = goal;
    const kind = every.value;
    parts.minutes.hidden = kind !== 'minutes';
    minutes.disabled = kind !== 'minutes';
    parts.hours.hidden = kind !== 'hours';
    parts.day.hidden = kind !== 'week';
    parts.date.hidden = kind !== 'once';
    parts.at.hidden = kind === 'hours' || kind === 'minutes';
    hours.disabled = kind !== 'hours';
    on.disabled = at.disabled = false;
    on.required = kind === 'once';
    at.required = !parts.at.hidden;
    inProject.hidden = !project.value;
  };
  [every, project, looks.box, ends.box].forEach((el) => el.addEventListener('change', show));
  show();
  dialog(routine ? `Change ${routine.name}` : 'New routine', form(async (values) => {
    const get = (name) => values.get(name);
    const kind = get('every');
    const when = kind === 'hours' || kind === 'minutes' ? { every: kind, [kind]: Number(get(kind)) } : { every: kind, at: get('at'), ...(kind === 'week' && { day: Number(get('day')) }), ...(kind === 'once' && { date: get('date') }) };
    const what = looks.chosen();
    const look = what ? { kind: what, ...(what === 'files' ? { paths: get('paths').split('\n') } : what === 'git' ? { ref: get('ref') } : { run: get('run') }) } : null;
    const until = ends.chosen() ? { done_when: get('done_when'), most: Number(get('most')) } : null;
    await api('/api/routines', { id: routine?.id, name: get('name'), text: get('text'), to: get('to') || null, project: get('project') || null, access: get('access'), place: get('place'), same: !!get('same'), when, look, until });
    close();
    await load();
    redraw();
  },
  field('Name', h('input', { name: 'name', value: r.name ?? '', required: true, maxlength: 60, autocomplete: 'off', placeholder: 'Morning check' })),
  field('What to do', h('textarea', { name: 'text', required: true, rows: 3, maxlength: 20000, placeholder: 'Run the tests and tell me what fails and why.' }, r.text ?? '')),
  h('div', { class: 'routine-pair' }, field('Who does it', to), field('Project', project)),
  inProject,
  looks.box,
  h('div', { class: 'routine-pair' }, field('How often', every), parts.minutes, parts.hours, parts.day, parts.date, parts.at),
  ends.box,
  conversation,
  h('p', { class: 'quiet small' }, 'It runs while this computer is on. A run that needs your yes or an answer waits for you.'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, routine ? 'Save routine' : 'Add routine'))));
}

function remove(r) {
  dialog(`Delete ${r.name}?`, form(async () => {
    await api(`/api/routines/${r.id}/delete`, {});
    close();
    await load();
    await hooks.reload();
    redraw();
  }, h('p', {}, 'It does not run again. The conversations it made stay.'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Delete routine'))));
}

function history(r) {
  if (!r.history.length) return h('p', { class: 'quiet small' }, 'It has not run yet.');
  const [last] = r.history;
  const box = h('details', { class: 'history', open: open.has(r.id) },
    h('summary', {}, `Last ${['nothing', 'looking'].includes(last.state) || (r.look && last.state === 'failed' && !last.room) ? 'look' : 'run'} ${inWords(last.at)}: ${OUTCOME[last.state] ?? last.state}`),
    h('ul', {}, r.history.map((one) => h('li', {},
      h('span', {}, inWords(one.at)), h('span', { class: ['failed', 'timeout', 'lost'].includes(one.state) ? 'error' : null },
        one.looks > 1 ? `Looked ${one.looks} times: nothing new` : OUTCOME[one.state] ?? one.state),
      one.room ? h('a', { href: `#room=${encodeURIComponent(one.room)}`, 'aria-label': `Open the run of ${inWords(one.at)}` }, 'Open') : h('span', {}),
      one.error && one.state !== 'done' ? h('small', {}, one.error) : ''))));
  box.addEventListener('toggle', () => (box.open ? open.add(r.id) : open.delete(r.id)));
  return box;
}

const looksAt = (look) => look && (look.kind === 'files' ? `Only after a change in ${look.paths.join(', ')}` : look.kind === 'git' ? `Only when ${look.ref} has new commits` : `Only when “${look.run}” says something new`);

// A decision that takes words, or ends a goal, is asked for by itself. The words survive a redraw of the page behind it.
function decide(r, what, heading, about, words, asks) {
  const text = asks ? h('textarea', { name: 'text', required: true, rows: 3, maxlength: 4000 }) : null;
  dialog(heading, form(async (values) => {
    await api(`/api/routines/${r.id}/goal`, { decide: what, text: values.get('text') });
    close();
    await load();
    await hooks.reload();
    redraw();
  }, h('p', {}, about), asks ? h('label', { class: 'f' }, asks, text) : '',
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, words))));
}

const CHECK = { passed: 'passed', failed: 'failed', timeout: 'ran out of time', stopped: 'stopped', running: 'running', lost: 'not known' };

function waiting(r, here) {
  const u = r.until;
  const who = r.to ? label(r.to) : 'The crew';
  const title = { reached: `${who} says the goal is reached`, blocked: `${who} needs something from you`, circles: 'Three runs in a row changed nothing', most: `It ran ${u.runs} times` }[r.paused];
  const choice = (words, run) => h('button', { type: 'button', class: 'b', 'aria-label': `${words}: ${r.name}`, onclick: (e) => run(e.currentTarget) }, words);
  const at = `/api/routines/${r.id}/goal`;
  const stop = choice('Stop here', () => decide(r, 'stop', `Stop ${r.name}?`, 'It runs no more. Its conversation stays.', 'Stop the goal'));
  const acts = {
    reached: [choice('Mark as reached', (b) => act(at, b, { decide: 'yes' })), choice('Not yet', () => decide(r, 'no', 'Not reached yet', 'It goes on at once with what you write.', 'Send and go on', 'What is missing?'))],
    blocked: [choice('Answer and go on', () => decide(r, 'answer', `${who} needs something from you`, u.said, 'Send and go on', 'Your answer')), stop],
    circles: [choice('Keep going', (b) => act(at, b, { decide: 'keep' })), stop],
    most: [choice('Run 10 more', (b) => act(at, b, { decide: 'more' })), stop],
  }[r.paused];
  const checks = r.checks?.length ? r.checks.map((c) => `${c.name} ${CHECK[c.state] ?? 'not run'}`).join(', ') : '';
  return h('div', { class: 'decision' },
    h('p', { class: 'needs-you' }, `Needs you: ${title}.`),
    u.said ? said(r, u.said) : '',
    checks ? h('p', {}, `Checks of the project: ${checks}.`) : '',
    r.history.find((one) => one.room) ? h('a', { href: `#room=${encodeURIComponent(r.history.find((one) => one.room).room)}` }, 'Read the conversation') : '',
    here ? h('div', { class: 'acts' }, acts) : h('p', { class: 'quiet small' }, 'Decide this on the computer that OpenTeam runs on.'));
}

// The proof can be long: its start is in sight, and the rest is said to be there.
function said(r, text) {
  if (text.length <= 280) return h('p', { class: 'said', dir: 'auto' }, text);
  const key = `said-${r.id}`;
  const box = h('details', { class: 'history', open: open.has(key) }, h('summary', {}, 'Read all of it'), h('p', { class: 'said', dir: 'auto' }, text));
  box.addEventListener('toggle', () => (box.open ? open.add(key) : open.delete(key)));
  return [h('p', { class: 'said', dir: 'auto' }, `${text.slice(0, 280).replace(/[\s.,;:]+$/, '')}…`), box];
}

function standing(r) {
  const u = r.until;
  if (r.paused === 'failures') return h('p', { class: 'needs-you' }, 'Needs you: it paused itself after 3 runs failed in a row. Look at the last run, then resume it.');
  if (r.paused === 'done') return h('p', {}, `${u.last === 'reached' ? 'Reached' : 'Stopped'} after ${u.runs} ${u.runs === 1 ? 'run' : 'runs'}. To take it up again, change when it is done.`);
  if (r.paused) return h('p', {}, 'Paused.');
  const [last] = r.history;
  return [u ? h('p', { dir: 'auto' }, `Goal · ${u.runs} of at most ${u.most} runs done${u.next ? ` · next: ${u.next}` : ''}`) : '',
    last?.state === 'nothing' ? h('p', {}, `Looked ${inWords(last.at)}: nothing new.`) : '',
    h('p', { class: 'next' }, r.next ? `${r.look ? 'Next look' : 'Next run'} ${inWords(r.next)}` : 'It ran its one time.')];
}

function card(r, here) {
  const words = [often(r.when), r.to ? label(r.to) : 'The crew', r.project ?? 'No project', r.project && (r.access === 'ask' ? 'Asks before changes' : 'Read only'), r.place === 'copy' && 'Separate copy', looksAt(r.look)].filter(Boolean).join(' · ');
  const decides = WAITS.includes(r.paused);
  const state = decides ? waiting(r, here) : standing(r);
  const stays = decides || r.paused === 'done';      // only a decision or a change moves it on
  const button = (words_, run, extra = '') => h('button', { type: 'button', class: `b plain ${extra}`, 'aria-label': `${words_} ${r.name}`, onclick: (e) => run(e.currentTarget) }, words_);
  return h('article', { class: 'routine' },
    h('h3', { dir: 'auto' }, r.name), h('p', {}, words), state, r.note && !r.paused ? h('p', {}, r.note) : '',
    history(r),
    here ? h('div', { class: 'acts' }, stays ? '' : button('Run now', (b) => act(`/api/routines/${r.id}/run`, b)),
      stays ? '' : r.paused ? button('Resume', (b) => act(`/api/routines/${r.id}/resume`, b)) : r.next ? button('Pause', (b) => act(`/api/routines/${r.id}/pause`, b)) : '',
      button('Change', () => edit(r)), button('Delete', () => remove(r), 'bad')) : '');
}

const checkWords = (c) => `${c.seat === 'lead' ? 'The crew' : label(c.seat)} looks at this again ${inWords(c.at)}`;
const cancelCheck = (c, after) => h('button', { type: 'button', class: 'b plain', 'aria-label': `Cancel: ${checkWords(c)}`, onclick: async (e) => {
  e.currentTarget.disabled = true;
  await api(`/api/checks/${c.id}/cancel`, {}).catch(() => {});
  after();
} }, 'Cancel');

addSection({ id: 'routines', title: 'Routines', order: 16, live: true, draw(box) {
  if (Date.now() - loaded > 2000) load();
  const here = !app.me.device;
  box.append(h('h2', {}, 'Routines'), h('p', {}, 'A task that runs by itself at the times you choose. It only reads, or asks you before each change.'));
  if (problem) box.append(h('p', { class: 'error', role: 'alert' }, problem));
  if (!data) return box.append(h('p', { class: 'quiet small' }, 'Loading…'));
  if (data.full) box.append(h('p', { class: 'needs-you', role: 'status' }, `${data.full} runs began by themselves in the last 24 hours. The rest wait. If that is too few, raise limits.auto_per_day in the config.`));
  box.append(...[...data.routines].sort((a, b) => needsYou(b) - needsYou(a)).map((r) => card(r, here)),
    ...(data.routines.length ? [] : [h('p', { class: 'quiet small' }, 'No routines yet.')]),
    here ? h('button', { type: 'button', class: 'b add', onclick: () => edit(null) }, 'New routine') : h('p', { class: 'quiet small' }, 'Routines are changed on the computer that OpenTeam runs on.'));
  if (data.checks.length) {
    box.append(h('h2', {}, 'Waiting to check again'), h('p', {}, 'A member asked to look at something once more later.'),
      h('ul', { class: 'waiting-checks' }, data.checks.map((c) => h('li', {},
        h('div', {}, h('strong', {}, checkWords(c)), h('p', {}, c.note), h('a', { href: `#room=${encodeURIComponent(c.room)}` }, c.name)),
        here ? cancelCheck(c, async () => { await load(); redraw(); }) : ''))));
  }
} });

// Above the message box: what waits to happen in this conversation.
export function drawChecks() {
  const box = $('checks');
  const found = app.view === 'talk' ? app.talk?.checks ?? [] : [];
  const sign = JSON.stringify(found);
  box.hidden = !found.length;
  if (box.dataset.sign === sign) return;
  box.dataset.sign = sign;
  box.replaceChildren(...found.map((c) => h('li', {}, h('span', { title: c.note }, `${checkWords(c)}: ${c.note}`), app.me?.device ? '' : cancelCheck(c, () => hooks.refresh()))));
}

// A routine can pause itself without a run that the page hears about.
setInterval(() => { if (app.me && !document.hidden) hooks.reload(); }, 60000);
