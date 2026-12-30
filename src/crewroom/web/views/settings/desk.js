// Settings > Channel agents: helpers that answer in a channel, what waits for the core team, and what they were told.
import { h } from '../../parts/text.js';
import { addSection } from './settings.js';
import { api, app, cancel, close, dialog, form, hooks, label, ready, when } from '../../parts/ui.js';
import { engine } from '../../parts/fields.js';
import { upload } from '../panel/viewer.js';

const STATES = { queued: 'Starting', running: 'Looking it up', posted: 'Answered', chatter: 'Not a question', sorted: 'Sorted', failed: 'Not posted',
  dropped: 'Dropped', handled: 'Answered by the team', gave_up: 'Nobody decided', skipped: 'Over the limit', waiting: 'Waiting for you' };
// What each chat app is called, and what the form says about its channels, its core channel and its people.
const APPS = {
  slack: { name: 'Slack', where: 'Invite the Crewroom app to the channel to see it here: send /invite @Crewroom there.',
    core: 'A private channel. Drafts go there, with Send, Change and Drop.', ids: 'In Slack open a profile, then the three dots, then Copy member ID.' },
  teams: { name: 'Teams', option: 'Teams (preview)', where: 'Add the Crewroom app to the team or group chat, then open this form again. The steps are in docs/TEAMS.md.',
    core: 'A group chat, or a channel that only the core team can read. Drafts go there, with Send, Change and Drop.',
    ids: 'People show here after they write there and mention Crewroom. An administrator finds the object ID of anyone else in Microsoft Entra, under Users.' },
  telegram: { name: 'Telegram', option: 'A Telegram group', where: 'In BotFather send /setprivacy and choose Disable, add the bot to the group, write one message there, then open this form again.',
    core: 'A private group. Drafts go there, with Send, Change and Drop.', ids: 'People show here after they write in the core group.' },
};
let data = null, editing = null, problem = '', root = null, timer = 0, drawn = '';
const typed = new Map();      // what is half written under "Needs you", kept while the list is drawn again

async function load() {
  if (!root?.isConnected) return;
  try {
    data = await api('/api/desk');
    if (data.waiting.length !== (app.me.questions ?? 0)) hooks.reload();      // the sidebar counts them too
  } catch (error) { problem = error.message; }
  paint();
}

async function act(path, body, note) {
  try {
    const reply = await api(path, body);
    problem = reply?.note ?? '';
    note?.();
  } catch (error) { problem = error.message; }
  drawn = '';
  await load();
}

const channelName = (kind, id) => {
  if (!id) return 'no channel yet';
  const found = data.apps[kind].channels.find((c) => c.id === id);
  return found ? shownName(kind, found) : id;
};
const shownName = (kind, c) => (kind === 'slack' ? `#${c.name}` : c.kind === 'private' ? `${c.name} (private)` : c.name);
/** Somebody in Teams is a long object ID. Its beginning tells two people with the same name apart. */
const personName = (kind, id, name) => {
  if (kind !== 'teams') return name ? `${name} (${id})` : id;
  return `${name || 'Somebody'} (${id.slice(0, 8)}…${id.includes('@') ? ', another organisation' : ''})`;
};

function sources(list) {
  if (!list.length) return '';
  return h('ul', { class: 'desk-sources' }, list.map((s) => h('li', {}, h('code', {}, s.path), s.ok ? '' : h('span', { class: 'bad' }, ` ${s.problem}`),
    s.quote ? h('blockquote', {}, s.quote) : '')));
}

function waitingCard(q) {
  const agent = data.agents.find((a) => a.id === q.agent);
  const kept = typed.get(q.id) ?? {};
  const own = h('textarea', { rows: '4', 'aria-label': `Your answer to question ${q.id}`, oninput: (e) => typed.set(q.id, { ...typed.get(q.id), own: e.target.value }) });
  own.value = kept.own ?? q.draft;
  const fix = h('input', { type: 'text', 'aria-label': `What to change in question ${q.id}`, placeholder: 'What to change', oninput: (e) => typed.set(q.id, { ...typed.get(q.id), fix: e.target.value }) });
  fix.value = kept.fix ?? '';
  const decide = (word, text) => act(`/api/desk/questions/${q.id}`, { do: word, text }, () => typed.delete(q.id));
  return h('li', { class: 'desk-card desk-wait' },
    h('p', { class: 'meta' }, `${agent?.name ?? ''} · from ${q.who || 'someone'} · `, when(q.at)),
    h('p', { class: 'desk-asked' }, q.text),
    h('p', { class: 'desk-why' }, q.why),
    h('label', { class: 'field' }, q.draft ? 'Draft. Change it here to send your own words.' : 'Your answer', own),
    q.internal ? h('p', { class: 'note' }, 'Internal files were in reach while this was written. Check that nothing internal is in it.') : '',
    q.note ? h('p', { class: 'note' }, `Note: ${q.note}`) : '',
    q.sources.length ? h('details', {}, h('summary', {}, 'What it rests on'), sources(q.sources)) : '',
    h('div', { class: 'desk-row' },
      h('button', { type: 'button', class: 'primary', onclick: () => (own.value.trim() === q.draft.trim() && q.draft ? decide('send') : decide('say', own.value)) }, 'Post it'),
      h('button', { type: 'button', onclick: () => decide('drop') }, 'Drop')),
    h('div', { class: 'desk-row' }, fix, h('button', { type: 'button', onclick: () => decide('fix', fix.value) }, 'Write it again')));
}

function agentCard(a) {
  const state = a.on ? ['On', 'good'] : a.problems.length ? ['Needs setup', 'wait'] : ['Off', 'off'];
  const question = h('input', { type: 'text', 'aria-label': `Try a question on ${a.name}`, placeholder: 'Try a question', title: 'Nothing is posted in the channel' });
  const tried = data.trials.find((t) => t.agent === a.id);
  question.value = typed.get(`try ${a.id}`) ?? '';
  question.addEventListener('input', () => typed.set(`try ${a.id}`, question.value));
  return h('li', { class: 'desk-card' },
    h('header', {}, h('h4', {}, a.name), h('span', { class: `desk-state ${state[1]}` }, state[0]),
      h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': String(a.on), 'aria-label': `${a.name} on`, onclick: () => act(`/api/desk/agents/${a.id}/on`, { on: !a.on }) })),
    h('p', {}, `${APPS[a.app].name}${a.channel ? ' ' : ', '}${channelName(a.app, a.channel)}. `,
      a.task === 'sort' ? 'Sorts questions for the core team.' : a.review === 'sure' ? 'Answers alone when it is sure.' : 'Always asks first.',
      ` Core team: ${a.core ? channelName(a.app, a.core) : 'this page'}.`),
    a.problems.length ? h('ul', { class: 'desk-problems' }, a.problems.map((p) => h('li', {}, p))) : '',
    h('form', { class: 'desk-row', onsubmit: (e) => { e.preventDefault(); act(`/api/desk/agents/${a.id}/try`, { question: question.value }); } },
      question, h('button', { type: 'submit' }, 'Try it')),
    tried ? h('div', { class: 'desk-tried', role: 'status' }, ['queued', 'running'].includes(tried.state) ? h('p', {}, 'Looking it up…') : [
      h('p', {}, h('strong', {}, 'It would: '), tried.would ?? ''), tried.draft ? h('p', { class: 'desk-asked' }, tried.draft) : '',
      tried.why ? h('p', { class: 'desk-why' }, tried.why) : '', sources(tried.sources)]) : '',
    h('div', { class: 'desk-row' },
      h('button', { type: 'button', onclick: () => edit(a) }, 'Change'),
      h('button', { type: 'button', class: 'quiet bad', onclick: () => remove(a) }, 'Delete')));
}

function remove(a) {
  dialog(`Delete ${a.name}?`, form(async () => { await api(`/api/desk/agents/${a.id}/delete`, {}); close(); drawn = ''; await load(); },
    h('p', {}, 'Its questions and everything it remembers are deleted. What it posted stays in the channel.'),
    h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Delete'))));
}

function answerRow(one) {
  const agent = data.agents.find((a) => a.id === one.agent);
  const change = () => {
    const text = h('textarea', { rows: '6', name: 'text', 'aria-label': 'The answer', required: true });
    text.value = one.text;
    dialog('Change the answer', form(async () => { await api(`/api/desk/answers/${one.id}`, { text: text.value }); close(); drawn = ''; await load(); },
      h('p', {}, one.question), text, h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Save'))));
  };
  return h('li', { class: 'desk-card' },
    h('p', { class: 'meta' }, `${agent?.name ?? ''} · from ${one.by_who} · `, when(one.at)),
    h('p', { class: 'desk-asked' }, one.question), h('p', {}, one.text),
    h('div', { class: 'desk-row' }, h('button', { type: 'button', onclick: change }, 'Change'),
      h('button', { type: 'button', class: 'quiet bad', onclick: () => act(`/api/desk/answers/${one.id}`, { delete: true }) }, 'Forget')));
}

/* ---------- the form of one channel agent ---------- */

const field = (text, control, hint) => h('label', { class: 'field' }, text, control, hint ? h('small', {}, hint) : '');
const select = (name, options, value) => {
  const box = h('select', { name }, options.map(([v, t, off]) => h('option', { value: v, disabled: !!off }, t)));
  box.value = value;
  return box;
};
const check = (name, text, on) => {
  const box = h('input', { type: 'checkbox', name });
  box.checked = on;
  return [h('label', { class: 'desk-check' }, box, h('span', {}, text)), box];
};

function edit(agent) {
  editing = agent ?? { name: '', app: 'slack', channel: '', trigger: 'every', task: 'answer', member: '', harness: '', model: null, effort: null, account: null,
    sources: [], core: '', deciders: [], review: 'always', per_person: 5, per_day: 40, remind_hours: 4, give_up_hours: 24, keep_days: 180, tell_waiting: false };
  problem = '';
  drawn = '';
  paint();
  root.querySelector('input')?.focus();
}

function editor() {
  const a = editing;
  const chosen = a.sources.map((s) => ({ ...s }));
  const name = h('input', { type: 'text', name: 'name', required: true, maxlength: '40', autocomplete: 'off' });
  name.value = a.name;
  const kind = select('app', Object.entries(APPS).map(([id, one]) => [id, one.option ?? one.name]), a.app);
  const trigger = select('trigger', [['every', 'Every new message'], ['mention', 'Only when it is mentioned']], a.trigger);
  const task = select('task', [['answer', 'Answer the question'], ['sort', 'Only say what kind of problem it is and who should look']], a.task);

  // channels and people depend on the app
  const places = h('div', { class: 'desk-group' }), people = h('div', { class: 'desk-group' }), corePlace = h('div', { class: 'desk-group' });
  const heard = h('p', { class: 'note desk-heard', id: 'desk-heard', role: 'status' }), coreHeard = h('p', { class: 'note desk-heard', id: 'desk-core-heard', role: 'status' });
  trigger.setAttribute('aria-describedby', 'desk-heard');
  let channel, core, ids = [], extra;
  const about = () => {
    const found = data.apps[kind.value];
    const saved = kind.value === a.app ? a : { channel: '', core: '' };      // another app has other channels
    const options = (value, none) => [['', none], ...found.channels.map((c) => [c.id, shownName(kind.value, c)]),
      ...(value && !found.channels.some((c) => c.id === value) ? [[value, value]] : [])];
    channel = select('channel', options(saved.channel, 'Choose a channel'), saved.channel);
    core = select('core', options(saved.core, 'No channel: I decide on this page'), saved.core);
    core.addEventListener('change', () => { who(); hear(); });
    channel.addEventListener('change', hear);
    core.setAttribute('aria-describedby', 'desk-core-heard');
    places.replaceChildren(
      found.configured ? '' : h('p', { class: 'note' }, 'First connect this app under Chat apps.'),
      field('Channel it answers in', channel, APPS[kind.value].where),
      found.problem ? h('p', { class: 'error' }, found.problem) : '');
    corePlace.replaceChildren(field('Their channel', core, APPS[kind.value].core), coreHeard);
    who();
    hear();
  };
  // Teams gives a bot every message only with a permission, and Microsoft's own pages disagree about private channels
  const hear = () => {
    const at = (box) => (kind.value === 'teams' ? data.apps.teams.channels.find((c) => c.id === box.value) : null);
    const closed = 'Microsoft says that a bot cannot post in a private channel. Choose a group chat, a shared channel, or a channel of a small team.';
    const asks = at(channel), team = at(core);
    heard.textContent = !asks ? '' : asks.kind === 'private' ? closed : asks.every ? 'Every message that a person writes there arrives here.'
      : trigger.value === 'every' ? 'So far only messages that mention Crewroom arrive from there. For every message the app needs a permission of that team or chat: see “Every message” in docs/TEAMS.md. Until then, what is written while this computer sleeps is lost.'
        : 'What is written while this computer sleeps is lost, unless the app may read every message there: see “Every message” in docs/TEAMS.md.';
    coreHeard.textContent = !team ? '' : team.kind === 'private' ? closed : team.every ? '' : 'Replies there have to mention Crewroom. The buttons work without that.';
    heard.hidden = !heard.textContent;
    coreHeard.hidden = !coreHeard.textContent;
  };
  const who = () => {
    const found = data.apps[kind.value];
    const seen = found.channels.find((c) => c.id === core.value)?.people ?? {};
    const deciders = kind.value === a.app ? a.deciders : [];
    const all = [...new Set([...(found.me ? [found.me] : []), ...Object.keys(seen)])];
    ids = all.map((id) => [id, ...check('decider', personName(kind.value, id, id === found.me ? 'You' : seen[id]), deciders.includes(id) || (!deciders.length && id === found.me))]);
    extra = h('input', { type: 'text', name: 'deciders', autocomplete: 'off', spellcheck: 'false' });
    extra.value = deciders.filter((d) => !all.includes(d)).join(', ');
    people.hidden = !core.value;
    people.replaceChildren(h('p', { class: 'desk-legend' }, 'Who may decide'), ...ids.map(([, row]) => row),
      field(kind.value === 'teams' ? 'More object IDs, separated by commas' : 'More member IDs, separated by commas', extra, APPS[kind.value].ids));
  };
  kind.addEventListener('change', about);
  trigger.addEventListener('change', hear);
  about();

  // who answers
  const fine = data.coding.filter((c) => !c.why).map((c) => c.name);
  const member = select('member', [['', 'Choose a coding agent and model'], ...data.members.map((m) => [m.name, `${m.name} (${label(m.harness)})`])], a.member);
  const picked = engine({ harness: a.harness || fine.find((n) => ready().includes(n)) || fine[0], model: a.model, effort: a.effort }, { onAgent: () => logins() });
  for (const option of picked.harness.options) if (!fine.includes(option.value)) option.disabled = true;
  const account = h('select', { name: 'account' });
  const why = h('p', { class: 'note' });
  const [confirmRow, confirm] = check('confirm', '', false);
  const own = h('div', { class: 'desk-group' }, picked.all);
  const agentName = () => (member.value ? data.members.find((m) => m.name === member.value)?.harness : picked.harness.value);
  const loginWords = () => {
    const used = member.value ? data.members.find((m) => m.name === member.value)?.account ?? '' : account.value;
    const found = (data.logins[agentName()] ?? []).find((l) => l.account === used);
    const set = found?.confirm && !found.ok;
    why.textContent = found?.why ?? '';
    why.hidden = !why.textContent;
    confirmRow.hidden = !found?.confirm;
    confirm.checked = !!found?.ok && !!found.confirm;
    confirmRow.querySelector('span').textContent = set || found?.confirm ? `My organisation${found.org ? ` (${found.org})` : ''} allows this login to answer other people.` : '';
  };
  const logins = () => {
    own.hidden = !!member.value;
    const list = data.logins[agentName()] ?? [];
    account.replaceChildren(...list.map((l) => h('option', { value: l.account }, l.name)));
    const wanted = a.account ?? '';
    account.value = list.some((l) => l.account === wanted) ? wanted : (list.find((l) => l.ok)?.account ?? list[0]?.account ?? '');
    account.parentElement?.toggleAttribute('hidden', !!member.value);
    loginWords();
  };
  member.addEventListener('change', logins);
  account.addEventListener('change', loginWords);
  const blocked = data.coding.filter((c) => c.why);

  // sources
  const list = h('ul', { class: 'desk-list' });
  const drawSources = () => {
    list.replaceChildren(...chosen.map((s, i) => {
      const [row, box] = check('public', 'May be quoted in public', s.public);
      box.addEventListener('change', () => { s.public = box.checked; });
      let control;
      if ('project' in s) {
        const project = select('project', data.projects.map((p) => [p, p]), s.project);
        project.addEventListener('change', () => { s.project = project.value; });
        const sub = h('input', { type: 'text', placeholder: 'Folder inside it, or empty for all', 'aria-label': `Folder inside project ${i + 1}` });
        sub.value = s.sub ?? '';
        sub.addEventListener('input', () => { s.sub = sub.value; });
        project.setAttribute('aria-label', `Project of source ${i + 1}`);
        control = [project, sub];
      } else if (s.upload) {
        control = h('code', {}, s.name);
      } else {
        const path = h('input', { type: 'text', placeholder: '/whole/path/to/file.md', 'aria-label': `File ${i + 1}` });
        path.value = s.path ?? '';
        path.addEventListener('input', () => { s.path = path.value; });
        control = path;
      }
      return h('li', { class: 'desk-source' }, h('div', { class: 'desk-row' }, control,
        h('button', { type: 'button', class: 'quiet', 'aria-label': `Remove source ${i + 1}`, onclick: () => { chosen.splice(i, 1); drawSources(); } }, 'Remove')), row);
    }));
  };
  drawSources();
  const error = h('p', { class: 'error', role: 'alert' });
  const file = h('input', { type: 'file', hidden: true, onchange: async (e) => {
    for (const one of e.target.files) {
      try { const found = await upload(one); chosen.push({ upload: found.id, name: found.name, public: false }); } catch (problemNow) { error.textContent = problemNow.message; }
    }
    e.target.value = '';
    drawSources();
  } });
  const add = (s) => { chosen.push(s); drawSources(); };

  const review = select('review', [['always', 'Always ask the core team first'], ['sure', 'Answer alone when it is sure']], a.review);
  const [tellRow, tell] = check('tell_waiting', 'While a question waits, say in the channel that someone will look', a.tell_waiting);
  const numbers = [['per_person', 'Questions per person per day'], ['per_day', 'Questions per day'], ['remind_hours', 'Remind after hours (0 is never)'],
    ['give_up_hours', 'Give up after hours'], ['keep_days', 'Keep answers for days']].map(([key, text]) => {
    const input = h('input', { type: 'number', name: key, min: key === 'remind_hours' ? '0' : '1', required: true, inputmode: 'numeric' });
    input.value = a[key];
    return [key, input, field(text, input)];
  });

  const save = async (e) => {
    e.preventDefault();
    error.textContent = '';
    const body = {
      name: name.value, app: kind.value, channel: channel.value, core: core.value, trigger: trigger.value, task: task.value, review: review.value, tell_waiting: tell.checked,
      member: member.value, account: account.value || null, confirm: confirm.checked,
      ...(member.value ? {} : { harness: picked.harness.value, model: picked.model.value || null, effort: picked.effort.value || null }),
      sources: chosen.map(({ name: _, ...s }) => s),
      deciders: core.value ? [...ids.filter(([, , box]) => box.checked).map(([id]) => id), ...extra.value.split(',')] : [],
      ...Object.fromEntries(numbers.map(([key, input]) => [key, Number(input.value)])),
    };
    try {
      await api(a.id ? `/api/desk/agents/${a.id}` : '/api/desk/agents', body);
      editing = null;
      drawn = '';
      await load();
    } catch (problemNow) { error.textContent = problemNow.message; error.scrollIntoView({ block: 'nearest' }); }
  };

  const form_ = h('form', { class: 'desk-form', onsubmit: save },
    h('h3', {}, a.id ? `Change ${a.name}` : 'New channel agent'),
    field('Name it signs with', name), field('App', kind), places, field('What starts it', trigger), heard, field('Its task', task),
    h('h4', {}, 'Who answers'), data.members.length ? field('A member of your crew', member) : '', own, field('Login', account), why, confirmRow,
    blocked.length ? h('p', { class: 'note' }, `Not offered: ${blocked.map((c) => `${label(c.name)}. ${c.why}`).join(' ')}`) : '',
    h('h4', {}, 'What it may read'),
    h('p', { class: 'note' }, 'It reads a copy of these and nothing else. Internal sources are used for drafts that the core team checks, and are never quoted.'),
    list,
    h('div', { class: 'desk-row' },
      h('button', { type: 'button', disabled: !data.projects.length, onclick: () => add({ project: data.projects[0], sub: '', public: false }) }, 'Add a project folder'),
      h('button', { type: 'button', onclick: () => add({ path: '', public: false }) }, 'Add a file by its path'),
      h('button', { type: 'button', onclick: () => file.click() }, 'Upload a file'), file),
    h('h4', {}, 'The core team'), corePlace, people,
    field('Before an answer is posted', review), tellRow,
    h('details', {}, h('summary', {}, 'Limits and times'), h('div', { class: 'desk-numbers' }, numbers.map((n) => n[2]))),
    error,
    h('div', { class: 'desk-row desk-foot' },
      h('button', { type: 'button', onclick: () => { editing = null; drawn = ''; paint(); } }, 'Cancel'),
      h('button', { type: 'submit', class: 'primary' }, 'Save')));
  logins();
  return form_;
}

function paint() {
  if (!root?.isConnected) return;
  if (editing) {
    if (drawn !== 'editor' && data) { drawn = 'editor'; root.replaceChildren(editor()); }
    return;
  }
  const now = JSON.stringify([data, problem]);
  if (now === drawn) return;
  drawn = now;
  const held = root.contains(document.activeElement) ? document.activeElement : null;
  const spot = held?.getAttribute('aria-label'), caret = held?.selectionStart;
  const open = [...root.querySelectorAll('details')].map((d) => d.open);
  const parts = [problem ? h('p', { class: 'error', role: 'alert' }, problem) : ''];
  if (!data) parts.push(problem ? '' : h('p', { class: 'note' }, 'Loading…'));
  else {
    if (data.waiting.length) parts.push(h('h3', {}, 'Needs you'), h('ul', { class: 'desk-list' }, data.waiting.map(waitingCard)));
    parts.push(data.agents.length ? h('ul', { class: 'desk-list' }, data.agents.map(agentCard)) : h('p', { class: 'note' }, 'No channel agent yet.'),
      h('button', { type: 'button', class: 'add', onclick: () => edit(null) }, 'New channel agent'));
    if (data.answers.length) parts.push(h('h3', {}, 'What the core team told it'), h('ul', { class: 'desk-list' }, data.answers.map(answerRow)));
    if (data.recent.length) {
      parts.push(h('h3', {}, 'Recent questions'), h('ul', { class: 'desk-recent' }, data.recent.map((q) => h('li', {},
        h('span', { class: 'desk-asked' }, q.text), h('span', { class: 'meta' }, `${STATES[q.state] ?? q.state}${q.why && ['failed', 'skipped', 'sorted'].includes(q.state) ? `. ${q.why}` : ''} · `, when(q.at))))));
    }
  }
  root.replaceChildren(...parts.filter(Boolean));
  root.querySelectorAll('details').forEach((d, i) => { d.open = !!open[i]; });
  const back = spot && root.querySelector(`[aria-label="${CSS.escape(spot)}"]`);
  back?.focus();
  if (caret != null) back?.setSelectionRange(caret, caret);
}

addSection({ id: 'agents', title: 'Channel agents', order: 26, live: false, draw(box) {
  box.append(h('h2', {}, 'Channel agents'), h('p', {}, 'A channel agent answers questions in a channel from the sources you name. When it is not sure, it asks your core team, and it remembers what they say. It answers while this computer is on.'));
  if (app.me.device) { box.append(h('p', { class: 'note' }, 'Channel agents can only be set up on the computer that Crewroom runs on.')); return; }
  root = h('div', { class: 'desk' });
  drawn = '';
  editing = null;
  box.append(root);
  queueMicrotask(load);
  clearInterval(timer);
  // a run that ends, a question that arrives; what is half written is kept in `typed`
  timer = setInterval(() => { if (!root.isConnected) clearInterval(timer); else if (!editing) load(); }, 3000);
} });
