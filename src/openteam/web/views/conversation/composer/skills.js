// The skills that the team may use here, for the list after /. Choosing one writes into the message that it is to be used.
import { list } from '../../../parts/words.js';
import { api } from '../../../app/server.js';
import { setting } from '../compose.js';
import { having } from '../../settings/giving.js';

let known = [];
let of; // the project that they are of
let asked = false;

// Those that a member was given, and those of the project, which everybody has who works in it.
export const skills = () =>
  known
    .map((s) => ({ ...s, who: having('skills', s.name) }))
    .filter((s) => s.who.length || s.from === 'Project')
    .map((s) => ({
      title: s.name,
      about: [
        s.who.length ? `${list(s.who)} ${s.who.length > 1 ? 'have' : 'has'} it` : 'For all in this project',
        s.description,
      ]
        .filter(Boolean)
        .join('. '),
      icon: 'plan',
      put: `Use the skill ${s.name}${s.who.length ? ` (${list(s.who)} ${s.who.length > 1 ? 'have' : 'has'} it)` : ''}. `,
    }));

export async function lookForSkills(then) {
  const project = setting().project?.name ?? '';
  if (asked) return;
  if (project !== of) known = [];
  of = project;
  asked = true;
  const before = JSON.stringify(known);
  try {
    known = await api(`/api/skills${project ? `?project=${encodeURIComponent(project)}` : ''}`);
  } catch {
    /* the other rows are there all the same */
  }
  asked = false;
  if (JSON.stringify(known) !== before) then();
}
