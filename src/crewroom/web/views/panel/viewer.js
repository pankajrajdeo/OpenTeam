// Files: the cards under a message, a picture that waits to be sent, and the viewer in the side panel.
//   openFile({ id, files? })  or  openFile({ room, path, line? })
//   fileCards(files, { room })   what a message brought
//   fileContext(room, files)     for markdown(text, ...): file names open the viewer, pictures of the message are shown
//   thumb(file, { onRemove })    an upload in the message box; upload(file, onProgress) sends it
import { h, icon } from '../../parts/element.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { rooms } from '../conversation/talk.js';
import { markdown, math } from '../../parts/text.js';
import { diagram, frame, onLarge } from '../../parts/diagram.js';
import { highlight, highlightLines } from '../../parts/highlight.js';

const PICTURES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];

/* ---------- words and addresses ---------- */

// What an agent showed is stored under a name that begins with a piece of its hash.
const shownName = (file) => (file.source === 'agent' ? file.name.replace(/^[0-9a-f]{12}-/, '') : file.name) || 'file';
const ending = (name) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '');
const size = (bytes) => (bytes == null ? '' : bytes < 1000 ? `${bytes} bytes` : bytes < 1e6 ? `${Math.round(bytes / 1000)} KB` : `${(bytes / 1e6).toFixed(1)} MB`);
const KINDS = { pdf: 'PDF', docx: 'Word document', xlsx: 'Excel workbook', xlsm: 'Excel workbook', pptx: 'PowerPoint slides', csv: 'CSV table', tsv: 'TSV table', md: 'Markdown', ipynb: 'Notebook', png: 'Picture', jpg: 'Picture', jpeg: 'Picture', gif: 'Picture', webp: 'Picture', svg: 'SVG picture', html: 'Web page', txt: 'Text' };
const kindName = (name) => KINDS[ending(name)] ?? (ending(name) ? `${ending(name).toUpperCase()} file` : 'File');

function addresses(target) {
  if (target.id) {
    const base = `/api/files/${target.id}`;
    return { raw: base, download: `${base}?download=1`, preview: (more) => `${base}/preview?${new URLSearchParams(more)}` };
  }
  const base = `/api/rooms/${encodeURIComponent(target.room)}/file?${new URLSearchParams({ path: target.path })}`;
  return { raw: base, download: `${base}&download=1`, preview: (more) => `${base}&${new URLSearchParams({ preview: 1, ...more })}` };
}

/* ---------- cards in the conversation ---------- */

const saveLink = (file) => h('a', { class: 'b plain only file-save', href: `/api/files/${file.id}?download=1`, download: shownName(file), 'aria-label': `Download ${shownName(file)}`, title: 'Download' }, icon('save'));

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
  return h('div', { class: 'file-cards' },
    pictures.length ? h('ul', { class: `pics${one ? ' one' : ''}` }, pictures.map((f) => h('li', {},
      h('button', { type: 'button', class: 'pic', 'aria-label': `Open ${shownName(f)}`, onclick: () => open(f) },
        h('img', { src: `/api/files/${f.id}`, alt: f.caption || shownName(f), loading: 'lazy', decoding: 'async', ...(one ? fitted(f, 480, 340) : {}) })),
      saveLink(f), f.caption ? h('p', { class: 'quiet small' }, f.caption) : ''))) : '',
    others.length ? h('ul', { class: 'cards' }, others.map((f) => h('li', { class: 'card' },
      h('button', { type: 'button', class: 'open', onclick: () => open(f) },
        h('span', { class: `mark m-${ending(shownName(f))}`, 'aria-hidden': 'true' }, ending(shownName(f)).slice(0, 4).toUpperCase() || 'FILE'),
        h('span', { class: 'what' }, h('strong', {}, shownName(f)), h('span', {}, [kindName(shownName(f)), size(f.size)].filter(Boolean).join(' · ')), f.caption ? h('span', {}, f.caption) : '')),
      saveLink(f)))) : '');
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
      const found = files.find((f) => PICTURES.includes(f.kind) && f.ref === target) ?? files.find((f) => PICTURES.includes(f.kind) && shownName(f) === name);
      return found ? h('button', { type: 'button', class: 'pic in-text', 'aria-label': `Open ${words || shownName(found)}`, onclick: () => openFile({ ...found, files }) },
        h('img', { src: `/api/files/${found.id}`, alt: words || shownName(found), loading: 'lazy', ...fitted(found, 480, 340) })) : null;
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
  const el = h('div', { class: 'thumb' },
    picture ? h('img', { src: url, alt: '' }) : h('span', { class: `mark m-${ending(name)}`, 'aria-hidden': 'true' }, ending(name).slice(0, 4).toUpperCase() || 'FILE'),
    h('span', { class: 'what' }, h('strong', {}, name), note, bar),
    h('button', { type: 'button', class: 'b plain only', 'aria-label': `Remove ${name}`, title: 'Remove', onclick: () => { el.remove(); if (local && url) URL.revokeObjectURL(url); onRemove?.(); } }, icon('close')));
  el.progress = (part) => { bar.hidden = false; bar.value = part; };
  el.done = (row) => { bar.hidden = true; note.textContent = size(row?.size ?? file.size); };
  el.fail = (message) => { bar.hidden = true; el.classList.add('failed'); note.textContent = message; note.setAttribute('role', 'alert'); };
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
    request.onerror = () => reject(new Error('The upload did not arrive. Check that Crewroom is running, then add the file again.'));
    request.onload = () => {
      let data = null;
      try { data = JSON.parse(request.responseText); } catch { /* said below */ }
      if (request.status === 200 && data) resolve(data);
      else reject(new Error(data?.error?.message ?? `The upload failed (${request.status}). Add the file again.`));
    };
    request.send(file);
  });
}

/* ---------- the viewer ---------- */

let wide = false;       // full width stays while one goes from file to file

onLarge((kind, text) => hooks.showPanel({ id: panelId('diagram', Date.now()), title: kind === 'svg' ? 'SVG picture' : 'Diagram',
  draw(box) { box.classList.add('viewer'); box.classList.toggle('full', wide); box.append(h('div', { class: 'viewer-bar' }, h('span', { class: 'meta' }), fullButton(box)), h('div', { class: 'viewer-body pad' }, diagram(kind, text, { large: true }))); } }));

function fullButton(box) {
  const button = h('button', { type: 'button', class: 'b low full-toggle', 'aria-pressed': String(wide) }, 'Full width');
  button.addEventListener('click', () => {
    wide = !wide;
    box.classList.toggle('full', wide);
    button.setAttribute('aria-pressed', String(wide));
  });
  return button;
}

export function openFile(target) {
  const name = target.path ? target.path.split('/').pop() : target.name ? shownName(target) : 'File';
  hooks.showPanel({ id: target.id ? panelId('stored', target.id) : panelId('file', target.room, target.path, target.line), title: name, draw: (box) => draw(box, target, name) });
}

function draw(box, target, name) {
  box.classList.add('viewer');
  box.classList.toggle('full', wide);
  const where = addresses(target);
  const meta = h('span', { class: 'meta' }, [kindName(name), size(target.size)].filter(Boolean).join(' · '));
  const extra = h('span', { class: 'viewer-extra' });
  const files = target.files ?? [];
  const at = files.findIndex((f) => f.id === target.id);
  const step = (by, words) => h('button', { type: 'button', class: 'b', disabled: !files[at + by], onclick: () => openFile({ ...files[at + by], files }) }, words);
  const download = h('a', { class: 'b', href: where.download, download: name }, icon('save'), 'Download');
  const tab = h('a', { class: 'b', href: where.raw, target: '_blank', rel: 'noopener', hidden: true }, 'Open in a new tab');
  const note = h('p', { class: 'viewer-note', hidden: true });
  const body = h('div', { class: 'viewer-body' });
  box.append(h('div', { class: 'viewer-bar' }, meta,
    files.length > 1 ? h('span', { class: 'group' }, step(-1, 'Previous'), h('span', { class: 'quiet small' }, `${at + 1} of ${files.length}`), step(1, 'Next')) : '',
    h('span', { class: 'group end' }, extra, fullButton(box), tab, download)), note, body);
  const tell = (words) => { note.textContent = [note.textContent, words].filter(Boolean).join(' '); note.hidden = false; };
  const view = { target, where, name, body, extra, tell, tab, download };

  const load = async () => {
    body.className = 'viewer-body';
    body.replaceChildren(h('p', { class: 'viewer-state', role: 'status' }, 'Opening…'));
    extra.replaceChildren();
    note.textContent = '';
    note.hidden = true;
    download.hidden = false;
    try {
      const data = await api(where.preview({}));
      if (!box.isConnected) return;
      meta.textContent = [kindName(data.name), size(data.size)].filter(Boolean).join(' · ');
      if (data.masked) tell('Parts that look like passwords or keys are hidden here.');
      if (data.held) { download.hidden = true; tell('This file cannot be downloaded from the page. Open it in its folder on your computer.'); }
      if (data.cut) tell('Only the beginning is shown. Download the file to see all of it.');
      tab.hidden = data.held || !['image', 'pdf'].includes(data.kind);
      body.replaceChildren();
      (SHOW[data.kind] ?? SHOW.none)(view, data);
    } catch (error) {
      if (!box.isConnected) return;
      download.hidden = !target.id;       // a file of the folder that is refused is refused as a download too
      body.replaceChildren(h('div', { class: 'viewer-state' }, h('p', { class: 'error', role: 'alert' }, error.message), h('button', { type: 'button', class: 'b', onclick: load }, 'Try again')));
    }
  };
  load();
}

/* ---------- one kind of file each ---------- */

function picture({ body, extra, where, name }) {
  body.classList.add('stage-body');
  const img = h('img', { class: 'fit', src: where.raw, alt: name, draggable: 'false' });
  const stage = h('div', { class: 'stage', tabindex: '0', role: 'group', 'aria-label': `${name}. Plus and minus zoom, 0 fits it.` }, img);
  const level = h('span', { class: 'quiet small', 'aria-live': 'polite' }, 'Fit');
  let zoom = 0;         // 0 means: fitted
  const show = (next, x = stage.clientWidth / 2, y = stage.clientHeight / 2) => {
    const before = img.getBoundingClientRect();
    const box = stage.getBoundingClientRect();
    const rx = before.width ? (box.left + x - before.left) / before.width : 0.5;
    const ry = before.height ? (box.top + y - before.top) / before.height : 0.5;
    zoom = next && Math.min(16, Math.max(0.05, next));
    img.classList.toggle('fit', !zoom);
    if (zoom) img.width = Math.round(img.naturalWidth * zoom); else img.removeAttribute('width');
    level.textContent = zoom ? `${Math.round(zoom * 100)}%` : 'Fit';
    if (zoom) {
      const after = img.getBoundingClientRect();
      stage.scrollLeft += after.left + rx * after.width - (box.left + x);
      stage.scrollTop += after.top + ry * after.height - (box.top + y);
    }
  };
  const now = () => zoom || img.clientWidth / (img.naturalWidth || 1);
  extra.append(h('span', { class: 'group' },
    h('button', { type: 'button', class: 'b', onclick: () => show(0) }, 'Fit'), h('button', { type: 'button', class: 'b', onclick: () => show(1) }, '100%'),
    h('button', { type: 'button', class: 'b only', 'aria-label': 'Zoom out', onclick: () => show(now() / 1.25) }, '−'),
    h('button', { type: 'button', class: 'b only', 'aria-label': 'Zoom in', onclick: () => show(now() * 1.25) }, '+'), level));
  stage.addEventListener('wheel', (e) => {
    e.preventDefault();
    const box = stage.getBoundingClientRect();
    show(now() * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX - box.left, e.clientY - box.top);
  }, { passive: false });
  stage.addEventListener('keydown', (e) => {
    const next = { '+': now() * 1.25, '=': now() * 1.25, '-': now() / 1.25, 0: 0, 1: 1 }[e.key];
    if (next !== undefined) { e.preventDefault(); show(next); }
  });
  let from = null;
  stage.addEventListener('pointerdown', (e) => { if (e.button === 0 && e.pointerType === 'mouse') { from = [e.clientX, e.clientY]; stage.setPointerCapture(e.pointerId); stage.classList.add('dragging'); } });
  stage.addEventListener('pointermove', (e) => {
    if (!from) return;
    stage.scrollLeft -= e.clientX - from[0];
    stage.scrollTop -= e.clientY - from[1];
    from = [e.clientX, e.clientY];
  });
  for (const type of ['pointerup', 'pointercancel']) stage.addEventListener(type, () => { from = null; stage.classList.remove('dragging'); });
  img.addEventListener('error', () => body.replaceChildren(h('p', { class: 'viewer-state error' }, 'The picture could not be loaded. Close this panel and open it again.')));
  body.append(stage);
}

function pdf({ body, where, name, tell }) {
  // Phones often show no PDF, or only its first page, inside a page.
  if (navigator.pdfViewerEnabled === false) {
    body.append(h('div', { class: 'viewer-state' }, h('p', {}, 'This browser cannot show a PDF here.'), h('a', { class: 'b main', href: where.raw, target: '_blank', rel: 'noopener' }, 'Open in a new tab')));
    return;
  }
  if (matchMedia('(pointer: coarse)').matches) tell('If only the first page shows, open it in a new tab.');
  body.classList.add('stage-body');
  body.append(h('iframe', { class: 'pdf', src: where.raw, title: name }));
}

function source(view, text, language, line) {
  const lines = highlightLines(text, language);
  if (lines.length > 1 && text.endsWith('\n')) lines.pop();
  const code = h('div', { class: 'lines', tabindex: '0', role: 'region', 'aria-label': `Contents of ${view.name}`, dir: 'ltr' },
    lines.map((nodes, i) => h('div', { class: 'ln' }, h('span', { class: 'no', 'data-n': i + 1 }), h('span', { class: 'src' }, nodes.length ? nodes : ' '))));
  code.classList.toggle('long', lines.length > 999);
  const jump = (n) => {
    const row = code.children[n - 1];
    code.querySelector('.target')?.classList.remove('target');
    if (!row) return false;
    row.classList.add('target');
    row.scrollIntoView({ block: 'center', inline: 'nearest' });
    code.scrollLeft = 0;
    return true;
  };
  const field = h('input', { type: 'number', min: 1, max: lines.length, inputmode: 'numeric', 'aria-label': 'Go to line', placeholder: 'Line' });
  field.addEventListener('keydown', (e) => { if (e.key === 'Enter') jump(+field.value); });
  field.addEventListener('change', () => jump(+field.value));
  if (line) {
    field.value = line;
    requestAnimationFrame(() => { if (!jump(line)) view.tell(`There is no line ${line}; the file shown has ${lines.length}.`); });
  }
  return { code, field };
}

// A drawn form and the text behind it, with a button between them.
function both(view, drawn, data, language) {
  const holder = h('div', { class: 'holder' });
  const button = h('button', { type: 'button', class: 'b' });
  let shown = view.target.line ? 'source' : 'drawn';
  const set = () => {
    button.textContent = shown === 'source' ? 'Preview' : 'Source';
    if (shown === 'source') {
      const { code, field } = source(view, data.text, language, view.target.line);
      holder.replaceChildren(h('div', { class: 'jump-line' }, field), code);
    } else holder.replaceChildren(drawn());
  };
  button.addEventListener('click', () => { shown = shown === 'source' ? 'drawn' : 'source'; set(); });
  view.extra.append(button);
  view.body.append(holder);
  set();
}

function text(view, data) {
  const kind = ending(data.name);
  if (!data.text) { view.body.append(h('p', { class: 'viewer-state' }, 'This file is empty.')); return; }
  if (kind === 'html' || kind === 'htm') { both(view, () => frame('html', data.text, { title: `Preview of ${data.name}` }), data, 'html'); return; }
  if (kind === 'svg' || kind === 'mmd') { both(view, () => h('div', { class: 'pad' }, diagram(kind === 'svg' ? 'svg' : 'mermaid', data.text, { large: true })), data, 'html'); return; }
  const { code, field } = source(view, data.text, data.language, view.target.line);
  view.extra.append(field);
  view.body.append(code);
}

// Pictures that a file of the folder names are files of that folder too.
function besides(view) {
  const { room, path } = view.target;
  if (!room) return {};
  const folder = view.target.path.split('/').slice(0, -1);
  return {
    open: (next, line) => openFile({ room, path: next, line }),
    stamp: path,
    picture(target, words) {
      if (/^[a-z][a-z0-9+.-]*:|^\/\//i.test(target)) return null;
      const parts = [...(target.startsWith('/') ? [''] : folder), ...target.split('/')];
      return h('img', { class: 'in-doc', src: addresses({ room, path: parts.join('/') }).raw, alt: words, loading: 'lazy' });
    },
  };
}

function prose(view, data) {
  const context = besides(view);
  both(view, () => h('article', { class: 'prose md reading' }, markdown(data.text, context)), data, 'markdown');
}

function runs(list) {
  return list.map((run) => {
    let node = run.text;
    if (run.b) node = h('strong', {}, node);
    if (run.i) node = h('em', {}, node);
    return run.href && /^(https?|mailto):/i.test(run.href) ? h('a', { href: run.href, target: '_blank', rel: 'noopener noreferrer' }, node) : node;
  });
}

function blocks(view, list) {
  const out = [];
  let lists = [];       // the open lists, one for each level
  for (const block of list) {
    if (block.t === 'li') {
      const tag = block.ordered ? 'OL' : 'UL';
      lists.length = Math.min(lists.length, block.level + 1);
      if (lists.length === block.level + 1 && lists.at(-1).tagName !== tag) lists.pop();
      while (lists.length < block.level + 1) {
        const next = h(tag);
        if (lists.length) (lists.at(-1).lastElementChild ?? lists.at(-1).appendChild(h('li'))).append(next); else out.push(next);
        lists.push(next);
      }
      lists.at(-1).append(h('li', { dir: 'auto' }, runs(block.runs)));
      continue;
    }
    lists = [];
    if (block.t === 'h') out.push(h(`h${Math.min(6, block.level + 2)}`, { class: `h${block.level}`, dir: 'auto' }, runs(block.runs)));
    else if (block.t === 'p') out.push(h('p', { class: block.level ? `level-${block.level}` : null, dir: 'auto' }, runs(block.runs)));
    else if (block.t === 'table') {
      out.push(h('div', { class: 'table', tabindex: '0', role: 'region', 'aria-label': 'Table' }, h('table', {}, h('tbody', {}, block.rows.map((row) => h('tr', {},
        row.map((cell) => h('td', { colspan: cell.colspan, rowspan: cell.rowspan }, blocks(view, cell.blocks)))))))));
    } else if (block.t === 'img') {
      out.push(h('img', { class: 'in-doc', src: view.where.preview({ part: block.part }), alt: 'Picture in the document', loading: 'lazy', width: block.width, height: block.height }));
    } else if (block.t === 'md') out.push(h('div', { class: 'cell md' }, markdown(block.text, besides(view))));
    else if (block.t === 'code') {
      out.push(h('figure', { class: 'code cell' }, h('figcaption', {}, h('span', {}, [block.language, block.count != null && `run ${block.count}`].filter(Boolean).join(' · ') || 'text')),
        h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, highlight(block.text, block.language)))));
    } else if (block.t === 'out') out.push(h('pre', { class: `output${block.bad ? ' bad' : ''}`, tabindex: '0' }, block.text));
    else if (block.t === 'math') out.push(math(block.text.trim().replace(/^\$\$?([\s\S]*?)\$\$?$/, '$1'), true));
    else if (block.t === 'svg') out.push(diagram('svg', block.text));
  }
  return out;
}

function documentView(view, data) {
  view.body.append(data.blocks.length ? h('article', { class: 'prose md reading' }, blocks(view, data.blocks)) : h('p', { class: 'viewer-state' }, 'This document has no text.'));
}

function slides(view, data) {
  if (!data.slides.length) { view.body.append(h('p', { class: 'viewer-state' }, 'There are no slides in this file.')); return; }
  view.body.append(h('ol', { class: 'slides' }, data.slides.map((slide, i) => h('li', {},
    h('p', { class: 'quiet small' }, `Slide ${i + 1}`),
    h('div', { class: 'slide prose md' }, slide.title ? h('h3', {}, slide.title) : '', blocks(view, slide.blocks)),
    slide.notes.length ? h('details', {}, h('summary', {}, 'Speaker notes'), h('div', { class: 'prose md' }, blocks(view, slide.notes))) : ''))));
}

const collate = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const amount = (value) => { const n = parseFloat(value.replace(/[,%\s]/g, '')); return Number.isNaN(n) ? null : n; };

function table(view, first) {
  let data = first;
  let sort = null;
  let find = '';
  const { body } = view;
  body.classList.add('table-body');
  const search = h('input', { type: 'search', 'aria-label': 'Find in the table', placeholder: 'Find in the table', autocomplete: 'off' });
  const status = h('p', { class: 'quiet small', role: 'status' });
  const more = h('button', { type: 'button', class: 'b' }, 'Show more rows');
  const tabs = h('div', { class: 'sheets', role: 'tablist', 'aria-label': 'Sheets' });
  const scroller = h('div', { class: 'grid', tabindex: '0', role: 'region', 'aria-label': `Table in ${view.name}` });

  const rowsNow = () => {
    let order = data.rows.map((row, i) => [row, i]);
    if (find) order = order.filter(([row]) => row.some((v) => v.toLowerCase().includes(find)));
    if (sort) {
      const [n, way] = sort;
      const number = data.types[n] === 'number';
      order.sort(([a], [b]) => {
        const x = number ? amount(a[n] ?? '') : a[n] || null;
        const y = number ? amount(b[n] ?? '') : b[n] || null;
        if (x === null || y === null) return (x === null) - (y === null);      // empty cells stay at the end
        return way * (number ? x - y : collate.compare(x, y));
      });
    }
    return order;
  };

  const drawn = () => {
    const spans = new Map();
    const covered = new Set();
    if (!find && !sort) {
      for (const [r, c, down, across] of data.spans ?? []) {
        spans.set(`${r} ${c}`, [down, across]);
        for (let y = r; y < r + down; y++) for (let x = c; x < c + across; x++) if (y !== r || x !== c) covered.add(`${y} ${x}`);
      }
    }
    const align = (n) => (data.types[n] === 'number' ? 'num' : null);
    const head = h('tr', {}, h('th', { class: 'row-no', scope: 'col' }, h('span', { class: 'sr' }, 'Row')), data.header.map((title, n) => {
      const way = sort?.[0] === n ? sort[1] : 0;
      return h('th', { scope: 'col', class: align(n), 'aria-sort': way ? (way > 0 ? 'ascending' : 'descending') : null },
        data.spans?.length ? title : h('button', { type: 'button', class: 'b', title: 'Sort by this column', onclick: () => {
          sort = way === 0 ? [n, 1] : way > 0 ? [n, -1] : null;
          const left = scroller.scrollLeft;
          drawn();
          scroller.scrollLeft = left;
          scroller.querySelectorAll('thead th button')[n]?.focus({ preventScroll: true });
        } }, h('span', {}, title || ' '), h('i', { 'aria-hidden': 'true' }, way > 0 ? '↑' : way < 0 ? '↓' : '')));
    }));
    const order = rowsNow();
    const number = data.first ?? data.from + 1;
    scroller.replaceChildren(h('table', {}, h('thead', {}, head), h('tbody', {}, order.map(([row, i]) => h('tr', {}, h('th', { class: 'row-no', scope: 'row' }, number + i),
      data.header.map((_, n) => {
        if (covered.has(`${i} ${n}`)) return null;
        const span = spans.get(`${i} ${n}`);
        const value = row[n] ?? '';
        // Only long text wraps; a gene name or a date is not broken in the middle.
        return h('td', { class: value.length > 40 ? 'long' : align(n), dir: 'auto', rowspan: span?.[0], colspan: span?.[1] }, value);
      }))))));
    const total = data.counted ? data.total.toLocaleString() : `more than ${data.total.toLocaleString()}`;
    const loaded = data.rows.length;
    status.textContent = [
      find ? `${order.length.toLocaleString()} of ${loaded.toLocaleString()} loaded rows match` : loaded < data.total ? `${loaded.toLocaleString()} of ${total} rows` : `${total} ${data.total === 1 ? 'row' : 'rows'}`,
      `${data.header.length} ${data.header.length === 1 ? 'column' : 'columns'}${data.columns_cut ? ' (the first 200 are shown)' : ''}`,
      sort && loaded < data.total ? 'sorted within the loaded rows' : '',
    ].filter(Boolean).join(' · ');
    more.hidden = data.from + loaded >= data.total;
    if (!data.rows.length) scroller.append(h('p', { class: 'viewer-state' }, 'There are no rows under the header.'));
  };

  const sheetTabs = () => {
    if (!(data.sheets?.length > 1)) return;
    tabs.replaceChildren(...data.sheets.map((name, i) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(i === data.sheet), tabindex: i === data.sheet ? 0 : -1, onclick: () => open(i) }, name)));
  };
  tabs.addEventListener('keydown', (e) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (by) { e.preventDefault(); open((data.sheet + by + data.sheets.length) % data.sheets.length, true); }
  });

  let asked = 0;
  async function open(sheet, focus) {
    const mine = ++asked;
    status.textContent = 'Opening the sheet…';
    try {
      const next = await api(view.where.preview({ sheet }));
      if (mine !== asked) return;
      data = next;
      sort = null;
      sheetTabs();
      drawn();
      scroller.scrollTo(0, 0);
      if (focus) tabs.children[sheet]?.focus();
    } catch (error) { status.textContent = error.message; }
  }
  more.addEventListener('click', async () => {
    const mine = ++asked;
    more.disabled = true;
    try {
      const next = await api(view.where.preview({ sheet: data.sheet ?? 0, from: data.from + data.rows.length }));
      if (mine === asked && next.rows) {
        const shift = data.rows.length;
        const top = scroller.scrollTop;
        data = { ...data, rows: [...data.rows, ...next.rows], spans: [...(data.spans ?? []), ...(next.spans ?? []).map(([r, ...rest]) => [r + shift, ...rest])] };
        drawn();
        scroller.scrollTop = top;
      }
    } catch (error) { status.textContent = error.message; }
    more.disabled = false;
  });
  let wait = 0;
  search.addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(() => { find = search.value.trim().toLowerCase(); drawn(); }, 150); });
  search.addEventListener('keydown', (e) => { if (e.key === 'Escape' && search.value) { e.preventDefault(); search.value = ''; find = ''; drawn(); } });

  if (!data.header.length) { body.append(h('p', { class: 'viewer-state' }, data.sheets ? 'This sheet is empty.' : 'This table is empty.'), data.sheets?.length > 1 ? tabs : ''); sheetTabs(); return; }
  body.append(h('div', { class: 'table-bar' }, search, status, more), scroller, data.sheets?.length > 1 ? tabs : '');
  sheetTabs();
  drawn();
}

function none(view, data) {
  view.body.append(h('div', { class: 'viewer-state' }, h('p', {}, data.why ?? 'This kind of file cannot be shown here.'),
    data.held ? '' : h('a', { class: 'b main', href: view.where.download, download: view.name }, 'Download')));
}

const SHOW = { image: picture, pdf, table, text, code: text, markdown: prose, document: documentView, slides, none };

hooks.panels.file = (room, path, line) => openFile({ room, path, line: Number(line) || undefined });
hooks.panels.stored = (id) => { const file = rooms().flatMap((r) => [...r.messages.flatMap((m) => m.files ?? []), ...(r.steps ?? []).map((s) => s.file).filter(Boolean)]).find((f) => String(f.id) === id); if (file) openFile(file); };
