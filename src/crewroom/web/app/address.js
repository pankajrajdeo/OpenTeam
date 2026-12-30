// Where the person is, in the address behind #: one view, the panel that is open beside it, and what the list is searched for.
const parts = () => new URLSearchParams(location.hash.slice(1));
const written = (at) => `#${String(at).replaceAll('%3A', ':').replaceAll('%2F', '/')}`;

export function here() {
  const at = parts();
  const id = at.get('room');
  const view = id ? 'talk' : at.has('settings') || at.has('crew') ? 'settings' : at.has('project') ? 'project' : at.has('new') ? 'new' : 'list';
  return { view, id, project: at.get('project'), page: at.get('settings') || 'crew', jump: Number(at.get('at')) || null, panel: at.get('panel'), find: at.get('find') ?? '' };
}

// "member:ROOM:NAME" and back. A part may hold any character.
export const panelId = (kind, ...more) => [kind, ...more.map((x) => encodeURIComponent(x ?? ''))].join(':');
export const panelOf = (id) => { const [kind, ...more] = id.split(':'); return [kind, ...more.map(decodeURIComponent)]; };

// An open panel is a step of its own, so that "back" closes it. `deep` counts the steps since there was none, so that
// closing goes back as many and leaves nothing behind. `beside`: it takes the place of the panel that is open.
export function toPanel(id, beside = false) {
  const at = parts();
  const open = at.get('panel');
  if (open === id) return;
  const deep = history.state?.deep ?? 0;
  at.set('panel', id);
  const state = { ...history.state, deep: open && (beside || !deep) ? deep : deep + 1 };
  if (open && beside) history.replaceState(state, '', written(at)); else history.pushState(state, '', written(at));
}

export function leavePanel() {
  const at = parts();
  if (!at.has('panel')) return;
  if (history.state?.deep) { history.go(-history.state.deep); return; }
  at.delete('panel');
  history.replaceState(history.state, '', written(at));
}

export function keepFind(words) {
  const at = parts();
  if ((at.get('find') ?? '') === words) return;
  words ? at.set('find', words) : at.delete('find');
  history.replaceState(history.state, '', at.size ? written(at) : location.pathname);
}

// A conversation that was opened from the list leads back to it with one step, not with a new one.
export const cameFromList = () => { if (!history.state) history.replaceState({ list: true }, ''); };
export const backToList = () => (history.state?.list ? history.back() : location.assign('#'));

// What stood behind # and may be used once, such as the code of a link to sign in.
export function takeOut(key) {
  const at = parts();
  const value = at.get(key);
  if (value === null) return null;
  at.delete(key);
  history.replaceState(null, '', at.size ? written(at) : location.pathname);
  return value;
}
