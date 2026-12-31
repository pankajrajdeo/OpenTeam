// The events of the server, and whether it can be reached.
import { app } from './state.js';
import { hooks } from './hooks.js';
import { api } from './server.js';

const EVENTS = ['message', 'turn', 'run', 'room', 'notice', 'task', 'step', 'approval', 'text'];

let source = null;
let last = null; // the event after which it goes on
let retry = null;
let on = null;

// on: { event(type, data), up(), down() }
export function listen(what) {
  on = what;
  connect();
}

export function hush() {
  source?.close();
  source = null;
  clearTimeout(retry);
}

export function connect() {
  if (!on) return;
  hush();
  const mine = (source = new EventSource(`/api/events${last ? `?after=${encodeURIComponent(last)}` : ''}`));
  const came = (event) => {
    if (event.lastEventId) last = event.lastEventId;
    let data = null;
    try {
      data = JSON.parse(event.data);
    } catch {
      /* then everything is read again */
    }
    on.event(event.type, data);
  };
  for (const type of EVENTS) mine.addEventListener(type, came);
  hooks.stream(mine);
  mine.onopen = () => {
    app.online = true;
    on.up();
  };
  mine.onerror = () => {
    down();
    if (mine.readyState !== EventSource.CLOSED) return; // the browser tries again by itself
    retry = setTimeout(async () => {
      try {
        await api('/api/state');
      } catch (error) {
        if (error.status === 401) return;
      }
      connect();
    }, 3000);
  };
}

function down() {
  app.online = false;
  on?.down();
}

window.addEventListener('offline', () => {
  if (source) {
    hush();
    down();
  }
});
window.addEventListener('online', () => {
  if (app.online === false) connect();
});
hooks.reconnect = () => {
  if (source) connect();
};
