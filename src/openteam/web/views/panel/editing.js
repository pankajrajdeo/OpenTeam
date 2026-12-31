// Changing a text file by hand: the field with line numbers, what happens when somebody else changed the file, and
// keeping what was typed. What is not saved stays in this browser until it is saved or given up.
import { h } from '../../parts/element.js';
import { button, busy, copied, mainButton, plainButton } from '../../parts/button.js';
import { close, dialog } from '../../parts/dialog.js';
import { note } from '../../parts/notice.js';
import { toggle } from '../../parts/choice.js';
import { clock } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { store } from '../../app/store.js';
import { api } from '../../app/server.js';
import { upload } from './viewer.js';

const PATIENCE = 30000;
const IDLE = 2000; // after this long without a key, a file saves itself where the person asked for that
const SAME = 'application/x-openteam-file'; // what the tree puts on a dragged file
const MOST = 10; // unsaved files that are kept

/* ---------- writing to the server: the refusals carry the file as it is now ---------- */

export async function send(path, body) {
  let reply;
  let data = null;
  try {
    reply = await fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(PATIENCE),
      body: JSON.stringify(body),
    });
    data = await reply.json();
  } catch {
    data = null;
  }
  if (reply?.ok && data) return data;
  if (reply?.status === 401) hooks.signedOut();
  const error = data?.error ?? {};
  const words = !reply
    ? 'OpenTeam does not answer. Check that it is running on this computer.'
    : reply.status >= 500 || !error.message
      ? 'OpenTeam could not do this just now.'
      : [error.message, error.next].filter(Boolean).join(' ');
  throw Object.assign(new Error(words), { ...error, message: words, status: reply?.status });
}

export const who = (error, or = 'Somebody') => error.who || or;

/* ---------- what is typed and not saved ---------- */

const key = (room, path) => `file-draft:${room}:${path}`;
const memory = new Map(); // where the browser keeps nothing

export const unsaved = (room, path) =>
  memory.get(key(room, path)) ?? store.read(key(room, path), (d) => typeof d?.text === 'string', null);

function keep(room, path, draft) {
  const name = key(room, path);
  if (!draft) {
    memory.delete(name);
    store.write(name, null);
    return;
  }
  memory.set(name, draft);
  store.write(name, draft);
  try {
    const all = Object.keys(localStorage)
      .filter((k) => k.startsWith('file-draft:'))
      .map((k) => [k, store.read(k, (d) => d?.at > 0, { at: 0 }).at])
      .sort((a, b) => b[1] - a[1]);
    for (const [k] of all.slice(MOST)) store.set(k, null);
  } catch {
    /* storage is off */
  }
}

async function copyText(el, text) {
  el.textContent = (await copied(text)) ? 'Copied' : 'Select it to copy';
}
const copyButton = (words, text) => button(words, (e) => copyText(e.currentTarget, text()), { class: 'low' });

// What was typed into a file that cannot be changed now: gone, too long by now, or the conversation is archived.
export function stranded(room, path) {
  const field = h('textarea', {
    class: 'edit-field other',
    readonly: true,
    wrap: 'off',
    'aria-label': 'Your unsaved text',
  });
  field.value = unsaved(room, path).text;
  const el = h('div', { class: 'stranded' });
  el.append(
    note(
      'This file cannot be changed now. Your unsaved text is kept here.',
      copyButton('Copy it', () => field.value),
      button(
        'Throw it away',
        () =>
          dialog(
            'Throw away your text?',
            h('p', {}, `What you wrote in ${path} was not saved.`),
            h(
              'div',
              { class: 'acts' },
              plainButton('Keep it', close),
              button('Throw it away', () => {
                keep(room, path, null);
                el.remove();
                close();
              }),
            ),
          ),
        { class: 'low' },
      ),
    ),
    field,
  );
  return el;
}

/* ---------- a question when the field goes away with text in it ---------- */

const live = new Set();
let watching = false;

const shown = (editor) => editor.el.isConnected && editor.el.getClientRects().length > 0;

function check() {
  for (const editor of live) {
    if (shown(editor)) continue;
    live.delete(editor);
    if (!editor.dirty() || [...live].some((other) => other.key === editor.key && shown(other))) continue;
    if (editor.auto()) {
      editor.autosave(); // it was asked for: leaving the file saves it
      continue;
    }
    dialog(
      'Your changes are not saved',
      h('p', {}, `You were writing in ${editor.name}. Your text is kept in this browser until you decide.`),
      h(
        'div',
        { class: 'acts' },
        button('Throw them away', () => {
          editor.drop();
          close();
        }),
        mainButton('Go back to them', () => {
          close();
          location.hash = editor.address;
        }),
      ),
    );
  }
}
const later = () => {
  check();
  setTimeout(check, 500); // a panel that closes takes a moment
};

function watch() {
  if (watching) return;
  watching = true;
  new MutationObserver(check).observe(document.getElementById('panel-body'), { childList: true, subtree: true });
  addEventListener('hashchange', later);
  addEventListener('popstate', later);
  addEventListener('beforeunload', (e) => {
    if ([...live].some((editor) => editor.dirty())) e.preventDefault();
  });
}

/* ---------- the field ---------- */

const normal = (text) => text.replace(/\r\n?/g, '\n');

function unitOf(text, name) {
  if (/^\t/m.test(text)) return '\t';
  const spaces = (text.match(/^ {2,8}(?=\S)/gm) ?? []).map((s) => s.length);
  return ' '.repeat(spaces.length ? Math.min(...spaces) : name.endsWith('.py') ? 4 : 2);
}

// room, path, name: the file. text, hash: what was read. address: the place that leads back here.
// done(result) after a save ({ hash, edit }) and after giving up (null).
export function editor({ room, path, name, text, hash, address, done, secret }) {
  const kept = unsaved(room, path);
  let base = kept?.hash ?? hash; // the file the person started from
  let original = normal(kept?.original ?? text);
  let windows = kept?.windows ?? text.includes('\r\n');
  let aside = kept?.aside ?? null; // your text, while theirs is shown
  let changed = null; // theirs, in "Show both"
  const unit = unitOf(original, name);

  const field = h('textarea', {
    class: 'edit-field',
    wrap: 'off',
    spellcheck: 'false',
    autocapitalize: 'off',
    autocomplete: 'off',
    dir: 'auto',
    'aria-label': `Text of ${name}`,
    'aria-describedby': 'edit-hint',
  });
  field.value = normal(kept?.text ?? text);
  const numbers = h('pre', { class: 'edit-numbers', 'aria-hidden': 'true' });
  const said = h('div', { class: 'edit-said', role: 'status' });
  const theirs = h('div', { class: 'edit-theirs', hidden: true });
  const hint = h(
    'p',
    { class: 'quiet small edit-hint', id: 'edit-hint' },
    'Tab indents. Press Escape, then Tab, to leave the field.',
  );
  const mine = h('div', { class: 'edit-area' }, numbers, field);
  let paused = false; // somebody changed the file, or a save failed: it is not saved by itself until the person decides
  let timer = 0;
  const stamp = h('span', { class: 'quiet small', role: 'status' });
  const auto = () => store.get('autosave') === 'on';
  const switchEl = toggle('Save automatically', auto(), () => {
    store.set('autosave', auto() ? null : 'on');
    switchEl.setAttribute('aria-checked', String(auto()));
    stamp.textContent = auto() ? 'Saves when you stop typing or leave the file.' : '';
    if (auto()) autosave();
  });
  const foot = h(
    'div',
    { class: 'edit-foot' },
    h('label', { class: 'edit-auto' }, switchEl, h('span', {}, 'Save automatically')),
    stamp,
  );
  const label = h('p', { class: 'quiet small edit-label', hidden: true }, 'Your text');
  const el = h('div', { class: 'edit' }, said, theirs, label, mine, hint, foot);

  let lines = 0;
  const number = () => {
    const n = field.value.split('\n').length;
    if (n === lines) return;
    lines = n;
    numbers.textContent = Array.from({ length: n }, (_, i) => i + 1).join('\n');
    numbers.classList.toggle('long', n > 999);
  };
  const dirty = () => field.value !== original || aside !== null;
  const draft = () =>
    keep(
      room,
      path,
      dirty() ? { text: field.value, hash: base, original, windows, aside, at: Date.now(), v: 1 } : null,
    );
  field.addEventListener('input', () => {
    number();
    draft();
    clearTimeout(timer);
    if (auto() && !paused) timer = setTimeout(autosave, IDLE);
  });
  // Leaving the field, the window or the tab saves a file that saves itself.
  field.addEventListener(
    'blur',
    () => auto() && setTimeout(() => !el.contains(document.activeElement) && autosave(), 0),
  );
  addEventListener('blur', () => auto() && live.has(self) && autosave());
  // A file from the tree or from the computer is put in as a path, and a picture of a Markdown file as a picture.
  field.addEventListener('dragover', (e) => {
    if ([...e.dataTransfer.types].some((t) => t === SAME || t === 'Files')) e.preventDefault();
  });
  field.addEventListener('drop', async (e) => {
    const kind = [...e.dataTransfer.types].includes(SAME);
    if (!kind && !e.dataTransfer.files.length) return;
    e.preventDefault();
    field.focus();
    try {
      const paths = kind ? [JSON.parse(e.dataTransfer.getData(SAME)).path] : await bring([...e.dataTransfer.files]);
      insert(paths.map((p) => link(p)).join('\n'));
    } catch (error) {
      tell(error.message);
    }
  });
  const folder = path.slice(0, Math.max(0, path.lastIndexOf('/')));
  async function bring(files) {
    const out = [];
    for (const file of files) {
      const sent = await upload(file);
      out.push(
        (await api(`/api/rooms/${encodeURIComponent(room)}/tree-do`, { do: 'bring', in: folder, file: sent.id })).path,
      );
    }
    return out;
  }
  function link(target) {
    const from = folder ? folder.split('/') : [];
    const to = target.split('/');
    let same = 0;
    while (same < from.length && same < to.length - 1 && from[same] === to[same]) same++;
    const way = [...from.slice(same).map(() => '..'), ...to.slice(same)].join('/');
    if (!/\.(md|markdown)$/i.test(name)) return way;
    const picture = /\.(png|jpe?g|gif|webp|svg)$/i.test(target);
    return `${picture ? '!' : ''}[${target.split('/').pop()}](${way.includes(' ') ? `<${way}>` : way})`;
  }
  field.addEventListener('scroll', () => {
    numbers.scrollTop = field.scrollTop;
  });

  // insertText keeps the browser's own undo.
  const insert = (words) => {
    if (!document.execCommand?.('insertText', false, words)) {
      field.setRangeText(words, field.selectionStart, field.selectionEnd, 'end');
      field.dispatchEvent(new Event('input'));
    }
  };
  function indent(out) {
    const { value, selectionStart: a, selectionEnd: b } = field;
    if (!out && !value.slice(a, b).includes('\n')) return insert(unit);
    const start = value.lastIndexOf('\n', a - 1) + 1;
    const end = b > a && value[b - 1] === '\n' ? b - 1 : b;
    const stop = value.indexOf('\n', end);
    const block = value.slice(start, stop < 0 ? value.length : stop);
    const next = block
      .split('\n')
      .map((line) => {
        if (!out) return line ? unit + line : line;
        return line.startsWith(unit) ? line.slice(unit.length) : line.replace(/^[ \t]/, '');
      })
      .join('\n');
    if (next === block) return undefined;
    field.setSelectionRange(start, start + block.length);
    insert(next);
    field.setSelectionRange(start, start + next.length);
    return undefined;
  }

  let leave = false; // Escape was pressed: the next Tab goes on
  field.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault(); // and the panel stays open
      e.stopPropagation();
      leave = true;
      hint.textContent = 'Press Tab to leave the field.';
      return;
    }
    if (e.key === 'Tab' && !leave && !e.metaKey && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      indent(e.shiftKey);
    }
    if (e.key !== 'Shift') {
      leave = false;
      hint.textContent = 'Tab indents. Press Escape, then Tab, to leave the field.';
    }
  });

  const tell = (words, ...acts) => said.replaceChildren(words ? note(words, ...acts) : '');
  const out = () => (windows ? field.value.replace(/\n/g, '\r\n') : field.value);

  const finish = (result) => {
    live.delete(self);
    keep(room, path, null);
    done(result);
  };

  // `byItself`: nobody pressed Save, so the project's formatter does not change the text under the cursor, and the field stays.
  async function write(byItself = false) {
    const sent = out();
    try {
      const saved = await send(`/api/rooms/${encodeURIComponent(room)}/file`, {
        path,
        text: sent,
        hash: base,
        ...(!byItself && { tidy: true }),
        ...(secret && { secret: true }),
      });
      if (byItself) {
        base = saved.hash;
        original = normal(sent);
        draft();
        stamp.textContent = `Saved at ${clock.format(Date.now())}.`;
        return;
      }
      if (out() !== sent) {
        // They wrote on while it was saved.
        base = saved.hash;
        original = normal(sent);
        draft();
        tell('Saved what you had written by then. Save again for the rest.');
        return;
      }
      finish(saved);
    } catch (error) {
      paused = true;
      if (error.code === 'changed') {
        // The answer to an earlier save was lost on the way, and the file holds this text already.
        if (normal(error.text ?? '') === normal(sent)) {
          paused = false;
          if (!byItself) return finish({ hash: error.hash, edit: null });
          base = error.hash;
          original = normal(sent);
          draft();
        } else conflict(error);
      } else if (error.code === 'busy')
        // It lasts as long as that member's work, also while it waits for a yes.
        tell(`${who(error)} is writing in this folder. Your text is still here. Save again when that is done.`);
      else
        tell(
          `${error.message} Your text is still here.`,
          copyButton('Copy my text', () => field.value),
        );
    }
    return undefined;
  }

  let sending = false;
  function autosave() {
    clearTimeout(timer);
    if (!auto() || paused || sending || aside !== null || !dirty() || field.value === original) return;
    sending = true;
    write(true).finally(() => {
      sending = false;
    });
  }

  const take = (next, value) => {
    paused = false; // the person has decided
    base = next.hash;
    original = normal(next.text ?? '');
    windows = (next.text ?? '').includes('\r\n');
    field.value = value;
    number();
    draft();
  };

  function conflict(now) {
    const changed = now.who ? `${now.who} changed this file` : 'This file was changed outside OpenTeam';
    const possessive = now.who ? `${now.who}’s` : 'the new';
    // The file as it is now can no longer be edited here (too long, or it seems to hold a key).
    if (typeof now.text !== 'string') {
      tell(
        `${changed}, and it cannot be changed here any more. Your text is still here.`,
        copyButton('Copy my text', () => field.value),
      );
      return;
    }
    tell(
      now.who ? `${changed} while you wrote.` : `${changed}.`,
      button(
        'Keep mine',
        () => {
          base = now.hash;
          tell('');
          save();
        },
        { class: 'low' },
      ),
      button(
        `Take ${possessive} version`,
        () => {
          aside = field.value;
          take(now, normal(now.text ?? ''));
          tell(
            `This is ${possessive} version. Your text is not lost.`,
            button(
              'Bring my text back',
              () => {
                const text = aside;
                aside = null;
                field.value = text;
                number();
                draft();
                tell('');
                field.focus();
              },
              { class: 'low' },
            ),
          );
          field.focus();
        },
        { class: 'low' },
      ),
      button(
        'Show both',
        () => {
          changed = now;
          const other = h('textarea', {
            class: 'edit-field other',
            readonly: true,
            wrap: 'off',
            dir: 'auto',
            'aria-label': `${possessive} version of ${path}`,
          });
          other.value = normal(changed.text ?? '');
          theirs.replaceChildren(h('p', { class: 'quiet small edit-label' }, `${possessive} version`), other);
          theirs.hidden = false;
          label.hidden = false;
          take(now, field.value); // from now on, Save puts your text over theirs
          tell('Copy what you want into your text, then save. Saving replaces the version above.');
          field.focus();
        },
        { class: 'low' },
      ),
    );
  }

  const save = () =>
    busy(saveButton, async () => {
      paused = false;
      if (!dirty() || field.value === original) return finish(null);
      return write();
    });

  const cancel = () => {
    if (!dirty()) return finish(null);
    return dialog(
      'Throw away your changes?',
      h('p', {}, `What you wrote in ${name} is not saved.`),
      h(
        'div',
        { class: 'acts' },
        plainButton('Keep writing', () => {
          close();
          field.focus();
        }),
        button('Throw away the changes', () => {
          close();
          finish(null);
        }),
      ),
    );
  };

  const saveButton = mainButton('Save', () => save(), { class: 'low', 'aria-keyshortcuts': 'Meta+S Control+S' });
  const cancelButton = plainButton('Cancel', () => cancel(), { class: 'low' });
  el.addEventListener('keydown', (e) => {
    if (e.key === 's' && (e.metaKey || e.ctrlKey) && !e.altKey) {
      e.preventDefault();
      save();
    }
  });

  const self = {
    el,
    name,
    key: key(room, path),
    address,
    dirty,
    auto,
    autosave,
    drop: () => keep(room, path, null),
    save,
    buttons: [cancelButton, saveButton],
    focus: () => field.focus({ preventScroll: true }),
    // Somebody saved the file while the person writes.
    movedOn(by, at) {
      paused = true;
      tell(`${by} changed this file at ${clock.format(at * 1000)}. When you save you can choose what to keep.`);
    },
  };
  number();
  draft();
  if (kept) tell('This is your unsaved text from before.');
  watch();
  live.add(self);
  return self;
}
