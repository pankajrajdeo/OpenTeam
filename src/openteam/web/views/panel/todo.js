// The tasks of the crew as the server knows them, for what stands beside a member, a change or the way into the project.
import { api } from '../../app/server.js';
import { rooms } from '../conversation/talk.js';
import { drawPanel } from './frame.js';

const kept = new Map();       // the room that has the list: { tasks, doubt, sign }
const home = () => rooms().find((r) => r.room.tasks);

export const todo = () => kept.get(home()?.room.id) ?? { tasks: [], doubt: false };

// Reads the list again when the count of a state or a piece of work has changed. A failure leaves what was known.
export async function lookAtTodo() {
  const at = home();
  if (!at) return;
  const sign = JSON.stringify([at.room.tasks, rooms().map((r) => r.runs.map((x) => x.state))]);
  const one = kept.get(at.room.id) ?? { tasks: [], doubt: false };
  if (one.sign === sign) return;
  one.sign = sign;
  kept.set(at.room.id, one);
  try {
    const { tasks, doubt } = await api(`/api/todo?room=${encodeURIComponent(at.room.id)}`);
    if (one.sign !== sign) return;
    Object.assign(one, { tasks, doubt: !!doubt });
    drawPanel();
  } catch { /* the next change asks again */ }
}
