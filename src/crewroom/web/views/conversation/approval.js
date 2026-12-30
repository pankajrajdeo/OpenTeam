// An action that waits for a yes: all that will happen, and the answers to it.
import { h, icon } from '../../parts/element.js';
import { button, mainButton, plainButton, unread } from '../../parts/button.js';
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

export function approvalCard(a, many) {
  const { detail } = a;
  const early = unread();
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const place = homeOf(a.room)?.room;

  /* what may be changed before it is allowed */
  const shown = detail.command ? code(detail.command) : '';
  const edited = detail.command && a.scopes.includes('edit') ? h('textarea', { class: 'mono', rows: Math.min(8, detail.command.split('\n').length + 1), spellcheck: 'false', 'aria-label': 'Command', hidden: true }) : null;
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
  const deny = h('div', { class: 'deny', hidden: true }, field(`Tell ${label(a.seat)} why not (optional)`, why),
    h('div', { class: 'acts' }, plainButton('Back', () => { deny.hidden = true; acts.hidden = false; once.focus(); }), button('Deny', decide(false))));

  const card = h('section', { class: 'yours-card', 'aria-labelledby': 'asks-title' },
    h('header', {}, icon('hand'), h('h2', { id: 'asks-title', tabindex: '-1' }, `${label(a.seat)} ${WANTS[a.kind] ?? WANTS.tool}`, a.kind === 'command' ? '' : [' ', h('span', { class: 'mono' }, visible(a.title))]),
      h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : '')),
    h('div', { class: 'inner', tabindex: '0', role: 'region', 'aria-label': 'What will happen' },
      detail.why && detail.why !== a.title ? h('p', { dir: 'auto' }, detail.why) : '',
      shown, edited ?? '',
      detail.diff ? diffView(detail.diff) : '', detail.input ? code(detail.input) : '',
      detail.outside ? careful('This file is outside the project, hidden, or tells agents what to do. Look twice.') : '',
      detail.sends ? careful('This sends something out of this computer.') : '',
      detail.host ? careful(`It connects to ${visible(detail.host)}.`) : '',
      h('p', { class: 'quiet small' }, place?.project ? `In ${[place.project, place.copy ? `separate copy ${place.branch}` : place.branch, detail.folder].filter(Boolean).join(', ')}. ` : '',
        `Asked ${since(a.at)}. Without an answer by ${clock.format(a.until * 1000)} it is not done.`), problem),
    acts, deny);
  return card;
}
