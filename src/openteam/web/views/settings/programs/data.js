// The agents as the page knows them: those OpenTeam knows by name, those of the person, and how each was when it was last asked.
import { h } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { state } from '../../../parts/state.js';
import { capital } from '../../../parts/words.js';
import { app } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { address, redraw, source } from '../page.js';

// A command in a sentence of the server stands between backticks.
export const spoken = (text) =>
  capital(text)
    .split(/(`[^`]+`)/)
    .map((x) => (x.startsWith('`') ? h('code', {}, x.slice(1, -1)) : x));
export const agents = source('/api/agents');
export const markOf = (id) => brand(id, '', 'agent');
export const show = (id) => {
  location.hash = address('programs', id ? { of: id } : {});
};
export const mine = () => (agents.data ? [...agents.data.known.filter((a) => a.added), ...agents.data.own] : []);
export const changed = () => Promise.all([agents.load(), hooks.reload()]);

// id: what it said, or { asking: true } while it is asked. The answer is kept until the page is loaded again.
export const looks = new Map();
export async function look(id) {
  looks.set(id, { asking: true });
  redraw();
  let found;
  try {
    found = await api(`/api/agents/${id}/check`, {});
  } catch (error) {
    found = { ok: false, reason: error.message, models: [], can: {} };
  }
  looks.set(id, found);
  await changed();
  redraw();
  return found;
}

export function health(a) {
  const seen = looks.get(a.id);
  if (app.me.harnesses[a.id]?.off) return state('stopped', 'Switched off');
  if (seen?.asking) return state('doing', 'Starting it and asking what it can do');
  if (seen?.sign_in) return state('yours', 'You have to sign in');
  if (seen && !seen.ok) return state('failed', spoken(seen.reason ?? 'It does not answer'));
  if (app.me.harnesses[a.id]?.looking) return state('doing', 'Looking for it…');
  if (!a.ok) return state('failed', spoken(a.reason ?? 'Not found on this computer'));
  return seen ? state('done', 'Works') : state('next', 'Not tried yet');
}

// The added agents that were used in real work. Every other one says "Beta".
export const TRIED = new Set(['opencode']);
