// An action that waits for a yes: all that will happen, and the answers to it.
import { h, icon } from '../../parts/element.js';
import { button, linkButton, mainButton, plainButton, unread } from '../../parts/button.js';
import { clock, label, since, visible } from '../../parts/words.js';
import { diffView } from '../../parts/diff.js';
import { field } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { homeOf } from './talk.js';
import { announce } from '../notices.js';

const WANTS = { command: 'wants to run a command', edit: 'wants to change', read: 'wants to read', web: 'wants to open a web page', tool: 'wants to use a tool' };
const careful = (words) => h('p', { class: 'careful' }, icon('warn'), words);
const code = (text) => h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(text)));

// A part was cut or taken out as a secret. The yes is possible only here, once all of it is on the screen.
function whole(a, yes, problem) {
  const box = h('div', { class: 'whole' }, h('p', { class: 'quiet small', role: 'status' }, 'Loading all of it…'));
  const parts = (text) => h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, text.map(([piece, secret]) => (secret ? h('mark', { title: 'Looks like a secret' }, visible(piece)) : visible(piece)))));
  const cut = () => box.replaceChildren(careful('A part of this is not shown here. To allow it, open OpenTeam on the computer it runs on.'),
    ...['command', 'path', 'diff', 'input'].filter((k) => a.detail[k]).map((k) => parts([[a.detail[k], false]])));
  for (const b of yes) b.hidden = true;
  if (app.me?.device) { cut(); return box; }
  api(`/api/approvals/${a.id}/original`).then((all) => {
    box.replaceChildren(careful('This is all of it, as it would be done. What looks like a secret is marked. It is shown only on this computer and not saved.'),
      ...Object.entries(all).filter(([k]) => !['step', 'why', a.kind === 'command' ? 'title' : ''].includes(k)).map(([, text]) => parts(text)));
    for (const b of yes) b.hidden = false;
  }, (error) => { cut(); if (error.code !== 'only_here') { problem.textContent = error.message; problem.hidden = false; } });
  return box;
}

export function approvalCard(a, many) {
  const { detail } = a;
  const early = unread();
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const place = homeOf(a.room)?.room;

  /* what may be changed before it is allowed */
  const shown = detail.command && !detail.hidden ? code(detail.command) : '';
  const edited = detail.command && !detail.hidden && a.scopes.includes('edit') ? h('textarea', { class: 'mono', rows: Math.min(8, detail.command.split('\n').length + 1), spellcheck: 'false', 'aria-label': 'Command', hidden: true }) : null;
  const edit = edited ? plainButton('Edit', () => {
    edited.hidden = !edited.hidden;
    shown.hidden = !edited.hidden;
    edit.textContent = edited.hidden ? 'Edit' : 'Keep the original';
    once.textContent = edited.hidden ? 'Allow once' : 'Run this instead';
    if (edited.hidden) edited.value = detail.command; else edited.focus();
  }) : '';
  if (edited) edited.value = detail.command;

  /* the answer */
  const why = h('textarea', { rows: 2, maxlength: 500, dir: 'auto' });
  let going = false;
  const decide = (allow, scope) => async (e) => {
    if (going || early(e)) return;
    going = true;
    card.setAttribute('aria-busy', 'true');
    problem.hidden = true;
    try {
      await api(`/api/approvals/${a.id}`, { allow, scope, note: why.value.trim() || undefined, edited: allow && edited && !edited.hidden ? edited.value : undefined }, { patience: 30000 });
      const room = homeOf(a.room);
      if (room) room.approvals = room.approvals.map((x) => (x.id === a.id ? { ...x, state: allow ? 'allowed' : 'denied' } : x));
      announce(allow ? 'Allowed.' : 'Denied.');
      hooks.refresh();
      hooks.redraw();
    } catch (error) {
      problem.textContent = error.message;
      problem.hidden = false;
      problem.scrollIntoView({ block: 'nearest' });
      if (error.code === 'too_late') hooks.refresh();
    }
    going = false;
    card.removeAttribute('aria-busy');
  };
  const once = mainButton('Allow once', decide(true, 'once'));
  const acts = h('div', { class: 'acts' }, plainButton('Deny…', () => { acts.hidden = true; deny.hidden = false; why.focus(); }, { class: 'first' }), edit,
    a.scopes.includes('run') && !app.me?.device ? button(a.kind === 'edit' ? 'Allow all changes in this task' : 'Allow it for this task', decide(true, 'run'), { class: 'wide-b' }) : '', once);
  const every = linkButton(h('span', {}, 'Allow this every time for “', h('bdi', {}, detail.routine?.name), '”'), decide(true, 'every'));
  const all = detail.hidden ? whole(a, [...acts.children].slice(1), problem) : '';
  const deny = h('div', { class: 'deny', hidden: true }, field(`Tell ${label(a.seat)} why not (optional)`, why),
    h('div', { class: 'acts' }, plainButton('Back', () => { deny.hidden = true; acts.hidden = false; once.focus(); }), button('Deny', decide(false))));

  const card = h('section', { class: 'yours-card', 'aria-labelledby': 'asks-title' },
    h('header', {}, icon('hand'), h('h2', { id: 'asks-title', tabindex: '-1' }, `${label(a.seat)} ${WANTS[a.kind] ?? WANTS.tool}`, a.kind === 'command' ? '' : [' ', h('span', { class: 'mono' }, visible(a.title))]),
      h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : '')),
    h('div', { class: 'inner', tabindex: '0', role: 'region', 'aria-label': 'What will happen' },
      detail.why && detail.why !== a.title ? h('p', { dir: 'auto' }, detail.why) : '',
      all, shown, edited ?? '',
      detail.diff && !detail.hidden ? diffView(detail.diff) : '', detail.input && !detail.hidden ? code(detail.input) : '',
      detail.outside ? careful('This file is outside the project, hidden, tells agents what to do, or runs by itself later. Look twice.') : '',
      detail.sends ? careful('This sends something out of this computer.') : '',
      detail.secret ? careful('It names a file that looks like it holds keys or passwords. Allow it only if you know why it has to leave.') : '',
      a.scopes.includes('every') && !app.me?.device ? h('div', {}, every, h('p', { class: 'quiet small' }, 'Only this very command. You can take it back under Settings, Routines.')) : '',
      detail.host ? careful(`It connects to ${visible(detail.host)}.`) : '',
      h('p', { class: 'quiet small' }, place?.project ? `In ${[place.project, place.copy ? `separate copy ${place.branch}` : place.branch, detail.folder].filter(Boolean).join(', ')}. ` : '',
        `Asked ${since(a.at)}. Without an answer by ${clock.format(a.until * 1000)} it is not done.`), problem),
    acts, deny);
  return card;
}
