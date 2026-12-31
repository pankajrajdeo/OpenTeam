// What the page knows. `me` is GET /api/state, `rooms` the list, `talk` the open conversation; the rest is where the person is (`shelf`: the list shows what is archived).
export const app = {
  me: null,
  stateError: null,
  rooms: null,
  roomsError: null,
  limit: 100,
  waiting: [],
  atWork: null, // GET /api/at-work: what goes on, and `items`, what waits for the person
  atWorkError: null,
  answered: new Set(), // keys of items that were just answered here: gone at once, back if the server refuses
  archived: null,
  archivedError: null,
  talk: null,
  talkError: null,
  view: 'list',
  id: null,
  project: null,
  page: '',
  find: '',
  shelf: false,
  jump: null,
  panel: null,
  online: null,
  sending: new Map(), // conversation: what is on its way there
  open: new Set(),
  nodes: new Map(),
  seen: 0,
  pinned: true,
};

export const ready = () =>
  Object.entries(app.me?.harnesses ?? {})
    .filter(([, s]) => s.ok)
    .map(([n]) => n);
// An agent at an address only answers: it has no files here and cannot give work to others.
export const mayLead = (name) => app.me?.harnesses[name]?.kind !== 'url';
export const named = () => app.me?.members ?? [];
