// The tabs of the panel, in their order. The overview is always there; the others are open once they were looked at, until they are closed.
import { hooks } from '../../app/hooks.js';
import { app } from '../../app/state.js';
import { changed, workRoom } from './changed.js';
import { changesPanel } from './changes.js';
import { crew, teamPanel } from './team.js';
import { allFiles, filesPanel } from './files.js';
import { overviewPanel } from './overview.js';
import { terminalCount, terminalHere, terminalPanel } from './terminal.js';
import './thread.js';

const work = () => workRoom()?.room.id;
hooks.panelTabs = [
  { id: 'overview', words: 'Overview', fixed: true, open: overviewPanel },
  {
    id: 'changes',
    words: 'Changes',
    icon: 'diff',
    offered: () => !!work() || app.panel?.tab === 'changes',
    value: () => changed(work()).found?.files.length,
    open: () => changesPanel(work()),
  },
  { id: 'files', words: 'Files', icon: 'folder', value: () => allFiles().length, open: filesPanel },
  { id: 'team', words: 'Team', icon: 'people', value: () => crew().length, open: teamPanel },
  {
    id: 'terminal',
    words: 'Terminal',
    icon: 'command',
    offered: () => terminalHere() && (!!work() || app.panel?.tab === 'terminal'),
    value: terminalCount,
    open: () => terminalPanel(true),
  },
];
