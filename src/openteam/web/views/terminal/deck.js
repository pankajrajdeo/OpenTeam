// Terminals in one place of the page: their tabs, the saved commands, find, and the terminals of the chosen tab side by side.
// The panel of a conversation has one, the floating terminal another. Each shows the terminals of its own place only.
//   deck({ key, where, mine, project, folder, file }) -> { el, draw(), focus() }
//   where()    { room } or { project }: where a new terminal opens
//   mine(info) whether a terminal belongs here
import { h, icon } from '../../parts/element.js';
import { button, iconButton, mainButton, plainButton } from '../../parts/button.js';
import { cancel, close as shut, dialog } from '../../parts/dialog.js';
import { failed } from '../../parts/notice.js';
import { announce } from '../notices.js';
import { close, keys, linkState, open, shells, watch } from './link.js';
import { colour, screenOf } from './screen.js';
import { savedBar, runSaved } from './saved.js';

const MAC = /Mac|iP/.test(navigator.platform);
export const SAVED_KEY = MAC ? '⌃' : 'Alt ';
const chosenTabs = new Map(); // deck key: the tab in front

const nameOf = (info) => info.running ?? info.shell ?? 'Terminal';
// A tab of several side by side is named by what runs in it, else by its first, with how many more: "npm +2", as faces are counted.
const tabName = (list) => {
  const first = list.find((s) => s.info.running) ?? list[0];
  return `${nameOf(first.info)}${list.length > 1 ? ` +${list.length - 1}` : ''}`;
};

// `atStart` and `atEnd` stand before the tabs and after the tools: what the floating one chooses and closes with.
export function deck({ key, where, mine, project, folder, file, atStart = '', atEnd = '' }) {
  let busy = false;
  let problem = null;
  let selection = '';
  const tabsEl = h('div', { class: 'term-tabs', role: 'tablist', 'aria-label': 'Terminals' });
  const quote = plainButton([icon('say', 's'), h('span', { class: 'term-words' }, 'Add to message')], () => quoteIt(), {
    class: 'low',
    hidden: true,
    'aria-label': 'Add the selected output to your message',
    title: 'Add the selected output to your message',
  });
  const split = iconButton('split', 'Split: another terminal beside this one', () => openOne(true), { class: 'low' });
  const findButton = iconButton('search', `Find in the output (${MAC ? '⌘' : 'Ctrl '}F)`, () => finding(true), {
    class: 'low',
    'aria-expanded': 'false',
  });
  const bar = savedBar({ project, run: (c) => runIt(c), key: SAVED_KEY });
  const tools = h('div', { class: 'term-tools' }, quote, bar.first, split, findButton, atEnd);
  const findField = h('input', {
    type: 'search',
    'aria-label': 'Find in the output',
    placeholder: 'Find…',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const findCount = h('span', { class: 'quiet small term-count', 'aria-live': 'polite' });
  const findBar = h(
    'div',
    { class: 'term-find', hidden: true, role: 'search' },
    h('span', { class: 'with-i' }, icon('search', 's'), findField),
    findCount,
    iconButton('up', 'Previous match', () => step(-1), { class: 'low' }),
    iconButton('down', 'Next match', () => step(1), { class: 'low' }),
    iconButton('close', 'Close find', () => finding(false), { class: 'low' }),
  );
  const panes = h('div', { class: 'term-panes' });
  const foot = h('p', { class: 'term-foot quiet small' });
  const el = h(
    'div',
    { class: 'term-deck' },
    h(
      'div',
      { class: 'term-head' },
      atStart,
      tabsEl,
      iconButton('plus', 'New terminal', () => openOne(false), { class: 'low' }),
      tools,
    ),
    bar.el,
    findBar,
    panes,
    foot,
  );

  const all = () => [...shells.values()].filter((s) => mine(s.info));
  const tabs = () => {
    const out = new Map();
    for (const s of all()) out.set(s.info.tab, [...(out.get(s.info.tab) ?? []), s]);
    return [...out];
  };
  const front = () => {
    const list = tabs();
    const chosen = list.find(([t]) => t === chosenTabs.get(key)) ?? list.at(-1);
    return chosen ?? [null, []];
  };
  let last = null; // the terminal that had the focus last: find and saved commands act on it
  const focused = () => {
    const [, list] = front();
    return (
      list.find((s) => s.screen?.host.contains(document.activeElement)) ??
      list.find((s) => s.info.id === last) ??
      list[0] ??
      null
    );
  };
  el.addEventListener('focusin', (e) => {
    const box = e.target.closest('.term-pane');
    if (box) last = box.dataset.id;
  });

  async function openOne(beside) {
    if (busy) return;
    busy = true;
    try {
      const [tab] = front();
      const made = await open(where(), beside && tab ? { tab } : {});
      chosenTabs.set(key, made[0].tab);
      problem = null;
      await draw();
      shells.get(made.at(-1).id)?.screen?.term.focus();
    } catch (error) {
      problem = error;
      draw();
    } finally {
      busy = false;
    }
  }

  async function runIt(saved) {
    if (saved.how === 'here' && focused()?.info.alive) {
      keys(focused().info.id, `${saved.lines.join(' && ')}\r`);
      focused().screen?.term.focus();
      return;
    }
    try {
      const made = await runSaved(where(), saved);
      chosenTabs.set(key, made[0].tab);
      problem = null;
      await draw();
      shells.get(made[0].id)?.screen?.term.focus();
      announce(`${saved.name} runs in a new terminal.`);
    } catch (error) {
      problem = error;
      draw();
    }
  }

  function closeTab(tab, list) {
    const running = list.map((s) => s.info.running).filter(Boolean);
    const go = () => {
      for (const s of list) {
        s.screen?.end();
        close(s.info.id);
      }
      if (chosenTabs.get(key) === tab) chosenTabs.delete(key);
      draw();
      (tabsEl.querySelector('[aria-selected="true"]') ?? el.querySelector('.term-blank button'))?.focus();
    };
    if (!running.length) return go();
    dialog(
      `Stop ${running.join(' and ')}?`,
      h('p', {}, `Closing this terminal stops ${running.join(' and ')} and everything it started.`),
      h(
        'div',
        { class: 'acts' },
        cancel(),
        button(
          'Stop and close',
          () => {
            shut();
            go();
          },
          { class: 'main bad' },
        ),
      ),
    );
  }

  function quoteIt() {
    if (!selection) return;
    import('../conversation/quotes.js').then(({ quote }) => {
      const one = focused();
      quote({ where: `Terminal (${one ? nameOf(one.info) : 'output'})`, text: selection });
    });
  }

  /* ---------- find ---------- */
  const searcher = () => focused()?.screen?.search;
  const look = { decorations: null };
  function finding(on) {
    findBar.hidden = !on;
    findButton.setAttribute('aria-expanded', String(on));
    if (on) {
      findField.focus();
      findField.select();
    } else {
      searcher()?.clearDecorations();
      findCount.textContent = '';
      focused()?.screen?.term.focus();
    }
  }
  const counted = new WeakSet();
  function step(way) {
    const s = searcher();
    if (!s) return;
    if (!findField.value) {
      s.clearDecorations();
      findCount.textContent = '';
      return;
    }
    if (!counted.has(s)) {
      counted.add(s);
      s.onDidChangeResults(({ resultIndex, resultCount }) => {
        findCount.textContent = resultCount
          ? `${resultIndex < 0 ? resultCount : `${resultIndex + 1} of ${resultCount}`}${resultIndex < 0 ? ' found' : ''}`
          : 'No match';
      });
    }
    look.decorations ??= decorations();
    const options = { decorations: look.decorations, incremental: way === 0 };
    const hit = way < 0 ? s.findPrevious(findField.value, options) : s.findNext(findField.value, options);
    if (!hit) findCount.textContent = 'No match';
  }
  const decorations = () => ({
    matchBackground: colour('--term-found'),
    matchOverviewRuler: colour('--term-found'),
    activeMatchBackground: colour('--you'),
    activeMatchColorOverviewRuler: colour('--you'),
  });
  findField.addEventListener('input', () => step(0));
  findField.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      step(e.shiftKey ? -1 : 1);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      finding(false);
    }
  });

  /* ---------- keys inside a terminal ---------- */
  function keyed(e) {
    if (e.type !== 'keydown') return false;
    if (e.key === 'F6') {
      (tabsEl.querySelector('[aria-selected="true"]') ?? tools.querySelector('button'))?.focus();
      return true;
    }
    if ((MAC ? e.metaKey : e.ctrlKey) && !e.altKey && e.key.toLowerCase() === 'f') {
      e.preventDefault();
      finding(true);
      return true;
    }
    const n = /^Digit([1-9])$/.exec(e.code)?.[1];
    if (n && (MAC ? e.ctrlKey && !e.metaKey && !e.altKey : e.altKey && !e.ctrlKey) && !e.shiftKey) {
      const saved = bar.nth(Number(n) - 1);
      if (saved) {
        e.preventDefault();
        runIt(saved);
        return true;
      }
    }
    // The page's own keys with ⌘ (or Ctrl Shift): the list, the palette.
    return MAC && e.metaKey && ['k', 'b'].includes(e.key.toLowerCase());
  }
  el.addEventListener('keydown', (e) => {
    if (e.target.closest('.term-screen') || e.defaultPrevented) return;
    if ((MAC ? e.metaKey : e.ctrlKey) && e.key.toLowerCase() === 'f' && !findBar.hidden) {
      e.preventDefault();
      finding(true);
    } else if (/^Digit[1-9]$/.test(e.code) && (MAC ? e.ctrlKey : e.altKey)) keyed(e);
  });

  /* ---------- drawing ---------- */
  function tabButton([tab, list], index, many) {
    const on = tab === front()[0];
    const ended = list.every((s) => !s.info.alive);
    const base = tabName(list);
    const words = base + (many.filter((x) => x === base).length > 1 ? ` ${index + 1}` : '');
    return h(
      'span',
      { class: `term-tab${on ? ' on' : ''}`, role: 'presentation' },
      h(
        'button',
        {
          type: 'button',
          role: 'tab',
          'aria-selected': String(on),
          'aria-controls': `${key}-panes`,
          tabindex: on ? '0' : '-1',
          'data-tab': tab,
          'aria-keyshortcuts': 'Delete',
          title: list[0].info.folder,
          onclick: () => {
            chosenTabs.set(key, tab);
            draw();
            shells.get(list[0].info.id)?.screen?.term.focus();
          },
        },
        list.some((s) => s.info.running) ? h('span', { class: 'ring', 'aria-hidden': 'true' }) : '',
        h('span', { class: 'cut' }, words),
        ended ? h('span', { class: 'sr' }, ', ended') : '',
      ),
      // As in the panel's own tabs: the cross is for a pointer, Delete closes the tab that has the focus.
      h(
        'span',
        { class: 'term-x', 'aria-hidden': 'true', title: `Close ${words}`, onclick: () => closeTab(tab, list) },
        icon('close', 's'),
      ),
    );
  }
  tabsEl.addEventListener('keydown', (e) => {
    const list = [...tabsEl.querySelectorAll('[role=tab]')];
    const at = list.indexOf(e.target);
    if (at < 0) return;
    const next = {
      ArrowRight: list[(at + 1) % list.length],
      ArrowLeft: list.at(at - 1),
      Home: list[0],
      End: list.at(-1),
    }[e.key];
    if (e.key === 'Delete') {
      e.preventDefault();
      const [, list] = tabs().find(([t]) => t === e.target.dataset.tab) ?? [];
      if (list) closeTab(e.target.dataset.tab, list);
    } else if (next) {
      e.preventDefault();
      chosenTabs.set(key, next.dataset.tab);
      draw().then(() => tabsEl.querySelector('[aria-selected="true"]')?.focus());
    }
  });

  function paneOf(s, count) {
    const box = h('div', { class: 'term-pane', 'data-id': s.info.id });
    if (count > 1)
      box.append(
        h(
          'div',
          { class: 'term-pane-head' },
          h('span', { class: 'cut small' }, nameOf(s.info)),
          iconButton('close', `Close ${nameOf(s.info)}`, () => closeTab(s.info.tab, [s]), { class: 'low' }),
        ),
      );
    const screenBox = h('div', { class: 'term-box' });
    box.append(screenBox);
    if (!s.info.alive)
      box.append(
        h(
          'div',
          { class: 'term-ended', role: 'status' },
          h(
            'p',
            {},
            s.info.gone
              ? 'This terminal is closed. OpenTeam was restarted, or it stopped the terminal after this page was away.'
              : `This terminal ended${s.info.code === null || s.info.code === undefined ? '' : ` with the exit code ${s.info.code}`}.`,
          ),
          h(
            'div',
            { class: 'acts' },
            button('Open a new terminal', async () => {
              await close(s.info.id);
              s.screen?.end();
              openOne(false);
            }),
            plainButton('Close', () => closeTab(s.info.tab, [s])),
          ),
        ),
      );
    return [box, screenBox];
  }

  let drawing = Promise.resolve();
  function draw() {
    drawing = drawing.then(paint, paint);
    return drawing;
  }
  async function paint() {
    const list = tabs();
    const [tab, inFront] = front();
    const many = list.map(([, l]) => tabName(l));
    const sign = JSON.stringify([
      tab,
      list.map(([t, l]) => [t, l.map((s) => [s.info.id, s.info.alive, s.info.running])]),
    ]);
    split.disabled = !inFront.length || inFront.length >= 4;
    split.title = inFront.length >= 4 ? 'A tab holds 4 terminals at most' : 'Split: another terminal beside this one';
    foot.replaceChildren(
      ...(inFront[0]
        ? [
            h(
              'span',
              { class: 'mono cut', title: inFront[0].info.folder, translate: 'no' },
              h('bdi', { dir: 'ltr' }, inFront[0].info.folder),
            ),
          ]
        : []),
      ...(linkState() === 'lost' ? [h('span', { role: 'status' }, 'Reconnecting…')] : []),
    );
    if (problem) panes.before(problemEl());
    else el.querySelector('.term-problem')?.remove();
    if (el.dataset.sign === sign) return;
    el.dataset.sign = sign;
    const held = tabsEl.contains(document.activeElement);
    tabsEl.replaceChildren(...list.map((t, i) => tabButton(t, i, many)));
    if (held) tabsEl.querySelector('[aria-selected="true"]')?.focus({ preventScroll: true });
    tools.hidden = !list.length;
    panes.id = `${key}-panes`;
    panes.setAttribute('role', 'tabpanel');
    if (!list.length) {
      panes.className = 'term-panes';
      panes.replaceChildren(
        h(
          'div',
          { class: 'term-blank' },
          icon('command'),
          h('h2', {}, 'No terminal open'),
          h('p', {}, `A terminal runs commands as you, with your rights, in ${folder() ?? 'this folder'}.`),
          mainButton('Open a terminal', () => openOne(false)),
        ),
      );
      return;
    }
    panes.className = `term-panes n${inFront.length}`;
    const typing = inFront.find((s) => s.screen?.host.contains(document.activeElement));
    const boxes = inFront.map((s) => paneOf(s, inFront.length));
    panes.replaceChildren(...boxes.map(([b]) => b));
    await Promise.all(
      inFront.map(async (s, i) => {
        const screen = await screenOf(s.info.id, {
          key: keyed,
          file,
          selected: (text) => {
            selection = text;
            quote.hidden = !text.trim();
          },
        }).catch((error) => {
          problem = error;
          return null;
        });
        if (screen && boxes[i][1].isConnected) screen.show(boxes[i][1]);
      }),
    );
    // Moving a terminal into its new box took the focus from it.
    if (typing && document.activeElement === document.body) typing.screen.term.focus();
  }
  function problemEl() {
    const made = failed(problem, () => {
      problem = null;
      openOne(false);
    });
    made.classList.add('term-problem');
    el.querySelector('.term-problem')?.remove();
    return made;
  }

  const stop = watch(() => {
    if (!el.isConnected) return;
    draw();
  });
  return {
    el,
    draw,
    stop,
    focus: () => {
      const one = focused();
      if (one?.screen) one.screen.term.focus();
      else el.querySelector('.term-blank button, [role=tab][aria-selected="true"]')?.focus();
    },
    start: () => (all().length ? null : openOne(false)),
  };
}
