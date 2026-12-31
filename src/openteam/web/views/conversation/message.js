// One entry of the conversation: a message with what was done for it, or a line of its history.
import { $, h, icon } from '../../parts/element.js';
import { copyButton, linkButton, plainButton } from '../../parts/button.js';
import { clock, count, date, label, lasted, list, when, who, everyone, capital } from '../../parts/words.js';
import { brand } from '../../parts/brand.js';
import { face } from '../../parts/face.js';
import { state } from '../../parts/state.js';
import { markdown, plain } from '../../parts/text.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { WORDS, seatOf } from './talk.js';
import { bring, fail, write } from './compose.js';
import { doneSteps } from './steps.js';
import { didList } from './did.js';
import { changesPanel } from '../panel/changes.js';
import { memberPanel } from '../panel/member.js';
import { fileCards, fileContext } from '../panel/viewer.js';

export const said = (m) => (m.sender === 'human' ? m.text.split(/\n\n## (?:Earlier in this conversation|What GitHub says)\n/)[0] : m.text);
const contextOf = (m) => fileContext(m.home.room.id, m.files ?? [], { root: m.home.room.cwd });
const remember = (box, key) => { box.addEventListener('toggle', () => (box.open ? app.open.add(key) : app.open.delete(key))); return box; };

export const fold = (key, words, ...inside) => remember(h('details', { open: app.open.has(key) }, h('summary', {}, icon('right', 's chev'), h('span', {}, words)), inside), key);

// The same, with an inside that is only made once somebody looks.
function opened(key, words, make) {
  const box = fold(key, words);
  const fill = () => { if (box.open && box.children.length === 1) box.append(make()); };
  box.addEventListener('toggle', fill);
  fill();
  return box;
}

// Long text shows its beginning until it is opened.
function prose(key, text, lines, context) {
  const box = h('div', { class: 'prose', dir: 'auto' });
  const rows = text.split('\n');
  if (!lines || (rows.length <= lines * 1.5 && text.length <= lines * 130)) { box.append(...markdown(text, context)); return box; }
  const more = linkButton('', () => { app.open.has(key) ? app.open.delete(key) : app.open.add(key); draw(); });
  const draw = () => {
    const open = app.open.has(key);
    let short = rows.slice(0, lines).join('\n').slice(0, lines * 110).trimEnd();
    if ((short.match(/^\s*```/gm) ?? []).length % 2) short += '\n```';
    box.replaceChildren(...markdown(open ? text : /[\w,]$/.test(short) ? `${short} …` : short, context));
    more.textContent = open ? 'Show less' : 'Show all';
    more.setAttribute('aria-expanded', String(open));
  };
  draw();
  return h('div', {}, box, h('div', { class: 'more-of-it' }, more));
}

const folded = (key, words, m) => h('li', { class: 'line' }, fold(key, words, prose(`${key}t`, m.text, 0, contextOf(m))));

// Below a message that waits: what happens to it, and what the person can still do.
function waiting(m, held) {
  const many = held.seats.length > 1;
  const words = `${capital(everyone(held.seats))} ${many ? 'read' : 'reads'} this ${held.busy ? `after ${many ? 'their step' : 'its step'}` : 'next'}.`;
  const act = (name, path, done) => linkButton(name, async (e) => {
    const link = e.currentTarget;
    link.disabled = true;
    fail('');
    try { done(await api(`/api/messages/${m.seq}/${path}`, {})); } catch (error) { fail(error.message); link.disabled = false; }
    hooks.refresh();
  });
  const back = (was) => {
    const typed = $('text').value.trimEnd();
    bring(was.files);
    write(typed ? `${typed}\n\n${was.text}` : was.text);
  };
  return h('div', { class: 'held' }, h('span', {}, words), held.busy ? act('Tell now', 'now', () => {}) : '', held.back ? act('Take back', 'take-back', back) : '');
}

// Pictures that stand in the text already are not shown a second time below it.
const below = (m) => (m.files ?? []).filter((f) => !(f.ref && m.text?.includes(`](${f.ref}`)));

// A notice may repeat what a member wrote, so only the address of a pull request that OpenTeam knows becomes a link.
const linked = (text) => text.split(/(https:\/\/\S+)/).map((part) => (app.talk?.pulls?.some((p) => p.url === part) ? h('a', { href: part, target: '_blank', rel: 'noopener noreferrer' }, part) : part));

const head = (who, about, time, more) => h('header', {}, who, h('span', { class: 'about cut' }, about), time, more ?? '');

function mine(m, held, more) {
  const to = m.recipients.filter((r) => r !== 'human');
  const about = held?.gone ? 'taken back before anyone read it' : m.kind === 'answer' && m.reply_to ? 'your answer' : m.home.room.lead ? '' : `to ${list((to.length ? to : m.home.seats.map((s) => s.name)).map(label))}`;
  return h('li', { class: `msg mine${held ? (held.gone ? ' gone' : ' waits') : ''}` }, face('human'), head(h('b', {}, 'You'), about, when(m.at), more),
    h('div', { class: 'body' }, m.files?.length ? fileCards(m.files, { room: m.home.room.id }) : '', prose(`m${m.seq}`, said(m), 16), held && !held.gone ? waiting(m, held) : ''));
}

export const sendingRow = (it) => h('li', { class: 'msg mine sending' }, face('human'), head(h('b', {}, 'You'), 'sending…', ''),
  h('div', { class: 'body' }, it.files?.length ? fileCards(it.files, {}) : '', h('div', { class: 'prose', dir: 'auto' }, plain(it.text))));

// `same`: it goes on from the message before; `last`: no later answer of the same member; `open`: it waits for an answer; `turn`: the work to show with it; `more`: the button for what else can be done with it.
export function entry(m, { same, last, open, turn, held, more }) {
  const key = `m${m.seq}`;
  const to = m.recipients.filter((r) => r !== 'human');
  if (m.kind === 'notice' || m.kind === 'refused') return h('li', { class: 'line' }, h('p', {}, h('span', {}, linked(m.text.replace(/^(The work is split into \d+ tasks?):\n[\s\S]*/, '$1.')))));
  if (m.sender === 'human') return mine(m, held, more);
  if (m.kind === 'note') return folded(key, `${capital(who(m.sender))} to ${everyone(to)}: ${m.text.split('\n')[0].slice(0, 90)}${m.text.length > 90 ? '…' : ''}`, m);
  if (m.kind === 'ask') return folded(key, `${m.sender === 'coordinator' ? 'The terminal' : capital(who(m.sender))} asked ${everyone(to)}`, m);
  const seat = seatOf(m.home, m.sender);
  const program = seat && label(m.sender) !== label(seat.harness) ? [brand(seat.harness, 'in'), label(seat.harness)] : '';
  const cards = below(m);
  const name = seat ? h('button', { type: 'button', class: 'who cut', title: `See the work of ${label(m.sender)}`, onclick: () => memberPanel(m.home.room.id, m.sender) }, label(m.sender)) : h('b', {}, label(m.sender));
  return h('li', { class: `msg${same ? ' same' : ''}` }, face(m.sender), head(name, m.kind === 'question' ? 'asks you' : program, when(m.at), same ? '' : more),
    h('div', { class: 'body' }, turn ? doneSteps(m.home, turn) : '',
      open ? h('p', {}, state('yours', 'Waits for your answer below')) : prose(key, m.text ?? '', m.kind === 'question' || m.home.room.lead ? 0 : last ? 14 : 5, contextOf(m)),
      cards.length ? fileCards(cards, { room: m.home.room.id }) : '',
      more ? (same ? h('div', { class: 'after' }, more) : '') : m.kind === 'answer' && last && m.text ? h('div', { class: 'after' }, copyButton(m.text)) : ''));
}

/* ---------- the end of a task ---------- */

const reasonOf = (run) => (run.error ?? '').replace(/^[a-z][\w-]*(?=: )/, label).trim();

// Shared work goes on by itself when there is room again: that is no failure.
const full = (run) => !!run.parent_run && /(^|: )quota: /.test(run.error ?? '');

export function endWords(run) {
  if (full(run)) return 'Stopped, because the limit is used up';
  if (run.state === 'cancelled' || run.state === 'done') return `${run.state === 'done' ? 'Done' : 'Stopped'}${run.started ? ` after ${lasted(run.started, run.ended)}` : ''}`;
  return WORDS[run.state] ?? run.state;
}

export function endRow(run, all) {
  const bad = !full(run) && !['done', 'cancelled'].includes(run.state);
  const again = bad && run.asked && !run.parent_run ? () => { write(run.asked); } : null;
  return h('li', { class: `line${bad ? ' failed' : ''}` }, h('p', {}, bad ? state('failed', endWords(run)) : h('span', {}, endWords(run)),
    run.edits ? linkButton(`See ${count(run.edits, 'changed file')}`, () => changesPanel(run.home.room.id, run.id)) : '',
    run.findings ? linkButton(`See ${count(run.findings, 'finding')}`, () => changesPanel(run.home.room.id)) : '',
    bad ? h('span', { class: 'why' }, reasonOf(run) || 'The program gave no reason.') : '',
    again ? plainButton('Write it again', again, { class: 'low' }) : ''),
    all ? opened(`d${run.id}`, all.words, () => didList(all.groups)) : '');
}

const at = (t) => (new Date(t * 1000).toDateString() === new Date().toDateString() ? clock.format(t * 1000) : `${date.format(t * 1000)}, ${clock.format(t * 1000)}`);

// Several looks in a row that OpenTeam began by itself and that found nothing new.
export const quietRow = (key, first, last, n, rows) => h('li', { class: 'line' }, fold(key, `Looked ${n} times between ${at(first.started)} and ${at(last.started)}. Nothing new.`, h('ol', {}, rows)));
