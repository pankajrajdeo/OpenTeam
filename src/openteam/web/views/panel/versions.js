// Earlier versions of a file: the list, one of them shown read only, what changed since, and putting one back.
import { h } from '../../parts/element.js';
import { button, busy, mainButton, plainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { diffView } from '../../parts/diff.js';
import { note } from '../../parts/notice.js';
import { when } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { app } from '../../app/state.js';
import { send, who } from './editing.js';
import { SHOW } from './kinds.js';

const base = (target) => `/api/rooms/${encodeURIComponent(target.room)}`;

// Nothing kept, or a server that does not keep versions, is the same: there is nothing to offer.
export async function versionsOf(target) {
  if (!target.room || !target.path) return [];
  try {
    const found = await api(
      `${base(target)}/file-versions?${new URLSearchParams({ path: target.path, ...(target.tree && { tree: 1 }), ...(target.secret && { secret: 1 }) })}`,
    );
    return (found.versions ?? []).length > 1 ? found.versions : [];
  } catch {
    return [];
  }
}

/* ---------- what changed, line by line ---------- */

const runs = (list) => (list ?? []).map((r) => r.text).join('');
const blockLines = (blocks) =>
  (blocks ?? []).flatMap((b) =>
    b.t === 'table'
      ? b.rows.map((row) => row.map((c) => blockLines(c.blocks).join(' ')).join(' | '))
      : [b.text ?? runs(b.runs)],
  );
const textOf = (data) => {
  if (typeof data.text === 'string') return data.text;
  if (data.kind === 'table') return [data.header, ...data.rows].map((r) => r.join(', ')).join('\n');
  if (data.blocks) return blockLines(data.blocks).join('\n');
  if (data.slides)
    return data.slides.flatMap((s, i) => [`Slide ${i + 1}: ${s.title ?? ''}`, ...blockLines(s.blocks)]).join('\n');
  return null;
};

const MOST = 4_000_000; // cells of the table that finds the lines that stayed

// A unified patch from `before` to `after`, with three lines of context. null: too much differs to show.
function patch(before, after) {
  const a = before.split('\n');
  const b = after.split('\n');
  let head = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head++;
  let tail = 0;
  while (tail < a.length - head && tail < b.length - head && a.at(-1 - tail) === b.at(-1 - tail)) tail++;
  const [x, y] = [a.slice(head, a.length - tail), b.slice(head, b.length - tail)];
  if (x.length * y.length > MOST) return null;
  const same = Array.from({ length: x.length + 1 }, () => new Uint32Array(y.length + 1));
  for (let i = x.length - 1; i >= 0; i--)
    for (let j = y.length - 1; j >= 0; j--)
      same[i][j] = x[i] === y[j] ? same[i + 1][j + 1] + 1 : Math.max(same[i + 1][j], same[i][j + 1]);
  const ops = a.slice(0, head).map((line) => [' ', line]);
  for (let i = 0, j = 0; i < x.length || j < y.length;) {
    if (i < x.length && j < y.length && x[i] === y[j]) ops.push([' ', x[i++]]) && j++;
    else if (i < x.length && (j >= y.length || same[i + 1][j] >= same[i][j + 1])) ops.push(['-', x[i++]]);
    else ops.push(['+', y[j++]]);
  }
  ops.push(...a.slice(a.length - tail).map((line) => [' ', line]));
  const near = ops.map((_, i) => ops.slice(Math.max(0, i - 3), i + 4).some(([sign]) => sign !== ' '));
  const out = [];
  let [old, now, open] = [1, 1, false];
  ops.forEach(([sign, line], i) => {
    if (near[i]) {
      if (!open) out.push(`@@ -${old} +${now} @@`);
      out.push(sign + line);
    }
    open = near[i];
    if (sign !== '+') old++;
    if (sign !== '-') now++;
  });
  return out.join('\n');
}

/* ---------- the views ---------- */

// view: the file's viewer (target, name, where, body, extra). versions: what versionsOf found.
// data: the file as it is now. leave(result): back to the file; result after one was put back ({ hash, edit }).
export function versionsView(view, versions, data, leave) {
  const { target, body, extra, where, name } = view;
  const clear = () => {
    body.className = 'viewer-body';
    body.removeAttribute('tabindex');
    extra.replaceChildren();
  };
  const words = (v) => h('span', {}, v.words, v.at ? h('small', {}, when(v.at)) : '');

  const list = (focus) => {
    clear();
    body.replaceChildren(
      h(
        'div',
        { class: 'versions' },
        h('h3', {}, 'Earlier versions'),
        h(
          'ul',
          {},
          versions.map((v) =>
            h(
              'li',
              {},
              h(
                'button',
                { type: 'button', class: 'version', 'data-version': v.id, onclick: () => (v.now ? leave() : one(v)) },
                words(v),
              ),
            ),
          ),
        ),
        button('Back to the file', () => leave(), { class: 'low' }),
      ),
    );
    (
      body.querySelector(`[data-version="${CSS.escape(String(focus ?? ''))}"]`) ?? body.querySelector('button')
    )?.focus();
  };

  async function one(version) {
    clear();
    body.replaceChildren(h('p', { class: 'viewer-state', role: 'status' }, 'Opening…'));
    let past;
    try {
      past = await api(where.preview({ version: version.id }));
    } catch (error) {
      body.replaceChildren(
        h(
          'div',
          { class: 'viewer-state' },
          note(error.message),
          button('All versions', () => list(version.id), { class: 'low' }),
        ),
      );
      return;
    }
    const inside = h('div', { class: 'version-text' });
    const said = h('div', { role: 'status' });
    const canCompare = textOf(past) !== null && textOf(data) !== null;
    let comparing = false;
    const show = () => {
      clear();
      inside.replaceChildren();
      compare.textContent = comparing ? 'Show the old version' : 'See what changed since';
      if (comparing) {
        const changes = patch(textOf(past), textOf(data));
        inside.append(
          changes === ''
            ? h('p', { class: 'viewer-state' }, 'Nothing is different.')
            : changes === null
              ? h('p', { class: 'viewer-state' }, 'Too much is different to show line by line.')
              : diffView(changes, null, name),
        );
        return;
      }
      if (past.kind === 'pdf') {
        inside.append(
          h('p', { class: 'viewer-state' }, 'This old version cannot be shown here. You can still put it back.'),
        );
        return;
      }
      const sub = {
        ...view,
        body: h('div', { class: 'viewer-body' }),
        tell: () => {},
        where: {
          ...where,
          raw: `${where.raw}&${new URLSearchParams({ version: version.id })}`,
          preview: (more) => where.preview({ version: version.id, ...more }),
        },
      };
      inside.append(sub.body);
      (SHOW[past.kind] ?? SHOW.none)(sub, past);
    };
    const compare = plainButton(
      'See what changed since',
      () => {
        comparing = !comparing;
        show();
      },
      { class: 'low', hidden: !canCompare },
    );
    const back = () => {
      said.replaceChildren();
      dialog(
        'Put this version back?',
        h('p', {}, `${name} goes back to how it was: ${version.words}. You can undo this.`),
        h(
          'div',
          { class: 'acts' },
          cancel(),
          mainButton('Put it back', (e) => {
            const go = e.currentTarget;
            busy(go, async () => {
              try {
                const done = await send(`${base(target)}/file-versions`, {
                  path: target.path,
                  version: version.id,
                  hash: data.hash,
                });
                close();
                leave(done);
              } catch (error) {
                close();
                const why =
                  error.code === 'changed'
                    ? 'The file changed just now. Go back to the file, look at it, then try again.'
                    : error.code === 'busy'
                      ? `${who(error)} is writing in this folder right now. Try again in a moment.`
                      : error.message;
                said.replaceChildren(note(`Not put back. ${why}`));
              }
            });
          }),
        ),
      );
    };
    body.replaceChildren(
      h(
        'div',
        { class: 'version-view' },
        h(
          'div',
          { class: 'version-bar' },
          h('p', { class: 'small' }, `${version.words}, read only.`),
          button('Put this version back…', back, { class: 'low', hidden: !data.hash || !!app.me?.device }),
          compare,
          plainButton('All versions', () => list(version.id), { class: 'low' }),
          said,
        ),
        inside,
      ),
    );
    show();
    body.querySelector('.version-bar button:not([hidden])')?.focus();
  }

  list();
}
