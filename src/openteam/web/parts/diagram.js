// Diagrams, SVG and HTML previews. What is drawn may have been written by an agent, so it never runs in the page: it
// goes by message into frame.html, a sandboxed frame without an origin that cannot reach any server.

const frames = new Map(); // the window of a frame -> what to do with its messages
let openLarge = null;

/** viewer.js shows a diagram in the side panel. */
export function onLarge(show) {
  openLarge = show;
}

const dark = () =>
  (document.documentElement.dataset.theme ??
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';

addEventListener('message', (e) => frames.get(e.source)?.(e.data ?? {}));
function repaint() {
  for (const [window, hear] of frames) {
    if (!hear.frame.isConnected) frames.delete(window);
    else hear.send();
  }
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', repaint);
new MutationObserver(repaint).observe(document.documentElement, { attributeFilter: ['data-theme'] });

function make(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  Object.assign(el, props);
  el.append(...kids);
  return el;
}

/** An <iframe> that draws `text` (a string, or a promise of one). kind: mermaid, svg or html. heard({ height, svg, error }) says how it went. */
export function frame(kind, text, { title = 'Preview', heard } = {}) {
  const el = make('iframe', { className: `sandbox k-${kind}`, title });
  el.setAttribute('sandbox', 'allow-scripts');
  el.addEventListener('load', () => {
    if (!el.contentWindow) return;
    for (const [window, hear] of frames) if (!hear.frame.isConnected) frames.delete(window);
    const hear = (data) => {
      if (data.ready) hear.send();
      else if (kind !== 'html') heard?.(data);
    };
    hear.frame = el;
    hear.send = async () => {
      const words = await text;
      el.contentWindow?.postMessage({ kind, text: words, dark: dark() }, '*');
    };
    frames.set(el.contentWindow, hear);
    hear.send(); // the frame may have said "ready" before we listened
  });
  el.src = '/frame.html';
  return el;
}

/** A drawing with its source behind it. */
export function diagram(kind, text, { large = false, toggled = true } = {}) {
  const name = kind === 'svg' ? 'SVG picture' : 'Diagram';
  let svg = null;
  const source = make(
    'pre',
    { className: 'diagram-source', hidden: true, tabIndex: 0 },
    make('code', { textContent: text }),
  );
  const problem = make('p', { className: 'error', hidden: true, role: 'alert' });
  const save = make('button', {
    type: 'button',
    className: 'b plain low',
    textContent: 'Download SVG',
    disabled: true,
  });
  const toggle = make('button', { type: 'button', className: 'b plain low', textContent: 'Source' });
  const drawing = frame(kind, text, {
    title: name,
    heard: (data) => {
      if (data.error) {
        problem.textContent = `This ${name.toLowerCase()} could not be drawn. ${data.error}`;
        problem.hidden = source.hidden = false;
        drawing.hidden = toggle.disabled = true;
      } else if (data.height) {
        drawing.height = String(Math.min(Math.max(60, data.height), large ? 20000 : 560));
        svg = data.svg;
        save.disabled = !svg;
      }
    },
  });
  drawing.height = large ? '480' : '200';
  toggle.addEventListener('click', () => {
    const showing = source.hidden;
    source.hidden = !showing;
    drawing.classList.toggle('away', showing); // hidden by size, so that it keeps its drawing
    toggle.textContent = showing ? 'Diagram' : 'Source';
  });
  save.addEventListener('click', () => {
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
    make('a', { href: url, download: 'diagram.svg' }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  });
  const tools = make('span', {}, toggled ? toggle : '', save); // a file has its own Preview and Source above
  if (!large)
    tools.append(
      make('button', {
        type: 'button',
        className: 'b plain low',
        textContent: 'Open large',
        onclick: () => openLarge?.(kind, text),
      }),
    );
  return make(
    'figure',
    { className: `diagram${large ? ' large' : ''}` },
    make('figcaption', {}, make('span', { textContent: name }), tools),
    problem,
    drawing,
    source,
  );
}
