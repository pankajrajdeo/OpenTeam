// The tabs of the panel, in their order, and what else can be shown in it.
import { hooks } from '../../app/hooks.js';
import { app } from '../../app/state.js';
import { rooms } from '../conversation/talk.js';
import { changed, lookAgain, workRoom } from './changed.js';
import { changesPanel } from './changes.js';
import { crewPanel } from './crew.js';
import { allFiles, filesPanel } from './files.js';
import './thread.js';

const work = () => workRoom()?.room.id;
hooks.panelTabs = [
  // Counted while the panel is open, so that a closed one asks nothing.
  { id: 'changes', words: 'Changes', offered: () => !!work() || app.panel?.tab === 'changes', count: () => { if (app.panel && work()) lookAgain(work()); return changed(work()).found?.files.length; }, open: () => changesPanel(work()),
    some: () => rooms().some((r) => r.steps?.some((s) => s.kind === 'edit' && s.state === 'done')) },
  { id: 'files', words: 'Files', count: () => allFiles().length, open: filesPanel },
  { id: 'crew', words: 'Crew', count: () => new Set(rooms().flatMap((r) => r.seats.map((s) => s.name))).size, open: crewPanel },
];
