// Files in the conversation: the cards under a message, pictures in the text, and what waits to be sent.
//   openFile({ id, files? })  or  openFile({ room, path, line? })   opens one in the panel
//   fileCards(files, { room })   what a message brought
//   fileContext(room, files)     for markdown(text, ...): file names open the viewer, pictures of the message are shown
//   thumb(file, { onRemove })    an upload in the message box; upload(file, onProgress) sends it
//   selectable(element, about)   words selected in it can be asked about; about names it, such as "Ada’s answer"
import { h, icon } from '../../parts/element.js';
import { selected } from '../../parts/selected.js';
import { size } from '../../parts/words.js';
import { PICTURES, ending, kindName, shownName } from './file-names.js';
import { toBox } from './file-tools.js';
import { openFile } from './files.js';

export { openFile };

export const selectable = (element, about) => selected(element, ({ text }) => toBox({ where: about, text }));

/* ---------- cards in the conversation ---------- */

const saveLink = (file) =>
  h(
    'a',
    {
      class: 'b plain only file-save',
      href: `/api/files/${file.id}?download=1`,
      download: shownName(file),
      'aria-label': `Download ${shownName(file)}`,
      title: 'Download',
    },
    icon('save'),
  );

// The width and height attributes keep the room free before the picture arrives.
function fitted(file, wide, high) {
  if (!file.width || !file.height) return {};
  const scale = Math.min(1, wide / file.width, high / file.height);
  return { width: Math.max(1, Math.round(file.width * scale)), height: Math.max(1, Math.round(file.height * scale)) };
}

export function fileCards(files, { room } = {}) {
  const pictures = files.filter((f) => PICTURES.includes(f.kind));
  const others = files.filter((f) => !PICTURES.includes(f.kind));
  const open = (file) => openFile({ ...file, files, room: undefined, from: room });
  const one = pictures.length === 1;
  return h(
    'div',
    { class: 'file-cards' },
    pictures.length
      ? h(
          'ul',
          { class: `pics${one ? ' one' : ''}` },
          pictures.map((f) =>
            h(
              'li',
              {},
              h(
                'button',
                { type: 'button', class: 'pic', 'aria-label': `Open ${shownName(f)}`, onclick: () => open(f) },
                h('img', {
                  src: `/api/files/${f.id}`,
                  alt: f.caption || shownName(f),
                  loading: 'lazy',
                  decoding: 'async',
                  ...(one ? fitted(f, 480, 340) : {}),
                }),
              ),
              saveLink(f),
              f.caption ? h('p', { class: 'quiet small' }, f.caption) : '',
            ),
          ),
        )
      : '',
    others.length
      ? h(
          'ul',
          { class: 'cards' },
          others.map((f) =>
            h(
              'li',
              { class: 'card' },
              h(
                'button',
                { type: 'button', class: 'open', onclick: () => open(f) },
                h(
                  'span',
                  { class: `mark m-${ending(shownName(f))}`, 'aria-hidden': 'true' },
                  ending(shownName(f)).slice(0, 4).toUpperCase() || 'FILE',
                ),
                h(
                  'span',
                  { class: 'what' },
                  h('strong', {}, shownName(f)),
                  h('span', {}, [kindName(shownName(f)), size(f.size)].filter(Boolean).join(', ')),
                  f.caption ? h('span', {}, f.caption) : '',
                ),
              ),
              saveLink(f),
            ),
          ),
        )
      : '',
  );
}

// root: the folder of the conversation, if known, so that a path outside it is not offered at all.
export function fileContext(room, files = [], { root } = {}) {
  return {
    stamp: files.map((f) => f.id).join(),
    root,
    open: room ? (path, line) => openFile({ room, path, line }) : undefined,
    picture(target, words) {
      if (/^(?!file:)[a-z][a-z0-9+.-]*:|^\/\//i.test(target)) return null;
      const name = target.split('/').pop();
      const found =
        files.find((f) => PICTURES.includes(f.kind) && f.ref === target) ??
        files.find((f) => PICTURES.includes(f.kind) && shownName(f) === name);
      return found
        ? h(
            'button',
            {
              type: 'button',
              class: 'pic in-text',
              'aria-label': `Open ${words || shownName(found)}`,
              onclick: () => openFile({ ...found, files }),
            },
            h('img', {
              src: `/api/files/${found.id}`,
              alt: words || shownName(found),
              loading: 'lazy',
              ...fitted(found, 480, 340),
            }),
          )
        : null;
    },
  };
}

/** A file in the message box that is not sent yet. file: a File, or what the upload answered. */
export function thumb(file, { onRemove } = {}) {
  const local = file instanceof Blob;
  const name = local ? file.name || 'picture' : shownName(file);
  const picture = PICTURES.includes(local ? file.type : file.kind);
  let url = '';
  if (picture) url = local ? URL.createObjectURL(file) : `/api/files/${file.id}`;
  const note = h('span', { class: 'state' }, size(file.size));
  const bar = h('progress', { max: 1, value: 0, hidden: !local, 'aria-label': `Uploading ${name}` });
  const el = h(
    'div',
    { class: 'thumb' },
    picture
      ? h('img', { src: url, alt: '' })
      : h(
          'span',
          { class: `mark m-${ending(name)}`, 'aria-hidden': 'true' },
          ending(name).slice(0, 4).toUpperCase() || 'FILE',
        ),
    h('span', { class: 'what' }, h('strong', {}, name), note, bar),
    h(
      'button',
      {
        type: 'button',
        class: 'b plain only',
        'aria-label': `Remove ${name}`,
        title: 'Remove',
        onclick: () => {
          el.remove();
          if (local && url) URL.revokeObjectURL(url);
          onRemove?.();
        },
      },
      icon('close'),
    ),
  );
  el.progress = (part) => {
    bar.hidden = false;
    bar.value = part;
  };
  el.done = (row) => {
    bar.hidden = true;
    note.textContent = size(row?.size ?? file.size);
  };
  el.fail = (message) => {
    bar.hidden = true;
    el.classList.add('failed');
    note.textContent = message;
    note.setAttribute('role', 'alert');
  };
  return el;
}

/** Send one file, with progress from 0 to 1. Resolves with what a message names by its id. */
export function upload(file, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', '/api/files');
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.setRequestHeader('X-File-Name', encodeURIComponent(file.name || 'picture.png'));
    request.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    request.onerror = () =>
      reject(new Error('The upload did not arrive. Check that OpenTeam is running, then add the file again.'));
    request.onload = () => {
      let data = null;
      try {
        data = JSON.parse(request.responseText);
      } catch {
        /* said below */
      }
      if (request.status === 200 && data) resolve(data);
      else reject(new Error(data?.error?.message ?? `The upload failed (${request.status}). Add the file again.`));
    };
    request.send(file);
  });
}
