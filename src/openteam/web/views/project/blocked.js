// A folder that OpenTeam cannot read: why, and what one can press.
import { busy, button } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';
import { badNote } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { announce } from '../notices.js';

const known = (name) => app.me.projects.find((p) => p.name === name);
const settings = () => api('/api/open-permissions', {});
async function look(name) {
  await hooks.reload();
  hooks.redraw();
  announce(known(name)?.blocked ? 'OpenTeam still cannot read this folder' : 'OpenTeam can read this folder now');
}

// Only macOS keeps folders back this way, and its settings open only on the computer itself.
export const blockedActs = (p) => {
  const again = button('Check again', () => busy(again, () => look(p.name)), { class: 'low', 'aria-label': `Check again whether ${p.name} can be read` });
  const open = p.allow && app.me.opens ? button('Open System Settings', () => settings().catch((error) => hooks.tell('blocked', error.message)), { class: 'low' }) : '';
  return [open, again];
};
export const blockedWords = (p) => (p.allow ? `${p.blocked}${/click Allow/.test(p.blocked) ? '' : ' Switch the folder on for OpenTeam under Files and Folders.'}` : p.blocked);
export const blockedNote = (p) => badNote(blockedWords(p), ...blockedActs(p));

export function pickBlocked(el, name) {
  const p = known(name);
  if (!p?.blocked) return;
  pick(el, 'What to do about the folder', [
    { text: blockedWords(p) },
    p.allow && app.me.opens && { title: 'Open System Settings', about: 'Switch the folder on for OpenTeam under Files and Folders', act: () => settings().catch((error) => hooks.tell('blocked', error.message)) },
    { title: 'Check again', act: () => look(name) },
  ].filter(Boolean));
}
