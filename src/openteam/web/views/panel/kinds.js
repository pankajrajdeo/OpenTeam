// How each kind of file is shown: pictures, PDF, text and code, pages, Markdown, Word, slides, notebooks, and what cannot be shown.
import { h } from '../../parts/element.js';
import { iconButton, plainButton } from '../../parts/button.js';
import { segments } from '../../parts/choice.js';
import { diagram, frame } from '../../parts/diagram.js';
import { highlight, highlightLines } from '../../parts/highlight.js';
import { markdown, math } from '../../parts/text.js';
import { addresses, ending } from './file-names.js';
import { api } from '../../app/server.js';
import { assemble } from './page-parts.js';
import { table } from './table.js';

function picture({ body, extra, where, name }) {
  body.classList.add('stage-body');
  const img = h('img', { class: 'fit', src: where.raw, alt: name, draggable: 'false' });
  const stage = h(
    'div',
    { class: 'stage', tabindex: '0', role: 'group', 'aria-label': `${name}. Plus and minus zoom, 0 fits it.` },
    img,
  );
  const level = plainButton('Fit', () => show(zoom ? 0 : 1), { class: 'low level num' });
  let zoom = 0; // 0 means: fitted
  const show = (next, x = stage.clientWidth / 2, y = stage.clientHeight / 2) => {
    const before = img.getBoundingClientRect();
    const box = stage.getBoundingClientRect();
    const rx = before.width ? (box.left + x - before.left) / before.width : 0.5;
    const ry = before.height ? (box.top + y - before.top) / before.height : 0.5;
    zoom = next && Math.min(16, Math.max(0.05, next));
    img.classList.toggle('fit', !zoom);
    if (zoom) img.width = Math.round(img.naturalWidth * zoom);
    else img.removeAttribute('width');
    level.textContent = zoom ? `${Math.round(zoom * 100)}%` : 'Fit';
    level.title = zoom ? 'Fit it into the window' : 'Show it in its real size';
    level.setAttribute('aria-label', `Size: ${level.textContent}. ${level.title}`);
    if (zoom) {
      const after = img.getBoundingClientRect();
      stage.scrollLeft += after.left + rx * after.width - (box.left + x);
      stage.scrollTop += after.top + ry * after.height - (box.top + y);
    }
  };
  const now = () => zoom || img.clientWidth / (img.naturalWidth || 1);
  extra.append(
    h(
      'span',
      { class: 'group' },
      plainButton('−', () => show(now() / 1.25), { class: 'only low', 'aria-label': 'Zoom out', title: 'Zoom out' }),
      level,
      plainButton('+', () => show(now() * 1.25), { class: 'only low', 'aria-label': 'Zoom in', title: 'Zoom in' }),
    ),
  );
  stage.addEventListener(
    'wheel',
    (e) => {
      e.preventDefault();
      const box = stage.getBoundingClientRect();
      show(now() * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX - box.left, e.clientY - box.top);
    },
    { passive: false },
  );
  stage.addEventListener('keydown', (e) => {
    const next = { '+': now() * 1.25, '=': now() * 1.25, '-': now() / 1.25, 0: 0, 1: 1 }[e.key];
    if (next !== undefined) {
      e.preventDefault();
      show(next);
    }
  });
  let from = null;
  stage.addEventListener('pointerdown', (e) => {
    if (e.button === 0 && e.pointerType === 'mouse') {
      from = [e.clientX, e.clientY];
      stage.setPointerCapture(e.pointerId);
      stage.classList.add('dragging');
    }
  });
  stage.addEventListener('pointermove', (e) => {
    if (!from) return;
    stage.scrollLeft -= e.clientX - from[0];
    stage.scrollTop -= e.clientY - from[1];
    from = [e.clientX, e.clientY];
  });
  for (const type of ['pointerup', 'pointercancel'])
    stage.addEventListener(type, () => {
      from = null;
      stage.classList.remove('dragging');
    });
  img.addEventListener('error', () =>
    body.replaceChildren(h('p', { class: 'viewer-state error' }, 'The picture could not be loaded. Open it again.')),
  );
  body.append(stage);
  show(0);
}

function pdf({ body, where, name, tell }) {
  // Phones often show no PDF, or only its first page, inside a page.
  if (navigator.pdfViewerEnabled === false) {
    body.append(
      h(
        'div',
        { class: 'viewer-state' },
        h('p', {}, 'This browser cannot show a PDF here.'),
        h('a', { class: 'b', href: where.raw, target: '_blank', rel: 'noopener' }, 'Open in a new tab'),
      ),
    );
    return;
  }
  if (matchMedia('(pointer: coarse)').matches) tell('If only the first page shows, open it in a new tab.');
  body.classList.add('stage-body');
  body.append(h('iframe', { class: 'pdf', src: where.raw, title: name }));
}

function source(view, text, language, line) {
  const lines = highlightLines(text, language);
  if (lines.length > 1 && text.endsWith('\n')) lines.pop();
  const code = h(
    'div',
    { class: 'lines', tabindex: '0', role: 'region', 'aria-label': `Contents of ${view.name}`, dir: 'ltr' },
    lines.map((nodes, i) =>
      h(
        'div',
        { class: 'ln' },
        h('span', { class: 'no', 'data-n': i + 1 }),
        h('span', { class: 'src' }, nodes.length ? nodes : ' '),
      ),
    ),
  );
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
  const field = h('input', {
    type: 'number',
    min: 1,
    max: lines.length,
    inputmode: 'numeric',
    'aria-label': 'Go to line',
    placeholder: 'Line',
  });
  field.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') jump(+field.value);
  });
  field.addEventListener('change', () => jump(+field.value));
  if (line) {
    field.value = line;
    requestAnimationFrame(() => {
      if (!jump(line)) view.tell(`There is no line ${line}; the file shown has ${lines.length}.`);
    });
  }
  return { code, field };
}

// A drawn form and the text behind it, with a choice between them.
function both(view, drawn, data, language) {
  const holder = h('div', { class: 'holder' });
  const first = view.target.line ? 'source' : 'drawn';
  const set = (shown) => {
    if (shown === 'source') {
      const { code, field } = source(view, data.text, language, view.target.line);
      holder.replaceChildren(h('div', { class: 'jump-line' }, field), code);
    } else holder.replaceChildren(drawn());
  };
  view.extra.append(
    segments(
      'How to show it',
      [
        ['drawn', 'Preview'],
        ['source', 'Source'],
      ],
      first,
      set,
    ),
  );
  view.body.append(holder);
  set(first);
}

function text(view, data) {
  const kind = ending(data.name);
  if (!data.text) {
    view.body.append(h('p', { class: 'viewer-state' }, 'This file is empty.'));
    return;
  }
  if (kind === 'html' || kind === 'htm') {
    // Once: the files beside the page are read, and what was left out is said in one line above it.
    const page = assemble(data.text, { room: view.target.room, path: data.path }).catch(() => ({ html: data.text }));
    page.then(({ words }) => words && view.tell(words));
    const html = page.then((made) => made.html);
    both(view, () => frame('html', html, { title: `Preview of ${data.name}` }), data, 'html');
    return;
  }
  if (kind === 'svg' || kind === 'mmd') {
    both(
      view,
      () =>
        h(
          'div',
          { class: 'pad' },
          diagram(kind === 'svg' ? 'svg' : 'mermaid', data.text, { large: true, toggled: false }),
        ),
      data,
      'html',
    );
    return;
  }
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
    open: (next, line) => view.open({ room, path: next, line }),
    stamp: path,
    picture(target, words) {
      if (/^[a-z][a-z0-9+.-]*:|^\/\//i.test(target)) return null;
      const parts = [...(target.startsWith('/') ? [''] : folder), ...target.split('/')];
      return h('img', {
        class: 'in-doc',
        src: addresses({ room, path: parts.join('/') }).raw,
        alt: words,
        loading: 'lazy',
      });
    },
  };
}

function prose(view, data) {
  const context = besides(view);
  view.body.tabIndex = 0;
  both(view, () => h('article', { class: 'prose md reading' }, markdown(data.text, context)), data, 'markdown');
}

function runs(list) {
  return list.map((run) => {
    let node = run.text;
    if (run.b) node = h('strong', {}, node);
    if (run.i) node = h('em', {}, node);
    return run.href && /^(https?|mailto):/i.test(run.href)
      ? h('a', { href: run.href, target: '_blank', rel: 'noopener noreferrer' }, node)
      : node;
  });
}

function blocks(view, list) {
  const out = [];
  let lists = []; // the open lists, one for each level
  for (const block of list) {
    if (block.t === 'li') {
      const tag = block.ordered ? 'OL' : 'UL';
      lists.length = Math.min(lists.length, block.level + 1);
      if (lists.length === block.level + 1 && lists.at(-1).tagName !== tag) lists.pop();
      while (lists.length < block.level + 1) {
        const next = h(tag);
        if (lists.length) (lists.at(-1).lastElementChild ?? lists.at(-1).appendChild(h('li'))).append(next);
        else out.push(next);
        lists.push(next);
      }
      lists.at(-1).append(h('li', { dir: 'auto' }, runs(block.runs)));
      continue;
    }
    lists = [];
    if (block.t === 'h')
      out.push(h(`h${Math.min(6, block.level + 2)}`, { class: `h${block.level}`, dir: 'auto' }, runs(block.runs)));
    else if (block.t === 'p')
      out.push(h('p', { class: block.level ? `level-${block.level}` : null, dir: 'auto' }, runs(block.runs)));
    else if (block.t === 'table') {
      out.push(
        h(
          'div',
          { class: 'table', tabindex: '0', role: 'group', 'aria-label': 'Table' },
          h(
            'table',
            {},
            h(
              'tbody',
              {},
              block.rows.map((row) =>
                h(
                  'tr',
                  {},
                  row.map((cell) =>
                    h('td', { colspan: cell.colspan, rowspan: cell.rowspan }, blocks(view, cell.blocks)),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    } else if (block.t === 'img') {
      out.push(
        h('img', {
          class: 'in-doc',
          src: view.where.preview({ part: block.part }),
          alt: 'Picture in the document',
          loading: 'lazy',
          width: block.width,
          height: block.height,
        }),
      );
    } else if (block.t === 'md') out.push(h('div', { class: 'cell md' }, markdown(block.text, besides(view))));
    else if (block.t === 'code') {
      out.push(
        h(
          'figure',
          { class: 'code cell' },
          h(
            'figcaption',
            {},
            h(
              'span',
              {},
              [block.language, block.count != null && `number ${block.count}`].filter(Boolean).join(', ') || 'text',
            ),
          ),
          h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, highlight(block.text, block.language))),
        ),
      );
    } else if (block.t === 'out')
      out.push(h('pre', { class: `output${block.bad ? ' bad' : ''}`, tabindex: '0' }, block.text));
    else if (block.t === 'math') out.push(math(block.text.trim().replace(/^\$\$?([\s\S]*?)\$\$?$/, '$1'), true));
    else if (block.t === 'svg') out.push(diagram('svg', block.text));
  }
  return out;
}

function documentView(view, data) {
  view.body.tabIndex = 0;
  const article = h('article', { class: 'prose md reading' }, data.blocks.length ? blocks(view, data.blocks) : '');
  view.body.append(
    data.blocks.length || data.chapters ? article : h('p', { class: 'viewer-state' }, 'This document has no text.'),
  );
  if (data.chapters?.length > 1) chapters(view, data, article);
}

// A book is read a chapter at a time: a list of them and the way to the next and the one before.
function chapters(view, data, article) {
  const pick = h(
    'select',
    { 'aria-label': `Chapter of ${data.title || view.name}`, class: 'chapters' },
    data.chapters.map((c, i) => h('option', { value: i }, c.title)),
  );
  pick.value = data.chapter;
  const go = async (to) => {
    to = Math.min(Math.max(to, 0), data.chapters.length - 1);
    pick.value = to;
    before.disabled = !to;
    after.disabled = to === data.chapters.length - 1;
    try {
      const got = await api(view.where.preview({ chapter: to }));
      article.replaceChildren(...blocks(view, got.blocks));
      if (!got.blocks.length) article.append(h('p', { class: 'quiet' }, 'This part has no text.'));
      view.body.scrollTop = 0;
      view.body.focus({ preventScroll: true });
    } catch (error) {
      view.tell(error.message);
    }
  };
  const before = iconButton('back', 'Chapter before', () => go(+pick.value - 1), { class: 'low' });
  const after = iconButton('right', 'Next chapter', () => go(+pick.value + 1), { class: 'low' });
  before.disabled = !data.chapter;
  after.disabled = data.chapter === data.chapters.length - 1;
  pick.addEventListener('change', () => go(+pick.value));
  view.extra.append(before, pick, after);
}

function slides(view, data) {
  view.body.tabIndex = 0;
  if (!data.slides.length) {
    view.body.append(h('p', { class: 'viewer-state' }, 'There are no slides in this file.'));
    return;
  }
  view.body.append(
    h(
      'ol',
      { class: 'slides' },
      data.slides.map((slide, i) =>
        h(
          'li',
          {},
          h('p', { class: 'quiet small' }, `Slide ${i + 1}`),
          h(
            'div',
            { class: 'slide prose md' },
            slide.title ? h('h3', {}, slide.title) : '',
            blocks(view, slide.blocks),
          ),
          slide.notes.length
            ? h(
                'details',
                {},
                h('summary', {}, 'Speaker notes'),
                h('div', { class: 'prose md' }, blocks(view, slide.notes)),
              )
            : '',
        ),
      ),
    ),
  );
}

function none(view, data) {
  view.body.append(
    h(
      'div',
      { class: 'viewer-state' },
      h('p', {}, data.why ?? 'This kind of file cannot be shown here.'),
      data.held ? '' : h('a', { class: 'b', href: view.where.download, download: view.name }, 'Download'),
    ),
  );
}

export const SHOW = {
  image: picture,
  pdf,
  table,
  text,
  code: text,
  markdown: prose,
  document: documentView,
  slides,
  none,
};
