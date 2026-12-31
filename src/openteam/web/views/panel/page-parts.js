// A web page of the folder often names files beside it: style sheets, scripts, pictures. The frame that shows it has no
// origin and reaches no server, so the viewer reads them here and puts them into the text. The text goes into that frame
// and nowhere else. What is neither beside the page nor on the list of the frame's policy is named for the person.
import { count } from '../../parts/words.js';
import { addresses, ending } from './file-names.js';

// The same hosts as FRAME_POLICY in server/http.py, which is what keeps to them. Here they only decide what is named.
const LIBRARIES = ['cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'unpkg.com', 'cdn.tailwindcss.com'];
const HOSTS = { style: [...LIBRARIES, 'fonts.googleapis.com'], script: LIBRARIES, picture: [] };
// Safari and the Mac app refuse Tailwind's own host, which sends no header for an isolated page. The browser build of
// version 4 stands in there: it knows nearly all the same names, but not the settings of the page (tailwind.config).
const TAILWIND = 'cdn.tailwindcss.com';
const STAND_IN = 'https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4';
const refuses = !/Chrome\/|Firefox\//.test(navigator.userAgent); // the same question as in server/http.py

const PICTURES = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  svg: 'image/svg+xml',
};
// Only these endings are read, so that a page cannot have other files of the folder put into its text.
const ENDINGS = { style: ['css'], script: ['js', 'mjs'], picture: Object.keys(PICTURES) };
const MOST_FILES = 40;
const MOST = { style: 1_000_000, script: 2_000_000, picture: 2_000_000 }; // bytes of one file
const MOST_ALL = 6_000_000;
const SHOWN = 3; // names in the line

const WEB = /^(https?:)?\/\//i;
const OTHER = /^([a-z][a-z0-9+.-]*:|#|$)/i; // data:, blob:, mailto: and the like

// The parts of the path that `ref` names, seen from `folder`, or null when it leads out of the folder of the conversation.
function beside(folder, ref) {
  const out = ref.startsWith('/') ? [] : [...folder];
  for (const raw of ref.split(/[?#]/)[0].split('/')) {
    let part;
    try {
      part = decodeURIComponent(raw);
    } catch {
      return null;
    }
    if (part === '..') {
      if (!out.length) return null;
      out.pop();
    } else if (part && part !== '.') out.push(part);
  }
  return out.length ? out : null;
}

function base64(bytes) {
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

function reader(room) {
  const known = new Map(); // path -> bytes, or null when it is not read
  let total = 0;
  return async (kind, path) => {
    const name = path.join('/');
    if (!ENDINGS[kind].includes(ending(name))) return null;
    if (known.has(name)) return known.get(name);
    if (known.size >= MOST_FILES) return null;
    let bytes = null;
    try {
      const reply = await fetch(addresses({ room, path: name }).raw, { cache: 'no-cache' });
      const size = Number(reply.headers.get('Content-Length'));
      if (reply.ok && size <= MOST[kind] && total + size <= MOST_ALL) {
        bytes = new Uint8Array(await reply.arrayBuffer());
        total += bytes.length;
      } else await reply.body?.cancel();
    } catch {
      /* it is named as not loaded */
    }
    known.set(name, bytes);
    return bytes;
  };
}

function words(missing) {
  if (!missing.size) return '';
  const all = [...missing.values()];
  const web = all.filter((m) => m.web).length;
  const names = [...new Set(all.map((m) => m.name))];
  const list = names.slice(0, SHOWN).join(', ') + (names.length > SHOWN ? ` and ${names.length - SHOWN} more` : '');
  const what =
    web === all.length
      ? `${count(all.length, 'thing')} from the web`
      : web
        ? count(all.length, 'thing')
        : `${count(all.length, 'file')} beside the page`;
  return `${what} ${all.length === 1 ? 'was' : 'were'} not loaded: ${list}. The page may look different.`;
}

/** { html, words }: the page with the files beside it put in, and the line about what was left out ('' if nothing).
 *  `room` and `path` say where the page lies. A page that was added to a message has no folder. */
export async function assemble(text, { room, path } = {}) {
  const missing = new Map();
  const read = room && path ? reader(room) : null;
  const folder = path ? path.split('/').slice(0, -1) : [];
  const doc = new DOMParser().parseFromString(text, 'text/html');
  let changed = false;
  let stood = false; // Tailwind 4 in place of the page's own

  const lost = (ref, web) => {
    let name = ref.split(/[?#]/)[0].split('/').pop() || ref;
    if (web)
      try {
        name = new URL(ref, 'https://x').host;
      } catch {
        name = ref;
      }
    missing.set(ref, { name: name.slice(0, 60), web });
  };

  // A reference to the web: the address the frame may load, or null. A host of the list is always asked over https.
  const allowed = (kind, ref) => {
    let url;
    try {
      url = new URL(ref, 'https://x');
    } catch {
      return null;
    }
    if (!HOSTS[kind].includes(url.host)) return null;
    if (url.host === TAILWIND && refuses) {
      stood = true;
      return STAND_IN;
    }
    url.protocol = 'https:';
    return url.href;
  };

  // The bytes of a file beside the page, or null after naming it.
  const file = async (kind, ref, from = folder) => {
    const at = beside(from, ref);
    const bytes = at && read ? await read(kind, at) : null;
    if (!bytes) lost(ref, false);
    return bytes && { bytes, at };
  };

  // url() and @import in a style: pictures beside it are put in, the rest of the web is named.
  const styled = async (css, from) => {
    const found = [...css.matchAll(/url\(\s*(['"]?)([^'")]*)\1\s*\)|@import\s+(['"])([^'"]*)\3/gi)];
    let out = '';
    let at = 0;
    for (const m of found) {
      const ref = (m[2] ?? m[4] ?? '').trim();
      const imported = m[4] !== undefined || /@import\s*$/i.test(css.slice(0, m.index));
      let next = null;
      if (WEB.test(ref)) {
        if (!allowed(imported ? 'style' : 'script', ref) && !/^(https:)?\/\/fonts\.gstatic\.com\//i.test(ref))
          lost(ref, true);
      } else if (!OTHER.test(ref)) {
        const got = !imported && (await file('picture', ref, from));
        if (got) next = `url("data:${PICTURES[ending(got.at.at(-1))]};base64,${base64(got.bytes)}")`;
        else if (imported) lost(ref, false);
      }
      if (next) {
        out += css.slice(at, m.index) + next;
        at = m.index + m[0].length;
      }
    }
    return out + css.slice(at);
  };

  const elements = [...doc.querySelectorAll('link[rel~="stylesheet" i][href], script[src], img[src], style')];
  const lateFromWeb = !!doc.querySelector('script[defer][src*="//"]');
  for (const el of elements) {
    if (el.localName === 'style') {
      const css = await styled(el.textContent, folder);
      if (css !== el.textContent) {
        el.textContent = css;
        changed = true;
      }
      continue;
    }
    const kind = { link: 'style', script: 'script', img: 'picture' }[el.localName];
    const attribute = el.localName === 'link' ? 'href' : 'src';
    const ref = el.getAttribute(attribute).trim();
    if (WEB.test(ref)) {
      const url = allowed(kind, ref);
      if (!url) lost(ref, true);
      else if (!/^https:/i.test(ref) || url === STAND_IN) {
        el.setAttribute(attribute, url);
        changed = true;
      }
      continue;
    }
    if (OTHER.test(ref)) continue;
    const got = await file(kind, ref);
    if (!got) continue;
    changed = true;
    if (kind === 'picture') {
      el.setAttribute('src', `data:${PICTURES[ending(got.at.at(-1))]};base64,${base64(got.bytes)}`);
      el.removeAttribute('srcset');
      continue;
    }
    const inside = new TextDecoder().decode(got.bytes);
    if (kind === 'style') {
      const style = doc.createElement('style');
      if (el.media) style.media = el.media;
      style.textContent = (await styled(inside, got.at.slice(0, -1))).replace(/<\/style/gi, '<\\/style');
      el.replaceWith(style);
      continue;
    }
    // A script in the text runs where it stands; one that was to wait for the page goes to its end.
    const late = el.defer || el.type === 'module';
    let code = inside.replace(/<\/script/gi, '<\\/script');
    if (late && lateFromWeb && el.type !== 'module')
      code = `addEventListener('DOMContentLoaded', () => {\n${code}\n});`;
    for (const name of ['src', 'defer', 'async', 'integrity', 'crossorigin']) el.removeAttribute(name);
    el.textContent = code;
    if (late) doc.body.append(el);
  }

  const html = changed ? `${doc.doctype ? '<!doctype html>\n' : ''}${doc.documentElement.outerHTML}` : text;
  const other = stood ? 'Tailwind 4 stands in for the version of this page, so colours and spacing may differ.' : '';
  return { html, words: [words(missing), other].filter(Boolean).join(' ') };
}
