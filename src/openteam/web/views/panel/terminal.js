// The Terminal tab of the panel: shells in the folder this conversation works in, on this computer only. What draws them is loaded
// the first time it is opened. Control ` opens the floating terminal, which belongs to a project and not to a conversation.
import { h } from '../../parts/element.js';
import { failed } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { shells, watch } from '../terminal/link.js';
import { workRoom } from './changed.js';

// Until the state is read it is not known to be a phone: the server refuses a phone in any case.
export const terminalHere = () => !app.me?.device;
const roomNow = () => workRoom()?.room ?? null;
export const terminalCount = () => {
  const room = roomNow();
  return room ? [...shells.values()].filter((s) => s.info.room === room.id && s.info.alive).length : 0;
};

const decks = new Map(); // room: its deck, kept while the page lives so that a terminal keeps its screen

async function deckOf(room) {
  if (!decks.has(room.id)) {
    const [{ deck }, { styled }] = await Promise.all([import('../terminal/deck.js'), import('../terminal/screen.js')]);
    await styled();
    decks.set(
      room.id,
      deck({
        key: `room-${room.id}`,
        where: () => ({ room: room.id }),
        mine: (info) => info.room === room.id,
        project: room.project,
        folder: () => room.cwd,
        file: (path, line) => hooks.panels.file?.(room.id, path, line ?? ''),
      }),
    );
  }
  return decks.get(room.id);
}

// `start`: a press opened it, so the first time a terminal opens when there is none.
export function terminalPanel(start = false) {
  const room = roomNow();
  if (!room || !terminalHere()) return;
  hooks.showPanel({
    id: 'terminal',
    title: 'Terminal',
    tab: 'terminal',
    body: 'terminal',
    draw: async (box) => {
      const first = !decks.has(room.id);
      box.classList.add('flush', 'term-view');
      const loading = h('p', { class: 'quiet small term-loading', role: 'status' }, 'Loading the terminal…');
      const late = setTimeout(() => box.append(loading), 300);
      try {
        const made = await deckOf(room);
        clearTimeout(late);
        loading.remove();
        if (!box.isConnected) return;
        box.append(made.el);
        await made.draw();
        if (start && first) await made.start();
        made.focus();
      } catch (error) {
        clearTimeout(late);
        box.replaceChildren(failed(error, () => terminalPanel(start)));
      }
    },
  });
}
hooks.panels.terminal = () => terminalPanel(false);

// The floating terminal: Control ` everywhere, or from the project page and ⌘ K.
hooks.floatTerminal = (project) => {
  if (terminalHere()) import('../terminal/floating.js').then(({ toggleFloating }) => toggleFloating(project));
};
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey && !e.metaKey && !e.altKey && e.code === 'Backquote' && terminalHere()) {
    e.preventDefault();
    hooks.floatTerminal();
  }
});

// The count at the tab follows the terminals.
watch(() => hooks.redraw());
