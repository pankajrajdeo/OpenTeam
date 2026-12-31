// What can be done with a conversation, or with several: one menu for its row in the list and for its head.
import { h } from '../parts/element.js';
import { copied, submitForGood } from '../parts/button.js';
import { cancel, close, dialog } from '../parts/dialog.js';
import { caution } from '../parts/notice.js';
import { form } from '../parts/field.js';
import { pick } from '../parts/menu.js';
import { count } from '../parts/words.js';
import { drafts } from '../app/store.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';
import { readArchived, readRooms } from '../app/load.js';
import { CHAT } from './conversation/talk.js';
import { choosing } from './choosing.js';
import { say, sayBad } from './said.js';
import { fresh, isOpen, markUnread, unseen } from './talks.js';
import { compareItems } from './conversation/branches.js';

const of = (t, what) => `/api/conversations/${encodeURIComponent(t.id)}/${what}`;
const named = (all) => (all.length === 1 ? `“${all[0].name}”` : count(all.length, 'conversation'));

async function again() {
  await Promise.all([readRooms(), readArchived()]);
  hooks.refresh();
  hooks.redraw();
}

/* ---------- rename, in its place ---------- */

let naming = null; // { t, place, el }: the field stands in the list or in the head, and lives through every new drawing

export const nameField = (id, place) => (naming?.place === place && naming.t.ids.includes(id) ? naming.el : null);

export function rename(t, place) {
  const input = h('input', {
    value: t.name,
    maxlength: 80,
    autocomplete: 'off',
    dir: 'auto',
    'aria-label': 'Name of the conversation',
    enterkeyhint: 'done',
  });
  const problem = h('p', { class: 'error', role: 'alert', id: 'naming-problem', hidden: true });
  const el = h('form', { class: 'naming' }, input, problem);
  const me = { t, place, el };
  let going = false;
  const end = () => {
    if (naming !== me) return;
    const held = el.contains(document.activeElement);
    naming = null;
    hooks.redraw();
    if (held)
      (place === 'head'
        ? document.getElementById('more')
        : document.querySelector(`#list a[data-talk="${CSS.escape(t.id)}"]`)
      )?.focus({ preventScroll: true });
  };
  const save = async () => {
    const name = input.value.trim();
    if (going) return;
    if (!name || name === t.name) {
      end();
      return;
    }
    going = true;
    try {
      await api(of(t, 'rename'), { name });
      for (const r of [...(app.rooms ?? []), ...(app.archived ?? []), ...(app.talk?.rooms.map((x) => x.room) ?? [])])
        if (r.id === t.id) r.name = name;
      end();
      again();
    } catch (error) {
      going = false;
      problem.textContent = error.message;
      problem.hidden = false;
      input.setAttribute('aria-describedby', problem.id);
      input.focus();
    }
  };
  el.addEventListener('submit', (e) => {
    e.preventDefault();
    save();
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      end();
    }
  });
  input.addEventListener('blur', () => {
    if (el.isConnected) save();
  });
  naming = me;
  hooks.redraw();
  input.focus();
  input.select();
}

/* ---------- pin, archive, export, delete ---------- */

// One after the other, so that what is refused is said for that one and the rest is done.
async function each(all, work) {
  const refused = [];
  const done = [];
  for (const t of all)
    try {
      await work(t);
      done.push(t);
    } catch (error) {
      refused.push([t, error]);
    }
  if (refused.length)
    sayBad(
      refused.length === 1
        ? `“${refused[0][0].name}”: ${refused[0][1].message}`
        : `${count(refused.length, 'conversation')} stayed as they were. ${refused[0][1].message}`,
    );
  return done;
}

async function pin(t, on) {
  await each([t], () => api(of(t, 'shelf'), { pinned: on }));
  again();
}

export async function archive(all, on) {
  const done = await each(all, (t) => api(of(t, 'shelf'), { archived: on }));
  if (done.length === all.length)
    say(`${on ? 'Archived' : 'Brought back'}: ${named(done)}.`, async () => {
      await each(done, (t) => api(of(t, 'shelf'), { archived: !on, ...(on && t.pinned ? { pinned: true } : {}) }));
      again();
    });
  await again();
}

export async function exportAll(all) {
  const done = await each(all, async (t) => {
    const { name, text } = await api(of(t, 'export'));
    const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }));
    h('a', { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    if (all.length > 1)
      await new Promise((go) => {
        setTimeout(go, 250);
      }); // a browser drops downloads that come at one moment
  });
  if (done.length && done.length === all.length)
    say(`Exported: ${named(done)}. ${done.length === 1 ? 'The file is' : 'The files are'} in your downloads.`);
}

const SHOWN = 6;
export function remove(all) {
  const one = all.length === 1;
  const busy = all.some((t) => ['running', 'queued', 'needs_input'].includes(t.state));
  dialog(
    one ? 'Delete this conversation?' : `Delete ${count(all.length, 'conversation')}?`,
    form(
      async () => {
        const left = [];
        for (const t of all)
          try {
            await api(of(t, 'delete'), {});
            drafts.set(t.id, '');
          } catch (error) {
            left.push(error.message);
          }
        if (left.length === all.length) throw new Error(left[0]);
        close();
        choosing.end();
        if (all.some(isOpen)) location.hash = matchMedia('(max-width: 700px)').matches ? '' : 'new';
        if (left.length) sayBad(`${count(left.length, 'conversation')} could not be deleted. ${left[0]}`);
        again();
      },
      one
        ? [
            h('p', {}, `“${all[0].name}” and everything said in it are removed from this computer.`),
            caution(`This cannot be undone.${busy ? ' The work in it is stopped.' : ''}`),
          ]
        : h(
            'div',
            {},
            h(
              'ul',
              { class: 'goes' },
              all.slice(0, SHOWN).map((t) => h('li', { class: 'cut', dir: 'auto' }, t.name)),
              all.length > SHOWN ? h('li', { class: 'quiet' }, `and ${all.length - SHOWN} more`) : '',
            ),
            h('p', {}, 'They and everything said in them are removed from this computer.'),
            caution(`This cannot be undone.${busy ? ' The work in them is stopped.' : ''}`),
          ),
      h(
        'div',
        { class: 'acts' },
        cancel(),
        submitForGood(one ? 'Delete conversation' : `Delete ${count(all.length, 'conversation')}`),
      ),
    ),
  );
}

/* ---------- again, by itself ---------- */

// The form of a new routine, filled from what this conversation was asked. Nothing is saved or run before the person saves it there.
export async function doAgain(room) {
  try {
    const [found, { editRoutine }] = await Promise.all([
      api(`/api/conversations/${encodeURIComponent(room)}/again`),
      import('./settings/routine.js'),
    ]);
    editRoutine(found, async () => {
      await hooks.reload();
      hooks.refresh();
      say('Routine added. It stands under Routines, in the list.');
    });
  } catch (error) {
    sayBad(error.message);
  }
}

/* ---------- the rest ---------- */

async function copyLink(t) {
  if (await copied(`${location.origin}/#room=${encodeURIComponent(t.id)}`)) say('Link copied.');
  else sayBad('The link could not be copied. Open the conversation and copy it from the address bar.');
}

// The same conversation goes on in the chat app too: its last result is sent there, to the person's own chat.
async function share(t, where) {
  const on = !t.main.in_chat;
  const done = await each([t], () => api(`/api/rooms/${encodeURIComponent(t.id)}/share`, { on }));
  if (done.length) say(on ? `It is in ${where} now.` : `It is no longer shown in ${where}.`);
  again();
}

// `place` is "list" or "head": where the new name is written. `at` is where the pointer is, for a right click.
export function talkMenu(anchor, t, place, at) {
  const here = !app.me?.device; // a phone cannot delete, and shares nothing
  const chat = t.main.in_chat ?? app.me?.chats?.[0];
  const unread = fresh(t) || unseen(t);
  pick(
    anchor,
    `What to do with “${t.name}”`,
    [
      { title: 'Rename', icon: 'edit', keys: 'F2', act: () => rename(t, place) },
      t.archived ? null : { title: t.pinned ? 'Unpin' : 'Pin to the top', icon: 'pin', act: () => pin(t, !t.pinned) },
      {
        title: unread ? 'Mark as read' : 'Mark as unread',
        icon: 'unread',
        off: ['running', 'queued', 'needs_input'].includes(t.state),
        act: async () => {
          await each([t], () => markUnread(t, !unread));
          again();
        },
      },
      { title: 'Copy link', icon: 'copy', act: () => copyLink(t) },
      { title: 'Export conversation', icon: 'save', act: () => exportAll([t]) },
      // Only the conversation on the screen can be printed. The wait lets the menu close first.
      place === 'head' ? { title: 'Print…', icon: 'read', act: () => setTimeout(() => print(), 0) } : null,
      here && ['done', 'partial'].includes(t.state)
        ? { title: 'Repeat on a schedule…', icon: 'repeat', act: () => doAgain(t.id) }
        : null,
      ...(here && isOpen(t) ? compareItems() : []),
      chat && here && !(t.main.in_chat && !t.main.shared)
        ? {
            title: t.main.in_chat ? `Stop showing it in ${CHAT[chat]}` : `Continue in ${CHAT[chat]}`,
            icon: 'say',
            act: () => share(t, CHAT[chat]),
          }
        : null,
      place === 'list' ? { title: 'Select', icon: 'select', act: () => choosing.begin(t.id) } : null,
      {
        title: t.archived ? 'Bring back' : 'Archive',
        icon: t.archived ? 'back-up' : 'archive',
        act: () => archive([t], !t.archived),
      },
      ...(here ? [{ line: true }, { title: 'Delete…', icon: 'trash', bad: true, act: () => remove([t]) }] : []),
    ],
    at,
  );
}
