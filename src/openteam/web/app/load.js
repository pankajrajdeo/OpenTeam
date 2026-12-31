// Reading what the page shows: the state of OpenTeam, the list and the open conversation.
import { app } from './state.js';
import { api } from './server.js';

// An answer that a later one has overtaken is dropped.
function newest(ask, take) {
  let asked = 0;
  let shown = 0;
  return async () => {
    const mine = ++asked;
    let value = null;
    let error = null;
    try {
      value = await ask();
    } catch (problem) {
      error = problem;
    }
    if (mine < shown) return;
    shown = mine;
    take(value, error);
  };
}

export const readState = newest(
  () => api('/api/state'),
  (me, error) => {
    app.me = me ?? app.me;
    app.stateError = error;
  },
);
export const readRooms = newest(
  () => api(`/api/rooms?limit=${app.limit}`),
  (rooms, error) => {
    app.rooms = rooms ?? app.rooms;
    app.roomsError = error;
    // A message brings an archived conversation back without a word about it.
    if (rooms && app.archived) app.archived = app.archived.filter((x) => !rooms.some((r) => r.id === x.id));
  },
);
export const readWaiting = newest(
  () => api('/api/waiting'),
  (items) => {
    app.waiting = items ?? app.waiting;
  },
);
export const readAtWork = newest(
  () => api('/api/at-work'),
  (found, error) => {
    app.atWork = found ?? app.atWork;
    app.atWorkError = error;
  },
);
export const readArchived = newest(
  () => api('/api/rooms?archived=1&limit=500'),
  (rooms, error) => {
    app.archived = rooms ?? app.archived;
    app.archivedError = error;
  },
);

const talk = newest(
  async () => {
    const { id } = app;
    try {
      return { id, talk: await api(`/api/conversations/${encodeURIComponent(id)}`) };
    } catch (error) {
      return { id, error };
    }
  },
  ({ id, talk: found, error }) => {
    if (app.id !== id) return;
    app.talk = found ?? (error.status === 404 ? null : app.talk);
    app.talkError = error ?? null;
  },
);
export const readTalk = async () => {
  if (app.id) await talk();
};
