// The terminals of this page and their one connection to the server. A terminal is a shell on this computer; the server keeps its
// output, so a reload or a lost connection picks up where it was. Output comes over GET /api/terminals/out, keys go by POST.
// Nothing of xterm is loaded here, so that the panel's tabs can count terminals without it.
import { api } from '../../app/server.js';

const KEY = 'openteam.terminal-page.1';
const HAD = 'openteam.terminals.1';
const session = {
  get: (k) => {
    try {
      return sessionStorage.getItem(k);
    } catch {
      return null;
    }
  },
  set: (k, v) => {
    try {
      if (v) sessionStorage.setItem(k, v);
      else sessionStorage.removeItem(k);
    } catch {
      /* storage is off */
    }
  },
};

// The key of this page: the server gives a terminal only to the page that opened it. A reload keeps it, another tab makes its own.
const bytes = crypto.getRandomValues(new Uint8Array(18));
export const page =
  session.get(KEY) ??
  btoa(String.fromCharCode(...bytes)).replace(/[+/=]/g, (c) => ({ '+': '-', '/': '_', '=': '' })[c]);
session.set(KEY, page);

// id: { info, offset, write(bytes) | null, held: [Uint8Array] } — info as the server tells it
export const shells = new Map();
const watchers = new Set();
let source = null;
let state = 'off'; // off | joining | on | lost
let again = 0;
let lostSince = 0;

export const linkState = () => (state === 'lost' && Date.now() - lostSince > 3000 ? 'lost' : 'on');
export const watch = (fn) => {
  watchers.add(fn);
  return () => watchers.delete(fn);
};
const tell = () => {
  session.set(HAD, shells.size ? '1' : null);
  for (const fn of [...watchers]) fn();
};

const decoded = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

function out({ id, from, data }) {
  const one = shells.get(id);
  if (!one) return;
  const all = decoded(data);
  // The server no longer has what lay between: start the screen again from what it has.
  const fresh = one.offset !== null && from > one.offset;
  const chunk = one.offset !== null && from < one.offset ? all.subarray(one.offset - from) : all;
  one.offset = from + all.length;
  if (!chunk.length) return;
  if (one.write) one.write(chunk, fresh);
  else one.held.push(chunk);
}

const closed = new Set(); // closed here: a report of the server from before does not bring them back
function known(list) {
  const seen = new Set();
  for (const info of list) {
    if (closed.has(info.id)) continue;
    seen.add(info.id);
    const one = shells.get(info.id);
    if (one) one.info = info;
    else shells.set(info.id, { info, offset: null, write: null, held: [] });
  }
  for (const [id, one] of shells)
    if (!seen.has(id) && !one.info.gone) one.info = { ...one.info, alive: false, gone: true };
  tell();
}

export function connect() {
  if (source) return;
  clearTimeout(again);
  const at = [...shells].filter(([, s]) => s.offset !== null).map(([id, s]) => `${id}:${s.offset}`);
  source = new EventSource(
    `/api/terminals/out?page=${encodeURIComponent(page)}&at=${encodeURIComponent(at.join(','))}`,
  );
  if (state !== 'lost') state = 'joining';
  source.addEventListener('open', () => {
    state = 'on';
    tell();
  });
  source.addEventListener('out', (e) => out(JSON.parse(e.data)));
  source.addEventListener('state', (e) => known(JSON.parse(e.data).terminals));
  // EventSource would come back with the same address, so with old places: it is made anew with the places of now.
  source.addEventListener('error', () => {
    source?.close();
    source = null;
    if (state !== 'lost') lostSince = Date.now();
    state = 'lost';
    tell();
    again = setTimeout(connect, 1500);
  });
}

// Opens one or more terminals: { room } or { project }, and `tab` to put it beside others, `saved` for a saved command.
export async function open(where, more = {}) {
  const made = await api('/api/terminals', { page, ...where, ...more });
  known([...[...shells.values()].map((s) => s.info).filter((i) => !i.gone), ...made.terminals]);
  connect();
  return made.terminals;
}

export async function close(id) {
  const one = shells.get(id);
  closed.add(id);
  shells.delete(id);
  clearTimeout(sizes.get(id));
  tell();
  if (one && !one.info.gone) await api(`/api/terminals/${encodeURIComponent(id)}/close`, { page }).catch(() => {});
}

// Keys in order, a few at a time: what is typed while one request goes stays together for the next.
const queued = new Map();
export function keys(id, data) {
  const q = queued.get(id) ?? { text: '', going: null };
  queued.set(id, q);
  q.text += data;
  if (!q.going) send(id, q);
}
async function send(id, q) {
  while (q.text) {
    const text = q.text;
    q.text = '';
    q.going = api(`/api/terminals/${encodeURIComponent(id)}/keys`, { page, data: text }).catch(() => {});
    await q.going;
  }
  q.going = null;
}

const sizes = new Map();
export function size(id, cols, rows) {
  clearTimeout(sizes.get(id));
  sizes.set(
    id,
    setTimeout(() => {
      api(`/api/terminals/${encodeURIComponent(id)}/size`, { page, cols, rows }).catch(() => {});
    }, 120),
  );
}

// After a reload the terminals of this page are still there for a little while: they are taken up again at once.
if (session.get(HAD))
  api(`/api/terminals?page=${encodeURIComponent(page)}`)
    .then((found) => {
      known(found.terminals);
      if (shells.size) connect();
    })
    .catch(() => {});
