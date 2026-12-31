// Settings > General > This computer: the backups, putting one back, and the space that OpenTeam uses. Routes that the server
// does not have (404) leave the rows out.
import { h } from '../../parts/element.js';
import { busy, button } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { bones, caution } from '../../parts/notice.js';
import { form } from '../../parts/field.js';
import { capital, clock, count, date, list, since, size } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { announce } from '../notices.js';
import { act, line, source, undo, wrongAt } from './page.js';

const backups = source('/api/backups');
const storage = source('/api/storage');
export const readBackups = () => Promise.all([backups.load(), storage.load()]);

const KINDS = {
  auto: 'daily',
  manual: 'made by you',
  'before-restore': 'before a restore',
  'before-delete': 'before deleting',
  imported: 'from a file',
};
const stamp = (at) => `${date.format(at * 1000)}, ${clock.format(at * 1000)}`;

/* ---------- backing up ---------- */

function about(data) {
  if (data.failed)
    return `The last automatic backup failed: ${data.failed.why}${data.failed.next ? ` ${data.failed.next}` : ''}`;
  if (!data.last) return 'No backup yet. OpenTeam makes one a day once there is something to keep.';
  return [
    `Last backup ${since(data.last.at)}, ${size(data.last.size)}. One a day is kept for two weeks, then one a week for two months, in `,
    h('code', { dir: 'ltr' }, data.folder),
    '.',
  ];
}

function backUp(data) {
  return button(
    'Back up now',
    (e) =>
      busy(e.currentTarget, async () => {
        await act('backup', () => api('/api/backups', {}), readBackups);
        const now = backups.data?.last;
        if (now) announce(`Backup made, ${size(now.size)}`);
      }),
    { class: 'low', 'data-key': 'backup', disabled: data.making || undefined },
  );
}

/* ---------- putting one back ---------- */

function restoreDialog(data) {
  const choose = h(
    'select',
    { name: 'name', id: 'restore-which' },
    data.backups.map((b) =>
      h('option', { value: b.name }, `${stamp(b.at)}, ${KINDS[b.kind] ?? b.kind}, ${size(b.size)}`),
    ),
  );
  dialog(
    'Put a backup back?',
    form(
      async (fields) => {
        const done = await api('/api/backups/restore', { name: fields.get('name') });
        close();
        await Promise.all([hooks.reload(), readBackups()]);
        hooks.refresh();
        undo(`Put back the backup of ${stamp(done.at)}.`, async () => {
          await api('/api/backups/restore', { name: done.before });
          await Promise.all([hooks.reload(), readBackups()]);
          hooks.refresh();
        });
      },
      caution(
        'Conversations, memory and settings go back to how they were then. What happened since is replaced, after OpenTeam has made a backup of now, so that you can go back. Who may sign in and write stays as it is now.',
      ),
      h('div', { class: 'f' }, h('label', { for: 'restore-which' }, 'Backup'), choose),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Put this backup back')),
    ),
  );
}

function restoreRow(data) {
  if (!data.backups.length) return '';
  const work = data.work;
  return line(
    'Put a backup back',
    work
      ? `Not now: ${count(work, 'conversation')} ${work === 1 ? 'is' : 'are'} at work. Try again when they are done.`
      : 'Brings back conversations, memory and settings as they were. A backup of now is made first.',
    button('Put a backup back…', () => restoreDialog(data), { class: 'low', disabled: work > 0 || undefined }),
  );
}

/* ---------- the space that OpenTeam uses ---------- */

async function freeDialog() {
  const body = h(
    'form',
    { method: 'dialog', onsubmit: (e) => e.preventDefault() },
    bones('Looking at what can be taken out', 2),
  );
  dialog('Free up space?', body);
  let seen;
  try {
    seen = await api('/api/storage/reclaim', { dry: true });
  } catch (error) {
    body.replaceChildren(
      h('p', { class: 'error', role: 'alert' }, error.message),
      h('div', { class: 'acts' }, cancel()),
    );
    return;
  }
  const nothing = seen.freed < 1e6 && seen.empty < 1e6;
  const [no, stay] = [cancel(), button('Close', close)];
  const parts = [
    `the output of ${count(seen.steps, 'finished step')} in conversations that were quiet for ${storage.data.old_days} days`,
    seen.checks ? `the output of ${count(seen.checks, 'old check')}` : '',
    seen.news ? `${count(seen.news, 'old live update')}` : '',
  ].filter(Boolean);
  const go = button(
    'Free up space',
    (e) =>
      busy(e.currentTarget, async () => {
        try {
          const done = await api('/api/storage/reclaim', { dry: false });
          await Promise.all([readBackups(), hooks.reload()]);
          const now = `OpenTeam’s data take ${size(done.size_after ?? done.size)} now.`;
          announce(now);
          if (!done.why) return close();
          body.replaceChildren(h('p', {}, `${now} ${done.why}`), h('div', { class: 'acts' }, cancel()));
        } catch (error) {
          body.querySelector('.error')?.remove();
          body.append(h('p', { class: 'error', role: 'alert' }, error.message));
        }
      }),
    { class: 'main' },
  );
  const shown = [
    nothing
      ? h('p', {}, `There is nothing to take out yet. OpenTeam’s data take ${size(seen.size)}.`)
      : [
          h(
            'p',
            {},
            `OpenTeam’s data take ${size(seen.size)}. ${capital(list(parts))} can go: about ${size(seen.freed)}.${seen.empty >= 1e6 ? ` ${size(seen.empty)} that is free in it already is given back to the disk.` : ''}`,
          ),
          h('p', {}, 'Conversations, answers, changes and steps that failed stay.'),
          storage.data.work
            ? caution('Making the file smaller waits until nobody is at work. The output is taken out now.')
            : '',
        ],
    h('div', { class: 'acts' }, nothing ? stay : [no, go]),
  ];
  body.replaceChildren(...shown.flat(9).filter(Boolean));
  (nothing ? stay : no).focus();
}

function roomRow(data) {
  return line(
    'Space that OpenTeam uses',
    `Conversations and settings take ${size(data.size)}. ${size(data.free)} is free on this disk.`,
    button('Free up space…', freeDialog, { class: 'low' }),
  );
}

/* ---------- the rows ---------- */

export function backupRows() {
  if (backups.error?.status === 404) return '';
  if (!backups.data)
    return backups.error
      ? line('Backups', `They could not be read: ${backups.error.message}`)
      : line('Backups', 'Looking…');
  const data = backups.data;
  return [
    line('Backups', about(data), backUp(data)),
    wrongAt('backup'),
    restoreRow(data),
    wrongAt('restore'),
    storage.data ? roomRow(storage.data) : '',
  ];
}
