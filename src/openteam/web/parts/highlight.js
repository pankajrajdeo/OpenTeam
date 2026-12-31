// Light colouring of code: comments, strings, numbers and keywords. Everything stays text.

const words = (list) => `\\b(?:${list.trim().replaceAll(/\s+/g, '|')})\\b`;
const NUMBER = '\\b(?:0[xX][\\da-fA-F_]+|\\d[\\d_]*(?:\\.\\d+)?(?:[eE][-+]?\\d+)?)\\b';
// Each pattern either closes or runs to the end, so that an open quote is never searched for twice.
const END = '$(?![\\s\\S])';
const DOUBLE = '"(?:\\\\[\\s\\S]|[^"\\\\\\n])*"?';
const SINGLE = "'(?:\\\\[\\s\\S]|[^'\\\\\\n])*'?";
const BLOCK = `\\/\\*[\\s\\S]*?(?:\\*\\/|${END})`;

const rule = (comment, string, keyword, extra = '', flags = 'gm') =>
  new RegExp(`(?<c>${comment})|(?<s>${string})|(?<n>${NUMBER})|(?<k>${keyword})${extra}`, flags);

const js =
  'await async break case catch class const continue default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while yield interface type enum implements private public readonly';
const LANGUAGES = {
  python: () =>
    rule(
      '#[^\\n]*',
      `[rbfuRBFU]{0,2}(?:"""[\\s\\S]*?(?:"""|${END})|'''[\\s\\S]*?(?:'''|${END})|${DOUBLE}|${SINGLE})`,
      words(
        'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield match case self',
      ),
    ),
  javascript: () =>
    rule(`\\/\\/[^\\n]*|${BLOCK}`, `${DOUBLE}|${SINGLE}|\`(?:\\\\[\\s\\S]|[^\`\\\\])*(?:\`|${END})`, words(js)),
  json: () => rule('(?!)', DOUBLE, words('true false null')),
  bash: () =>
    rule(
      '(?<![^\\s;])#[^\\n]*',
      `${DOUBLE}|'[^'\\n]*'?`,
      words(
        'if then else elif fi for in do done while until case esac function return export local set cd echo source exit',
      ),
      '|(?<v>\\$\\{?[\\w@?#]+\\}?)',
    ),
  sql: () =>
    rule(
      `--[^\\n]*|${BLOCK}`,
      `${SINGLE}|${DOUBLE}`,
      words(
        'select from where and or not null is in as on join left right inner outer full group by order having limit offset insert into values update set delete create table view index drop alter union all distinct case when then else end with count sum avg min max desc asc between like exists primary key',
      ),
      '',
      'gim',
    ),
  r: () =>
    rule(
      '#[^\\n]*',
      `${DOUBLE}|${SINGLE}`,
      words('function if else for while repeat break next return in TRUE FALSE NULL NA Inf NaN library require'),
    ),
  yaml: () =>
    rule(
      '(?<![^\\s])#[^\\n]*',
      `${DOUBLE}|${SINGLE}`,
      words('true false null yes no'),
      '|(?<v>^\\s*(?:-\\s+)?[\\w.\\-\\/]+(?=:(?:\\s|$)))',
    ),
  html: () =>
    new RegExp(
      `(?<c><!--[\\s\\S]*?(?:-->|${END}))|(?<s>(?<==)(?:"[^"<>]*"?|'[^'<>]*'?))|(?<k><\\/?[A-Za-z][\\w:\\-]*|\\/?>)|(?<v>\\b[\\w\\-:]+(?==["']))`,
      'gm',
    ),
  css: () =>
    new RegExp(
      `(?<c>${BLOCK})|(?<s>${DOUBLE}|${SINGLE})|(?<n>#[\\da-fA-F]{3,8}\\b|-?\\b\\d+(?:\\.\\d+)?(?:px|em|rem|%|vh|vw|s|ms|deg|fr)?)|(?<k>@[\\w-]+|!important)|(?<v>(?<![\\w-])-{0,2}[A-Za-z][\\w-]*(?=\\s*:[^;{}\\n]*;))`,
      'gm',
    ),
  diff: () => /(?<h>^(?:@@|diff |index |\+\+\+ |--- )[^\n]*)|(?<a>^\+[^\n]*)|(?<d>^-[^\n]*)/gm,
};
const ALIASES = {
  py: 'python',
  js: 'javascript',
  jsx: 'javascript',
  ts: 'javascript',
  tsx: 'javascript',
  typescript: 'javascript',
  sh: 'bash',
  shell: 'bash',
  zsh: 'bash',
  console: 'bash',
  yml: 'yaml',
  xml: 'html',
  svg: 'html',
  jsonl: 'json',
  patch: 'diff',
};
const made = new Map();

/** [[kind or '', text], ...] that together are the code. */
function tokens(code, language) {
  const name = String(language ?? '').toLowerCase();
  const key = Object.hasOwn(ALIASES, name) ? ALIASES[name] : name;
  if (!Object.hasOwn(LANGUAGES, key) || code.length > 300000) return [['', code]];
  if (!made.has(key)) made.set(key, LANGUAGES[key]());
  const out = [];
  let from = 0;
  for (const m of code.matchAll(made.get(key))) {
    if (!m[0]) continue;
    if (m.index > from) out.push(['', code.slice(from, m.index)]);
    out.push([Object.keys(m.groups).find((k) => m.groups[k] !== undefined), m[0]]);
    from = m.index + m[0].length;
  }
  if (from < code.length) out.push(['', code.slice(from)]);
  return out;
}

function node([kind, text]) {
  if (!kind) return text;
  const span = document.createElement('span');
  span.className = `tk-${kind}`;
  span.textContent = text;
  return span;
}

export const highlight = (code, language) => tokens(code, language).map(node);

/** The same, one list of nodes for each line. */
export function highlightLines(code, language) {
  const lines = [[]];
  for (const [kind, text] of tokens(code, language)) {
    text.split('\n').forEach((piece, i) => {
      if (i) lines.push([]);
      if (piece) lines.at(-1).push(node([kind, piece]));
    });
  }
  return lines;
}
