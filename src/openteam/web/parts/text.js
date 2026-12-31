// Turns the agents' Markdown into page elements. Everything becomes text nodes: no HTML, no pictures from elsewhere, and
// links only to http and https, with their host shown, because an agent may repeat what it read in a file from somewhere else.
// Formulas are drawn by Temml with trust off; diagrams only inside the sandboxed frame (/parts/diagram.js).
//
// A caller may pass a context so that names of files open them:
//   { open(path, line), picture(target, words) -> element or null, stamp: changes when the pictures do }
import { h } from './element.js';
import { copied, copyButton } from './button.js';
import { straight } from './words.js';
import { highlight, highlightLines } from './highlight.js';
import { diagram } from './diagram.js';

/* ---------- formulas ---------- */

let temml = null; // half a megabyte: read when the first formula comes
const drawing = import.meta.resolve('../assets/vendor/temml-0.14.1.js');

export function math(tex, display = false) {
  const el = h(display ? 'div' : 'span', { class: 'math' });
  const draw = () => {
    try {
      if (tex.length > 5000) throw new Error('too long');
      temml.render(tex, el, {
        displayMode: display,
        trust: false,
        throwOnError: true,
        maxSize: [25, 250],
        maxExpand: 500,
        macros: {},
      });
    } catch {
      el.replaceChildren(h('code', { class: 'math-source' }, display ? tex : `$${tex}$`));
    }
  };
  if (temml) draw();
  else {
    el.append(h('code', { class: 'math-source' }, display ? tex : `$${tex}$`));
    import(drawing)
      .then((m) => {
        temml = m.default;
        draw();
      })
      .catch(() => {});
  }
  el.dataset.tex = tex;
  if (!display) return el;
  el.tabIndex = 0;
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', 'Formula');
  return h('div', { class: 'math-box' }, el, copyButton(tex));
}

/* ---------- names of files ---------- */

const ENDINGS =
  'py|ipynb|js|mjs|cjs|jsx|ts|tsx|json|jsonl|ya?ml|toml|ini|cfg|md|markdown|txt|log|csv|tsv|xlsx|docx|pptx|pdf|png|jpe?g|gif|webp|svg|html?|css|sh|bash|zsh|sql|r|R|rmd|Rmd|diff|patch|c|h|cpp|hpp|java|go|rs|rb|swift|kt|php|pl|lock|xml|tex|bed|gtf|gff|vcf|fa|fasta|nf|smk';
const NAME = `\\/?(?:[\\w~@+.\\-]*\\/)*[\\w@+\\-][\\w@+.\\-]*\\.(?:${ENDINGS})`;
const AT = '(?:(?::|#L)(\\d{1,7})(?:[:\\-]L?\\d{1,7})*)';
const CODE_FILE = new RegExp(`^(${NAME})${AT}?$`); // the whole of a piece of inline code
const LINK_FILE = new RegExp(`^([^\\n]+?)${AT}?$`); // the target of a link, which may hold spaces

// { path, line } when the text names a file that may be opened. Hidden files are never offered; an absolute path is
// refused here only when the caller said where the folder is, else the server decides.
function fileName(text, context, linked = false) {
  if (!context?.open) return null;
  let target = text;
  if (linked) {
    if (/^(?!file:\/\/)([a-z][a-z0-9+.-]*:|\/\/|#)/i.test(target)) return null;
    try {
      target = decodeURI(target.replace(/^file:\/\//i, ''));
    } catch {
      return null;
    }
  }
  const m = target.match(linked ? LINK_FILE : CODE_FILE);
  if (!m) return null;
  const [, path, line] = m;
  if (linked && !line && !new RegExp(`\\.(?:${ENDINGS})$`).test(path) && !/^\.{0,2}\//.test(path)) return null;
  if (path.split('/').some((part) => part.startsWith('.') && part !== '.' && part !== '..')) return null;
  if (context.root && (path.startsWith('/') ? !path.startsWith(`${context.root}/`) : path.startsWith('../')))
    return null;
  return { path, line: line ? +line : undefined };
}

/* ---------- inside a line ---------- */

const INLINE = new RegExp(
  [
    '(?<tick>`+)(?<code>[^`]|[^`][^\\n]*?[^`])\\k<tick>(?!`)',
    '\\\\\\((?<paren>[^\\n]{1,1500}?)\\\\\\)',
    '\\\\\\[(?<bracket>[^\\n]{1,1500}?)\\\\\\]',
    '\\\\(?<escaped>[\\\\`*_$#|~>\\-!{}.+])',
    '\\$\\$(?<double>[^$\\n]{1,1500}?)\\$\\$',
    // "costs $5 and $10" stays text: no space inside the signs, and no letter or digit right after the closing one.
    '(?<![$\\w])\\$(?![\\s$])(?<single>(?:\\\\.|[^$\\\\\\n]){0,1000}?(?:\\\\.|[^$\\\\\\s]))\\$(?![$\\w])',
    '!\\[(?<alt>[^\\[\\]\\n]{0,300})\\]\\(<?(?<src>[^)<>\\n]{1,1000}?)>?(?:\\s+"[^"\\n]*")?\\)',
    '\\[\\^(?<note>[\\w-]{1,40})\\]',
    '\\[(?<label>[^\\[\\]\\n]{1,300})\\]\\((?<url>https?:\\/\\/[^\\s()<>]{1,1500}(?:\\([^\\s()<>]{0,200}\\)[^\\s()<>]{0,500})?)\\)',
    '\\[(?<name>[^\\[\\]\\n]{1,300})\\]\\((?:<(?<wrapped>[^<>\\n]{1,800})>|(?<path>[^()<>\\n]{1,800}))\\)',
    '<(?<angle>https?:\\/\\/[^\\s<>]{1,1500})>',
    '(?<bare>(?:https?:\\/\\/|(?<![\\w./@])www\\.)[^\\s<>"\'`]{1,1500})',
    '\\*\\*(?<bold>[^*\\n](?:[^\\n]{0,1000}?[^*\\n])?)\\*\\*',
    '(?<![\\w*])\\*(?<star>[^*\\s](?:[^*\\n]{0,500}[^*\\s])?)\\*(?![\\w*])',
    '(?<!\\w)_(?<under>[^_\\s](?:[^_\\n]{0,500}[^_\\s])?)_(?!\\w)',
    '~~(?<struck>[^~\\n]{1,500})~~',
    // A file and a line, bare in a sentence. Without a line it stays text: "node.js" is no file.
    `(?<![\\w@.\\/\\-~:])(?<loose>${NAME}:\\d{1,7}(?:-\\d{1,7})?)`,
  ].join('|'),
  'g',
);

const EMOJI = Object.fromEntries(
  (
    'smile:😄 smiley:😃 grin:😁 laughing:😆 wink:😉 blush:😊 thinking:🤔 confused:😕 cry:😢 joy:😂 sweat_smile:😅 ' +
    'eyes:👀 wave:👋 clap:👏 pray:🙏 muscle:💪 +1:👍 thumbsup:👍 -1:👎 thumbsdown:👎 ok_hand:👌 point_right:👉 rocket:🚀 tada:🎉 sparkles:✨ ' +
    'fire:🔥 star:⭐ heart:❤️ zap:⚡ bulb:💡 warning:⚠️ white_check_mark:✅ heavy_check_mark:✔️ x:❌ question:❓ exclamation:❗ bug:🐛 wrench:🔧 ' +
    'hammer:🔨 gear:⚙️ lock:🔒 key:🔑 memo:📝 book:📖 package:📦 chart_with_upwards_trend:📈 chart_with_downwards_trend:📉 bar_chart:📊 ' +
    'mag:🔍 link:🔗 pushpin:📌 calendar:📅 hourglass:⏳ clock:🕒 construction:🚧 red_circle:🔴 green_circle:🟢 yellow_circle:🟡 100:💯 dna:🧬 ' +
    'microscope:🔬 test_tube:🧪 computer:💻 folder:📁 file_folder:📁 email:📧 bell:🔔 stop_sign:🛑 arrow_right:➡️ arrow_left:⬅️'
  )
    .split(' ')
    .map((p) => p.split(':')),
);
const emoji = (text) =>
  text.replace(/:([a-z0-9_+-]{1,30}):/g, (all, name) => (Object.hasOwn(EMOJI, name) ? EMOJI[name] : all));

function link(url, label) {
  let host;
  try {
    host = new URL(url).host;
  } catch {
    return [label ?? url];
  }
  return [
    h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, label ?? url),
    label && !label.includes(host) ? h('span', { class: 'host' }, ` (${host})`) : '',
  ];
}

function opener(context, file, label, kind) {
  return h(
    'button',
    {
      type: 'button',
      class: `file-link ${kind}`,
      title: `Open ${file.path}${file.line ? ` at line ${file.line}` : ''}`,
      onclick: () => context.open(file.path, file.line),
    },
    label,
  );
}

function footnoteRef(number) {
  return h(
    'sup',
    { class: 'note-ref' },
    h(
      'button',
      {
        type: 'button',
        'aria-label': `Footnote ${number}`,
        'data-note': number,
        onclick: (e) =>
          e.target
            .closest('.prose, .md')
            ?.querySelector(`[data-footnote="${number}"]`)
            ?.scrollIntoView({ block: 'nearest' }),
      },
      String(number),
    ),
  );
}

function inline(text, env, depth = 0) {
  if (depth > 3 || text.length > 20000) return [text];
  const out = [];
  let from = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index < from) continue;
    const g = m.groups;
    out.push(emoji(text.slice(from, m.index)));
    from = m.index + m[0].length;
    const context = env.context;
    if (g.code !== undefined) {
      const file = fileName(g.code, context);
      out.push(file ? opener(context, file, h('code', {}, g.code), 'in-code') : h('code', {}, g.code));
    } else if (g.paren !== undefined || g.single !== undefined) out.push(math(g.paren ?? g.single));
    else if (g.bracket !== undefined || g.double !== undefined) out.push(math(g.bracket ?? g.double, true));
    else if (g.escaped !== undefined) out.push(g.escaped);
    else if (g.src !== undefined) {
      // Only a picture that the message brought along is shown; one from elsewhere would tell its server who looked.
      out.push(context?.picture?.(g.src, g.alt) ?? h('span', { class: 'no-picture' }, g.alt || g.src.split('/').pop()));
    } else if (g.note !== undefined) out.push(env.notes.has(g.note) ? footnoteRef(env.notes.get(g.note)) : m[0]);
    else if (g.url !== undefined) out.push(...link(g.url, g.label));
    else if (g.path !== undefined || g.wrapped !== undefined) {
      const target = (g.path ?? g.wrapped).trim();
      const file = fileName(target, context, true);
      // Not ours to open: the words and where they point, as text.
      out.push(file ? opener(context, file, g.name, 'named') : context?.open ? `${g.name} (${target})` : m[0]);
    } else if (g.loose !== undefined) {
      const file = fileName(g.loose, context);
      out.push(file ? opener(context, file, g.loose, 'named') : g.loose);
    } else if (g.angle !== undefined) out.push(...link(g.angle));
    else if (g.bare !== undefined) {
      const url = g.bare.replace(/[.,;:!?)\]]+$/, '');
      out.push(...(url.startsWith('www.') ? link(`https://${url}`, url) : link(url)), g.bare.slice(url.length));
    } else if (g.bold !== undefined) out.push(h('strong', {}, inline(g.bold, env, depth + 1)));
    else if (g.struck !== undefined) out.push(h('s', {}, inline(g.struck, env, depth + 1)));
    else out.push(h('em', {}, inline(g.star ?? g.under, env, depth + 1)));
  }
  out.push(emoji(text.slice(from)));
  return out;
}

// The lines of a paragraph, each on its own row; a backslash that only asks for this is not shown.
const rows = (lines, env) =>
  lines.flatMap((l, i) => [i ? h('br') : '', ...inline(l.replace(/(?<!\\)\\$/, '').trimEnd(), env)]);

/* ---------- code and tables ---------- */

// Above this many lines a block numbers them. The numbers are drawn by the style sheet, so a selection does not take them along.
const NUMBERED = 5;

function codeBlock(name, code, pending = false) {
  const numbered = name !== 'diff' && code.split('\n').length > NUMBERED;
  const inside = numbered
    ? highlightLines(code, name).flatMap((line, i) => [i ? '\n' : '', h('span', { class: 'codeline' }, line)])
    : highlight(code, name);
  return h(
    'figure',
    { class: `code${pending ? ' pending' : ''}${numbered ? ' numbered' : ''}` },
    h('figcaption', {}, h('span', {}, name || 'text'), copyButton(code)),
    h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, inside)),
  );
}

// A cell that begins like a formula would be run by a spreadsheet; an apostrophe makes it text there.
function toCsv(table) {
  const cell = (value) => {
    const safe = /^[=+@\t\r]|^-(?![\d.])/.test(value) ? `'${value}` : value;
    return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
  };
  return table.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n';
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  h('a', { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function words(cell) {
  const copy = cell.cloneNode(true);
  for (const formula of copy.querySelectorAll('[data-tex]')) formula.replaceWith(`$${formula.dataset.tex}$`);
  return copy.textContent;
}

function tableTools(table) {
  const read = () => toCsv([...table.rows].map((tr) => [...tr.cells].map(words)));
  const copy = h('button', { type: 'button', class: 'b plain low' }, 'Copy as CSV');
  copy.addEventListener('click', async () => {
    copy.textContent = (await copied(read())) ? 'Copied' : 'Could not copy. Download it instead.';
    setTimeout(() => {
      copy.textContent = 'Copy as CSV';
    }, 2000);
  });
  return h(
    'div',
    { class: 'table-tools' },
    copy,
    h(
      'button',
      { type: 'button', class: 'b plain low', onclick: () => download('table.csv', `\ufeff${read()}`, 'text/csv') },
      'Download CSV',
    ),
  );
}

// A column that holds only numbers stands at the right, so that they can be compared.
const numbers = (top, body) =>
  top.map((_, n) =>
    body.length &&
    body.every((r) => /^\s*[-+\u2212]?[$€£]?[\d.,]+\s?%?\s*$/.test(r[n] || '0')) &&
    body.some((r) => r[n])
      ? 'right'
      : '',
  );

// sides: "", "right" or "center" for each column; cell(value) makes the content of one cell.
function tableOf(top, body, sides, cell) {
  const side = (n) => (sides[n] ? `to-${sides[n]}` : null);
  const table = h(
    'table',
    {},
    h(
      'thead',
      {},
      h(
        'tr',
        {},
        top.map((c, n) => h('th', { scope: 'col', dir: 'auto', class: side(n) }, cell(c))),
      ),
    ),
    h(
      'tbody',
      {},
      body.map((r) =>
        h(
          'tr',
          {},
          top.map((_, n) => h('td', { dir: 'auto', class: side(n) }, cell(r[n] ?? ''))),
        ),
      ),
    ),
  );
  const scroller = h('div', { class: 'table', tabindex: '0', role: 'group', 'aria-label': 'Table' }, table);
  return body.length > 5 ? h('div', { class: 'table-box' }, scroller, tableTools(table)) : scroller;
}

// A "|" inside code or a formula does not end a cell.
function cells(row) {
  const out = [''];
  for (const [part] of row
    .trim()
    .replace(/^\||(?<!\\)\|$/g, '')
    .matchAll(/`[^`]*`|(?<![$\w])\$(?![\s$])(?:\\.|[^$\\])*?[^$\\\s]\$(?![$\w])|\\.|\||[^`$\\|]+|[\s\S]/g)) {
    if (part === '|') out.push('');
    else out[out.length - 1] += part === '\\|' ? '|' : part;
  }
  return out.map((c) => c.trim());
}

function separated(text, mark) {
  const out = [[]];
  let value = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        value += c;
        i++;
      } else if (c === '"') quoted = false;
      else value += c;
    } else if (c === '"' && !value) quoted = true;
    else if (c === mark) {
      out.at(-1).push(value);
      value = '';
    } else if (c === '\n') {
      out.at(-1).push(value);
      value = '';
      out.push([]);
    } else value += c;
  }
  out.at(-1).push(value);
  return out.filter((r) => r.length > 1 || r[0]);
}

function csvBlock(text, mark) {
  const all = separated(text, mark);
  if (!all.length) return codeBlock(mark === ',' ? 'csv' : 'tsv', text);
  const top = Array.from({ length: Math.min(50, Math.max(...all.map((r) => r.length))) }, (_, n) => all[0][n] ?? '');
  const sides = numbers(top, all.slice(1, 50));
  const table = tableOf(top, all.slice(1, 501), sides, (c) => c);
  return all.length > 501
    ? h('div', {}, table, h('p', { class: 'quiet small' }, `The first 500 of ${all.length - 1} rows are shown.`))
    : table;
}

/* ---------- blocks ---------- */

const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])(?:\s+(.*))?$/;
const FENCE = /^(\s*)(`{3,}|~{3,})\s*([^\s`]*)[^`]*$/;
const SEPARATOR = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const ALERTS = { NOTE: 'Note', TIP: 'Tip', IMPORTANT: 'Important', WARNING: 'Warning', CAUTION: 'Caution' };
const indentOf = (line) => line.match(/^\s*/)[0].replaceAll('\t', '    ').length;
const isTable = (lines, i) =>
  lines[i].includes('|') && SEPARATOR.test(lines[i + 1] ?? '') && lines[i + 1].includes('-');
const starts = (lines, i) =>
  FENCE.test(lines[i]) ||
  ITEM.test(lines[i]) ||
  /^\s*(#{1,6}\s|>|\$\$|\\\[)/.test(lines[i]) ||
  /^\s*([-*_])(\s*\1){2,}\s*$/.test(lines[i]) ||
  isTable(lines, i);

function fenceBlock(name, code, closed, env) {
  const language = name.toLowerCase();
  // A diagram or a formula is drawn once it is complete; until then its source is shown.
  if (closed || !env.live) {
    if (language === 'mermaid' || language === 'svg') return diagram(language, code);
    if (language === 'math' || language === 'latex' || language === 'tex') {
      const drawn = math(code.trim().replace(/^\$\$([\s\S]*)\$\$$|^\\\[([\s\S]*)\\\]$/, '$1$2'), true);
      return drawn.matches('.math-box') ? drawn : codeBlock(name, code);
    }
  }
  if (language === 'csv' || language === 'tsv') return csvBlock(code, language === 'csv' ? ',' : '\t');
  return codeBlock(name, code, !closed && env.live);
}

function listItems(lines, env, depth) {
  const out = [];
  let list = null;
  let i = 0;
  const base = indentOf(lines[0]);
  while (i < lines.length) {
    const m = lines[i].match(ITEM);
    if (!m) {
      i++;
      continue;
    }
    const offset = m[1].length + m[2].length + 1;
    const body = [m[3] ?? ''];
    for (i++; i < lines.length && !(ITEM.test(lines[i]) && indentOf(lines[i]) <= base + 1); i++)
      body.push(lines[i].slice(Math.min(offset, indentOf(lines[i]))));
    const ordered = /\d/.test(m[2]);
    const tag = ordered ? 'OL' : 'UL';
    if (list?.tagName !== tag)
      out.push((list = h(tag, ordered && parseInt(m[2], 10) !== 1 ? { start: parseInt(m[2], 10) } : {})));
    const task = body[0].match(/^\[([ xX])\](?:\s+|$)(.*)$/);
    if (task) body[0] = task[2];
    const inner = parse(body, env, depth + 1);
    const first = inner[0]?.type === 'p' ? inner.shift().make() : null;
    const done = task && task[1] !== ' ';
    list.append(
      h(
        'li',
        { dir: 'auto', class: task ? 'todo' : null },
        task
          ? h('span', { class: 'box', role: 'img', 'aria-label': done ? 'Done' : 'Not done' }, done ? '☑ ' : '☐ ')
          : '',
        first ? [...first.childNodes] : '',
        inner.map((b) => b.make()),
      ),
    );
  }
  return out.length === 1 ? out[0] : h('div', { class: 'lists' }, out);
}

// Each block knows its source, so that an unchanged one is not made again while an answer is being written.
function parse(lines, env, depth = 0) {
  const out = [];
  const add = (type, source, make) => out.push({ type, source, make });
  if (depth > 6) {
    add('p', lines.join('\n'), () => h('p', { dir: 'auto' }, lines.join('\n')));
    return out;
  }
  let para = [];
  const flush = () => {
    const own = para;
    para = [];
    if (own.length) add('p', own.join('\n'), () => h('p', { dir: 'auto' }, rows(own, env)));
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = line.match(FENCE);
    if (fence) {
      flush();
      const [, indent, mark, name] = fence;
      const code = [];
      let closed = false;
      for (i++; i < lines.length; i++) {
        if (lines[i].trim().startsWith(mark) && !lines[i].trim().replaceAll(mark[0], '')) {
          closed = true;
          break;
        }
        code.push(lines[i].slice(Math.min(indent.length, indentOf(lines[i]))));
      }
      const text = code.join('\n');
      add('code', `${name}\n${closed}\n${text}`, () => fenceBlock(name, text, closed, env));
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    const opened = line.trim().match(/^(\$\$|\\\[)/)?.[1];
    if (opened) {
      const end = opened === '$$' ? '$$' : '\\]';
      let j = i;
      let body = line.trim().slice(2);
      while (!body.includes(end) && j + 1 < lines.length && lines[j + 1].trim()) body += `\n${lines[++j]}`;
      const at = body.indexOf(end);
      if (at >= 0 && !body.slice(at + 2).trim()) {
        flush();
        const tex = body.slice(0, at).trim();
        add('math', tex, () => math(tex, true));
        i = j;
        continue;
      }
      if (at < 0 && env.live && j === lines.length - 1) {
        flush();
        add('code', `latex\n${body}`, () => codeBlock('latex', body.trim(), true));
        i = j;
        continue;
      }
    }
    const head = line.match(/^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$/);
    if (head) {
      flush();
      const level = head[1].length;
      add('h', line, () =>
        h(`h${Math.min(6, level - env.top + 2)}`, { dir: 'auto', class: `h${level}` }, inline(head[2], env)),
      );
      continue;
    }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush();
      add('hr', line, () => h('hr'));
      continue;
    }
    if (/^\s*>/.test(line)) {
      flush();
      const quoted = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) quoted.push(lines[i].replace(/^\s*>\s?/, ''));
      i--;
      add('quote', quoted.join('\n'), () => {
        const alert = quoted[0]
          .trim()
          .match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]$/i)?.[1]
          .toUpperCase();
        const inside = parse(alert ? quoted.slice(1) : quoted, env, depth + 1).map((b) => b.make());
        return alert
          ? h(
              'div',
              { class: `alert a-${alert.toLowerCase()}`, role: 'note' },
              h('p', { class: 'alert-name' }, ALERTS[alert]),
              inside,
            )
          : h('blockquote', { dir: 'auto' }, inside);
      });
      continue;
    }
    // While an answer is being written, a header row may stand there before its separator row.
    const unfinished =
      env.live && /^\s*\|/.test(line) && lines.slice(i).every((l) => /^\s*\|/.test(l)) && !isTable(lines, i);
    if (isTable(lines, i) || unfinished) {
      flush();
      const source = [line];
      for (i += 1; i < lines.length && lines[i].includes('|'); i++) source.push(lines[i]);
      i--;
      add('table', source.join('\n'), () => {
        const top = cells(source[0]);
        const told = cells(source[1] && SEPARATOR.test(source[1]) ? source[1] : '');
        const body = source.slice(source[1] && SEPARATOR.test(source[1]) ? 2 : 1).map(cells);
        const sides = numbers(top, body).map((n, k) =>
          /^:-*:$/.test(told[k]) ? 'center' : /-:$/.test(told[k]) ? 'right' : /^:-/.test(told[k]) ? '' : n,
        );
        return tableOf(top, body, sides, (c) => inline(c, env));
      });
      continue;
    }
    if (ITEM.test(line)) {
      flush();
      const items = [];
      let fenced = false;
      for (; i < lines.length; i++) {
        const l = lines[i];
        if (ITEM.test(l) || (l.trim() && indentOf(l) >= 2) || (fenced && l.trim())) items.push(l);
        else if (!l.trim() && (fenced || ITEM.test(lines[i + 1] ?? '') || indentOf(lines[i + 1] ?? '') >= 2))
          items.push('');
        else break;
        if (/^\s*(`{3,}|~{3,})/.test(l)) fenced = !fenced;
      }
      i--;
      add('list', items.join('\n'), () => listItems(items, env, depth));
      continue;
    }
    if (para.length && starts(lines, i)) flush();
    para.push(line);
  }
  flush();
  return out;
}

/* ---------- a whole text ---------- */

// Footnotes are written anywhere and shown at the end, numbered in the order they are first named.
function footnotes(lines) {
  const found = new Map();
  const rest = [];
  let fence = null;
  for (let i = 0; i < lines.length; i++) {
    const mark = lines[i].match(FENCE)?.[2];
    if (mark) fence = !fence ? mark : mark.startsWith(fence) ? null : fence;
    const note = !fence && lines[i].match(/^\[\^([\w-]{1,40})\]:\s?(.*)$/);
    if (!note) {
      rest.push(lines[i]);
      continue;
    }
    const body = [note[2]];
    while (/^(\s{2,}|\t)\S/.test(lines[i + 1] ?? '')) body.push(lines[++i].trim());
    found.set(note[1], body);
  }
  const notes = new Map();
  if (found.size) {
    for (const [, id] of rest.join('\n').matchAll(/\[\^([\w-]{1,40})\]/g))
      if (found.has(id) && !notes.has(id)) notes.set(id, notes.size + 1);
  }
  return { rest, found, notes };
}

function blocks(text, context, live) {
  const { rest, found, notes } = footnotes(straight(text).replaceAll('\r\n', '\n').split('\n'));
  // The largest headline of a text comes right below the title of the page.
  const env = {
    context,
    live,
    notes,
    top: Math.min(6, ...rest.map((l) => l.match(/^(#{1,6})\s+\S/)?.[1].length ?? 6)),
  };
  const out = parse(rest, env);
  if (notes.size) {
    const list = [...notes].map(([id, n]) => [n, found.get(id)]);
    out.push({
      type: 'notes',
      source: JSON.stringify(list),
      make: () =>
        h(
          'section',
          { class: 'footnotes' },
          h(
            'ol',
            {},
            list.map(([n, body]) => h('li', { 'data-footnote': n }, rows(body, env))),
          ),
        ),
    });
  }
  for (const block of out) {
    const numbers = [...block.source.matchAll(/\[\^([\w-]{1,40})\]/g)].map((m) => notes.get(m[1]));
    block.key = `${block.type} ${live && block.type === 'code'} ${numbers} ${block.source.includes('![') ? (context?.stamp ?? '') : ''} ${block.source}`;
  }
  return out;
}

// one sentence of a member: only `code` is marked up
export const coded = (text) =>
  String(text ?? '')
    .split(/`([^`\n]+)`/)
    .map((part, i) => (i % 2 ? h('code', {}, part) : part));

export function plain(text) {
  return [h('p', { class: 'plain', dir: 'auto' }, straight(text).trim())];
}

export function markdown(text, context) {
  try {
    return text.length > 200000 ? plain(text) : blocks(text, context, false).map((b) => b.make());
  } catch {
    return plain(text);
  }
}

/** Brings `box` up to date with a text that is still being written. Blocks that did not change keep their elements;
 *  a block that was not there before gets the class "fresh". Call with { live: false } once the text is complete. */
export function update(box, text, { live = true, ...context } = {}) {
  let next;
  try {
    next = text.length > 200000 ? [{ type: 'p', key: text, make: () => plain(text)[0] }] : blocks(text, context, live);
  } catch {
    next = [{ type: 'p', key: text, make: () => plain(text)[0] }];
  }
  const before = box.blocks ?? [];
  if (!box.blocks) box.replaceChildren();
  box.blocks = next.map((block, i) => {
    const old = before[i];
    if (old?.key === block.key) return old;
    let el;
    try {
      el = block.make();
    } catch {
      el = plain(block.source)[0];
    }
    if (old?.type !== block.type) el.classList.add('fresh');
    if (old) old.el.replaceWith(el);
    else box.append(el);
    return { key: block.key, type: block.type, el };
  });
  for (const gone of before.slice(next.length)) gone.el.remove();
}
