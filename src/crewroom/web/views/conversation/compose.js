// The message box: what is written, files that go with it, where and how the crew works on it, and what waits for the person.
import { h, markdown } from '../../parts/text.js';
import { $, api, app, cancel, clock, close, dialog, face, form, hooks, icon, label, list, pick, ready, store, unread } from '../../parts/ui.js';
import { approvals, leadRoom, mentioned, people, projectRoom, questions, rooms, seatOf } from './talk.js';
import { addProject, allowChanges, branches, branchesNow, endChanges } from '../project/projects.js';
import { remember, toRemember } from '../settings/memory.js';
import { engine } from '../../parts/fields.js';
import { drawTell, interrupting, told } from './interrupt.js';
import { approvalCard } from './work.js';
import { changesPanel } from '../panel/changes.js';
import { fileContext, thumb, upload } from '../panel/viewer.js';
import { drawLink, linked, readAgain } from './links.js';

const MOST = 10;      // files of one message

/* ---------- what is chosen for the next conversation ---------- */

const saved = (() => { try { return JSON.parse(store.get('choices') || '{}'); } catch { return {}; } })();
export const choice = { project: saved.project ?? store.get('project') ?? null, access: saved.access ?? 'ask', lead: saved.lead ?? null, web: saved.web === true, copy: false, branch: null };

export function choose(change) {
  if ('project' in change && change.project !== choice.project) Object.assign(choice, { copy: false, branch: null });
  Object.assign(choice, change);
  store.set('choices', JSON.stringify({ project: choice.project, access: choice.access, lead: choice.lead, web: choice.web }));
  hooks.redraw();
}
hooks.choose = (project) => choose({ project });

// Nothing chosen yet: the first project.
export const projectNow = () => choice.project ?? app.me?.projects[0]?.name ?? '';
const projectOf = (name) => (app.me?.projects ?? []).find((p) => p.name === name);

// The project and access that count: those of the open conversation, or those chosen for a new one.
export function setting() {
  const room = app.id ? projectRoom()?.room : null;
  const project = projectOf(app.id ? room?.project : projectNow());
  let access = app.id ? room?.access ?? (project?.write ? 'write' : 'read') : choice.access;
  if (access === 'write' && !project?.write) access = app.id ? 'read' : 'ask';
  if (access === 'write' && linked()?.copy) access = 'ask';        // somebody else's code
  return { room, project, access: project ? access : 'read', web: app.id ? Boolean(rooms().some((r) => r.room.web)) : choice.web };
}

/* ---------- the choices below the text ---------- */

const ACCESS = { read: ['lock', 'Read only'], ask: ['hand', 'Ask me first'], write: ['edit', 'Changes allowed'] };

function chip(id, glyph, words, open, about) {
  let button = $(id);
  if (!button) { button = h('button', { type: 'button', id, class: 'chip', 'aria-haspopup': 'menu', 'aria-expanded': 'false' }); $('chips').append(button); }
  button.hidden = false;
  button.onclick = () => open(button);
  if (button.dataset.words !== words) { button.dataset.words = words; button.replaceChildren(icon(glyph), h('span', {}, words), icon('chevron')); }
  button.setAttribute('aria-label', `${about}: ${words}`);
  button.title = about;
}

function pickProject(button) {
  if (app.id) {
    const { room } = setting();
    return pick(button, 'Project', [{ heading: 'A conversation stays in its project' }, { title: 'See what changed in the files', icon: 'edit', off: !room?.project, act: () => changesPanel(room.id) },
      { title: 'New conversation in another project', icon: 'plus', act: () => { location.hash = 'new'; } }]);
  }
  pick(button, 'Project', [
    ...(app.me?.projects ?? []).map((p) => ({ title: p.name, about: p.blocked ? 'macOS does not let Crewroom read it' : p.folder, checked: p.name === projectNow(), act: () => choose({ project: p.name }) })),
    { title: 'No project', about: 'The crew answers but reads no files', checked: !projectNow(), act: () => choose({ project: '' }) },
    app.me?.device ? null : { title: 'Add a project…', icon: 'plus', act: () => addProject((name) => choose({ project: name })) },
  ]);
}

const changedWords = (n) => (n ? ` ${n} ${n === 1 ? 'file is' : 'files are'} changed and not committed.` : '');

async function pickPlace(button) {
  if (app.id) {
    const { room } = setting();
    return pick(button, 'Work in', [
      { heading: room.copy ? `Separate copy, made from ${room.base}` : 'The project’s own folder' },
      { title: 'See what changed', icon: 'edit', act: () => changesPanel(room.id) },
      room.copy && !room.copy_gone ? { title: 'Save on the branch', about: `Commits everything in the copy on ${room.branch}`, icon: 'done', act: () => copyWork(room, 'save') } : null,
      room.copy && !room.copy_gone ? { title: 'Remove the copy', about: 'The branch and what is saved on it stay', icon: 'close', act: () => copyWork(room, 'remove') } : null,
    ]);
  }
  const found = await branches(projectNow(), true);
  if (!button.isConnected) return;
  const now = found.current ?? 'the current state';
  pick(button, 'Work in', [
    { title: 'This folder', about: found.git ? `On ${now}.${changedWords(found.changed)}` : 'It is not a git repository, so there are no separate copies.', checked: !choice.copy, act: () => choose({ copy: false, branch: null }) },
    ...(found.git ? [
      { title: 'A separate copy', about: `A new branch from ${now}. Your folder stays as it is.`, checked: choice.copy && !choice.branch, act: () => choose({ copy: true, branch: null }) },
      found.branches.length > 1 ? { heading: 'A separate copy of another branch' } : null,
      ...found.branches.filter((b) => b !== found.current).slice(0, 40).map((b) => ({ title: b, checked: choice.copy && choice.branch === b, act: () => choose({ copy: true, branch: b }) })),
    ] : []),
  ]);
}

function copyWork(room, what) {
  const error = 'The branch keeps what is saved on it.';
  dialog(what === 'save' ? 'Save the work on its branch?' : 'Remove the separate copy?', form(async (data) => {
    await api(`/api/rooms/${encodeURIComponent(room.id)}/copy`, { do: what, message: data.get('message')?.trim() || undefined });
    close();
    hooks.refresh();
  }, what === 'save' ? h('p', {}, `All changes in the copy are committed on ${room.branch}. Nothing is sent anywhere.`) : h('p', {}, `The copied folder is deleted. ${error} You cannot go on in this conversation afterwards.`),
  what === 'save' ? h('label', { class: 'field' }, 'Message of the commit (optional)', h('input', { name: 'message', maxlength: 200, autocomplete: 'off' })) : '',
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: what === 'save' ? 'primary' : 'danger' }, what === 'save' ? 'Save on the branch' : 'Remove the copy'))));
}

function pickAccess(button) {
  const { project, access } = setting();
  const set = async (value) => {
    if (!app.id) return choose({ access: value });
    fail('');
    try { await api(`/api/conversations/${encodeURIComponent(app.id)}/access`, { access: value }); } catch (error) { fail(error.message); }
    hooks.refresh();
  };
  const asks = app.me?.asks ?? [];
  pick(button, 'What the crew may do', [
    { title: 'Read only', about: 'Reads the project and changes nothing.', icon: 'lock', checked: access === 'read', act: () => set('read') },
    { title: 'Ask me first', about: asks.length ? `${list(asks.map(label))} ${asks.length > 1 ? 'wait' : 'waits'} for your yes before each change and command. Others only read.` : 'No agent on this computer can wait for a yes.', icon: 'hand', off: !asks.length, checked: access === 'ask', act: () => set('ask') },
    project.write ? { title: `Changes allowed${project.until ? ` until ${clock.format(project.until * 1000)}` : ''}`, about: 'Codex works without asking, in its sandbox. Claude changes files of the project without asking, and asks before commands.', icon: 'edit', checked: access === 'write', act: () => set('write') }
      : app.me?.device ? null : { title: 'Allow changes without asking…', about: 'For some hours. Claude still asks before it runs a command.', icon: 'edit', act: () => allowChanges(project.name, () => set('write')) },
    project.write && project.until && !app.me?.device ? { title: 'End that permission now', icon: 'close', act: () => endChanges(project.name) } : null,
  ]);
}

const leadWords = (lead) => (lead ? [label(lead.harness), lead.model].filter(Boolean).join(' ') : 'Usual lead');

function pickLead(button) {
  const usual = app.me?.lead;
  const { lead } = choice;
  pick(button, 'Who leads', [
    { heading: 'Who leads this conversation' },
    { title: 'Usual lead', about: usual ? `${label(usual)}, as chosen in the settings` : 'Crewroom chooses one that is ready', checked: !lead, act: () => choose({ lead: null }) },
    ...ready().map((n) => ({ title: label(n), face: face(n, n), checked: lead?.harness === n && !lead.model && !lead.effort, act: () => choose({ lead: { harness: n } }) })),
    lead?.model || lead?.effort ? { title: leadWords(lead), about: lead.effort ? `${lead.effort} effort` : '', checked: true } : null,
    { title: 'Choose a model and effort…', icon: 'settings', act: () => {
      const fields = engine(lead ?? { harness: ready()[0] });
      dialog('Who leads this conversation', form(async (data) => {
        choose({ lead: Object.fromEntries([...data].filter(([, v]) => v)) });
        close();
      }, h('p', {}, 'The lead reads your messages and answers, or forms a team.'), ...fields.all, h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Use this'))));
    } },
  ]);
}

async function setWeb() {
  const on = !setting().web;
  if (!app.id) return choose({ web: on });
  fail('');
  try { await api(`/api/conversations/${encodeURIComponent(app.id)}/web`, { on }); } catch (error) { fail(error.message); }
  hooks.refresh();
}

// On or off, without a menu.
function webChip(on) {
  let button = $('chip-web');
  if (!button) { button = h('button', { type: 'button', id: 'chip-web', class: 'chip', onclick: setWeb }, icon('web'), h('span', {}, 'Web')); $('chips').append(button); }
  button.classList.toggle('picked', on);
  button.setAttribute('aria-pressed', on);
  button.title = on ? 'The crew may read the web in this conversation. An address can carry out what an agent has read.' : 'The crew does not read the web. Press to allow it in this conversation.';
}

function drawChips() {
  const { room, project, access, web } = setting();
  const fresh = !app.id;
  chip('chip-project', 'folder', (fresh ? project?.name : room?.project) ?? 'No project', pickProject, 'Project');
  if (project) {
    const git = fresh ? branchesNow(project.name) : null;
    if (fresh && !git) branches(project.name).then(() => drawChips());
    chip('chip-place', 'branch', fresh ? choice.copy ? `Copy of ${choice.branch ?? git?.current ?? 'it'}` : git?.current ? `This folder (${git.current})` : 'This folder'
      : room.copy ? `Copy (${room.branch.replace(/^crewroom\//, '')})` : 'This folder', pickPlace, 'Work in');
    if (linked()?.copy) $('chip-place').hidden = true;
    chip('chip-access', ACCESS[access][0], ACCESS[access][1], pickAccess, 'What the crew may do');
    $('chip-access').classList.toggle('on', access === 'write');
  } else for (const id of ['chip-place', 'chip-access']) if ($(id)) $(id).hidden = true;
  webChip(web);
  if (fresh && ready().length) chip('chip-lead', 'say', leadWords(choice.lead), pickLead, 'Who leads'); else if ($('chip-lead')) $('chip-lead').hidden = true;
}

/* ---------- files that go with the message ---------- */

const waiting = new Map();      // conversation: its files that are not sent yet
const files = () => waiting.get(app.id ?? '') ?? [];

export function attach(chosen) {
  const key = app.id ?? '';
  const mine = waiting.get(key) ?? [];
  waiting.set(key, mine);
  fail('');
  for (const file of chosen) {
    if (mine.length >= MOST) { fail(`One message can bring ${MOST} files.`); break; }
    const one = { row: null, failed: false };
    const drop = () => { mine.splice(mine.indexOf(one), 1); drawFiles(); drawBox(); $('text').focus(); };
    one.el = thumb(file, { onRemove: drop, remove: drop });
    one.done = upload(file, (part) => one.el.progress?.(part)).then((row) => { one.row = row; one.el.done?.(row); }, (error) => { one.failed = true; one.el.fail?.(error.message); }).then(() => drawBox());
    mine.push(one);
  }
  drawFiles();
  drawBox();
}

// The files of a message that was taken back, into the box again.
export function bring(rows) {
  const key = app.id ?? '';
  const mine = waiting.get(key) ?? [];
  waiting.set(key, mine);
  for (const row of rows.slice(0, MOST - mine.length)) {
    const one = { row, failed: false, done: Promise.resolve() };
    const drop = () => { mine.splice(mine.indexOf(one), 1); drawFiles(); drawBox(); $('text').focus(); };
    one.el = thumb(row, { onRemove: drop });
    mine.push(one);
  }
  drawFiles();
}

export function drawFiles() {
  $('attached').hidden = !files().length;
  $('attached').replaceChildren(...files().map((f) => h('li', {}, f.el)));
}

/* ---------- where the message goes ---------- */

// To the open question, unless it names someone else.
function target() {
  const names = mentioned($('text').value);
  const [question] = questions();
  if (question && (!names.length || (names.length === 1 && names[0] === question.sender.toLowerCase()))) return { question };
  return { to: names.includes('crew') ? ['crew'] : names };
}

function drawAsked(question, count) {
  const [ask] = approvals();
  const spot = $('approval');
  const many = approvals().length;
  spot.hidden = !ask;
  if (!ask) { spot.replaceChildren(); delete spot.dataset.id; } else if (spot.dataset.id !== String(ask.id) || !spot.childElementCount) {
    spot.dataset.id = ask.id;
    spot.replaceChildren(approvalCard(ask, many));
    $('announce').textContent = `${label(ask.seat)} waits for your yes or no.`;
  } else { const of = spot.querySelector('.of'); if (of) { of.hidden = many < 2; of.textContent = `1 of ${many}`; } }
  const box = $('question');
  box.hidden = !question;
  if (question && box.dataset.seq !== String(question.seq)) {
    const early = unread();
    $('question-text').replaceChildren(h('div', { class: 'prose' }, markdown(question.text, fileContext(question.room.room.id, question.files, { root: question.room.room.cwd }))),
      question.options?.length ? h('div', { class: 'options' }, question.options.map((o) => h('button', { type: 'button', onclick: (e) => { if (!early(e)) send(o); } }, o))) : '');
  }
  box.dataset.seq = question?.seq ?? '';
  $('question-title').textContent = question ? `${label(question.sender)} needs your answer${count > 1 ? ` (1 of ${count})` : ''}` : '';
}

function hint(goes, team) {
  const { project, access } = setting();
  if (app.dictating) return 'Press Enter when you are done, or Escape to discard.';
  if (!app.me) return '';
  const to = goes ? `To ${goes}. ` : '';
  if (project?.blocked) return `macOS does not let Crewroom read ${project.name}. Run crewroom doctor on this computer.`;
  if (!project) return `${to}${app.id ? '' : 'Without a project, the crew reads no files.'}`;
  if (access === 'read' && team?.members?.some((m) => m.part === 'works')) return `${to}It only proposes changes, because this conversation is read only.`;
  return to + { read: `Nothing in ${project.name} is changed.`, ask: `You are asked before anything in ${project.name} is changed.`, write: `Codex may change files in ${project.name} without asking.` }[access];
}

export function drawBox() {
  const text = $('text').value;
  const { question, to } = target();
  const inTalk = !!app.id;
  drawAsked(questions()[0], questions().length);
  drawChips();
  $('text-label').textContent = question ? `Your answer to ${label(question.sender)}` : 'Message';
  $('text').placeholder = question ? question.options?.length ? 'Choose above, or write your answer' : 'Your answer' : inTalk ? 'Write a message' : 'Write a task, or @ to ask someone';
  const goes = question ? label(question.sender) : to.length ? list(to.map(label)) : leadRoom()?.room.lead || !inTalk ? 'the crew' : list((rooms()[0]?.seats ?? []).map((s) => label(s.name)));
  const busy = files().some((f) => !f.row && !f.failed);
  const reading = linked()?.reading;
  drawLink();
  $('chips').hidden = $('clip').hidden = !!app.dictating;
  $('send').textContent = busy ? 'Uploading…' : reading ? 'Reading…' : question ? 'Send answer' : 'Send';
  $('send').disabled = !!app.sending || !!app.dictating || busy || reading || !(text.trim() || files().some((f) => f.row)) || !app.online || (inTalk && !app.talk);
  $('hint').textContent = drawTell(question, to ?? []) ?? hint(goes, to?.length === 1 ? people().find((p) => p.name.toLowerCase() === to[0])?.team : undefined);
}

export function typed() {
  const { value } = $('text');
  value ? app.drafts.set(app.id ?? '', value) : app.drafts.delete(app.id ?? '');
  store.set('drafts', app.drafts.size ? JSON.stringify([...app.drafts].slice(-30)) : null);
  if (!CSS.supports('field-sizing', 'content')) { $('text').style.height = 'auto'; $('text').style.height = `${$('text').scrollHeight}px`; }
  drawBox();
}

export function fail(message) {
  $('error').textContent = message;
  $('error').hidden = !message;
}

/* ---------- names after @ ---------- */

export const menu = { at: 0, found: [], from: -1 };

export function suggest() {
  const box = $('text');
  const m = box.value.slice(0, box.selectionStart).match(/(?:^|[\s(])@([\w-]*)$/);
  menu.found = m && !app.dictating ? people().filter((p) => p.name.toLowerCase().startsWith(m[1].toLowerCase())) : [];
  const from = m ? box.selectionStart - m[1].length - 1 : -1;
  if (from !== menu.from || menu.at >= menu.found.length) menu.at = 0;
  menu.from = from;
  if (from === menu.closed) menu.found = [];
  $('mentions').hidden = !menu.found.length;
  if (!menu.found.length) { box.removeAttribute('aria-activedescendant'); box.removeAttribute('aria-controls'); return; }
  $('mentions').replaceChildren(...menu.found.map((p, i) => h('li', { id: `mention-${i}`, role: 'option', 'aria-selected': String(i === menu.at), onpointerdown: (e) => { e.preventDefault(); take(i); } }, face(p.name, p.harness), h('span', {}, label(p.name)), h('span', {}, p.about))));
  box.setAttribute('aria-controls', 'mentions');
  box.setAttribute('aria-activedescendant', `mention-${menu.at}`);
  $(`mention-${menu.at}`).scrollIntoView({ block: 'nearest' });
}

export function take(i) {
  $('text').setRangeText(`@${menu.found[i].name} `, menu.from, $('text').selectionStart, 'end');
  typed();
  suggest();
}

export function mention(name) {
  const box = $('text');
  if (!mentioned(box.value).includes(name.toLowerCase())) box.setRangeText(`@${name} `, 0, 0, 'preserve');
  write(box.value);
}

export function write(text) {
  const box = $('text');
  box.value = text;
  typed();
  box.focus();
  box.setSelectionRange(text.length, text.length);
}

/* ---------- sending ---------- */

// `option` is a choice of the open question that was pressed.
export async function send(option, other) {
  const own = typeof option !== 'string';
  const sent = own ? files().filter((f) => f.row) : [];
  const text = own ? $('text').value.trim() || (sent.length ? `Look at the attached ${sent.length > 1 ? 'files' : 'file'}.` : '') : option;
  if (!text || app.sending || (own && $('send').disabled)) return;
  const fact = own && !sent.length && toRemember(text);
  if (fact) {
    $('text').value = '';
    typed();
    try { await remember(fact, setting().project?.name); fail(''); } catch (error) { if (!$('text').value) $('text').value = text; typed(); fail(error.message); }
    return;
  }
  const { id } = app;
  const { question, to } = own ? target() : { question: questions()[0] };
  if (!own && !question) return;
  const ids = sent.length ? sent.map((f) => f.row.id) : undefined;
  const { project, access, web } = setting();
  const fresh = id ? {} : { web: web || undefined, project: project?.name, access: project ? access : undefined, place: project && choice.copy ? { branch: choice.branch ?? undefined } : undefined, lead: !to?.length || to[0] === 'crew' ? choice.lead ?? undefined : undefined };
  const link = id ? null : linked();
  if (link?.copy) fresh.place = undefined;
  if (link?.textOnly) fresh.project = fresh.access = fresh.place = undefined;
  // The same message sent again keeps its number, so it cannot start twice.
  const now = !question && interrupting(other) ? true : undefined;
  const sign = JSON.stringify([id, fresh, text, ids, question?.seq, now, link?.id]);
  if (app.sent?.sign !== sign) app.sent = { sign, request_id: crypto.randomUUID(), ref: `web:${crypto.randomUUID()}` };
  const { request_id, ref } = app.sent;
  app.sending = { id, text, files: sent.map((f) => f.row) };
  app.pinned = true;
  let done;
  try {
    fail('');
    if (own) { $('text').value = ''; waiting.delete(id ?? ''); drawFiles(); typed(); }
    hooks.redraw();
    done = question
      ? await api(`/api/rooms/${encodeURIComponent(question.room.room.id)}/say`, { text, files: ids, to: seatOf(question.room, question.sender) ? [question.sender] : undefined, request_id })
      : await api(link ? '/api/link/start' : '/api/thread', { link: link?.id, origin_ref: id ? app.talk.ref : ref, text, files: ids, to: to.length ? to : undefined, request_id, now, ...fresh });
    app.sent = null;
    told();
  } catch (error) {
    app.sending = null;
    const old = link && ['link_gone', 'changed'].includes(error.code);
    if (sent.length) waiting.set(id ?? '', [...sent, ...waiting.get(id ?? '') ?? []]);
    if (app.id === id) {
      if (own && !$('text').value) $('text').value = text;
      drawFiles();
      if (old) readAgain();
      typed();
      fail(error.message);
    } else if (own) app.drafts.set(id ?? '', text);
    hooks.redraw();
    return;
  }
  if (!id) Object.assign(choice, { copy: false, branch: null });
  hooks.sent(id, done);
}

