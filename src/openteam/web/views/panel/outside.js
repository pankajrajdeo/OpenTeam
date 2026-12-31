// Open a file or the folder of the project in an editor that is installed on this computer: Visual Studio Code, Cursor, Zed, JetBrains,
// Xcode and more. The server says which ones there are and remembers the last one used for each project; Cmd Option O (Ctrl Alt O) opens
// the file in view in that one. Only on the computer that runs OpenTeam.
import { $ } from '../../parts/element.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';

const MAC = /Mac|iP/.test(navigator.platform);
export const OPEN_KEY = MAC ? '⌥ ⌘ O' : 'Ctrl Alt O';
const known = new Map(); // conversation -> { editors, chosen, at }
const TTL = 60_000;
let viewing = null; // the file that is in view, and the place where it is shown

export const view = (target, box) => {
  viewing = { target, box };
};

export async function editorsOf(room) {
  const old = known.get(room);
  if (old && Date.now() - old.at < TTL) return old;
  if (app.me?.device) return { editors: [], chosen: null };
  try {
    const got = await api(`/api/rooms/${encodeURIComponent(room)}/editors`);
    known.set(room, { ...got, at: Date.now() });
  } catch {
    known.set(room, { editors: [], chosen: null, at: Date.now() });
  }
  return known.get(room);
}

async function openIn(editor, target) {
  const room = target.room;
  try {
    await api('/api/open', {
      what: 'app',
      app: editor.id,
      room,
      ...(target.path && !target.folder && { path: target.path, tree: 1, ...(target.secret && { secret: 1 }) }),
      ...(target.line && { line: target.line }),
    });
    known.set(room, { ...known.get(room), chosen: editor.id, at: Date.now() });
    $('announce').textContent = `Opened in ${editor.name}.`;
  } catch (error) {
    $('announce').textContent = error.message;
  }
}

// Menu items for a file ('file') or the folder of the project ('folder'). Read from what is known: ask `editorsOf` first.
export function editorItems(target, kind = 'file') {
  const { editors = [], chosen = null } = known.get(target.room) ?? {};
  if (!editors.length || (kind === 'file' && target.key && !target.secret)) return [];
  const aim = kind === 'folder' ? { ...target, folder: true } : target;
  const first = editors.find((e) => e.id === chosen) ?? editors[0];
  const word = kind === 'folder' ? 'the folder' : 'the file';
  return [
    {
      title: `Open ${word} in ${first.name}`,
      icon: 'compose',
      keys: kind === 'file' ? OPEN_KEY : '',
      act: () => openIn(first, aim),
    },
    ...(editors.length > 1
      ? [
          {
            title: 'Open in…',
            icon: 'compose',
            more: () => editors.map((e) => ({ title: e.name, checked: e.id === first.id, act: () => openIn(e, aim) })),
          },
        ]
      : []),
  ];
}

document.addEventListener('keydown', async (e) => {
  if (
    e.code !== 'KeyO' ||
    !e.altKey ||
    !(e.metaKey || e.ctrlKey) ||
    e.shiftKey ||
    !viewing?.box.isConnected ||
    !viewing.target.path
  )
    return;
  e.preventDefault();
  const { target } = viewing;
  const { editors, chosen } = await editorsOf(target.room);
  const one = editors.find((x) => x.id === chosen) ?? editors[0];
  if (!one) return;
  openIn(one, target);
});
