// A separate copy: save its work on the branch, remove it without losing what was not saved, and bring it back for two weeks.
import { h } from '../../../parts/element.js';
import { busy, button } from '../../../parts/button.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { bones, caution, failed } from '../../../parts/notice.js';
import { form } from '../../../parts/field.js';
import { count, date } from '../../../parts/words.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { announce } from '../../notices.js';

const place = (room) => `/api/rooms/${encodeURIComponent(room.id)}/copy`;
const UNDO_S = 60;

export function saveCopy(room) {
  dialog(
    'Save the work on its branch?',
    form(
      async (data) => {
        await api(place(room), { do: 'save', message: data.get('message')?.trim() || undefined });
        close();
        hooks.refresh();
      },
      h('p', {}, `All changes in the copy are committed on ${room.branch}. Nothing is sent anywhere.`),
      h(
        'label',
        { class: 'f' },
        'Message of the commit (optional)',
        h('input', { name: 'message', maxlength: 200, autocomplete: 'off' }),
      ),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Save on the branch')),
    ),
  );
}

// What leaves with the copy is said before, from what is in it now.
function said(seen) {
  if (seen.blocked) return [caution(seen.blocked)];
  const names = seen.files;
  return [
    seen.count
      ? [
          caution(
            `${count(seen.count, 'file')} ${seen.count === 1 ? 'is' : 'are'} not saved on ${seen.branch}. OpenTeam keeps ${seen.count === 1 ? 'it' : 'them'} for ${seen.days} days, and you can bring the copy back. Files that git ignores are not kept.`,
          ),
          h(
            'ul',
            { class: 'names' },
            names.map((n) => h('li', {}, h('code', { dir: 'ltr' }, n))),
            seen.count > names.length ? h('li', { class: 'quiet' }, `and ${seen.count - names.length} more`) : '',
          ),
        ]
      : h('p', {}, `Everything in the copy is saved on ${seen.branch}.`),
    seen.checks.length
      ? h(
          'p',
          {},
          `${seen.checks.length === 1 ? 'The check' : 'The checks'} running there, ${seen.checks.join(', ')}, will be stopped.`,
        )
      : '',
    h(
      'p',
      {},
      `The branch stays${seen.commits ? ` with its ${count(seen.commits, 'commit')}` : ''}. This conversation cannot go on until you bring the copy back.`,
    ),
  ];
}

export async function removeCopy(room) {
  const body = h(
    'form',
    { method: 'dialog', onsubmit: (e) => e.preventDefault() },
    bones('Looking at what is in the copy', 2),
  );
  dialog('Remove the separate copy?', body);
  let seen;
  try {
    seen = await api(place(room));
  } catch (error) {
    body.replaceChildren(failed(error), h('div', { class: 'acts' }, cancel()));
    return;
  }
  const no = cancel();
  const ok = button(
    'Remove the copy',
    async (e) => {
      const el = e.currentTarget;
      await busy(el, async () => {
        try {
          const done = await api(place(room), { do: 'remove' });
          close();
          hooks.refresh();
          undoNote(room, done);
        } catch (error) {
          body.querySelector('.error')?.remove();
          body.append(h('p', { class: 'error', role: 'alert' }, error.message));
        }
      });
    },
    { class: 'main' },
  );
  body.replaceChildren(
    ...[said(seen), h('div', { class: 'acts' }, no, seen.blocked ? '' : ok)].flat(9).filter(Boolean),
  );
  no.focus();
}

// One minute to change one's mind, in the note over the page. Later the menu still brings it back for two weeks.
function undoNote(room, done) {
  const words = `The copy is removed.${done.kept ? ` ${count(done.kept, 'unsaved file')} kept.` : ''}`;
  const undo = button(
    'Undo',
    (e) =>
      busy(e.currentTarget, async () => {
        try {
          await api(place(room), { do: 'back', id: done.undo });
          hooks.tell('copy');
          hooks.tell('copy-wrong');
          hooks.refresh();
          announce('The copy is back');
        } catch (error) {
          hooks.tell('copy-wrong', error.message);
        }
      }),
    { class: 'low' },
  );
  hooks.tell('copy', words, undo);
  setTimeout(() => {
    if (document.querySelector('#notices [data-key="copy"]')?.dataset.words === words) hooks.tell('copy');
  }, UNDO_S * 1000);
}

export function bringBack(room) {
  const when = date.format(room.removal.until * 1000);
  return {
    title: 'Bring the copy back',
    about: `Kept until ${when}${room.removal.count ? `, with ${count(room.removal.count, 'unsaved file')}` : ''}`,
    icon: 'again',
    act: async () => {
      try {
        const done = await api(place(room), { do: 'back', id: room.removal.id });
        hooks.refresh();
        announce(
          done.stays.length
            ? `The copy is back. ${count(done.stays.length, 'file')} stayed as the branch has them.`
            : 'The copy is back',
        );
      } catch (error) {
        hooks.tell('copy-wrong', error.message);
      }
    },
  };
}
