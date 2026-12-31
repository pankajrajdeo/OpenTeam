// The way out of a separate copy: its result comes into the project's own folder. Only the person does this.
import { h } from '../../parts/element.js';
import { button, busy, mainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { failed } from '../../parts/notice.js';
import { named } from '../../parts/path.js';
import { count } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { active, homeOf, rooms } from '../conversation/talk.js';
import { isOpen } from './findings.js';
import { unsettled } from './review.js';
import { todo } from './todo.js';

// What came of it, kept for the panel: { words, conflict, error }.
const outcomes = new Map();
export const outcomeOf = (roomId) => outcomes.get(roomId);

const path = (roomId) => `/api/rooms/${encodeURIComponent(roomId)}/bring`;

// It says before what the person should know: how it was checked, how many findings are open, how many files are not seen.
export function bringButton(roomId, { files: all, base, review }, findings, redraw) {
  const files = all.length;
  const open = findings.filter(isOpen).length;
  const unseen = all.filter((f) => !f.seen).length;
  const check = unsettled(review, findings);
  const { room } = homeOf(roomId) ?? { room: {} };
  const at = rooms().some(active);
  const broken = todo().doubt;
  const doubt = broken || check.must > 0;
  const warn = [
    broken && 'A task failed, or a check of the project fails on the joined work.',
    open && `${count(open, 'finding')} ${open === 1 ? 'is' : 'are'} open.`,
    check.must && `${check.who} said that ${check.must === 1 ? 'it' : `${check.must} of them`} must be repaired.`,
    check.words,
    unseen && `${count(unseen, 'file')} ${unseen === 1 ? 'is' : 'are'} not marked as seen.`,
  ].filter(Boolean);
  const go = () =>
    dialog(
      `Bring ${count(files, 'file')} into ${room.project}?`,
      form(
        async () => {
          try {
            const done = await api(path(roomId), {});
            outcomes.set(roomId, {
              words: done.files.length
                ? `${count(done.files.length, 'file')} came into ${room.project}, on the branch ${done.branch}.`
                : `Everything was in ${room.project} already.`,
            });
          } catch (error) {
            if (error.code !== 'conflict') throw error;
            outcomes.set(roomId, { conflict: true, words: error.message });
          }
          close();
          hooks.refresh();
          redraw();
        },
        h(
          'p',
          {},
          'The changes are joined into ',
          named('branch', base),
          ' in the project’s own folder, as one commit. OpenTeam cannot take that back for you.',
        ),
        warn.length
          ? h(
              'ul',
              { class: 'dots' },
              warn.map((w) => h('li', {}, w)),
            )
          : '',
        h(
          'div',
          { class: 'acts' },
          cancel(),
          h('button', { type: 'submit', class: 'b main' }, doubt ? 'Bring it in anyway' : 'Bring it in'),
        ),
      ),
    );
  return {
    at,
    el: mainButton(doubt ? 'Bring it in anyway…' : 'Bring into the project…', go, {
      disabled: at,
      'aria-describedby': at ? 'bring-why' : null,
    }),
  };
}

// Both sides changed the same lines: the team puts them together in its copy, and then it can be brought in.
export function outcome(roomId, redraw) {
  const one = outcomes.get(roomId);
  if (!one) return '';
  if (!one.conflict)
    return h(
      'div',
      { class: 'note good', role: 'status' },
      h('p', {}, one.words),
      button(
        'Close',
        () => {
          outcomes.delete(roomId);
          redraw();
        },
        { class: 'low', 'aria-label': 'Close this note' },
      ),
    );
  const settle = button(
    'Have your team settle it',
    () =>
      busy(settle, async () => {
        try {
          const done = await api(path(roomId), { settle: true });
          outcomes.set(roomId, {
            words: done.settled
              ? 'The present state of the project is in the copy now, and everything fits. You can bring it in.'
              : 'Your team settles it in its copy. Bring it in when it is done.',
          });
          hooks.refresh();
        } catch (error) {
          settle.after(failed(error));
          return;
        }
        redraw();
      }),
    { class: 'low' },
  );
  return h('div', { class: 'note bad', role: 'alert' }, h('p', {}, one.words), settle);
}
