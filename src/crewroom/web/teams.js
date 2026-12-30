// Settings > Teams: members who work together again and again, how they do it and where they ask the person.
import { h } from './text.js';
import { $, ago, api, app, cancel, close, dialog, face, form, hooks, label, list, named, pick, ready } from './ui.js';
import { WORDS } from './talk.js';
import { addSection, redraw } from './settings.js';
import { choice, typed } from './compose.js';
import { engine, models } from './fields.js';
import { accountField } from './usage.js';

const WAYS = {
  review: ['One builds, the others review', 'The reviewers get the changed files. What they find is repaired and checked again.'],
  relay: ['One after another', 'Plan, then the work, then the check. Each one gets what was written before.'],
  deliberation: ['Check each other', 'Everyone answers alone, then checks the answers of the others.'],
  parallel: ['Each on their own', 'Everyone answers alone. You see where they differ.'],
};
const PARTS = {
  review: { works: 'Builds', checks: 'Reviews' },
  relay: { plans: 'Plans', works: 'Does the work', checks: 'Checks' },
  deliberation: { checks: 'Answers', works: 'Answers, may change files' },
  parallel: { checks: 'Answers', works: 'Answers, may change files' },
};

// `who` is filled with the agents that are ready, one after another.
const STARTS = [
  ['Build and review', { name: 'build', about: 'Makes a change and has it reviewed', way: 'review', ask_me: { result: true }, who: [{ part: 'works' }, { part: 'checks', role: 'Looks for mistakes and missing cases, not for matters of taste' }] }],
  ['Research', { name: 'research', about: 'Looks into a question from several sides', way: 'parallel', who: [{ part: 'checks', role: 'Collects the facts, each with its source' }, { part: 'checks', role: 'Looks for what speaks against the obvious answer' }, { part: 'checks', role: 'Looks at cost, risk and what happens later' }] }],
  ['Second opinion', { name: 'opinions', about: 'Two answers that check each other', way: 'deliberation', who: [{ part: 'checks' }, { part: 'checks' }] }],
  ['Plan then build', { name: 'planned', about: 'Shows you a plan before anything is changed', way: 'relay', ask_me: { plan: true, result: true }, who: [{ part: 'plans' }, { part: 'works' }, { part: 'checks' }] }],
  ['Empty', { way: 'review', who: [{ part: 'works' }, { part: 'checks' }] }],
];

let editing = null;      // the team that is changed, {} for a new one
let loaded = null;       // the teams with their last tasks

const leave = () => { editing = null; loaded = null; redraw(); };

/* ---------- small fields ---------- */

function toggle(title, about, on, change) {
  const button = h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': String(!!on), 'aria-label': title, onclick: () => {
    const next = button.getAttribute('aria-checked') !== 'true';
    button.setAttribute('aria-checked', String(next));
    change(next);
  } });
  return h('div', { class: 'team-switch' }, h('div', {}, h('strong', {}, title), h('p', {}, about)), button);
}

const number = (title, value, max, hint, change, min = 1) => h('label', { class: 'field' }, title,
  h('input', { type: 'number', min, max, value: value ?? '', placeholder: String(max), inputmode: 'numeric', oninput: (e) => change(e.target.value ? Number(e.target.value) : null) }), h('small', {}, hint));

function choices(title, value, options, change) {
  const select = h('select', { onchange: (e) => change(e.target.value) }, options.map(([v, words]) => h('option', { value: v }, words)));
  select.value = String(value ?? '');
  return h('label', { class: 'field' }, title, select);
}

/* ---------- the editor ---------- */

function editor(box) {
  const old = editing.name && !editing.copied ? editing.name : null;
  const team = structuredClone({ name: '', about: '', way: 'review', rounds: 2, ask_me: {}, limits: {}, sub: null, members: [], ...editing });
  const agents = ready().length ? ready() : Object.keys(app.me.harnesses);
  team.rounds ??= 2;
  let rows = team.members.map((m) => ({ ...m }));

  const name = h('input', { value: team.name, required: true, maxlength: 24, pattern: '[A-Za-z][A-Za-z0-9_\\-]*', title: 'Letters, digits, - and _, beginning with a letter', autocomplete: 'off', placeholder: 'build', oninput: () => { team.name = name.value; } });
  const about = h('input', { value: team.about ?? '', maxlength: 200, autocomplete: 'off', placeholder: 'Makes a change and has it reviewed', oninput: () => { team.about = about.value; } });
  const who = h('div', { class: 'team-rows' });
  const honest = h('p', { class: 'note', role: 'status' });
  const allOn = h('div', { class: 'team-all' });
  const ways = h('fieldset', { class: 'team-ways' }, h('legend', { class: 'sr' }, 'How they work'));
  const asks = h('div', {});
  const more = h('div', { class: 'team-more' });

  const harnessOf = (row) => (row.member ? named().find((m) => m.name === row.member)?.harness : row.harness);

  function drawHonest() {
    const used = new Set(rows.map(harnessOf));
    honest.textContent = rows.length > 1 && used.size === 1 ? `All on ${label([...used][0])}: they share its usage limit, and a second opinion from the same model family is less independent.` : '';
    honest.hidden = !honest.textContent;
    for (const b of allOn.querySelectorAll('button')) b.setAttribute('aria-pressed', String(used.size === 1 ? b.dataset.on === [...used][0] : b.dataset.on === ''));
    drawSub();
  }

  function fitParts() {
    const offered = PARTS[team.way];
    for (const row of rows) if (!offered[row.part]) row.part = 'checks';
    let works = false;
    for (const row of rows) { if (row.part === 'works' && works) row.part = 'checks'; works ||= row.part === 'works'; }
    if (!works && rows.length && (team.way === 'review' || (team.way === 'relay' && !rows.some((r) => r.part === 'plans')))) rows[0].part = 'works';
  }

  function rowOf(row, i) {
    const parts = Object.entries(PARTS[team.way]);
    const part = choices('Part', row.part, parts, (value) => {
      if (value === 'works') for (const other of rows) if (other !== row && other.part === 'works') other.part = row.part === 'works' ? 'checks' : row.part;
      row.part = value;
      drawRows();
      who.children[i]?.querySelector('select')?.focus();
    });
    const select = h('select', {},
      named().length ? h('optgroup', { label: 'Members' }, named().map((m) => h('option', { value: `m:${m.name}` }, label(m.name)))) : '',
      row.member && !named().some((m) => m.name === row.member) ? h('option', { value: `m:${row.member}`, disabled: true }, `${row.member} (removed)`) : '',
      h('optgroup', { label: 'Coding agents' }, Object.entries(app.me.harnesses).map(([n, s]) => h('option', { value: `a:${n}` }, label(n), s.ok ? '' : ' (not ready)'))));
    select.value = row.member ? `m:${row.member}` : `a:${row.harness}`;
    const fields = engine(row.member ? { harness: agents[0] } : row);
    fields.effortField.firstChild.textContent = 'Effort';
    const chosen = () => { if (!row.member) Object.assign(row, { model: fields.model.value || null, effort: fields.effort.value || null }); };
    fields.model.addEventListener('change', chosen);
    fields.effort.addEventListener('change', chosen);
    const account = h('div', { class: 'team-account' });
    const drawAccount = () => account.replaceChildren(row.member ? '' : accountField(row.harness, row.account));
    account.addEventListener('change', (e) => { if (e.target.name === 'account') row.account = e.target.value || null; });
    const own = h('details', { class: 'team-own', open: row.open }, h('summary', {}, 'Name and what to look at'),
      h('label', { class: 'field' }, 'Name in the team', h('input', { value: row.name ?? '', maxlength: 24, pattern: '[A-Za-z0-9][A-Za-z0-9_\\-]*', autocomplete: 'off', placeholder: 'Chosen for you', oninput: (e) => { row.name = e.target.value.trim() || null; } })),
      h('label', { class: 'field' }, 'What this one looks at (optional)', h('textarea', { maxlength: 1000, rows: 2, oninput: (e) => { row.role = e.target.value.trim() || null; } }, row.role ?? '')), account);
    own.addEventListener('toggle', () => { row.open = own.open; });
    const about = h('p', { class: 'note team-about' });
    const show = () => {
      const member = row.member && named().find((m) => m.name === row.member);
      fields.modelField.hidden = own.hidden = !!row.member;
      if (row.member) fields.effortField.hidden = true;
      about.hidden = !member;
      about.textContent = member ? [label(member.harness), member.model, member.role].filter(Boolean).join(' · ') : '';
    };
    select.addEventListener('change', () => {
      const [kind, value] = [select.value[0], select.value.slice(2)];
      if (kind === 'm') { row.member = value; } else {
        Object.assign(row, { member: null, harness: value, model: null, effort: null, account: null });
        fields.harness.value = value;
        fields.harness.dispatchEvent(new Event('change'));
      }
      drawAccount();
      show();
      drawHonest();
    });
    drawAccount();
    show();
    return h('div', { class: 'team-row', role: 'group', 'aria-label': `Member ${i + 1}` }, h('div', { class: 'team-line' }, part, h('label', { class: 'field' }, 'Who', select), fields.modelField, fields.effortField, about,
      h('button', { type: 'button', class: 'quiet team-drop', 'aria-label': `Remove member ${i + 1}`, disabled: rows.length < 2, onclick: () => { rows.splice(i, 1); fitParts(); drawRows(); } }, 'Remove')), own);
  }

  function drawRows() {
    who.replaceChildren(...rows.map(rowOf));
    drawHonest();
  }

  // Everyone on one provider, each with another of its models as far as there are any; or one provider after another.
  async function refill(agent) {
    const offered = agent ? await models(agent) : [];
    rows = rows.map((row, i) => ({ part: row.part, role: row.role, name: row.name, open: row.open, harness: agent || agents[i % agents.length], model: offered.length > 1 ? offered[i % offered.length].id : null }));
    drawRows();
  }

  function drawAll() {
    allOn.replaceChildren(h('span', {}, 'All on'), ...agents.map((n) => h('button', { type: 'button', 'data-on': n, onclick: () => refill(n) }, label(n))),
      agents.length > 1 ? h('button', { type: 'button', 'data-on': '', onclick: () => refill('') }, 'Mixed') : '');
  }

  function drawWays() {
    ways.replaceChildren(ways.firstChild, ...Object.entries(WAYS).map(([id, [title, words]]) => {
      const input = h('input', { type: 'radio', name: 'way', value: id, onchange: () => { team.way = id; fitParts(); drawRows(); drawMore(); } });
      input.checked = team.way === id;
      return h('label', { class: 'team-way' }, input, h('span', {}, h('strong', {}, title), h('small', {}, words)));
    }));
  }

  function drawAsks() {
    asks.replaceChildren(
      toggle('Show me the plan first', 'You say go, stop or what to change. Nothing is changed before that.', team.ask_me.plan, (on) => { team.ask_me.plan = on; }),
      toggle('Ask me about the result', 'When files were changed, you keep them or send them back with your words.', team.ask_me.result, (on) => { team.ask_me.result = on; }));
  }

  const sub = h('div', { class: 'team-sub' });
  async function drawSub() {
    const used = [...new Set(rows.map(harnessOf))];
    const now = team.sub ?? {};
    const change = (key) => (value) => { team.sub = { ...team.sub, [key]: key === 'model' ? value || null : Number(value) }; };
    if (used.length > 1 && now.model) team.sub = { ...now, model: null };
    const offered = team.sub?.on && used.length === 1 && used[0] ? await models(used[0]) : [];
    sub.replaceChildren(toggle('Members may use helpers of their own', 'A member can give parts of its work to sub-agents. You see each of them in the conversation.', now.on, (on) => { team.sub = on ? { on: true, depth: 1, at_once: 3, model: null } : null; drawSub(); }),
      team.sub?.on ? h('div', { class: 'team-pair' },
        choices('Helpers of helpers', team.sub.depth, [[1, 'None'], [2, 'One level more'], [3, 'Two levels more']], change('depth')),
        choices('At the same time', team.sub.at_once, [1, 2, 3, 4, 5, 6].map((n) => [n, String(n)]), change('at_once')),
        offered.length ? choices('Model of the helpers', team.sub.model, [['', 'Each member decides'], ...offered.map((m) => [m.id, m.name ?? m.id])], change('model')) : '') : '');
  }

  function drawMore() {
    const most = app.me.limits;
    more.replaceChildren(h('div', { class: 'team-pair' },
      team.way === 'review' ? choices('Repairs at most', team.rounds, [[1, '1'], [2, '2'], [3, '3']], (v) => { team.rounds = Number(v); }) : '',
      number('Turns at most', team.limits.turns, most.turns, 'Then the team asks you whether to go on.', (v) => { team.limits.turns = v; }),
      number('Minutes at most', team.limits.minutes, most.minutes, 'Waiting for you does not count.', (v) => { team.limits.minutes = v; })), sub);
  }

  function begin(start) {
    const { who: seats, ...rest } = structuredClone(start);
    Object.assign(team, { about: '', ask_me: {}, name: '' }, rest);
    name.value = team.name; about.value = team.about;
    rows = seats.map((s, i) => ({ ...s, harness: agents[i % agents.length] }));
    fitParts(); drawWays(); drawAsks(); drawMore(); drawRows();
  }

  const starts = editing.name ? '' : h('div', { class: 'team-starts' }, STARTS.map(([title, start]) => h('button', { type: 'button', onclick: (e) => {
    for (const b of e.currentTarget.parentElement.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
    begin(start);
  }, 'aria-pressed': 'false' }, title)));

  const whole = form(async () => {
    const keys = ['harness', 'model', 'effort', 'role', 'name', 'account', 'skills', 'tools'];
    const members = rows.map((r) => (r.member ? { member: r.member, part: r.part } : { part: r.part, ...Object.fromEntries(keys.filter((k) => r[k]?.length).map((k) => [k, r[k]])) }));
    await api('/api/teams', { name: name.value.trim(), about: about.value.trim() || null, members, way: team.way, rounds: team.rounds, ask_me: team.ask_me, limits: team.limits, sub: team.sub, was: old ?? undefined });
    await hooks.reload();
    leave();
  }, starts ? h('p', { class: 'team-from' }, 'Start from') : '', starts,
  h('div', { class: 'team-pair two' }, h('label', { class: 'field' }, 'Name', name), h('label', { class: 'field' }, 'What it is for', about)),
  h('h3', {}, 'Who'), allOn, who, h('button', { type: 'button', class: 'team-add', onclick: () => { rows.push({ part: 'checks', harness: agents[rows.length % agents.length] }); drawRows(); who.lastElementChild.querySelector('select').focus(); } }, 'Add a member'), honest,
  h('h3', {}, 'How they work'), ways,
  h('h3', {}, 'Where they ask you'), asks,
  h('details', { class: 'team-limits' }, h('summary', {}, 'More: repairs, limits and helpers'), more),
  h('p', { class: 'note' }, 'A team has no rights of its own. Its working member changes files only where the conversation allows it, and the others only read.'),
  h('div', { class: 'team-foot' }, h('button', { type: 'button', onclick: leave }, 'Cancel'), h('button', { type: 'submit', class: 'primary' }, old ? 'Save team' : 'Add team')));
  whole.classList.add('team-form');
  box.append(h('h2', { tabindex: '-1' }, old ? `Change ${label(old)}` : 'New team'), whole);
  drawAll();
  if (rows.length) { drawWays(); drawAsks(); drawMore(); drawRows(); } else { starts.firstChild.setAttribute('aria-pressed', 'true'); begin(STARTS[0][1]); }
}

/* ---------- the list ---------- */

const doing = (team) => list(team.members.map((m) => `${label(m.name)}${m.harness && label(m.name) !== label(m.harness) ? ` (${[label(m.harness), m.model].filter(Boolean).join(' ')})` : m.model ? ` (${m.model})` : ''}`));

function removeTeam(team) {
  dialog(`Delete ${label(team.name)}?`, form(async () => {
    await api(`/api/teams/${encodeURIComponent(team.name)}/delete`, {});
    close();
    await hooks.reload();
    leave();
  }, h('p', {}, 'Its conversations stay, and so do its members.'), h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Delete team'))));
}

// The task is put into the message box again, so the person sees project and access before it starts.
function again(team, run) {
  Object.assign(choice, { project: run.project ?? '', access: run.access ?? choice.access, copy: false, branch: null });
  const text = new RegExp(`@${team.name}(?![\\w-])`, 'i').test(run.ask) ? run.ask : `@${team.name} ${run.ask}`;
  $('text').value = text;
  typed();
  location.hash = 'new';
}

const outcome = (run) => (run.state === 'done' && run.error ? 'Done, something is left open' : WORDS[run.state] ?? run.state);

function card(team, runs) {
  const more = h('button', { type: 'button', class: 'quiet', 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'aria-label': `More for ${label(team.name)}`, onclick: () => pick(more, `More for ${label(team.name)}`, [
    { title: 'Duplicate', act: () => { editing = { ...team, name: `${team.name.slice(0, 19)}-copy`, copied: true }; redraw(); } },
    { title: 'Delete…', act: () => removeTeam(team) }]) }, 'More');
  return h('section', { class: 'team' }, h('div', { class: 'member' }, face(team.name, 'team', `big${team.problem ? ' off' : ''}`),
    h('div', {}, h('strong', {}, label(team.name)), team.about ? h('p', {}, team.about) : '', h('p', {}, `${WAYS[team.way][0]}: ${doing(team)}`), team.problem ? h('p', { class: 'error' }, team.problem) : ''),
    app.me.device ? '' : h('div', { class: 'acts' }, h('button', { type: 'button', class: 'quiet', 'aria-label': `Change ${label(team.name)}`, onclick: () => { editing = team; redraw(); } }, 'Change'), more)),
  runs?.length ? h('details', { class: 'team-runs' }, h('summary', {}, runs.length === 1 ? 'Last task' : `Last ${runs.length} tasks`), h('ul', {}, runs.map((run) => h('li', {},
    h('a', { href: `#room=${encodeURIComponent(run.room)}`, dir: 'auto' }, run.ask.split('\n')[0]), h('span', { class: `st-${run.state}` }, `${outcome(run)} · ${[run.project, ago(run.ended ?? run.started)].filter(Boolean).join(' · ')}`),
    h('button', { type: 'button', class: 'quiet', 'aria-label': `Run again: ${run.ask.slice(0, 80)}`, onclick: () => again(team, run) }, 'Run again'))))) : '');
}

addSection({ id: 'teams', title: 'Teams', order: 11, live: false, draw(box) {
  if (editing && !app.me.device) { editor(box); return; }
  const teams = app.me.teams ?? [];
  const rows = h('div', {});
  const fill = () => rows.replaceChildren(...teams.map((t) => card(t, loaded?.find((x) => x.name === t.name)?.runs)));
  box.append(h('h2', {}, 'Teams'), h('p', {}, 'Members who work together the same way each time. Write @ and the name of a team here or in a chat app. The crew can use them too.'), rows,
    app.me.device ? h('p', { class: 'note' }, 'Teams are changed on the computer that Crewroom runs on.') : h('button', { type: 'button', class: 'add', onclick: () => { editing = {}; redraw(); } }, teams.length ? 'Add a team' : 'Make the first team'));
  fill();
  api('/api/teams').then((found) => { loaded = found; if (rows.isConnected) fill(); }).catch(() => {});
} });
window.addEventListener('hashchange', () => { if (app.page !== 'teams' || app.view !== 'settings') editing = null; });
