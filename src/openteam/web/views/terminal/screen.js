// What a terminal looks like: xterm.js (MIT, assets/vendor, see its README there), loaded the first time a terminal is shown.
// The page's content policy lets no script write a style element or attribute. xterm.js does both, so its style elements become
// constructed style sheets, and the colours of letters the style property of their span: both are what the policy allows.
import { shells, keys, size } from './link.js';

const at = (name) => new URL(`../../assets/vendor/${name}`, import.meta.url).href;
let loading = null;

function sheet(href) {
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = href;
  const done = new Promise((ok, no) => {
    link.onload = ok;
    link.onerror = no;
  });
  document.head.append(link);
  return done;
}

let styling = null;
export const styled = () =>
  (styling ??= Promise.all([
    sheet(at('xterm-6.0.0.css')),
    sheet(new URL('../../styles/terminal.css', import.meta.url).href),
  ])).catch((error) => {
    styling = null;
    throw error;
  });

export const loaded = () =>
  (loading ??= Promise.all([
    import(at('xterm-6.0.0.js')),
    import(at('xterm-addon-fit-0.11.0.js')),
    import(at('xterm-addon-search-0.16.0.js')),
    import(at('xterm-addon-web-links-0.12.0.js')),
    styled(),
    // xterm measures one letter once: the page's mono font must be there first, or the columns drift.
    document.fonts.load('400 13px "IBM Plex Mono"').catch(() => null),
  ]).then(([x, fit, search, links]) => ({
    Terminal: x.Terminal,
    Fit: fit.FitAddon,
    Search: search.SearchAddon,
    Links: links.WebLinksAddon,
  }))).catch((error) => {
    loading = null;
    throw error;
  });

// The colours of single letters: xterm.js writes them as a style attribute on a span, which the policy blocks. Only a colour, a
// background colour and the spacing of letters are let through, as the style property; any other style attribute stays blocked.
const COLOURS = /^(?:\s*(?:color|background-color|letter-spacing)\s*:\s*[#\w.,()\s%-]+;?)+\s*$/;
const plain = Element.prototype.setAttribute;
let lettered = false;
function colouredLetters() {
  if (lettered) return;
  lettered = true;
  Object.defineProperty(HTMLSpanElement.prototype, 'setAttribute', {
    configurable: true,
    writable: true,
    value(name, value) {
      if (name === 'style' && COLOURS.test(value) && !/url|expression/i.test(value)) this.style.cssText = value;
      else plain.call(this, name, value);
    },
  });
}

function styleSheet() {
  const el = document.createElement('template'); // never drawn, it only holds the place
  const kept = new CSSStyleSheet();
  let text = '';
  Object.defineProperty(el, 'textContent', {
    get: () => text,
    set: (value) => {
      text = String(value ?? '');
      kept.replaceSync(text);
    },
  });
  const remove = el.remove.bind(el);
  el.remove = () => {
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== kept);
    remove();
  };
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, kept];
  return el;
}
const fenced = new Proxy(document, {
  get(target, key) {
    if (key === 'createElement')
      return (tag, options) => {
        if (tag === 'style') return styleSheet();
        return target.createElement(tag, options);
      };
    const value = Reflect.get(target, key, target);
    return typeof value === 'function' ? value.bind(target) : value;
  },
});

// One part of xterm.js asks the page's own document for its style element, and only while it opens.
function opening(work) {
  const made = document.createElement;
  document.createElement = (tag, options) => (tag === 'style' ? styleSheet() : made.call(document, tag, options));
  try {
    work();
  } finally {
    delete document.createElement;
  }
}

// The colours of the page's tokens, as numbers xterm reads.
const probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
export function colour(token) {
  const el = document.createElement('i');
  el.style.color = `var(${token})`;
  document.body.append(el);
  const css = getComputedStyle(el).color;
  el.remove();
  probe.clearRect(0, 0, 1, 1);
  probe.fillStyle = css;
  probe.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = probe.getImageData(0, 0, 1, 1).data;
  return a === 255
    ? `#${[r, g, b].map((n) => n.toString(16).padStart(2, '0')).join('')}`
    : `rgba(${r},${g},${b},${a / 255})`;
}
const NAMES = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'];
function theme() {
  const out = {
    background: colour('--term-ground'),
    foreground: colour('--text'),
    cursor: colour('--text'),
    cursorAccent: colour('--term-ground'),
    selectionBackground: colour('--term-selected'),
    selectionInactiveBackground: colour('--term-selected'),
    scrollbarSliderBackground: colour('--term-bar'),
    scrollbarSliderHoverBackground: colour('--edge'),
    scrollbarSliderActiveBackground: colour('--edge'),
  };
  NAMES.forEach((n, i) => {
    out[n] = colour(`--term-${i}`);
    out[`bright${n[0].toUpperCase()}${n.slice(1)}`] = colour(`--term-${i + 8}`);
  });
  return out;
}
function letters() {
  const el = document.createElement('i');
  el.style.fontSize = 'var(--t13)';
  document.body.append(el);
  const px = parseFloat(getComputedStyle(el).fontSize) || 13;
  el.remove();
  return px;
}

const screens = new Set();
const restyle = () => {
  const now = theme();
  for (const s of screens) s.term.options.theme = now;
};
new MutationObserver(restyle).observe(document.documentElement, { attributeFilter: ['data-theme'] });
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', restyle);

const WEB = /^https?:\/\//i;
// A file of the folder, as programs print it: src/a.js, ./a.js:12, a/b.py:3:7.
const FILE = /(?:\.{1,2}\/)?(?:[\w@.-]+\/)+[\w@.-]+\.[A-Za-z0-9]{1,8}(?::\d+)?/g;

// The screen of one terminal: made once, kept while the terminal is open, and moved into whichever view shows it.
// `on`: { key(e) -> true when the page took the key, file(path, line), selected(text) }
export async function screenOf(id, on) {
  const one = shells.get(id);
  if (!one) return null;
  if (one.screen) return one.screen;
  const x = await loaded();
  if (one.screen) return one.screen;
  colouredLetters();
  const term = new x.Terminal({
    documentOverride: fenced,
    fontFamily: getComputedStyle(document.documentElement).getPropertyValue('--mono').trim() || 'monospace',
    fontSize: letters(),
    lineHeight: 1.25,
    scrollback: 5000,
    minimumContrastRatio: 4.5,
    screenReaderMode: true,
    allowProposedApi: true,
    macOptionClickForcesSelection: true,
    theme: theme(),
  });
  const fit = new x.Fit();
  const search = new x.Search();
  term.loadAddon(fit);
  term.loadAddon(search);
  term.loadAddon(
    new x.Links((event, uri) => {
      if (WEB.test(uri)) window.open(uri, '_blank', 'noopener,noreferrer');
    }),
  );
  term.registerLinkProvider({
    provideLinks(row, give) {
      const line = term.buffer.active.getLine(row - 1)?.translateToString(true) ?? '';
      const found = [];
      for (const m of line.matchAll(FILE)) {
        if (WEB.test(line.slice(Math.max(0, m.index - 8), m.index + 1))) continue;
        const [path, number] = m[0].split(':');
        found.push({
          text: m[0],
          range: { start: { x: m.index + 1, y: row }, end: { x: m.index + m[0].length, y: row } },
          activate: () => on.file(path.replace(/^\.\//, ''), Number(number) || undefined),
        });
      }
      give(found.length && one.info.room ? found : undefined);
    },
  });
  term.attachCustomKeyEventHandler((e) => !on.key(e));
  term.onData((data) => keys(id, data));
  term.onResize(({ cols, rows }) => size(id, cols, rows));
  term.onSelectionChange(() => on.selected(term.getSelection()));
  const host = document.createElement('div');
  host.className = 'term-screen';
  // A row of the file tree, dropped here, puts in its path as one word. Nothing runs before the person presses Enter.
  const ours = (e) => e.dataTransfer?.types.includes('application/x-openteam-file');
  host.addEventListener('dragover', (e) => {
    if (ours(e)) e.preventDefault();
  });
  host.addEventListener('drop', (e) => {
    if (!ours(e)) return;
    e.preventDefault();
    const path = e.dataTransfer.getData('text/plain');
    term.paste(/^[\w@%+=:,./-]+$/.test(path) ? `${path} ` : `'${path.replaceAll("'", "'\\''")}' `);
    term.focus();
  });
  host.setAttribute('translate', 'no'); // a translating browser would change what programs printed
  const screen = {
    term,
    host,
    search,
    opened: false,
    show(box) {
      box.append(host);
      if (!this.opened) {
        opening(() => term.open(host));
        term.textarea?.setAttribute('aria-label', `Terminal, ${one.info.shell}. F6 leaves it.`);
        this.opened = true;
      }
      requestAnimationFrame(() => this.fit());
    },
    fit() {
      if (!host.isConnected || !host.clientWidth) return;
      try {
        fit.fit();
      } catch {
        /* not drawn yet */
      }
    },
    end() {
      screens.delete(screen);
      term.dispose();
      host.remove();
    },
  };
  new ResizeObserver(() => screen.fit()).observe(host);
  one.write = (chunk, fresh) => {
    if (fresh) term.reset();
    term.write(chunk);
  };
  for (const chunk of one.held.splice(0)) term.write(chunk);
  one.screen = screen;
  screens.add(screen);
  return screen;
}
