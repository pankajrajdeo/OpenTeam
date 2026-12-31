// The part "Search" of the tab Files: words or a pattern in the text of the project's files, with the options that a programmer expects
// (capitals, whole words, pattern, which files). A hit opens its file at the line. The server does the reading and says when it stopped early.
import { h, icon } from '../../parts/element.js';
import { path as shortPath } from '../../parts/path.js';
import { keyed } from '../../parts/keyed.js';
import { failed } from '../../parts/notice.js';
import { count } from '../../parts/words.js';
import { api } from '../../app/server.js';

const WAIT = 450;
const views = new Map();
const OPTIONS = [
  ['case', 'Aa', 'Match capitals'],
  ['word', 'ab', 'Whole words only'],
  ['regex', '.*', 'Pattern (regular expression)'],
];

export function grepOf(room, hands) {
  if (!views.has(room)) views.set(room, make(room));
  const v = views.get(room);
  v.hands = hands;
  return v;
}

function make(room) {
  const v = { el: h('form', { class: 'grep-view', role: 'search', 'aria-label': 'Search in files' }) };
  const on = { case: false, word: false, regex: false };
  const closed = new Set(); // files whose hits are folded
  let result = null;
  let problem = null;
  let busy = false;
  let asked = 0;
  let due = 0;

  const words = h('input', {
    type: 'search',
    'aria-label': 'Search in files',
    placeholder: 'Search in files',
    autocomplete: 'off',
    spellcheck: 'false',
    enterkeyhint: 'search',
    maxlength: '500',
  });
  const buttons = OPTIONS.map(([key, text, name]) =>
    h(
      'button',
      {
        type: 'button',
        class: 'grep-opt',
        'aria-pressed': 'false',
        'aria-label': name,
        title: name,
        onclick: (e) => {
          on[key] = !on[key];
          e.currentTarget.setAttribute('aria-pressed', String(on[key]));
          go();
        },
      },
      text,
    ),
  );
  const only = h('input', {
    type: 'text',
    'aria-label': 'Only these files',
    placeholder: '*.py, src/**',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const not = h('input', {
    type: 'text',
    'aria-label': 'Leave out these files',
    placeholder: '*.test.js, dist/**',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const status = h('p', { class: 'quiet small grep-status', role: 'status' });
  const out = h('div', { class: 'grep-results' });
  v.el.append(
    h('div', { class: 'with-i' }, icon('search', 's'), words),
    h('div', { class: 'grep-opts' }, ...buttons),
    h(
      'details',
      { class: 'grep-more' },
      h('summary', {}, 'Which files'),
      h('label', {}, h('span', {}, 'Only these'), only),
      h('label', {}, h('span', {}, 'Leave out'), not),
    ),
    status,
    out,
  );
  v.el.addEventListener('submit', (e) => {
    e.preventDefault();
    go(true);
  });
  words.addEventListener('input', () => go());
  for (const input of [only, not]) input.addEventListener('input', () => go());

  function go(now = false) {
    clearTimeout(due);
    if (!words.value.trim()) {
      asked++;
      result = problem = null;
      busy = false;
      draw();
      return;
    }
    due = setTimeout(run, now ? 0 : WAIT);
  }

  async function run() {
    const mine = ++asked;
    busy = true;
    draw();
    const q = new URLSearchParams({
      q: words.value,
      include: only.value,
      exclude: not.value,
      ...(on.case && { case: 1 }),
      ...(on.word && { word: 1 }),
      ...(on.regex && { regex: 1 }),
    });
    try {
      const got = await api(`/api/rooms/${encodeURIComponent(room)}/grep?${q}`);
      if (mine !== asked) return;
      result = { ...got, words: words.value };
      problem = null;
    } catch (error) {
      if (mine !== asked) return;
      problem = error;
    }
    busy = false;
    draw();
  }

  function draw() {
    out.setAttribute('aria-busy', String(busy));
    if (problem) {
      status.textContent = '';
      out.replaceChildren(failed(problem, () => run()));
      out.kept = null;
      return;
    }
    status.textContent = busy
      ? 'Searching…'
      : !result
        ? ''
        : !result.hits
          ? `Nothing in the files has ${on.regex ? 'this pattern' : 'these words'}.${result.cut === 'time' ? ' The search stopped after 12 seconds.' : ''}`
          : `${count(result.hits, 'hit')} in ${count(result.files.length, 'file')}.${result.cut === 'hits' ? ' Only the first 500 are shown. Use more words, or name the files.' : result.cut === 'time' ? ' The search stopped after 12 seconds, so there may be more.' : ''}`;
    if (out.firstElementChild?.classList.contains('note')) out.replaceChildren();
    keyed(
      out,
      busy && !result
        ? []
        : (result?.files ?? []).map((f) => ({
            key: f.path,
            sign: `${closed.has(f.path)}|${f.hits.map((x) => x.line).join()}|${result.words}`,
            make: () => file(f),
          })),
    );
  }

  function file(f) {
    const shut = closed.has(f.path);
    const fold = h(
      'button',
      {
        type: 'button',
        class: 'grep-file',
        'aria-expanded': String(!shut),
        onclick: () => {
          if (closed.has(f.path)) closed.delete(f.path);
          else closed.add(f.path);
          draw();
        },
      },
      icon('right', 's tree-chev'),
      shortPath(f.path),
      h('span', { class: 'quiet small num' }, String(f.hits.length)),
    );
    return h(
      'section',
      { class: 'grep-hits' },
      h('h3', {}, fold),
      shut
        ? ''
        : h(
            'ul',
            {},
            f.hits.map((x) =>
              h(
                'li',
                {},
                h(
                  'button',
                  {
                    type: 'button',
                    class: 'grep-hit',
                    onclick: () => v.hands.open({ room, path: f.path, line: x.line, tree: true }),
                  },
                  h('span', { class: 'num quiet' }, String(x.line)),
                  h(
                    'span',
                    { class: 'grep-text', dir: 'auto' },
                    x.text.map(([text, hit]) => (hit ? h('mark', {}, text) : text)),
                  ),
                ),
              ),
            ),
          ),
    );
  }

  v.focus = (text) => {
    if (text) words.value = text;
    words.focus();
    words.select();
    if (text) go(true);
  };
  v.draw = draw;
  return v;
}
