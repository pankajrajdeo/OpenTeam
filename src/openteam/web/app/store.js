// What this browser remembers. A value that is damaged or of an older shape counts as absent; nothing here is secret.
export const store = {
  get(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      value ? localStorage.setItem(key, value) : localStorage.removeItem(key);
    } catch {
      /* storage is off or full */
    }
  },
  // JSON that passes `fits`, else `otherwise`.
  read(key, fits, otherwise) {
    try {
      const value = JSON.parse(store.get(key));
      return fits(value) ? value : otherwise;
    } catch {
      return otherwise;
    }
  },
  write(key, value) {
    store.set(key, value == null ? null : JSON.stringify(value));
  },
};

/* What was typed and not sent: one entry for each conversation, so that two tabs do not overwrite each other. */

const MOST = 60;
const key = (id) => `draft:${id || 'new'}`;
export const drafts = {
  get: (id) => store.read(key(id), (d) => typeof d?.text === 'string', {}).text ?? '',
  set(id, text) {
    store.write(key(id), text ? { text, at: Date.now() } : null);
    if (text) drafts.trim();
  },
  trim() {
    let all;
    try {
      all = Object.keys(localStorage).filter((k) => k.startsWith('draft:'));
    } catch {
      return;
    }
    if (all.length <= MOST) return;
    const old = all
      .map((k) => [k, store.read(k, (d) => d?.at > 0, { at: 0 }).at])
      .sort((a, b) => b[1] - a[1])
      .slice(MOST);
    for (const [k] of old) store.set(k, null);
  },
};
