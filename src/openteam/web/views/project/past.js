// Earlier sessions: what Claude Code, Codex and Antigravity saved on this computer by themselves, to be read and continued here.
// #earlier lists them (&q= what is searched, &in= one project), #earlier=KEY shows one before it is brought in.
import { $, h, icon } from '../../parts/element.js';
import { busy, button, copyButton, mainButton, plainButton, submit } from '../../parts/button.js';
import { brand } from '../../parts/brand.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form, search, wrong } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { badNote, bones, caution, empty, failed, note } from '../../parts/notice.js';
import { named, path } from '../../parts/path.js';
import { state } from '../../parts/state.js';
import { markdown, plain } from '../../parts/text.js';
import { ago, count, date, list as joined, since, visible } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { hrefOf } from '../../app/address.js';

const parts = () => new URLSearchParams(location.hash.slice(1));
// The address of the list, or of one session in it; what is searched goes along.
export function earlierHref(key, { q = parts().get('q') ?? '', project = parts().get('in') ?? '' } = {}) {
  const at = new URLSearchParams();
  at.set('earlier', key ?? '');
  if (q) at.set('q', q);
  if (project) at.set('in', project);
  return `#${at.toString().replace(/^earlier=(?=&|$)/, 'earlier')}`;
}

let list = null; // { sign, data, problem, rows, reading }
let one = null; // { key, data, problem }
let later = 0;

const ask = () => ({ q: parts().get('q') ?? '', project: parts().get('in') ?? '' });
const signOf = (a) => `${a.q}|${a.project}`;

async function readList(more = false) {
  const mine = list;
  if (mine.reading) return;
  mine.reading = true;
  const { q, project } = ask();
  try {
    const at = new URLSearchParams({ q, after: more ? String(mine.rows.length) : '0' });
    if (project) at.set('project', project);
    const data = await api(`/api/earlier?${at}`);
    if (list !== mine) return;
    mine.rows = more ? [...mine.rows, ...data.sessions] : data.sessions;
    mine.data = data;
    mine.old = false;
    mine.problem = null;
  } catch (error) {
    if (list === mine) mine.problem = error;
  } finally {
    mine.reading = false;
  }
  if (list !== mine) return;
  drawEarlier();
  clearTimeout(later);
  // While the files are read, the list fills up by itself; a page of more that was asked for stays.
  if (mine.data?.state?.scanning && !more) later = setTimeout(() => list === mine && readList(), 1200);
}

/* ---------- which programs are read ---------- */

function programsForm(programs, first) {
  const ticks = programs.map((p) => {
    const box = h('input', { type: 'checkbox', name: 'program', value: p.name });
    box.checked = first ? p.folders.length > 0 : p.chosen;
    return h(
      'label',
      { class: 'pick' },
      box,
      h('span', { class: 'with-brand' }, brand(p.name, 'in'), p.label),
      h('small', {}, p.folders.length ? joined(p.folders) : 'No sessions folder on this computer'),
    );
  });
  return form(
    async (data) => {
      if (first && !data.getAll('program').length) throw wrong('program', 'Tick at least one program.');
      await api('/api/earlier/programs', { programs: data.getAll('program') });
      if (!first) close();
      list = null;
      drawEarlier();
    },
    h('fieldset', { class: 'programs' }, h('legend', { class: 'sr' }, 'Programs'), ticks),
    h(
      'p',
      { class: 'quiet small' },
      'OpenTeam reads their sessions only to list them here. It changes nothing in them and sends nothing anywhere. A program you untick is forgotten here at once.',
    ),
    h('div', { class: 'acts' }, first ? '' : cancel(), submit(first ? 'Show sessions' : 'Save')),
  );
}

const choosePrograms = (programs) => dialog('Programs whose sessions are shown', programsForm(programs, false));

function firstLook(data) {
  return h(
    'section',
    { class: 'earlier-first' },
    h('h2', {}, 'Continue a session you began in a terminal'),
    h(
      'p',
      {},
      'Claude Code, Codex and Antigravity keep every session on this computer. Choose whose sessions to show. One you pick becomes a conversation here that goes on in the same session.',
    ),
    programsForm(data.programs, true),
  );
}

/* ---------- the list ---------- */

const many = (n, one) => `${n.toLocaleString()}\u00a0${n === 1 ? one : `${one}s`}`;

const when = (t) =>
  t ? h('time', { class: 'quiet small', datetime: new Date(t * 1000).toISOString(), title: since(t) }, ago(t)) : '';

// A folder that is no project of OpenTeam: its own name, and the whole address for whoever points at it.
const folderName = (folder) =>
  h('span', { dir: 'ltr', title: visible(folder) }, visible(folder.replace(/\/+$/, '').split('/').pop() || folder));

function sessionRow(s) {
  const where = named('folder', s.project ?? (s.folder ? folderName(s.folder) : 'No folder'));
  return h(
    'li',
    {},
    h(
      'a',
      { class: 'r', href: earlierHref(s.key) },
      brand(s.agent),
      h(
        'span',
        { class: 'what' },
        h('b', { dir: 'auto', title: s.title }, s.title),
        h(
          'small',
          {},
          h('span', {}, s.label),
          where,
          s.branch ? named('branch', s.branch) : '',
          h('span', {}, many(s.count, 'message')),
          s.room ? state('done', 'In OpenTeam') : s.in_use ? state('doing', 'May be open in a terminal') : '',
        ),
      ),
      when(s.updated),
    ),
  );
}

const sessions = (n) => `${n.toLocaleString()} ${n === 1 ? 'session' : 'sessions'}`;

function statusWords(data, rows) {
  const { state: now, total, every, wrong } = data;
  const parts = [];
  if (now.scanning)
    parts.push(
      now.total
        ? `Reading sessions, ${now.read.toLocaleString()} of ${now.total.toLocaleString()}…`
        : 'Looking for sessions…',
    );
  else if (ask().q || ask().project) parts.push(`${total.toLocaleString()} of ${sessions(every)}`);
  else parts.push(sessions(total));
  if (wrong?.length)
    parts.push(
      `${joined(wrong.map((w) => `“${w}”`))} was not understood. Write since:7d, since:2w or a date such as since:2026-05-01.`,
    );
  if (rows.length < total && !now.scanning) parts.push(`${rows.length.toLocaleString()} shown`);
  return parts.join('. ');
}

function problemsPart(problems) {
  return h(
    'details',
    { class: 'earlier-problems' },
    h('summary', {}, icon('warn', 's'), `${count(problems.length, 'file')} could not be read`),
    h(
      'ul',
      {},
      problems.map((p) => h('li', {}, path(p.path), h('span', { class: 'quiet small' }, p.problem))),
    ),
  );
}

function emptyList(data) {
  const { q, project } = ask();
  if (data.state.scanning) return bones('Looking for sessions', 4);
  if (q || project)
    return empty(
      q ? `No session matches “${q}”` : `No sessions in ${project}`,
      q ? 'Search for other words, or write agent:, since:, folder: or branch: before a word.' : '',
      h('a', { class: 'b', href: earlierHref(null, { q: '', project: '' }) }, 'Show all sessions'),
    );
  const folders = data.programs.filter((p) => p.chosen).flatMap((p) => p.folders);
  return empty(
    'No sessions found',
    folders.length
      ? `There are none in ${joined(folders)}. A session that you begin in a terminal appears here.`
      : 'The programs you chose have no sessions folder on this computer yet.',
    button('Choose programs', () => choosePrograms(data.programs)),
  );
}

let field = null;
function toolbar(data) {
  if (!field) {
    field = search('Search earlier sessions', 'Search sessions', {
      name: 'q',
      enterkeyhint: 'search',
      spellcheck: 'false',
      'aria-describedby': 'earlier-tips',
    });
    let due = 0;
    field.querySelector('input').addEventListener('input', (e) => {
      clearTimeout(due);
      due = setTimeout(() => {
        const at = parts();
        e.target.value.trim() ? at.set('q', e.target.value.trim()) : at.delete('q');
        history.replaceState(history.state, '', `#${at.toString().replace(/^earlier=(?=&|$)/, 'earlier')}`);
        drawEarlier();
      }, 200);
    });
  }
  const input = field.querySelector('input');
  if (document.activeElement !== input) input.value = ask().q;
  return h(
    'div',
    { class: 'earlier-tools' },
    field,
    plainButton([icon('settings', 's'), 'Programs'], () => choosePrograms(data.programs), { class: 'low' }),
    h(
      'p',
      { id: 'earlier-tips', class: 'quiet small' },
      'Words, or ',
      ['agent:codex', 'since:7d', 'folder:shop', 'branch:main'].flatMap((x, i) => [i ? ', ' : '', h('code', {}, x)]),
    ),
  );
}

function showList() {
  const now = ask();
  if (!list || list.sign !== signOf(now)) {
    // What was found for the words before stays in sight, with the field, until the new answer is in.
    const before = list?.data?.chosen.length ? list : null;
    list = {
      sign: signOf(now),
      data: before?.data ?? null,
      problem: null,
      rows: before?.rows ?? [],
      reading: false,
      old: !!before,
      ul: before?.ul,
    };
    readList();
  }
  const { data, problem, rows } = list;
  const body = $('earlier-body');
  // Back and Forward change the words in the address; the field follows unless somebody is typing in it.
  const typed = field?.querySelector('input');
  if (typed && document.activeElement !== typed) typed.value = now.q;
  if (!data) {
    return keyed(body, [
      problem
        ? { key: 'problem', sign: problem.message, make: () => failed(problem, () => readList()) }
        : { key: 'bones', sign: '', make: () => bones('Loading earlier sessions', 6) },
    ]);
  }
  if (!data.chosen.length)
    return keyed(body, [{ key: 'first', sign: JSON.stringify(data.programs), make: () => firstLook(data) }]);
  const more = data.more && !data.state.scanning;
  keyed(body, [
    { key: 'tools', sign: JSON.stringify(data.programs), make: () => toolbar(data) },
    ...(now.project
      ? [
          {
            key: 'in',
            sign: now.project,
            make: () =>
              note(
                ['Only sessions in ', named('folder', now.project), '.'],
                h('a', { class: 'b low', href: earlierHref(null, { project: '' }) }, 'Show all sessions'),
              ),
          },
        ]
      : []),
    {
      key: 'said',
      sign: `${list.old}${statusWords(data, rows)}`,
      // said once it is known, not at each step of a look
      make: () =>
        h(
          'p',
          { class: 'quiet small earlier-said', role: data.state.scanning || list.old ? null : 'status' },
          list.old ? 'Searching…' : statusWords(data, rows),
        ),
    },
    ...(problem ? [{ key: 'problem', sign: problem.message, make: () => failed(problem, () => readList()) }] : []),
    rows.length
      ? { key: 'rows', sign: '', make: () => (list.ul ??= h('ul', { class: 'rows earlier-rows' })) }
      : { key: 'none', sign: JSON.stringify([now, data.state.scanning]), make: () => emptyList(data) },
    ...(more
      ? [
          {
            key: 'more',
            sign: String(rows.length),
            make: () => {
              const el = button('Show more sessions', () => busy(el, () => readList(true)), { class: 'more' });
              return el;
            },
          },
        ]
      : []),
    ...(data.problems?.length
      ? [{ key: 'problems', sign: JSON.stringify(data.problems), make: () => problemsPart(data.problems) }]
      : []),
  ]);
  // one row is made again only when it changed, so that a look under way takes no focus away
  if (list.ul?.isConnected)
    keyed(
      list.ul,
      rows.map((s) => ({
        key: s.key,
        sign: JSON.stringify([s.title, s.updated, s.room, s.in_use, s.count, s.project, s.branch]),
        make: () => sessionRow(s),
      })),
    );
}

/* ---------- one session ---------- */

async function readOne(key) {
  const mine = one;
  try {
    mine.data = await api(`/api/earlier/${encodeURIComponent(key)}`);
    mine.problem = null;
  } catch (error) {
    mine.problem = error;
  }
  if (one === mine) drawEarlier();
}

function said(m, label, agent) {
  if (m.who === 'person') return h('li', { class: 'mine' }, h('div', { class: 'body' }, plain(m.text)));
  return h(
    'li',
    { class: 'theirs' },
    h(
      'p',
      { class: 'by' },
      brand(agent, 'in'),
      h('b', {}, label),
      m.at ? h('span', { class: 'quiet small' }, ago(m.at)) : '',
    ),
    h('div', { class: 'body prose' }, markdown(m.text)),
    m.cut ? h('p', { class: 'quiet small' }, 'The rest of this message is in the session itself.') : '',
  );
}

function copies(d) {
  const line = (words, text) =>
    h(
      'div',
      { class: 'copyline' },
      h('span', { class: 'quiet small' }, words),
      h('code', { class: 'copied' }, text),
      copyButton(text, `Copy ${words.toLowerCase()}`),
    );
  return h(
    'details',
    { class: 'earlier-copies' },
    h('summary', {}, 'Continue it in a terminal instead'),
    d.resume ? line('Command', d.resume) : '',
    line('Session', d.id),
    line('File', d.path),
  );
}

function detailOf(d) {
  const go = async (el) => {
    const problem = el.parentElement.querySelector('.error');
    await busy(el, async () => {
      try {
        const done = await api(`/api/earlier/${encodeURIComponent(d.key)}/continue`, {
          request_id: crypto.randomUUID(),
        });
        location.hash = hrefOf(done.room);
      } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
      }
    });
  };
  const first = d.messages[0]?.who === 'person' ? d.messages.slice(0, 1) : [];
  const rest = d.messages.slice(first.length);
  const head = h(
    'header',
    { class: 'earlier-head' },
    h('h2', { dir: 'auto', tabindex: '-1' }, d.title),
    h(
      'p',
      { class: 'quiet' },
      h('span', { class: 'with-brand' }, brand(d.agent, 'in'), d.label),
      d.project ? named('folder', d.project) : d.folder ? named('folder', folderName(d.folder)) : '',
      d.branch ? named('branch', d.branch) : '',
      h('span', {}, many(d.count, 'message')),
      d.started ? h('span', {}, `began ${date.format(d.started * 1000)}`) : '',
      d.updated ? h('span', {}, `last used ${since(d.updated)}`) : '',
    ),
  );
  const reasons = [
    !d.folder_here &&
      badNote(
        d.folder
          ? `The folder it worked in, ${d.folder}, is not on this computer, so it cannot go on here.`
          : 'It names no folder, so it cannot go on here.',
      ),
    d.in_use &&
      !d.room &&
      caution(
        `It changed ${since(d.updated)}, so it may still be open in a terminal. Close it there before you continue it here.`,
      ),
    d.folder_here &&
      !d.project &&
      !d.room &&
      note(
        `Its folder is not one of your projects, so ${d.label} only reads in it here. Add the folder as a project to let it change files.`,
        h('a', { class: 'b low', href: '#settings=projects' }, 'Add a project'),
      ),
  ].filter(Boolean);
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const act = d.room
    ? h(
        'div',
        { class: 'acts' },
        h('p', {}, state('done', 'It is a conversation here already.')),
        h('a', { class: 'b main', href: hrefOf(d.room) }, 'Open the conversation'),
      )
    : h(
        'div',
        { class: 'acts' },
        mainButton('Continue here', (e) => go(e.currentTarget), { disabled: !d.folder_here }),
        h(
          'p',
          { class: 'quiet small' },
          d.folder_here
            ? `${d.label} goes on in the same session, with the same account. The conversation shows its first request and up to 200 of its latest messages.`
            : 'It can still be read here, and continued in a terminal on the computer that has the folder.',
        ),
        error,
      );
  return h(
    'article',
    { class: 'earlier-one' },
    head,
    ...reasons,
    act,
    copies(d),
    h(
      'section',
      { 'aria-label': 'What was said' },
      h('h3', { class: 'sr' }, 'What was said'),
      h(
        'ol',
        { class: 'earlier-said-list' },
        first.map((m) => said(m, d.label, d.agent)),
        d.left_out ? h('li', { class: 'gap quiet small' }, `${count(d.left_out, 'message')} in between`) : '',
        rest.map((m) => said(m, d.label, d.agent)),
      ),
    ),
  );
}

function showDetail(key) {
  if (one?.key !== key) {
    one = { key, data: null, problem: null };
    readOne(key);
  }
  const back = {
    key: 'back',
    sign: location.hash,
    make: () =>
      h('a', { class: 'b plain low earlier-back', href: earlierHref(null) }, icon('back', 's'), 'All earlier sessions'),
  };
  const { data, problem } = one;
  keyed($('earlier-body'), [
    back,
    problem
      ? {
          key: 'problem',
          sign: problem.message,
          make: () =>
            [404, 409].includes(problem.status)
              ? badNote(problem.message, h('a', { class: 'b low', href: earlierHref(null) }, 'Show all sessions'))
              : failed(problem, () => readOne(key)),
        }
      : data
        ? { key: `one ${key}`, sign: JSON.stringify(data), make: () => detailOf(data) }
        : { key: 'bones', sign: '', make: () => bones('Loading the session', 8) },
  ]);
  // A screen reader hears the session's name, not only the name of the page.
  const head = data && !one.told && $('earlier-body').querySelector('.earlier-head h2');
  if (head && [document.body, $('title')].includes(document.activeElement)) {
    one.told = true;
    head.focus({ preventScroll: true });
  }
}

export function drawEarlier() {
  const view = $('earlier');
  view.hidden = app.view !== 'earlier';
  if (view.hidden) {
    clearTimeout(later);
    list = one = null;
    return;
  }
  if (app.me?.device) {
    keyed($('earlier-body'), [
      {
        key: 'away',
        sign: '',
        make: () =>
          empty(
            'Only on the computer',
            'Earlier sessions are files on the computer where OpenTeam runs, so they are shown only there.',
          ),
      },
    ]);
    return;
  }
  const key = parts().get('earlier');
  if (key) showDetail(key);
  else showList();
}
