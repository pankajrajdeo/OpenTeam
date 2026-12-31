// The files that were opened lately in a project, newest first, for Quick Open. Kept in this browser, for each folder.
import { store } from '../../app/store.js';

const MOST = 20;
const key = (cwd) => `recent-files:${cwd}`;
export const recent = (cwd) =>
  store.read(key(cwd), (d) => Array.isArray(d) && d.every((x) => typeof x === 'string'), []);
export function touch(cwd, path) {
  if (!cwd || !path) return;
  store.write(key(cwd), [path, ...recent(cwd).filter((p) => p !== path)].slice(0, MOST));
}
