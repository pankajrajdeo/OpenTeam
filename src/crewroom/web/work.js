// The work of the crew as it happens: steps, the answer while it is written, approvals, and one member's work in the side panel.
import { h, markdown, update as refill } from './text.js';
import { api, app, compact, copy, face, hooks, icon, label, lasted, visible, when } from './ui.js';
import { active, homeOf, seatOf, stepsOf } from './talk.js';
import { fileCards, fileContext, openFile } from './viewer.js';

const still = matchMedia('(prefers-reduced-motion: reduce)');
const open = new Set();             // steps that are open, also after they were drawn again
const details = new Map();          // `id/state` of a step: its details

/* ---------- a change of a file ---------- */

export function diffView(patch) {
  let [old, now] = [0, 0];
  const rows = [];
  for (const line of String(patch).split('\n')) {
    const at = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (at) { [old, now] = [+at[1], +at[2]]; if (rows.length) rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, '⋯'))); continue; }
    if (/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|old mode|new mode|\\ No newline)/.test(line)) continue;
    if (line.startsWith('=== ')) { rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, line.slice(4)))); continue; }
    if (!line && rows.length === 0) continue;
    const kind = line[0] === '+' ? 'add' : line[0] === '-' ? 'cut' : '';
    rows.push(h('tr', { class: kind }, h('td', { class: 'n' }, kind === 'add' ? '' : old || ''), h('td', { class: 'n' }, kind === 'cut' ? '' : now || ''),
      h('td', { class: 'c' }, h('span', { class: 'sr' }, { add: 'Added: ', cut: 'Removed: ' }[kind] ?? ''), visible(line.slice(1)) || ' ')));
    if (kind !== 'add' && old) old++;
    if (kind !== 'cut' && now) now++;
  }
  if (rows.at(-1)?.className === '' && !rows.at(-1).textContent.trim()) rows.pop();
  return h('div', { class: 'diff', tabindex: '0', role: 'region', 'aria-label': 'Change' }, h('table', {}, h('tbody', {}, rows)));
}

export const plusMinus = (x) => (x.added || x.removed ? h('span', { class: 'counts' }, x.added ? h('span', { class: 'plus' }, `+${x.added}`) : '', x.removed ? h('span', { class: 'minus' }, `−${x.removed}`) : '') : '');

/* ---------- steps ---------- */

const VERBS = { command: '', read: 'Read', edit: 'Changed', search: 'Searched', web: '', tool: 'Used', plan: '', think: '', agent: '', image: 'Looked at', say: '' };
const NOW = { read: 'Reads', edit: 'Changes', search: 'Searches', tool: 'Uses', image: 'Looks at' };
const ENDED = { failed: 'failed', denied: 'not allowed', stopped: 'stopped' };

function planView(items) {
  return h('ul', { class: 'plan' }, items.map((i) => h('li', { class: i.state }, h('i', { 'aria-hidden': 'true' }, i.state === 'done' ? icon('done') : ''), h('span', {}, i.text, i.state === 'open' ? '' : h('span', { class: 'sr' }, i.state === 'done' ? ' (done)' : ' (now)')))));
}

function inside(detail, step) {
  const block = (name, text) => h('figure', { class: 'code' }, h('figcaption', {}, h('span', {}, name), copy(text)), h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(text))));
  return [
    detail.command && detail.command !== step.title ? block('Command', detail.command) : '',
    detail.diff ? diffView(detail.diff) : '',
    detail.items ? planView(detail.items) : '',
    detail.text ? h('div', { class: 'prose' }, markdown(detail.text)) : '',
    detail.input ? block('Given', detail.input) : '',
    detail.output ? block(detail.exit ? `Output, ended with ${detail.exit}` : 'Output', detail.output) : '',
    /^https?:/.test(detail.url ?? '') ? h('p', {}, h('a', { href: detail.url, target: '_blank', rel: 'noopener noreferrer' }, detail.url)) : '',
  ].filter(Boolean);
}

export function stepRow(step, room) {
  const running = step.state === 'running';
  const verb = (running && NOW[step.kind]) || VERBS[step.kind];
  const code = ['command', 'read', 'edit', 'search'].includes(step.kind);
  const line = [icon(step.kind), h('span', { class: 'does' }, verb ? `${verb} ` : '', h('span', { class: code ? 'mono' : null, dir: 'auto' }, visible(step.title))),
    plusMinus(step), ENDED[step.state] ? h('span', { class: 'end' }, ENDED[step.state]) : ''];
  const kids = step.kind === 'plan' && step.items ? planView(step.items) : step.file ? fileCards([step.file], { room: room.room.id }) : '';
  const cls = `step ${step.kind} ${step.state}`;
  if (!step.more) return h('li', { class: cls }, h('div', { class: 'line-of' }, line), kids);
  const box = h('div', { class: 'inside' });
  const fill = async () => {
    const key = `${step.id}/${step.state}`;
    if (!details.has(key)) {
      if (!box.children.length) box.replaceChildren(h('p', { class: 'note' }, 'Loading…'));
      try { details.set(key, (await api(`/api/steps/${step.id}`)).detail); } catch (error) { box.replaceChildren(h('p', { class: 'error' }, error.message)); return; }
    }
    const kids = inside(details.get(key), step);
    box.replaceChildren(...(kids.length ? kids : [h('p', { class: 'note' }, 'Nothing more was reported.')]));
  };
  const more = h('details', open.has(step.id) ? { open: true } : {}, h('summary', {}, line), box);
  more.addEventListener('toggle', () => { if (more.open) { open.add(step.id); fill(); } else open.delete(step.id); });
  if (open.has(step.id)) fill();
  return h('li', { class: cls }, more, kids);
}

/* ---------- sub-agents: threads inside a turn ---------- */

const kidsOf = (step, all) => all.filter((s) => s.parent === step.key);
const inAll = (step, all) => kidsOf(step, all).reduce((n, s) => n + 1 + (s.kind === 'agent' ? inAll(s, all) : 0), 0);
const newest = (step, all) => kidsOf(step, all).findLast((s) => s.kind !== 'think' && s.kind !== 'agent');
const said = (step) => [step.model, step.effort && `${step.effort} effort`].filter(Boolean).join(', ');

// One line for a sub-agent, with those that it started itself below it. The line opens its thread at the side.
function agentRow(step, room, all, depth = 1) {
  const kids = kidsOf(step, all);
  const inner = kids.filter((s) => s.kind === 'agent');
  const running = step.state === 'running';
  const now = running && newest(step, all);
  const count = kids.length;
  return h('li', { class: `step agent ${step.state}` },
    h('button', { type: 'button', class: 'line-of', onclick: () => threadPanel(room.room.id, step.turn, step.key) }, icon('agent'),
      h('span', { class: 'does' }, step.title, h('span', { class: 'note' }, [said(step), count && `${count} ${count === 1 ? 'step' : 'steps'}`].filter(Boolean).map((x) => ` · ${x}`).join(''))),
      ENDED[step.state] ? h('span', { class: 'end' }, ENDED[step.state]) : running ? h('time', { 'data-since': step.started }, lasted(step.started)) : '', icon('chevron')),
    now ? h('p', { class: 'now' }, `${(now.state === 'running' && NOW[now.kind]) || VERBS[now.kind] || ''} ${visible(now.title)}`.trim()) : '',
    inner.length ? depth < 3 ? h('ol', { class: 'steps' }, inner.map((s) => agentRow(s, room, all, depth + 1))) : h('p', { class: 'now' }, `${inner.length} more inside`) : '');
}

const agentSign = (step, all) => `${step.id}/${step.state}/${step.title}/${step.model}/${kidsOf(step, all).map((s) => (s.kind === 'agent' ? agentSign(s, all) : `${s.id}${s.state[0]}`)).join()}`;

// The rows of a list of steps. A row is made again only when its step changed, so that what is open and selected stays.
export function stepList(list, steps, room) {
  const old = new Map([...list.children].map((el) => [el.dataset.step, el]));
  const all = steps.length ? stepsOf(room, steps[0].turn) : [];
  const rows = steps.map((s) => {
    const sign = s.kind === 'agent' ? agentSign(s, all) : `${s.id}/${s.state}/${s.title}/${s.more}/${s.items?.map((i) => i.state).join('')}`;
    if (old.has(sign)) return old.get(sign);
    const el = s.kind === 'agent' ? agentRow(s, room, all) : stepRow(s, room);
    el.dataset.step = sign;
    return el;
  });
  if (rows.length !== list.children.length || rows.some((el, i) => list.children[i] !== el)) list.replaceChildren(...rows);
  return list;
}

// The steps of the member itself, without those inside its sub-agents.
export const own = (steps) => { const keys = new Set(steps.map((s) => s.key)); return steps.filter((s) => !s.parent || !keys.has(s.parent)); };

// The thread of one sub-agent: its task, what it does now, and what it reported.
export function threadPanel(roomId, turnId, key) {
  const find = () => { const room = homeOf(roomId); const all = room ? stepsOf(room, turnId) : []; return { room, all, step: all.find((s) => s.key === key) }; };
  const draw = (box) => {
    const { room, all, step } = find();
    if (!step) return box.replaceChildren(h('p', { class: 'note' }, 'This sub-agent is not here any more.'));
    if (!box.built) {
      box.built = { path: h('nav', { class: 'path-of', 'aria-label': 'Where this sub-agent belongs' }), about: h('p', { class: 'note' }), task: h('div', {}), list: h('ol', { class: 'steps' }), answer: h('div', { class: 'prose' }) };
      box.replaceChildren(...Object.values(box.built));
    }
    const { path, about, task, list, answer } = box.built;
    if (!path.childElementCount) {
      const line = [];
      for (let s = step; s; s = all.find((x) => x.key === s.parent)) line.unshift(s);
      path.replaceChildren(h('button', { type: 'button', class: 'unfold', onclick: () => memberPanel(roomId, step.seat) }, label(step.seat)),
        ...line.flatMap((s) => [icon('chevron'), s === step ? h('span', {}, s.title) : h('button', { type: 'button', class: 'unfold', onclick: () => threadPanel(roomId, turnId, s.key) }, s.title)]));
    }
    const running = step.state === 'running';
    about.replaceChildren([running ? 'Works now' : ENDED[step.state] ?? 'Done', said(step), step.tokens && `${compact.format(step.tokens)} tokens`].filter(Boolean).join(' · '), running ? h('span', {}, ' · ', h('time', { 'data-since': step.started }, lasted(step.started))) : step.ended ? ` · ${lasted(step.started, step.ended)}` : '');
    stepList(list, kidsOf(step, all), room);
    if (box.at !== `${step.state}${step.more}`) {
      box.at = `${step.state}${step.more}`;
      api(`/api/steps/${step.id}`).then(({ detail }) => {
        task.replaceChildren(detail.task ? h('details', { class: 'task', ...(task.querySelector('details[open]') || !task.childElementCount ? { open: true } : {}) }, h('summary', {}, 'Its task'), h('div', { class: 'prose' }, markdown(detail.task))) : '');
        answer.replaceChildren(...(detail.report ? [h('h3', {}, 'What it reported'), ...markdown(detail.report)] : []));
      }).catch(() => {});
    }
  };
  const { step } = find();
  hooks.showPanel({ id: `thread:${turnId}:${key}`, title: step?.title ?? 'Sub-agent', wide: true, draw, update: draw });
}

const WORTH = (s) => s.kind !== 'think';

export function summary(steps, turn) {
  const files = new Set(steps.filter((s) => s.kind === 'edit' && s.state === 'done').map((s) => s.title));
  const refused = steps.filter((s) => s.state === 'denied').length;
  const failed = steps.filter((s) => s.state === 'failed').length;
  const spent = turn?.started && turn.ended - turn.started >= 1 ? lasted(turn.started, turn.ended) : '';
  const count = steps.filter(WORTH).length;
  const helpers = steps.filter((s) => s.kind === 'agent').length;
  return [`${count || steps.length} ${(count || steps.length) === 1 ? 'step' : 'steps'}`, helpers && `${helpers} ${helpers === 1 ? 'sub-agent' : 'sub-agents'}`, files.size && `${files.size} ${files.size === 1 ? 'file' : 'files'} changed`, failed && `${failed} ${failed === 1 ? 'step' : 'steps'} failed`, refused && `${refused} not allowed`, spent].filter(Boolean).join(' · ');
}

const MOST_WRONG = 3;

// What a finished turn did, folded into one line. What failed or was not allowed stays in sight below it.
export function doneSteps(room, turn, who = '') {
  const steps = stepsOf(room, turn.id);
  if (!steps.length) return '';
  const list = h('ol', { class: 'steps' });
  const box = h('details', { class: 'did' }, h('summary', {}, who ? `${who}: ` : '', summary(steps, turn)), list);
  box.addEventListener('toggle', () => { if (box.open) stepList(list, own(steps), room); });
  const wrong = steps.filter((s) => s.state === 'failed' || s.state === 'denied');
  const below = wrong.length ? stepList(h('ol', { class: 'steps wrong' }), wrong.slice(0, MOST_WRONG), room) : '';
  const more = wrong.length > MOST_WRONG ? h('p', { class: 'more' }, `and ${wrong.length - MOST_WRONG} more`) : '';
  return h('div', { class: 'worked' }, box, below, more);
}

/* ---------- an answer while it is written ---------- */

// Text comes in uneven pieces. It is let out a few words at a time, and each new phrase fades in.
export class Writing {
  constructor(box, context) { Object.assign(this, { box, context, text: '', shown: 0, phrases: [], timer: 0 }); }

  set(text) {
    if (text === this.text) return;
    if (!text.startsWith(this.text.slice(0, this.shown))) { this.shown = 0; this.phrases = []; }
    this.text = text;
    this.box.hidden = !text;
    if (still.matches || !this.box.isConnected && this.shown) { this.shown = text.length; this.draw(); return; }
    if (!this.timer) this.timer = setInterval(() => this.step(), 90);
  }

  step() {
    const left = this.text.length - this.shown;
    if (left > 0) {
      let to = this.shown + Math.max(14, Math.ceil(left / 7));
      while (to < this.text.length && !/\s/.test(this.text[to])) to++;
      this.phrases.push({ from: this.shown, at: performance.now() });
      this.shown = Math.min(to, this.text.length);
      this.draw();
    } else if (!this.phrases.length) { clearInterval(this.timer); this.timer = 0; }
    this.phrases = this.phrases.filter((p) => performance.now() - p.at < 700);
  }

  // Blocks that did not change stay as they are. In the others, what lies behind the first phrase that still fades is
  // wrapped; the letters are counted from the end of the text.
  draw() {
    const now = performance.now();
    refill(this.box, this.text.slice(0, this.shown), { ...this.context, live: true });
    const first = this.phrases[0];
    if (!first || still.matches) return;
    let end = this.shown;
    for (const block of [...this.box.children].reverse()) {
      if (end <= first.from) break;
      const long = block.textContent.length;
      if (!block.faded && !block.matches('figure, .table, .math')) {
        block.classList.remove('fresh');
        block.faded = true;
        this.fade(block, end, first.from, now);
      }
      end -= long + 1;
    }
  }

  fade(block, last, least, now) {
    const walk = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walk.nextNode()) nodes.push(walk.currentNode);
    let end = last;
    for (const node of nodes.reverse()) {
      const from = end - node.length;
      if (end <= least) break;
      for (const p of this.phrases.filter((x) => x.from < end).reverse()) {
        const at = Math.max(0, p.from - from);
        if (at >= node.length) continue;
        const part = at ? node.splitText(at) : node;
        const span = h('span', { class: 'fresh' });
        span.style.animationDelay = `${Math.round(p.at - now)}ms`;
        part.replaceWith(span);
        span.append(part);
        if (!at) break;
      }
      end = from;
    }
  }
}

// An answer that came in one piece appears block by block.
export function reveal(box) {
  if (still.matches) return;
  [...box.children].slice(0, 14).forEach((el, i) => { el.classList.add('fresh'); el.style.animationDelay = `${i * 70}ms`; });
}

/* ---------- a turn at work, at the end of the conversation ---------- */

export function liveTurn(room, turn) {
  const seat = seatOf(room, turn.seat);
  const plan = h('div', { class: 'live-plan' });
  const earlier = h('button', { type: 'button', class: 'unfold', hidden: true, onclick: () => memberPanel(room.room.id, turn.seat) });
  const list = h('ol', { class: 'steps' });
  const text = h('div', { class: 'prose', hidden: true });
  const writing = new Writing(text, fileContext(room.room.id, [], { root: room.room.cwd }));
  const word = h('span', {}, '');
  const el = h('li', { class: 'msg live' },
    h('header', {}, h('button', { type: 'button', class: 'who', title: `See the work of ${label(turn.seat)}`, onclick: () => memberPanel(room.room.id, turn.seat) }, face(turn.seat, seat?.harness ?? 'crew', 'busy'), h('strong', {}, label(turn.seat))),
      word, h('time', { 'data-since': turn.started ?? Date.now() / 1000 }, lasted(turn.started ?? Date.now() / 1000))),
    h('div', { class: 'body' }, plan, earlier, list, text));
  const update = () => {
    const home = homeOf(room.room.id) ?? room;
    const steps = own(stepsOf(home, turn.id));
    const now = steps.findLast((s) => s.kind === 'plan' && s.items);
    const rest = steps.filter((s) => s !== now && !(s.kind === 'think' && s.state === 'done' && s !== steps.at(-1)));
    if (now) stepList(plan.firstElementChild ?? plan.appendChild(h('ol', { class: 'steps' })), [now], home);
    stepList(list, rest.slice(-5), home);
    earlier.hidden = rest.length <= 5;
    earlier.textContent = `${rest.length - 5} earlier ${rest.length === 6 ? 'step' : 'steps'}`;
    writing.set(home.live?.[turn.id]?.text ?? '');
    word.textContent = (home.approvals ?? []).some((a) => a.turn === turn.id && a.state === 'pending') ? 'waits for you' : writing.text ? 'writes' : steps.length ? 'works' : 'thinks';
  };
  update();
  return { el, update };
}

/* ---------- approvals ---------- */

const WANTS = { command: 'wants to run a command', edit: 'wants to change', read: 'wants to read', web: 'wants to open a web page', tool: 'wants to use a tool' };

export function approvalCard(a, count) {
  const { detail } = a;
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const why = h('input', { type: 'text', maxlength: 500, autocomplete: 'off', 'aria-label': `What to tell ${label(a.seat)}`, placeholder: `Tell ${label(a.seat)} why not (optional)` });
  const field = detail.command && a.scopes.includes('edit') ? h('textarea', { rows: Math.min(8, detail.command.split('\n').length + 1), spellcheck: 'false', 'aria-label': 'Command', hidden: true }) : null;
  if (field) field.value = detail.command;
  const shown = detail.command ? h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(detail.command))) : '';
  const buttons = [];
  const decide = (allow, scope) => async () => {
    buttons.forEach((b) => { b.disabled = true; });
    error.hidden = true;
    try {
      await api(`/api/approvals/${a.id}`, { allow, scope, note: why.value.trim() || undefined, edited: allow && field && !field.hidden ? field.value : undefined });
      const room = homeOf(a.room);
      if (room) room.approvals = room.approvals.map((x) => (x.id === a.id ? { ...x, state: allow ? 'allowed' : 'denied' } : x));
      hooks.refresh();
      hooks.redraw();
    } catch (problem) {
      error.textContent = problem.message;
      error.hidden = false;
      buttons.forEach((b) => { b.disabled = false; });
      if (problem.code === 'too_late') hooks.refresh();
    }
  };
  buttons.push(h('button', { type: 'button', onclick: decide(false) }, 'Deny'), h('span', { class: 'gap' }));
  if (a.scopes.includes('run') && !app.me?.device) buttons.push(h('button', { type: 'button', onclick: decide(true, 'run') }, a.kind === 'edit' ? 'Allow all changes in this task' : 'Allow it for this task'));
  const once = h('button', { type: 'button', class: 'primary', onclick: decide(true, 'once') }, 'Allow once');
  buttons.push(once);
  const place = homeOf(a.room)?.room;
  return h('div', { class: 'approval' },
    h('h2', { id: 'approval-title' }, icon('hand'), h('span', {}, `${label(a.seat)} ${WANTS[a.kind] ?? WANTS.tool}${a.kind === 'command' ? '' : ' '}`, a.kind === 'command' ? '' : h('span', { class: 'mono' }, visible(a.title))), count > 1 ? h('span', { class: 'of' }, `1 of ${count}`) : ''),
    detail.why && detail.why !== a.title ? h('p', {}, detail.why) : '',
    shown, field ?? '',
    detail.diff ? diffView(detail.diff) : '',
    detail.input ? h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(detail.input))) : '',
    detail.outside ? h('p', { class: 'careful' }, icon('warn'), 'This file is outside the project, hidden, or tells agents what to do. Look twice.') : '',
    detail.host ? h('p', { class: 'careful' }, icon('warn'), `It connects to ${visible(detail.host)}.`) : '',
    h('p', { class: 'note' }, [place?.project, place?.copy ? `separate copy, ${place.branch}` : place?.branch, detail.folder && `in ${detail.folder}`].filter(Boolean).join(' · ')),
    why, error,
    h('div', { class: 'row' }, field ? h('button', { type: 'button', class: 'quiet', onclick: (e) => { field.hidden = !field.hidden; shown.hidden = !field.hidden; e.currentTarget.textContent = field.hidden ? 'Edit command' : 'Keep the original'; if (field.hidden) field.value = detail.command; else field.focus(); once.textContent = field.hidden ? 'Allow once' : 'Run this instead'; } }, 'Edit command') : '', buttons));
}

/* ---------- one member in the side panel ---------- */

export function memberPanel(roomId, name) {
  const draw = (box) => {
    const room = homeOf(roomId);
    const seat = room && seatOf(room, name);
    if (!seat) return box.replaceChildren(h('p', { class: 'note' }, 'This member is not here any more.'));
    if (!box.built) {
      box.built = { head: h('div', { class: 'member-head' }), turns: h('div', { class: 'turns' }), foot: h('div', {}) };
      box.replaceChildren(box.built.head, box.built.turns, box.built.foot);
    }
    const { head, turns, foot } = box.built;
    const mine = room.turns.filter((t) => t.seat === name);
    const last = mine.at(-1);
    const run = active(room);
    const sign = JSON.stringify([last?.state, last?.model, seat]);
    if (head.dataset.sign !== sign) {
      head.dataset.sign = sign;
      head.replaceChildren(face(seat.name, seat.harness, `big${last?.state === 'running' ? ' busy' : ''}`),
        h('div', {}, h('strong', {}, label(seat.name)), h('p', { class: 'note' }, [label(seat.harness), last?.model ?? seat.model, seat.effort && `${seat.effort} effort`, seat.write ? 'may change files' : 'reads only'].filter(Boolean).join(' · ')), seat.role ? h('p', { class: 'note' }, seat.role) : ''),
        run && last?.state === 'running' && room.seats.length === 1 ? h('button', { type: 'button', onclick: (e) => { e.currentTarget.disabled = true; api(`/api/rooms/${encodeURIComponent(roomId)}/cancel`, { run: run.id, request_id: crypto.randomUUID() }).catch(() => {}).then(() => hooks.refresh()); } }, 'Stop') : '');
      foot.replaceChildren(seat.resume ? h('section', {}, h('h3', {}, 'Go on in a terminal'), h('p', { class: 'note' }, `This is an ordinary ${label(seat.harness)} session of yours. This command opens it:`), h('div', { class: 'command' }, h('code', {}, seat.resume), copy(seat.resume))) : '');
    }
    const kept = new Map([...turns.children].map((el) => [el.dataset.turn, el]));
    const shown = mine.slice(-12).reverse().map((t) => {
      let el = kept.get(String(t.id));
      if (!el) {
        el = h('section', { 'data-turn': t.id }, h('h3', {}), h('ol', { class: 'steps' }), h('div', { class: 'prose' }));
        el.writing = new Writing(el.lastElementChild);
      }
      const [title, list] = el.children;
      const steps = stepsOf(room, t.id);
      const live = t.state === 'running';
      const sign = `${t.state}${steps.length}`;
      if (title.dataset.sign !== sign) {
        title.dataset.sign = sign;
        title.replaceChildren(live ? 'Now' : t.started ? when(t.started) : 'Waiting', h('span', { class: 'note' }, live ? h('time', { 'data-since': t.started }, lasted(t.started)) : steps.length ? summary(steps, t) : { queued: 'starts soon', done: 'answered without steps', interrupted: 'stopped to hear you' }[t.state] ?? t.state));
      }
      stepList(list, own(steps), room);
      const answer = live ? room.live?.[t.id]?.text ?? '' : room.messages.findLast((m) => m.turn === t.id && m.kind === 'answer')?.text ?? '';
      if (live) el.writing.set(answer);
      else if (el.dataset.answer !== String(answer.length)) { el.dataset.answer = answer.length; clearInterval(el.writing.timer); el.lastElementChild.hidden = !answer; refill(el.lastElementChild, answer, { ...fileContext(roomId, [], { root: room.room.cwd }), live: false }); }
      return el;
    });
    if (shown.length !== turns.children.length || shown.some((el, i) => turns.children[i] !== el)) turns.replaceChildren(...shown);
    if (!mine.length) turns.replaceChildren(h('p', { class: 'note' }, 'Has not begun yet.'));
  };
  hooks.showPanel({ id: `member:${roomId}:${name}`, title: label(name), wide: true, draw, update: draw });
}

/* ---------- what changed in the files ---------- */

export function changesPanel(roomId, run) {
  const draw = async (box) => {
    if (!box.childElementCount) box.replaceChildren(h('p', { class: 'note' }, 'Loading…'));
    const path = `/api/rooms/${encodeURIComponent(roomId)}/changes${run ? `?run=${run}` : ''}`;
    let found;
    try { found = await api(path); } catch (error) { return box.replaceChildren(h('p', { class: 'error' }, error.message)); }
    const error = h('p', { class: 'error', role: 'alert', hidden: true });
    const act = (name, body, done) => h('button', { type: 'button', onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      error.hidden = true;
      try { done(await api(name, body)); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
      button.disabled = false;
    } });
    const undo = found.undo ? act(`/api/rooms/${encodeURIComponent(roomId)}/undo`, { run }, () => { hooks.refresh(); draw(box); }) : '';
    if (undo) undo.append('Undo these changes');
    const save = found.copy && found.files.length ? act(`/api/rooms/${encodeURIComponent(roomId)}/copy`, { do: 'save' }, (r) => { error.className = 'note'; error.textContent = `Saved on the branch ${r.branch}${r.commit ? ` as ${r.commit}` : ''}.`; error.hidden = false; }) : '';
    if (save) save.append('Save on the branch');
    const at = box.scrollTop;
    box.replaceChildren(
      h('p', { class: 'note' }, !found.git ? 'This folder is not a git repository, so changes cannot be shown.' : found.files.length ? [found.copy ? `Separate copy on ${found.branch}, since it was made from ${found.base}` : run ? 'Changed by this work' : `Not committed yet, on ${found.branch ?? 'no branch'}`, `${found.files.length} ${found.files.length === 1 ? 'file' : 'files'}`].join(' · ') : 'No files are changed.'),
      h('div', { class: 'row wrap' }, undo, save), error,
      ...found.files.map((f, i) => {
        const body = h('div', {});
        const one = h('details', { class: 'file', ...(found.files.length < 6 || i < 2 ? { open: true } : {}) }, h('summary', {}, icon('chevron'), h('span', { class: 'mono' }, f.name), f.new ? h('span', { class: 'tag' }, 'new') : f.gone ? h('span', { class: 'tag' }, 'deleted') : '', plusMinus(f)), body);
        const fill = () => { if (!body.childElementCount) body.append(f.patch ? diffView(f.patch) : h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.'), f.gone ? '' : h('button', { type: 'button', class: 'unfold', onclick: () => openFile({ room: roomId, path: f.name }) }, 'Open the file')); };
        one.addEventListener('toggle', fill);
        if (one.open) fill();
        return one;
      }),
      found.cut ? h('p', { class: 'note' }, 'There is more than can be shown here.') : '');
    box.scrollTop = at;
  };
  hooks.showPanel({ id: `changes:${roomId}:${run ?? ''}`, title: 'Changes', wide: true, draw });
}

