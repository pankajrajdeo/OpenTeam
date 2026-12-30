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
const OUTCOME = { done: 'Done', failed: 'Failed', timeout: 'Ran out of time', lost: 'Interrupted', cancelled: 'Stopped', deleted: 'Conversation deleted', running: 'Working', starting: 'Starting' };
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

function often(w) {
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

async function act(path, button) {
  if (button) button.disabled = true;
  let error = '';
  try { await api(path, {}); } catch (e) { error = e.message; }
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
  const every = select('every', r.when.every, [['hours', 'Every few hours'], ['day', 'Every day'], ['weekdays', 'Monday to Friday'], ['week', 'Every week'], ['once', 'Once']]);
  const hours = h('input', { name: 'hours', type: 'number', min: 1, max: 168, step: 1, value: r.when.hours ?? 4, inputmode: 'numeric' });
  const day = select('day', r.when.day ?? 0, DAYS.map((d, i) => [i, d]));
  const on = h('input', { name: 'date', type: 'date', value: r.when.date ?? '' });
  const at = h('input', { name: 'at', type: 'time', value: r.when.at ?? '09:00' });
  const parts = { hours: field('Hours between runs', hours), day: field('Day', day), date: field('Date', on), at: field('Time', at) };
  const inProject = h('div', { class: 'routine-pair' }, field('What they may do', access), field('Where', place));
  const show = () => {
    const kind = every.value;
    parts.hours.hidden = kind !== 'hours';
    parts.day.hidden = kind !== 'week';
    parts.date.hidden = kind !== 'once';
    parts.at.hidden = kind === 'hours';
    hours.disabled = kind !== 'hours';
    on.disabled = at.disabled = false;
    on.required = kind === 'once';
    at.required = kind !== 'hours';
    inProject.hidden = !project.value;
  };
  every.addEventListener('change', show);
  project.addEventListener('change', show);
  show();
  dialog(routine ? `Change ${routine.name}` : 'New routine', form(async (values) => {
    const get = (name) => values.get(name);
    const kind = get('every');
    const when = kind === 'hours' ? { every: kind, hours: Number(get('hours')) } : { every: kind, at: get('at'), ...(kind === 'week' && { day: Number(get('day')) }), ...(kind === 'once' && { date: get('date') }) };
    await api('/api/routines', { id: routine?.id, name: get('name'), text: get('text'), to: get('to') || null, project: get('project') || null, access: get('access'), place: get('place'), same: !!get('same'), when });
    close();
    await load();
    redraw();
  },
  field('Name', h('input', { name: 'name', value: r.name ?? '', required: true, maxlength: 60, autocomplete: 'off', placeholder: 'Morning check' })),
  field('What to do', h('textarea', { name: 'text', required: true, rows: 3, maxlength: 20000, placeholder: 'Run the tests and tell me what fails and why.' }, r.text ?? '')),
  h('div', { class: 'routine-pair' }, field('Who does it', to), field('Project', project)),
  inProject,
  h('div', { class: 'routine-pair' }, field('How often', every), parts.hours, parts.day, parts.date, parts.at),
  field('Conversation', same),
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
    h('summary', {}, `Last run ${inWords(last.at)}: ${OUTCOME[last.state] ?? last.state}`),
    h('ul', {}, r.history.map((one) => h('li', {},
      h('span', {}, inWords(one.at)), h('span', { class: ['failed', 'timeout', 'lost'].includes(one.state) ? 'error' : null }, OUTCOME[one.state] ?? one.state),
      one.room ? h('a', { href: `#room=${encodeURIComponent(one.room)}`, 'aria-label': `Open the run of ${inWords(one.at)}` }, 'Open') : h('span', {}),
      one.error && one.state !== 'done' ? h('small', {}, one.error) : ''))));
  box.addEventListener('toggle', () => (box.open ? open.add(r.id) : open.delete(r.id)));
  return box;
}

function card(r, here) {
  const words = [often(r.when), r.to ? label(r.to) : 'The crew', r.project ?? 'No project', r.project && (r.access === 'ask' ? 'Asks before changes' : 'Read only'), r.place === 'copy' && 'Separate copy'].filter(Boolean).join(' · ');
  const state = r.paused === 'failures' ? h('p', { class: 'needs-you' }, 'Needs you: it paused itself after 3 runs failed in a row. Look at the last run, then resume it.')
    : r.paused ? h('p', {}, 'Paused.')
      : h('p', { class: 'next' }, r.next ? `Next run ${inWords(r.next)}` : 'It ran its one time.');
  const button = (words_, run, extra = '') => h('button', { type: 'button', class: `b plain ${extra}`, 'aria-label': `${words_} ${r.name}`, onclick: (e) => run(e.currentTarget) }, words_);
  return h('article', { class: 'routine' },
    h('h3', { dir: 'auto' }, r.name), h('p', {}, words), state, r.note && !r.paused ? h('p', {}, r.note) : '',
    history(r),
    here ? h('div', { class: 'acts' }, button('Run now', (b) => act(`/api/routines/${r.id}/run`, b)),
      r.paused ? button('Resume', (b) => act(`/api/routines/${r.id}/resume`, b)) : r.next ? button('Pause', (b) => act(`/api/routines/${r.id}/pause`, b)) : '',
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
  box.append(...data.routines.map((r) => card(r, here)),
    ...(data.routines.length ? [] : [h('p', { class: 'quiet small' }, 'No routines yet.')]),
    here ? h('button', { type: 'button', class: 'b add', onclick: () => edit(null) }, 'New routine') : h('p', { class: 'quiet small' }, 'Routines are changed on the computer that Crewroom runs on.'));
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
