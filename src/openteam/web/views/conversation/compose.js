// The message box: what is written, the files that go with it, where and how the team works on it, and sending. Its parts are in composer/.
import { $, h, icon } from '../../parts/element.js';
import { label, list, who } from '../../parts/words.js';
import { hasBrand } from '../../parts/brand.js';
import { tone } from '../../parts/face.js';
import { drafts, store } from '../../app/store.js';
import { sendKey } from '../../app/send-key.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import {
  NAMED,
  approvals,
  leadRoom,
  meant,
  mentioned,
  people,
  projectRoom,
  questions,
  rooms,
  seatOf,
  working,
} from './talk.js';
import { running, stop } from '../head.js';
import { remember, toRemember } from '../settings/memory.js';
import { thumb, upload } from '../panel/viewer.js';
import { pickBlocked } from '../project/blocked.js';
import { drawLink, linked, readAgain } from './links.js';
import { leadWords, pickMember, pickWay, pickWhen, put, together, toggle } from './composer/choosers.js';
import { couple, lacks } from './composer/second.js';
import { goes, sentence } from './composer/goes.js';
import { drawGround } from './composer/ground.js';
import { shutList } from './composer/lists.js';
import { makeStarters, startersDue, tellTeam } from './starters.js';
import { answered, asking, connects, settled } from './first.js';
import { drawTiles } from './composer/tiles.js';
import { drawQuotes, keepQuotes, quoted, quotesOf } from './quotes.js';

export const MOST = 10; // files of one message
const PATIENCE = 60000; // so long a message may be on its way. Sent again it has the same number, so it cannot start twice.
const touch = matchMedia('(pointer: coarse)');

/* ---------- what is chosen ---------- */

const saved = store.read('choices', (c) => c && typeof c === 'object', {});
export const choice = {
  project: saved.project ?? store.get('project') ?? null,
  access: ['edits', 'auto'].includes(saved.access) ? 'ask' : (saved.access ?? 'ask'), // asking less is chosen again for each conversation
  lead: saved.lead ?? null,
  web: !saved.offline,
  copy: false,
  branch: null,
};

export function choose(change) {
  if ('project' in change && change.project !== choice.project) Object.assign(choice, { copy: false, branch: null });
  Object.assign(choice, change);
  for (const key of Object.keys(lent ?? {})) if (key in change) lent[key] = change[key];
  const { project, access, lead, web } = { ...choice, ...lent };
  store.write('choices', { project, access, lead, offline: !web });
  hooks.redraw();
}

// What a first task sets counts for that task. Afterwards the person's own choices are there again.
let lent = null;
export function lend(change, pair) {
  lent ??= Object.fromEntries(Object.keys(change).map((key) => [key, choice[key]]));
  Object.assign(choice, change);
  Object.assign(mine(), { pair, way: null });
}
export function giveBack() {
  if (!lent) return;
  Object.assign(choice, lent);
  Object.assign(mine(), { pair: false, way: null });
  lent = null;
  hooks.redraw();
}
hooks.choose = (project) => choose({ project });

// For the message that is being written, in each conversation: the way its members work together, whether two of them give a second opinion
// (`lacks`: why they cannot), and whether it interrupts them.
const ways = new Map();
export function mine() {
  const key = app.id ?? '';
  if (!ways.has(key)) ways.set(key, { way: null, pair: false, lacks: false, now: false });
  return ways.get(key);
}

// Nothing chosen yet: the first project.
export const projectNow = () => choice.project ?? app.me?.projects[0]?.name ?? '';
const projectOf = (name) => (app.me?.projects ?? []).find((p) => p.name === name);

// The project and access that count: those of the open conversation, or those chosen for a new one.
export function setting() {
  const room = app.id ? projectRoom()?.room : null;
  const project = projectOf(app.id ? room?.project : projectNow());
  let access = app.id ? (room?.access ?? (project?.write ? 'write' : 'read')) : choice.access;
  if (access === 'write' && !project?.write) access = app.id ? 'read' : 'ask';
  if (access === 'write' && linked()?.copy) access = 'ask'; // somebody else's code
  return {
    room,
    project,
    access: project ? access : 'read',
    web: app.id ? Boolean(rooms().some((r) => r.room.web)) : choice.web,
  };
}

// A lead that was chosen before and is no longer there.
export const leadNow = () =>
  typeof choice.lead === 'string' && app.me && ![...named().map((m) => m.name), ...ready()].includes(choice.lead)
    ? null
    : choice.lead;

/* ---------- files that go with the message ---------- */

const waiting = new Map(); // conversation: its files that are not sent yet
const files = () => waiting.get(app.id ?? '') ?? [];

// A message that failed brings its files back in a new list, so the list is looked up here.
function leave(key, one) {
  waiting.set(
    key,
    (waiting.get(key) ?? []).filter((f) => f !== one),
  );
  drawFiles();
  drawBox();
  $('text').focus();
}

export function attach(chosen) {
  const key = app.id ?? '';
  const list = waiting.get(key) ?? [];
  waiting.set(key, list);
  fail('');
  for (const file of chosen) {
    if (list.length >= MOST) {
      fail(`One message can bring ${MOST} files.`);
      break;
    }
    const one = { row: null, failed: false };
    one.el = thumb(file, { onRemove: () => leave(key, one) });
    one.done = upload(file, (part) => one.el.progress?.(part))
      .then(
        (row) => {
          one.row = row;
          one.el.done?.(row);
        },
        (error) => {
          one.failed = true;
          one.el.fail?.(error.message);
        },
      )
      .then(() => drawBox());
    list.push(one);
  }
  drawFiles();
  drawBox();
}

// The files of a message that was taken back, into the box again.
export function bring(rows, key = app.id ?? '') {
  const list = waiting.get(key) ?? [];
  waiting.set(key, list);
  for (const row of rows.slice(0, MOST - list.length)) {
    const one = { row, failed: false, done: Promise.resolve() };
    one.el = thumb(row, { onRemove: () => leave(key, one) });
    list.push(one);
  }
  drawFiles();
}

function drawFiles() {
  $('attached').hidden = !files().length;
  $('attached').replaceChildren(...files().map((f) => h('li', {}, f.el)));
}

/* ---------- who gets the message ---------- */

export function addressed() {
  const names = mentioned($('text').value);
  return goes({
    names,
    question: questions()[0],
    people: people(),
    way: mine().way,
    pair: mine().pair ? couple(names) : null,
  });
}

// The work that "Stop" ends. While a member waits for the person, there is nothing to stop in a hurry: Plus has it.
export const stoppable = () =>
  (app.view === 'talk' ? running() : []).map((r) => ({
    room: r.room.id,
    run: r.runs.at(-1).id,
    waits: r.runs.at(-1).state === 'needs_input',
    names: [...new Set(r.turns.filter((t) => t.state === 'running').map((t) => who(t.seat)))],
  }));

// Seats that get a message without a name: the lead, or everyone of the team this conversation is with.
const usual = () => (!app.id || leadRoom()?.room.lead ? ['lead'] : (rooms()[0]?.seats ?? []).map((s) => s.name));
const seats = (to) =>
  (to.question
    ? [to.question.sender]
    : to.team
      ? to.team.members.map((m) => m.name)
      : to.to.length
        ? to.to.map((n) => (n === 'crew' ? 'lead' : n))
        : usual()
  ).map((n) => n.toLowerCase());

function crew(to) {
  const gets = new Set(seats(to).map((n) => (n === 'lead' ? 'crew' : n)));
  const at = (name) => working().find((w) => (w.turn.seat === 'lead' ? 'crew' : w.turn.seat.toLowerCase()) === name);
  const asks = new Set(
    [...questions().map((q) => q.sender), ...approvals().map((a) => a.seat)].map((n) =>
      n === 'lead' ? 'crew' : n.toLowerCase(),
    ),
  );
  const all = people().filter((p) => !p.team);
  const own = all.filter(
    (p) => p.name !== 'crew' && (named().length ? named().some((m) => m.name === p.name) : !p.seat),
  );
  const here = all.filter(
    (p) =>
      p.name !== 'crew' &&
      !own.includes(p) &&
      (gets.has(p.name.toLowerCase()) || rooms().some((r) => !r.room.lead && seatOf(r, p.name))),
  );
  if (own.length + here.length < 2) return [];
  return [all.find((p) => p.name === 'crew'), ...own, ...here].map((p) => {
    const name = p.name.toLowerCase();
    const work = at(name);
    const state = name === 'crew' ? null : app.me?.harnesses[p.harness];
    return {
      name: p.name,
      title: label(p.name),
      look: name === 'crew' ? 'crew' : `m${tone(p.name)}`,
      mark: p.name === p.harness && hasBrand(p.name),
      about: p.about,
      on: gets.has(name),
      work: !!work,
      asks: asks.has(name),
      away: state && !state.ok ? (state.reason ?? 'not found') : '',
      seat: work?.turn.seat,
      room: work?.room.room.id,
      run: work?.turn.run,
    };
  });
}

function press(member, tile, e) {
  if (member.away) return;
  if (member.work || member.asks) {
    pickMember(member, tile);
    return;
  }
  // Whoever gets it anyway and alone needs no name.
  if (member.on && !addressed().to.length && seats(addressed()).length === 1) $('text').focus();
  else toggle(member.name);
  if (!e.detail) tile.focus(); // with the keyboard one goes on to the next
}

/* ---------- drawing ---------- */

// One line: the whole sentence, or its short form.
function fit(line, says) {
  const words = line.querySelector('span');
  if (!says || !words) return;
  words.textContent = says.words;
  if (says.short !== says.words && words.offsetHeight > 24) words.textContent = says.short;
}

// The sentence is a button where the way or the moment can be changed. The same sentence stays as it is.
function drawLine(says) {
  const old = $('line');
  const key = says ? [says.words, says.kind].join('|') : '';
  if ((old.dataset.key ?? '') === key) {
    fit(old, says);
    return;
  }
  const menu = { way: pickWay, when: pickWhen, blocked: (el) => pickBlocked(el, setting().project?.name) }[says?.kind];
  const add =
    says?.kind === 'lacks' &&
    !app.me?.device &&
    h('a', { class: 'linkish', href: '#settings=programs' }, 'Add another');
  const line = menu
    ? h(
        'button',
        {
          type: 'button',
          id: 'line',
          class: 'says',
          'aria-haspopup': 'menu',
          'aria-expanded': 'false',
          onclick: () => menu(line),
        },
        h('span', {}, says.words),
        icon('chevron', 's'),
      )
    : h(
        'p',
        { id: 'line', class: `says ${says?.kind ?? ''}`, hidden: !says },
        says?.kind === 'warn' ? icon('warn', 's') : '',
        h('span', {}, says?.words),
        add || '',
      );
  line.dataset.key = key;
  const had = document.activeElement === old;
  old.replaceWith(line);
  fit(line, says);
  if (had) (menu ? line : $('text')).focus();
}

// A file named after @: it has an ending or a folder, so it is not the name of a member.
const PATHED = /(?<![\w@./-])@[\w-]*(?:[./][\w-]+)+\/?/g;

// The names in the text in the colour of their member. A name is Latin even in Arabic text, so it does not decide the direction.
function drawText() {
  const { value } = $('text');
  const known = new Map(people().map((p) => [p.name.toLowerCase(), p]));
  const out = [];
  let at = 0;
  const marks = [
    ...[...value.matchAll(NAMED)].map((m) => ({ m, who: known.get(meant(m[1])) })).filter((x) => x.who),
    ...[...value.matchAll(PATHED)].map((m) => ({ m })),
  ].sort((a, b) => a.m.index - b.m.index);
  for (const { m, who } of marks) {
    const kind = !who || who.team || who.name === 'crew' ? '' : `m${tone(who.name)}`;
    out.push(value.slice(at, m.index), h('mark', { class: kind }, m[0]));
    at = m.index + m[0].length;
  }
  $('mirror').replaceChildren(...out, `${value.slice(at)}\n`);
  $('text').dir = $('mirror').dir = value
    ? /^[^A-Za-z]*[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/.test(value.replace(/@[\w-]+/g, ''))
      ? 'rtl'
      : 'ltr'
    : 'auto';
}

function shape() {
  const text = $('text');
  if (!CSS.supports('field-sizing', 'content')) {
    text.style.height = 'auto';
    text.style.height = `${text.scrollHeight}px`;
  }
}

let can = false; // whether the arrow sends now
let stops = null; // since when the same place is "Stop"
function drawSend(full, whole) {
  const busy = app.sending.has(app.id ?? '') || holding || !!app.dictating?.ending;
  const work = stoppable().filter((s) => !s.waits);
  const mode = app.dictating
    ? 'done'
    : work.length && !full && !busy && app.online && !addressed().question && !approvals().length
      ? 'stop'
      : 'up';
  can = mode === 'up' && whole && !busy;
  if (mode !== 'stop') stops = null;
  else stops ??= performance.now();
  const button = $('send');
  const words = {
    done: 'Finish dictation',
    up: 'Send',
    stop: work.length > 1 ? 'Stop all work here' : `Stop ${list(work[0]?.names.length ? work[0].names : ['the work'])}`,
  }[mode];
  button.className = `slot send ${mode}${can || mode === 'done' ? ' on' : ''}`;
  button.setAttribute('aria-label', words);
  const key = { done: 'Enter', up: sendKey() }[mode];
  button.title = touch.matches || !key ? words : `${words} (${key})`;
  button.setAttribute('aria-disabled', String(mode === 'up' && !can));
  busy ? button.setAttribute('aria-busy', 'true') : button.removeAttribute('aria-busy');
  const sign = busy ? 'ring' : mode;
  if (button.dataset.sign !== sign) {
    button.dataset.sign = sign;
    button.replaceChildren(busy ? h('span', { class: 'ring', 'aria-hidden': 'true' }) : icon(mode));
  }
}

// "Stop" comes up under the hand that has just sent, so for a moment it does nothing.
export function pressSend(e) {
  if (!stops) return send();
  if (e.detail > 1 || performance.now() - stops < 700) return undefined;
  for (const s of stoppable().filter((x) => !x.waits)) stop(s.room, s.run);
  return undefined;
}

export function drawBox() {
  const text = $('text').value;
  const to = addressed();
  const question = to.question;
  const { project, access } = setting();
  const attached = files();
  const full = !!(text.trim() || attached.some((f) => f.row) || quotesOf(app.id).length);
  // A quote alone says nothing about what to do with it.
  const said = !!(text.trim() || attached.some((f) => f.row));
  const uploading = attached.filter((f) => !f.row && !f.failed).length;
  const reading = linked()?.reading;
  const whole = !!app.me && app.online !== false && said && !uploading && !reading && (!app.id || !!app.talk);
  const members = app.me ? crew(to) : [];
  $('composer').classList.toggle('talks', !!app.dictating);
  $('text-label').textContent = question ? `Your answer to ${who(question.sender)}` : 'Message';
  $('text').placeholder = app.dictating
    ? 'Your words appear here'
    : question
      ? question.options?.length
        ? 'Or write your answer'
        : 'Your answer'
      : quotesOf(app.id).length
        ? 'Say what should change'
        : !app.id
          ? 'Describe the work'
          : !working().length
            ? 'Write a message'
            : mine().now
              ? 'Message, read at once'
              : 'Message, read after this step';
  $('plus').hidden = $('mic').hidden = !!app.dictating;
  $('plus').disabled = $('mic').disabled = !app.me;
  $('voice-cancel').hidden = $('wave').hidden = !app.dictating;
  drawLink();
  drawQuotes();
  drawText();
  drawTiles(members, press, () => put('@'));
  drawLine(
    sentence({
      goes: to,
      full,
      offline: app.online === false,
      voice: app.dictating?.state,
      touch: touch.matches,
      blocked: project?.blocked && project.name,
      uploading,
      reading,
      failed: attached.filter((f) => f.failed).length,
      busy: app.id ? [...new Set(working().map((w) => w.turn.seat))] : [],
      gets: seats(to),
      now: mine().now,
      reads: access === 'read',
      choice: together(),
      lacks: mine().lacks && lacks(),
      lead: app.id ? '' : leadWords(leadNow()),
    }),
  );
  drawGround();
  shape();
  drawSend(full, whole);
}
new ResizeObserver(() => drawBox()).observe($('write'));

export function typed() {
  drafts.set(app.id, $('text').value);
  drawBox();
}

// What is kept for the conversation that opens now.
export function openDraft() {
  $('text').value = drafts.get(app.id);
  shutList();
  drawFiles();
  fail('');
  typed();
}

// `mild`: something to know, not something that went wrong.
export function fail(message, mild = false) {
  $('error').classList.toggle('quiet', mild);
  $('error').classList.toggle('error', !mild);
  $('error').textContent = message;
  $('error').hidden = !message;
}

export function write(text) {
  const box = $('text');
  box.value = text;
  typed();
  box.focus();
  box.setSelectionRange(text.length, text.length);
}

/* ---------- the blank in the words of a first task ---------- */

export const blanks = new Set();
const blank = () => [...blanks].find((words) => $('text').value.includes(words));
export function mark(words) {
  const from = $('text').value.indexOf(words);
  $('text').focus();
  $('text').setSelectionRange(from, from + words.length);
}

/* ---------- sending ---------- */

let making = false; // the first team, for the first task
let holding = false; // a first message waits until the programs have answered

// Sent before the programs have answered: the words stay in the box, and go when it is known who can take them.
async function hold(other) {
  const pressed = $('text').value;
  holding = true;
  const names = asking().map(label);
  fail(
    `Looking for ${list(names) || 'your AI programs'}. Your message starts as soon as ${names.length === 1 ? 'it answers' : 'they answer'}.`,
    true,
  );
  drawBox();
  await settled();
  holding = false;
  if (app.id) {
    hooks.tell(
      'held',
      'Your message for a new conversation was not sent yet. It is kept.',
      h('a', { class: 'b', href: '#new', onclick: () => hooks.tell('held') }, 'Open it'),
    );
    drawBox();
    return;
  }
  // What goes is what was there when Send was pressed: changing or clearing the words takes the press back.
  if ($('text').value !== pressed) {
    fail(
      $('text').value.trim() ? 'You changed the message, so it was not sent. Press Send when it is ready.' : '',
      true,
    );
    drawBox();
    return;
  }
  if (!answered()) {
    fail('OpenTeam does not answer. Your message stays here.');
    drawBox();
    return;
  }
  if (connects()) {
    fail('No AI program is ready here. Sign in to one or install one below. Your message stays here.');
    hooks.redraw();
    return;
  }
  if (mine().pair && !couple()) {
    fail(`${lacks()} Your message stays here.`); // asked for a second opinion: it does not go to one alone
    drawBox();
    return;
  }
  fail('');
  drawBox();
  await send(undefined, other);
}

// `option` is a choice of the open question that was pressed.
export async function send(option, other) {
  const own = typeof option !== 'string';
  const sent = own ? files().filter((f) => f.row) : [];
  const gap = own && blank();
  if (gap && !sent.length) {
    fail('Write your own words where the brackets are.');
    mark(gap);
    return;
  }
  const words = own
    ? $('text')
        .value.replace(gap || '', '')
        .trim() || (sent.length ? `Look at the attached ${sent.length > 1 ? 'files' : 'file'}.` : '')
    : option;
  const { id } = app;
  const key = id ?? '';
  const held = own ? quotesOf(id) : [];
  const text = words && held.length ? `${words}\n\n${quoted(held)}` : words;
  if (!text || making || holding || app.sending.has(key)) return;
  if (own && !id && app.online !== false && !answered()) return hold(other); // also while the page still loads
  if (own && !can) return;
  if (own && startersDue()) {
    making = true;
    try {
      const names = await makeStarters();
      if (names.length) tellTeam(names);
    } catch {
      /* it goes without a team: the program answers itself */
    } finally {
      making = false;
    }
  }
  const fact = own && !sent.length && !held.length && toRemember(text);
  if (fact) {
    $('text').value = '';
    typed();
    try {
      await remember(fact, setting().project?.name);
      fail('');
    } catch (error) {
      if (!$('text').value) $('text').value = text;
      typed();
      fail(error.message);
    }
    return;
  }
  const { question, to, way } = own ? addressed() : { question: questions()[0] };
  if (!own && !question) return;
  const ids = sent.length ? sent.map((f) => f.row.id) : undefined;
  const { project, access, web } = setting();
  const fresh = id
    ? {}
    : {
        web,
        project: project?.name,
        access: project ? access : undefined,
        place: project && choice.copy ? { branch: choice.branch ?? undefined } : undefined,
        lead: !to?.length || to[0] === 'crew' || way ? (leadNow() ?? undefined) : undefined,
      };
  const link = id ? null : linked();
  if (link?.copy) fresh.place = undefined;
  if (link?.textOnly) fresh.project = fresh.access = fresh.place = undefined;
  // The same message sent again keeps its number, so it cannot start twice.
  const now = !question && id && working().length && mine().now !== !!other ? true : undefined;
  const sign = JSON.stringify([id, fresh, text, ids, question?.seq, way, now, link?.id]);
  if (app.sent?.sign !== sign) app.sent = { sign, request_id: crypto.randomUUID(), ref: `web:${crypto.randomUUID()}` };
  const { request_id, ref } = app.sent;
  app.sending.set(key, { text, files: sent.map((f) => f.row) });
  app.pinned = true;
  const chosen = mine();
  const name = leadRoom()?.room.name ?? 'this conversation';
  let done;
  try {
    fail('');
    if (own) {
      $('text').value = '';
      waiting.delete(key);
      keepQuotes(id, []);
      drawFiles();
      typed();
    }
    hooks.redraw();
    done = question
      ? await api(
          `/api/rooms/${encodeURIComponent(question.room.room.id)}/say`,
          { text, files: ids, to: seatOf(question.room, question.sender) ? [question.sender] : undefined, request_id },
          { patience: PATIENCE },
        )
      : await api(
          link ? '/api/link/start' : '/api/thread',
          {
            link: link?.id,
            origin_ref: id ? app.talk.ref : ref,
            room: id ?? undefined,
            text,
            files: ids,
            to: to.length ? to : undefined,
            way: way ?? undefined,
            request_id,
            now,
            ...fresh,
          },
          { patience: PATIENCE },
        );
    app.sent = null;
    Object.assign(chosen, { way: null, pair: false, lacks: false, now: false });
  } catch (error) {
    app.sending.delete(key);
    const old = link && ['link_gone', 'changed'].includes(error.code);
    if (sent.length) waiting.set(key, [...sent, ...(waiting.get(key) ?? [])]);
    if (held.length) keepQuotes(id, [...held, ...quotesOf(id)]);
    if (app.id === id) {
      // What was typed in the meantime stays below it.
      if (own) $('text').value = [words, $('text').value].filter(Boolean).join('\n\n');
      drawFiles();
      if (old) readAgain();
      typed();
      fail(error.message);
    } else {
      // The person is somewhere else by now: the text is kept where it was written, and a note leads back to it.
      if (own) drafts.set(id, [words, drafts.get(id)].filter(Boolean).join('\n\n'));
      hooks.tell(
        `unsent-${key}`,
        `A message ${id ? `in “${name}”` : 'for a new conversation'} was not sent. ${error.message}`,
        h(
          'a',
          {
            class: 'b',
            href: id ? `#room=${encodeURIComponent(id)}` : '#new',
            onclick: () => hooks.tell(`unsent-${key}`),
          },
          'Open it',
        ),
      );
    }
    hooks.redraw();
    return;
  }
  if (!id) {
    Object.assign(choice, { copy: false, branch: null });
    giveBack();
  }
  hooks.sent(id, done);
}
