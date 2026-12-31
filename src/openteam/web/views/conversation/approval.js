// An action that waits for a yes: all that will happen, and the answers to it.
import { h, icon } from '../../parts/element.js';
import { button, linkButton, mainButton, plainButton, unread } from '../../parts/button.js';
import { clock, label, since, visible } from '../../parts/words.js';
import { diffView } from '../../parts/diff.js';
import { field } from '../../parts/field.js';
import { below } from '../../parts/below.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { homeOf } from './talk.js';
import { announce } from '../notices.js';

const WANTS = {
  command: 'wants to run a command',
  edit: 'wants to change',
  read: 'wants to read',
  web: 'wants to open a web page',
  tool: 'wants to use a tool',
};
const SHORT_REASON = 120; // a longer one stands below the heading
const UNKNOWN = 'OpenTeam cannot tell what this changes';
let moreOpen = false; // whoever opened "more" once finds it open in the next card
// What the server knows about taking it back, in a few words. Without `detail.undo` it knows nothing and says nothing.
// Of a command or a tool only the changes to files that a copy is kept of can be taken back.
const NEVER = 'Cannot be undone by OpenTeam.';
const undone = ({ kind, detail }) =>
  detail.undo === undefined
    ? ''
    : !detail.undo || kind === 'web'
      ? NEVER
      : kind === 'edit'
        ? 'Can be undone, under Changes.'
        : 'Only its changes to files OpenTeam keeps can be undone.';
const careful = (words) => h('p', { class: 'careful' }, icon('warn'), words);
const code = (text) => h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(text)));

// A part was cut or taken out as a secret. The yes is possible only here, once all of it is on the screen.
function whole(a, yes, problem) {
  const box = h('div', { class: 'whole' }, h('p', { class: 'quiet small', role: 'status' }, 'Loading all of it…'));
  const parts = (text) =>
    h(
      'pre',
      { tabindex: '0', dir: 'ltr' },
      h(
        'code',
        {},
        text.map(([piece, secret]) =>
          secret ? h('mark', { title: 'Looks like a secret' }, visible(piece)) : visible(piece),
        ),
      ),
    );
  const cut = () =>
    box.replaceChildren(
      careful('A part of this is not shown here. To allow it, open OpenTeam on the computer it runs on.'),
      ...['command', 'path', 'diff', 'input'].filter((k) => a.detail[k]).map((k) => parts([[a.detail[k], false]])),
    );
  for (const b of yes) b.hidden = true;
  if (app.me?.device) {
    cut();
    return box;
  }
  api(`/api/approvals/${a.id}/original`).then(
    (all) => {
      box.replaceChildren(
        careful(
          'This is all of it, as it would be done. What looks like a secret is marked. It is shown only on this computer and not saved.',
        ),
        ...Object.entries(all)
          .filter(([k]) => !['step', 'why', 'typed', 'does', a.kind === 'command' ? 'title' : ''].includes(k))
          .map(([, text]) => parts(text)),
      );
      for (const b of yes) b.hidden = false;
    },
    (error) => {
      cut();
      if (error.code !== 'only_here') {
        problem.textContent = error.message;
        problem.hidden = false;
      }
    },
  );
  return box;
}

// Under "Waits for you" the card stands with others: `place` says where the work is, `title` names the heading, and `leave()` takes the card
// away at once and gives { done, back } for when the server has answered.
export function approvalCard(a, many, { place = homeOf(a.room)?.room, title = 'asks-title', leave = null } = {}) {
  const { detail } = a;
  const early = unread();
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const here = !app.me?.device;

  /* what may be changed before it is allowed */
  const shown = detail.command && !detail.hidden ? code(detail.command) : '';
  const edited =
    detail.command && !detail.hidden && a.scopes.includes('edit')
      ? h('textarea', {
          class: 'mono',
          rows: Math.min(8, detail.command.split('\n').length + 1),
          spellcheck: 'false',
          'aria-label': 'Command',
          hidden: true,
        })
      : null;
  const edit = edited
    ? plainButton('Edit the command', () => {
        edited.hidden = !edited.hidden;
        shown.hidden = !edited.hidden;
        edit.textContent = edited.hidden ? 'Edit the command' : 'Keep the original';
        once.textContent = edited.hidden ? 'Allow once' : 'Run this instead';
        if (edited.hidden) edited.value = detail.command;
        else edited.focus();
      })
    : '';
  if (edited) edited.value = detail.command;

  /* the answer */
  const why = h('textarea', { rows: 2, maxlength: 500, dir: 'auto' });
  const whyNot = h(
    'div',
    { class: 'why-not', id: `why-${a.id}`, hidden: true },
    field(`Tell ${label(a.seat)} why not (optional)`, why),
  );
  const sayWhy = plainButton(
    'Don’t allow, and say why…',
    () => {
      whyNot.hidden = !whyNot.hidden;
      sayWhy.setAttribute('aria-expanded', String(!whyNot.hidden));
      if (!whyNot.hidden) why.focus();
    },
    { class: 'first', 'aria-expanded': 'false', 'aria-controls': `why-${a.id}` },
  );
  whyNot.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      sayWhy.click();
      sayWhy.focus();
    }
  });
  let going = false;
  const decide = (allow, scope) => async (e) => {
    if (going || early(e)) return;
    going = true;
    card.setAttribute('aria-busy', 'true');
    problem.hidden = true;
    const gone = leave?.();
    try {
      await api(
        `/api/approvals/${a.id}`,
        {
          allow,
          scope,
          note: allow || whyNot.hidden ? undefined : why.value.trim() || undefined,
          edited: allow && edited && !edited.hidden ? edited.value : undefined,
        },
        { patience: 30000 },
      );
      const room = homeOf(a.room);
      if (room)
        room.approvals = room.approvals.map((x) => (x.id === a.id ? { ...x, state: allow ? 'allowed' : 'denied' } : x));
      announce(allow ? 'Allowed.' : 'Not allowed.');
      if (gone) await gone.done();
      else {
        hooks.refresh();
        hooks.redraw();
      }
    } catch (error) {
      gone?.back();
      problem.textContent = error.message;
      problem.hidden = false;
      problem.scrollIntoView({ block: 'nearest' });
      if (error.code === 'too_late') hooks.refresh();
    }
    going = false;
    card.removeAttribute('aria-busy');
  };
  const once = mainButton('Allow once', decide(true, 'once'));
  const task =
    a.scopes.includes('run') && here
      ? button(a.kind === 'edit' ? 'Allow all changes in this task' : 'Allow it for this task', decide(true, 'run'))
      : '';
  const every =
    a.scopes.includes('every') && here
      ? h(
          'div',
          {},
          linkButton(
            h('span', {}, 'Allow this every time for “', h('bdi', {}, detail.routine?.name), '”'),
            decide(true, 'every'),
          ),
          h(
            'p',
            { class: 'quiet small' },
            'Only this very command. You can take it back in this routine, under Routines in the list.',
          ),
        )
      : '';
  // For longer: a kind of command, or a tool, for this conversation or this project. Only here, and never for what OpenTeam warns about.
  const keep = (scope, words, where) =>
    h(
      'div',
      {},
      linkButton(
        h('span', {}, `Always allow “`, h('bdi', { class: 'mono' }, words), `” ${where}`),
        decide(true, scope),
      ),
    );
  const always =
    detail.always && here
      ? ['room', 'project']
          .filter((s) => a.scopes.includes(s))
          .map((s) =>
            keep(
              s,
              detail.always.kind === 'command' ? `${detail.always.words} …` : detail.always.words,
              s === 'room' ? 'in this conversation' : 'in this project',
            ),
          )
      : [];
  const all = detail.hidden ? whole(a, [once, task, every].filter(Boolean), problem) : '';

  // The member's reason is its own claim: it is quoted under the member's name, and what OpenTeam knows stands below it.
  const reason = detail.why && detail.why !== a.title && detail.why !== detail.command ? visible(detail.why) : '';
  // Never where OpenTeam warns: the large words are then its own.
  const headed =
    reason &&
    reason.length <= SHORT_REASON &&
    !reason.includes('\n') &&
    !(detail.alarm || detail.outside || detail.secret || detail.host);
  const wants = `${label(a.seat)} ${WANTS[a.kind] ?? WANTS.tool}`;
  const subject = h('span', { class: 'mono' }, visible(a.title));
  const says = () => [`${label(a.seat)} says: “`, h('bdi', {}, reason), '”'];
  const touches = `${detail.touches ?? UNKNOWN}${a.kind === 'edit' && !detail.outside && place?.project && !leave ? ` in ${place.project}` : ''}.`;
  // Under "Waits for you" (`leave`) the project stands over the card, so it is not said again.
  const where = place?.project
    ? [leave ? '' : place.project, place.copy ? 'a separate copy' : place.branch, detail.folder].filter(Boolean)
    : [];
  const folded = !!detail.fold && !!shown; // the server says which command may wait out of sight

  const more = !(folded || edit || task || every || always.length)
    ? ''
    : h(
        'details',
        {
          class: 'more',
          open: moreOpen,
          ontoggle: (e) => {
            moreOpen = e.currentTarget.open;
          },
        },
        h('summary', {}, folded ? 'Show the command' : 'More choices'),
        h(
          'div',
          { class: 'stacked' },
          folded ? [shown, edited ?? ''] : '',
          edit || task ? h('div', { class: 'acts left' }, edit, task) : '',
          every,
          always,
          always.length
            ? h(
                'p',
                { class: 'quiet small' },
                'Only for this kind of command or tool, and only while you alone write here. You take it back under Settings, Projects.',
              )
            : '',
        ),
      );

  const inner = h(
    'div',
    { class: 'inner', tabindex: '0', role: 'region', 'aria-label': 'What will happen' },
    detail.alarm ? careful(touches) : h('p', {}, touches),
    detail.outside
      ? careful(
          'This file is outside the project, hidden, tells agents what to do, or runs by itself later. Look twice.',
        )
      : '',
    detail.danger ? careful(`${visible(detail.danger)}. It asks each time, in every mode. Look twice.`) : '',
    detail.hooks
      ? careful(
          `Sending ${detail.branch ? `“${visible(detail.branch)}”` : 'this'} starts programs of the repository: ${visible(detail.hooks.join(', '))}. It asks each time.`,
        )
      : '',
    detail.secret
      ? careful(
          'It names a file that looks like it holds keys or passwords. Allow it only if you know why it has to leave.',
        )
      : '',
    detail.host ? careful(`It connects to ${visible(detail.host)}.`) : '',
    detail.typed ? h('p', {}, visible(detail.typed)) : '',
    headed && a.kind !== 'command' ? h('p', { class: 'quiet small' }, wants, ' ', subject) : '',
    reason && !headed ? h('p', { dir: 'auto' }, says()) : '',
    a.kind === 'web' && !detail.hidden && (detail.url || detail.query) ? code(detail.url || detail.query) : '',
    all,
    folded ? '' : [shown, edited ?? ''],
    detail.diff && !detail.hidden ? diffView(detail.diff) : '',
    detail.input && !detail.hidden ? code(detail.input) : '',
    more,
    h(
      'p',
      { class: 'quiet small' },
      where.length ? `In ${where.join(', ')}. ` : '',
      `Asked ${since(a.at)}. Without an answer by ${clock.format(a.until * 1000)} it is not done.`,
    ),
    problem,
  );
  const card = h(
    'section',
    { class: 'yours-card decides', role: 'group', 'aria-labelledby': title },
    h(
      'header',
      {},
      icon('hand'),
      h('h2', { id: title, tabindex: '-1' }, headed ? says() : [wants, a.kind === 'command' ? '' : [' ', subject]]),
      h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : ''),
    ),
    inner,
    undone(a) ? h('p', { class: 'undo quiet small' }, undone(a)) : '',
    whyNot,
    h('div', { class: 'acts' }, sayWhy, below(inner), button('Don’t allow', decide(false)), once),
    h('p', { class: 'key-hint quiet' }, h('kbd', {}, 'A'), ', then ', h('kbd', {}, '↵'), ' to allow'),
  );
  return card;
}
