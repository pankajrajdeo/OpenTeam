// What keeps OpenTeam from a folder or its history: why, and what one can press. A folder that it cannot read, or a Mac without
// Apple's command line tools.
import { h } from '../../parts/element.js';
import { busy, button } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';
import { badNote, note } from '../../parts/notice.js';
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
  const again = button('Check again', () => busy(again, () => look(p.name)), {
    class: 'low',
    'aria-label': `Check again whether ${p.name} can be read`,
  });
  const open =
    p.allow && app.me.opens
      ? button('Open System Settings', () => settings().catch((error) => hooks.tell('blocked', error.message)), {
          class: 'low',
        })
      : '';
  return [open, again];
};
// The path stands beside it already, so "this folder" is enough.
export const blockedWords = (p) =>
  !p.allow
    ? p.blocked.replace(`The folder ${p.folder} `, 'This folder ')
    : /click Allow/.test(p.blocked)
      ? 'macOS is probably asking you now whether OpenTeam may read this folder. Click Allow in its question.'
      : 'macOS has not allowed OpenTeam to read this folder. Switch it on for OpenTeam under Files and Folders.';
export const blockedNote = (p) => badNote(blockedWords(p), ...blockedActs(p));

/* ---------- Apple's command line tools: undo, changes and separate copies need git ---------- */

let looking = 0; // while Apple's installer runs, whether git is there yet is asked every few seconds

async function arrived() {
  await hooks.reload().catch(() => {});
  if (app.me.needs_tools) return;
  clearInterval(looking);
  looking = 0;
  hooks.refresh();
  hooks.redraw();
  announce('Apple’s tools are installed');
}

// Nothing where git is there, and nothing on a phone. A press opens Apple's own window; OpenTeam installs nothing itself.
export function toolsActs() {
  if (!app.me?.needs_tools) return '';
  const said = h('p', { class: 'small quiet', role: 'status' }, looking ? WAITING : '');
  const install = button(
    'Install Apple’s tools',
    () =>
      busy(install, async () => {
        try {
          await api('/api/apple-tools', {});
        } catch (error) {
          said.textContent = error.message;
          return;
        }
        said.textContent = WAITING;
        looking ||= setInterval(arrived, 5000);
      }),
    { class: 'low' },
  );
  return h('div', { class: 'acts' }, install, said);
}
const WAITING = 'Press Install in Apple’s window. OpenTeam notices when it is done.';

// A sentence of the server that tells what to type, where the button stands below it: only what is missing is said.
export const beside = (words) =>
  app.me?.device ? words : words.replace(/(tools of Apple are not on this Mac)\. To get them[^]*?press Return/, '$1');

export const toolsNote = () =>
  note(
    'Undo, changes and separate copies need Apple’s command line tools, which are not on this Mac yet.',
    toolsActs(),
  );

export function pickBlocked(el, name) {
  const p = known(name);
  if (!p?.blocked) return;
  pick(
    el,
    'What to do about the folder',
    [
      { text: blockedWords(p) },
      p.allow &&
        app.me.opens && {
          title: 'Open System Settings',
          act: () => settings().catch((error) => hooks.tell('blocked', error.message)),
        },
      { title: 'Check again', act: () => look(name) },
    ].filter(Boolean),
  );
}
