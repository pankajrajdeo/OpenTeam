// What is asked of the server, and how its refusals are said to a person.
import { app } from './state.js';
import { hooks } from './hooks.js';

const PATIENCE = 30000; // for reading; what changes something may wait for git, or for a person at a folder dialog

const GONE = [
  [/^\/api\/(conversations|rooms)\//, 'This conversation is not here any more. It may have been deleted.'],
  [/^\/api\/steps\//, 'The details of this step were not kept.'],
  [/^\/api\/files\//, 'This file is not here any more.'],
];

// The server speaks to agents as well. Names of tools, codes and exceptions do not reach the page.
function said(path, status, e) {
  if (status >= 500 || !e.message)
    return 'OpenTeam could not do this just now. Try again. If it stays like this, restart OpenTeam on its computer.';
  const gone = status === 404 && GONE.find(([at]) => at.test(path));
  if (gone) return gone[1];
  const allowed = e.allowed
    ? ` Possible: ${[].concat(Array.isArray(e.allowed) ? e.allowed : Object.keys(e.allowed)).join(', ')}.`
    : '';
  return `${e.message}${allowed}${e.next ? ` ${e.next}` : ''}`
    .replace(/(?<![\w])'([^'\n]+)'(?!\w)/g, '“$1”')
    .replace(/(\w)'(\w)/g, '$1’$2');
}

const nobody = () =>
  new Error(
    app.me?.device
      ? 'The computer cannot be reached. Check that it is awake and that Tailscale is on, then try again.'
      : 'OpenTeam does not answer. Check that it is running on this computer, then try again.',
  );

// api(path) reads, api(path, body) changes. `patience` in milliseconds: after that it counts as failed.
export async function api(path, body, { patience = body ? 0 : PATIENCE } = {}) {
  let reply;
  let data = null;
  try {
    reply = await fetch(path, {
      credentials: 'same-origin',
      ...(patience && { signal: AbortSignal.timeout(patience) }),
      ...(body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });
    data = await reply.json().catch((error) => {
      if (error.name === 'TimeoutError') throw error;
      return undefined;
    });
  } catch {
    throw Object.assign(nobody(), { unreachable: true });
  }
  if (reply.ok && data !== undefined) return data;
  const e = data?.error ?? {};
  if (reply.status === 401) hooks.signedOut();
  throw Object.assign(new Error(said(path, reply.ok ? 500 : reply.status, e)), {
    status: reply.status,
    code: e.code,
    field: e.field,
  });
}
