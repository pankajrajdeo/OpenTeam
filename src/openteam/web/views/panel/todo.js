// The tasks of the open conversation as the server knows them, for the line over the messages and for what stands beside a member or a change.
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { rooms } from '../conversation/talk.js';

const kept = new Map(); // the room that has the list: { tasks, used, doubt, check, sign }
const home = () => rooms().find((r) => r.room.tasks);

export const todo = () => kept.get(home()?.room.id) ?? { tasks: [], doubt: false };

// Reads the list again when the count of a state or a piece of work has changed, or at once with `now`. A failure leaves what was known.
export async function lookAtTodo(now = false) {
  const at = home();
  if (!at) return;
  const sign = JSON.stringify([at.room.tasks, rooms().map((r) => r.runs.map((x) => x.state))]);
  const one = kept.get(at.room.id) ?? { tasks: [], doubt: false };
  if (one.sign === sign && !now) return;
  one.sign = sign;
  kept.set(at.room.id, one);
  try {
    const { tasks, doubt, check, used } = await api(`/api/todo?room=${encodeURIComponent(at.room.id)}`);
    if (one.sign !== sign) return;
    Object.assign(one, { tasks, used, check, doubt: !!doubt });
    hooks.redraw();
  } catch {
    one.sign = ''; /* the next change asks again */
  }
}
