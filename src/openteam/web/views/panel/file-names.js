// What a file is called, of what kind it is, and where the server gives it.
import { h } from '../../parts/element.js';

export const PICTURES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const DRAWN = ['png', 'jpg', 'jpeg', 'gif', 'webp'];

// What an agent showed is stored under a name that begins with a piece of its hash.
export const shownName = (file) => (file.source === 'agent' ? file.name.replace(/^[0-9a-f]{12}-/, '') : file.name) || 'file';
export const ending = (name) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '');
export const size = (bytes) => (bytes == null ? '' : bytes < 1000 ? `${bytes} bytes` : bytes < 1e6 ? `${Math.round(bytes / 1000)} KB` : `${(bytes / 1e6).toFixed(1)} MB`);
const KINDS = { pdf: 'PDF', docx: 'Word document', xlsx: 'Excel workbook', xlsm: 'Excel workbook', pptx: 'PowerPoint slides', csv: 'CSV table', tsv: 'TSV table', md: 'Markdown', ipynb: 'Notebook', png: 'Picture', jpg: 'Picture', jpeg: 'Picture', gif: 'Picture', webp: 'Picture', svg: 'SVG picture', html: 'Web page', htm: 'Web page', mmd: 'Diagram', txt: 'Text' };
export const kindName = (name) => KINDS[ending(name)] ?? (ending(name) ? `${ending(name).toUpperCase()} file` : 'File');

// What this computer opens on a click. The server looks at the file itself too.
const OPENS = ['pdf', 'docx', 'xlsx', 'pptx', 'csv', 'tsv', 'md', 'txt', ...DRAWN];
export const opensHere = (name) => OPENS.includes(ending(name));

// What the tab "Files" puts together. A file of another ending, such as source code, belongs to the changes.
const GROUPS = { 'Pages to try': ['html', 'htm'], Documents: ['pdf', 'docx', 'pptx', 'md', 'txt', 'ipynb', 'mmd', 'rtf', 'odt'], Tables: ['csv', 'tsv', 'xlsx', 'xlsm'], Images: [...DRAWN, 'svg'] };
export const groupOf = (name) => Object.keys(GROUPS).find((g) => GROUPS[g].includes(ending(name))) ?? null;
export const GROUP_ICONS = { 'Pages to try': 'web', Documents: 'read', Tables: 'list', Images: 'image', 'Other files': 'read' };

export function addresses(target) {
  if (target.id) {
    const base = `/api/files/${target.id}`;
    return { raw: base, download: `${base}?download=1`, preview: (more) => `${base}/preview?${new URLSearchParams(more)}` };
  }
  const base = `/api/rooms/${encodeURIComponent(target.room)}/file?${new URLSearchParams({ path: target.path })}`;
  return { raw: base, download: `${base}&download=1`, preview: (more) => `${base}&${new URLSearchParams({ preview: 1, ...more })}` };
}

// A picture of the folder, such as one that was changed. Nothing for other files.
export function pictureOf(path, room) {
  if (!DRAWN.includes(ending(path))) return null;
  const img = h('img', { class: 'in-doc', src: addresses({ room, path }).raw, alt: `${path} as it is now`, loading: 'lazy' });
  img.addEventListener('error', () => img.replaceWith(h('p', { class: 'quiet small pad-in' }, 'The picture could not be loaded.')));
  return img;
}
