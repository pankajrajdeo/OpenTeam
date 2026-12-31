// What a file is called, of what kind it is, and where the server gives it.
import { h } from '../../parts/element.js';

export const PICTURES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const DRAWN = ['png', 'jpg', 'jpeg', 'gif', 'webp'];

// What an agent showed is stored under a name that begins with a piece of its hash.
export const shownName = (file) =>
  (file.source === 'agent' ? file.name.replace(/^[0-9a-f]{12}-/, '') : file.name) || 'file';
// A long name is cut in the middle, so that its end, with the kind of file, stays in sight.
export function middle(name) {
  if (name.length <= 20) return [name];
  const letters = [...new Intl.Segmenter().segment(name)].map((l) => l.segment);
  return [
    h('span', { class: 'mid-head' }, letters.slice(0, -10).join('')),
    h('span', { class: 'mid-tail' }, letters.slice(-10).join('')),
  ];
}
export const ending = (name) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '');
const KINDS = {
  pdf: 'PDF',
  docx: 'Word document',
  epub: 'EPUB book',
  xlsx: 'Excel workbook',
  xlsm: 'Excel workbook',
  pptx: 'PowerPoint slides',
  csv: 'CSV table',
  tsv: 'TSV table',
  md: 'Markdown',
  ipynb: 'Notebook',
  png: 'Picture',
  jpg: 'Picture',
  jpeg: 'Picture',
  gif: 'Picture',
  webp: 'Picture',
  svg: 'SVG picture',
  html: 'Web page',
  htm: 'Web page',
  mmd: 'Diagram',
  txt: 'Text',
};
export const kindName = (name) => KINDS[ending(name)] ?? (ending(name) ? `${ending(name).toUpperCase()} file` : 'File');

// What the tab "Files" puts together. A file of another ending, such as source code, belongs to the changes.
const GROUPS = {
  'Pages to try': ['html', 'htm'],
  Documents: ['pdf', 'docx', 'epub', 'pptx', 'md', 'txt', 'ipynb', 'mmd', 'rtf', 'odt'],
  Tables: ['csv', 'tsv', 'xlsx', 'xlsm'],
  Images: [...DRAWN, 'svg'],
};
export const groupOf = (name) => Object.keys(GROUPS).find((g) => GROUPS[g].includes(ending(name))) ?? null;
export const GROUP_ICONS = {
  'Pages to try': 'web',
  Documents: 'read',
  Tables: 'list',
  Images: 'image',
  'Other files': 'read',
};

export function addresses(target) {
  if (target.id) {
    const base = `/api/files/${target.id}`;
    return {
      raw: base,
      download: `${base}?download=1`,
      preview: (more) => `${base}/preview?${new URLSearchParams(more)}`,
    };
  }
  // From the tree of the project, a hidden file may be asked for, and a key file only after the person asked to see it.
  const base = `/api/rooms/${encodeURIComponent(target.room)}/file?${new URLSearchParams({ path: target.path, ...(target.tree && { tree: 1 }), ...(target.secret && { secret: 1 }) })}`;
  return {
    raw: base,
    download: `${base}&download=1`,
    preview: (more) => `${base}&${new URLSearchParams({ preview: 1, ...more })}`,
  };
}

// A picture of the folder, such as one that was changed. Nothing for other files.
export function pictureOf(path, room) {
  if (!DRAWN.includes(ending(path))) return null;
  const img = h('img', {
    class: 'in-doc',
    src: addresses({ room, path }).raw,
    alt: `${path} as it is now`,
    loading: 'lazy',
  });
  img.addEventListener('error', () =>
    img.replaceWith(h('p', { class: 'quiet small pad-in' }, 'The picture could not be loaded.')),
  );
  return img;
}

// A file that looks like a key by its name: the tree does not open it before the person asks.
export const isKey = (path) =>
  /^(\.env.*|\.netrc|\.npmrc|\.pypirc|id_[a-z0-9]+|.*\.(pem|key|p12|pfx|keychain-db|kdbx?|ppk|jks|keystore|gpg|ovpn|mobileprovision)|((client[-_])?secrets?|credentials?)(\.(json|ya?ml|toml|ini|txt|csv))?|service[-_]account.*\.json|(pass(word|wort)s?|passwd)(\..+)?)$/i.test(
    path.split('/').pop(),
  );
