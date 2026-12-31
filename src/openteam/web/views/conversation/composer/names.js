// The files that can be named after @: those of the open conversation's folder, or of the project chosen for a new one.
import { app } from '../../../app/state.js';
import { api } from '../../../app/server.js';
import { rooms } from '../talk.js';
import { setting } from '../compose.js';

const WAIT = 150; // ms without typing before it is asked
let have = { sign: '', words: '', files: [] };
let asked = '';
let timer = 0;

function place() {
  const { project } = setting();
  if (!project) return '';
  return app.id
    ? `/api/rooms/${encodeURIComponent(rooms()[0]?.room.id ?? app.id)}`
    : `/api/projects/${encodeURIComponent(project.name)}`;
}

// What is known for these words now; `again` is called when more has come. An answer that typing has overtaken is dropped.
export function fileNames(words, again) {
  const at = place();
  if (!at || !words) return [];
  const sign = `${at}?${words}`;
  if (sign !== asked && sign !== have.sign) {
    asked = sign;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      let files = [];
      try {
        files = (await api(`${at}/file-names?q=${encodeURIComponent(words)}`)).files;
      } catch {
        /* no such list here: only members are offered */
      }
      if (asked !== sign) return;
      have = { sign, words, files };
      asked = '';
      again();
    }, WAIT);
  }
  // Until the answer is here, what was found for fewer letters stays, as far as it still fits.
  if (sign === have.sign) return have.files;
  return have.sign.startsWith(`${at}?`) && words.startsWith(have.words)
    ? have.files.filter((f) => f.toLowerCase().includes(words))
    : [];
}
