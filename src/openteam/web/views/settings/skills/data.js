// The skills as the page knows them, and the one that is being looked at before it is added.
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { address } from '../inside.js';

export const skills = { all: null, error: null, look: null };      // look: what /api/skills/look found; nothing of it is kept yet
export const page = { again() {} };                                // draws the section once more; skills.js fills it in
export const show = (name) => { location.hash = address('skills', name ? { of: name } : {}); };
export const read = (look) => { skills.look = look; if (location.hash === address('skills', { do: 'read' })) page.again(); else location.hash = address('skills', { do: 'read' }); };

export async function load() {
  try { Object.assign(skills, { all: await api('/api/skills'), error: null }); } catch (error) { skills.error = error; }
  page.again();
}
export async function changed() { await Promise.all([load(), hooks.reload()]); }

const tidy = (url) => url.replace(/^https:\/\//, '');
// Where a skill came from, in words.
export const where = (from) => ({ Shared: 'in the shared folder of the coding agents', Project: 'in this project' }[from] ?? `in ${from}`);
export const origin = (s) => (s.from !== 'OpenTeam' ? where(s.from).replace('in', 'In')
  : { github: () => `From ${tidy(s.source.url)}`, zip: () => `From ${s.source.name}`, folder: () => 'From a folder', text: () => 'Written here' }[s.source?.from]?.() ?? 'In OpenTeam');
export const size = (n) => (n < 1000 ? `${n} bytes` : n < 1e6 ? `${Math.round(n / 1000)} KB` : `${(n / 1e6).toFixed(1)} MB`);
