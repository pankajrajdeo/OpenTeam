// Turns the agents' Markdown into page elements. Everything becomes text nodes: no HTML, no pictures, and links only to
// http and https, with their host shown, because an agent may repeat what it read in a file from somewhere else.

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...kids.flat(3).filter((kid) => kid != null && kid !== false && kid !== ''));
  return el;
}

const INLINE = new RegExp([
  '(`+)([^`]|[^`][^\\n]*?[^`])\\1(?!`)',                          // 1, 2: code
  '\\[([^\\[\\]\\n]{1,300})\\]\\((https?:\\/\\/[^\\s()<>]{1,1500}(?:\\([^\\s()<>]{0,200}\\)[^\\s()<>]{0,500})?)\\)', // 3, 4: link
  '(https?:\\/\\/[^\\s<>"\'`]{1,1500})',                          // 5: bare address
  '\\*\\*([^*\\n](?:[^\\n]{0,1000}?[^*\\n])?)\\*\\*',             // 6: bold
  '(?<![\\w*])\\*([^*\\s](?:[^*\\n]{0,500}[^*\\s])?)\\*(?![\\w*])', // 7: italic
  '(?<!\\w)_([^_\\s](?:[^_\\n]{0,500}[^_\\s])?)_(?!\\w)',         // 8: italic
  '~~([^~\\n]{1,500})~~',                                         // 9: struck out
].join('|'), 'g');

function link(url, label) {
  let host;
  try { host = new URL(url).host; } catch { return [label ?? url]; }
  return [h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, label ?? url),
    label && !label.includes(host) ? h('span', { class: 'host' }, ` (${host})`) : ''];
}

function inline(text, depth = 0) {
  if (depth > 3 || text.length > 20000) return [text];
  const out = [];
  let from = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index < from) continue;
    out.push(text.slice(from, m.index));
    from = m.index + m[0].length;
    if (m[1]) out.push(h('code', {}, m[2]));
    else if (m[3]) out.push(...link(m[4], m[3]));
    else if (m[5]) {
      const url = m[5].replace(/[.,;:!?)\]]+$/, '');
      out.push(...link(url), m[5].slice(url.length));
    } else if (m[6]) out.push(h('strong', {}, inline(m[6], depth + 1)));
    else if (m[7] || m[8]) out.push(h('em', {}, inline(m[7] ?? m[8], depth + 1)));
    else out.push(h('s', {}, m[9]));
  }
  out.push(text.slice(from));
  return out;
}

const ITEM = /^(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$/;
const FENCE = /^\s*(`{3,}|~{3,})\s*([^\s`]*)[^`]*$/;
const cells = (row) => row.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map((c) => c.trim().replaceAll('\\|', '|'));

function codeBlock(name, code) {
  const copy = h('button', { type: 'button', class: 'copy' }, 'Copy code');
  copy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(code); copy.textContent = 'Copied'; } catch { copy.textContent = 'Select it to copy'; }
    setTimeout(() => { copy.textContent = 'Copy code'; }, 1600);
  });
  return h('figure', { class: 'code' }, h('figcaption', {}, h('span', {}, name || 'text'), copy),
    h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, code)));
}

function list(lines) {
  const root = { indent: -1, el: null };
  const stack = [root];
  const top = [];
  for (const line of lines) {
    const m = line.match(ITEM);
    if (!m) { stack.at(-1).last?.append(h('br'), ...inline(line.trim())); continue; }
    const indent = m[1].replaceAll('\t', '    ').length;
    while (stack.length > 1 && indent < stack.at(-1).indent) stack.pop();
    if (stack.length === 1 || indent > stack.at(-1).indent + 1) {
      const ordered = /\d/.test(m[2]);
      const el = h(ordered ? 'ol' : 'ul', ordered && parseInt(m[2], 10) !== 1 ? { start: parseInt(m[2], 10) } : {});
      if (stack.length > 1 && stack.length < 6) stack.at(-1).last.append(el); else top.push(el);
      stack.push({ indent, el, last: null });
    }
    const task = m[3].match(/^\[([ xX])\]\s+(.*)$/);
    const item = h('li', { dir: 'auto' }, task ? `${task[1] === ' ' ? '☐' : '☑'} ` : '', inline(task ? task[2] : m[3]));
    stack.at(-1).el.append(item);
    stack.at(-1).last = item;
  }
  return top;
}

function blocks(text) {
  const lines = text.replaceAll('\r\n', '\n').split('\n');
  const out = [];
  let para = [];
  const flush = () => {
    if (para.length) out.push(h('p', { dir: 'auto' }, para.flatMap((l, i) => [i ? h('br') : '', ...inline(l)])));
    para = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = line.match(FENCE);
    if (fence) {
      flush();
      const code = [];
      for (i++; i < lines.length && !(lines[i].trim().startsWith(fence[1]) && !lines[i].trim().slice(fence[1].length).trim()); i++) code.push(lines[i]);
      out.push(codeBlock(fence[2], code.join('\n')));
      continue;
    }
    if (!line.trim()) { flush(); continue; }
    const head = line.match(/^(#{1,6})\s+(.+?)\s*#*$/);
    if (head) { flush(); out.push(h(head[1].length < 3 ? 'h3' : 'h4', { dir: 'auto' }, inline(head[2]))); continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flush(); out.push(h('hr')); continue; }
    if (/^\s*>/.test(line)) {
      flush();
      const quoted = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) quoted.push(lines[i].replace(/^\s*>\s?/, ''));
      i--;
      out.push(h('blockquote', { dir: 'auto' }, quoted.flatMap((l, n) => [n ? h('br') : '', ...inline(l)])));
      continue;
    }
    if (line.includes('|') && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1] ?? '') && lines[i + 1].includes('-')) {
      flush();
      const top = cells(line);
      const rows = [];
      for (i += 2; i < lines.length && lines[i].includes('|'); i++) rows.push(cells(lines[i]));
      i--;
      out.push(h('div', { class: 'table', tabindex: '0', role: 'region', 'aria-label': 'Table' }, h('table', {},
        h('thead', {}, h('tr', {}, top.map((c) => h('th', { scope: 'col', dir: 'auto' }, inline(c))))),
        h('tbody', {}, rows.map((r) => h('tr', {}, top.map((_, n) => h('td', { dir: 'auto' }, inline(r[n] ?? '')))))))));
      continue;
    }
    if (ITEM.test(line)) {
      flush();
      const items = [];
      for (; i < lines.length; i++) {
        if (ITEM.test(lines[i]) || (lines[i].trim() && /^\s{2,}/.test(lines[i]) && !FENCE.test(lines[i]))) items.push(lines[i]);
        else if (!lines[i].trim() && ITEM.test(lines[i + 1] ?? '')) continue;
        else break;
      }
      i--;
      out.push(...list(items));
      continue;
    }
    para.push(line);
  }
  flush();
  return out;
}

export function plain(text) {
  return [h('p', { class: 'plain', dir: 'auto' }, String(text ?? '').trim())];
}

export function markdown(text) {
  try {
    return text.length > 200000 ? plain(text) : blocks(text);
  } catch {
    return plain(text);
  }
}
