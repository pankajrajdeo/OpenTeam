// What the keys, the mouse and dropped files do in the message box, and how the conversation follows its newest message.
import { $ } from '../../parts/element.js';
import { app } from '../../app/state.js';
import { dictate, dropDictation, endDictation } from '../../voice/dictate.js';
import { sendsWith } from '../../app/send-key.js';
import { attach, pressSend, send, typed } from './compose.js';
import { pickModel } from './composer/model.js';
import { pickAccess, pickBranch, pickMore, pickPlace } from './composer/choosers.js';
import { listKey, shutList, suggest } from './composer/lists.js';
import { pressSecond } from './composer/second.js';
import { intoTiles } from './composer/tiles.js';
import { bottom } from './log.js';
import { mentioned } from './talk.js';

const touch = matchMedia('(pointer: coarse)');
const text = $('text');

$('composer').addEventListener('submit', (e) => {
  e.preventDefault();
});
$('send').addEventListener('click', (e) => {
  if (app.dictating) endDictation();
  else {
    pressSend(e);
    if (!touch.matches) text.focus();
  }
});
text.addEventListener('input', () => {
  typed();
  suggest();
});
text.addEventListener(
  'scroll',
  () => {
    $('mirror').scrollTop = text.scrollTop;
  },
  { passive: true },
);
text.addEventListener('click', suggest);
text.addEventListener('blur', shutList);
text.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (app.dictating) {
    if (e.key === 'Enter') {
      e.preventDefault();
      endDictation();
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      dropDictation();
    }
    return;
  }
  if (listKey(e)) return;
  if (e.key === 'ArrowUp' && !text.selectionEnd && !e.shiftKey && intoTiles()) {
    e.preventDefault();
    return;
  }
  // A name of a member or a file goes as a whole.
  if (e.key === 'Backspace' && text.selectionStart === text.selectionEnd && !e.metaKey && !e.altKey && !e.ctrlKey) {
    const before = text.value.slice(0, text.selectionStart);
    const named = before.match(/(?:^|\s)(@([\w-]+) )$/);
    const file = before.match(/(?:^|\s)(@[\w-]*(?:[./][\w-]+)+ )$/);
    if (file || (named && mentioned(named[1]).length)) {
      e.preventDefault();
      text.setRangeText('', text.selectionStart - (file ?? named)[1].length, text.selectionStart, 'end');
      typed();
      return;
    }
  }
  if (e.key !== 'Enter') return;
  const command = e.ctrlKey || e.metaKey;
  // With ⌘ Enter as the key, Enter alone makes a new line, and ⇧ with it takes the other moment (now, or after this step).
  const mod = sendsWith() === 'mod';
  if (command || (!mod && !e.shiftKey && !e.altKey && !touch.matches)) {
    e.preventDefault();
    send(undefined, mod ? e.shiftKey : command);
  }
});
$('mic').addEventListener('click', dictate);
$('voice-cancel').addEventListener('click', dropDictation);
$('plus').addEventListener('click', pickMore);
$('place').addEventListener('click', () => pickPlace($('place')));
$('branch').addEventListener('click', () => pickBranch($('branch')));
$('access').addEventListener('click', () => pickAccess($('access')));
$('second').addEventListener('click', pressSecond);
$('model').addEventListener('click', () => pickModel($('model')));
$('file').addEventListener('change', (e) => {
  attach([...e.target.files]);
  e.target.value = '';
  text.focus();
});
text.addEventListener('paste', (e) => {
  const brought = [...(e.clipboardData?.files ?? [])];
  if (brought.length && !e.clipboardData.getData('text/plain')) {
    e.preventDefault();
    attach(brought);
  }
});

// Files may be dropped anywhere on the conversation.
let over = 0;
const dropping = (on) => $('main').classList.toggle('dropping', on && !$('dock').hidden);
const brings = (e) => [...(e.dataTransfer?.types ?? [])].includes('Files');
document.addEventListener('dragenter', (e) => {
  if (brings(e)) {
    over++;
    dropping(true);
  }
});
document.addEventListener('dragleave', (e) => {
  if (brings(e) && --over <= 0) {
    over = 0;
    dropping(false);
  }
});
document.addEventListener('dragover', (e) => {
  if (brings(e)) e.preventDefault();
});
document.addEventListener('drop', (e) => {
  if (!brings(e)) return;
  e.preventDefault();
  over = 0;
  dropping(false);
  if (!$('dock').hidden) attach([...e.dataTransfer.files]);
});

/* ---------- following ---------- */

const scroll = $('scroll');
const away = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight;
let moved = 0; // when the person last scrolled by hand
$('jump').addEventListener('click', () => {
  bottom();
  text.focus({ preventScroll: true });
});
for (const kind of ['wheel', 'touchmove', 'keydown', 'pointerdown'])
  scroll.addEventListener(
    kind,
    () => {
      moved = Date.now();
    },
    { passive: true },
  );
scroll.addEventListener(
  'scroll',
  () => {
    if (away() < 80) {
      app.pinned = true;
      $('jump').hidden = true;
    } else if (Date.now() - moved < 1500) {
      app.pinned = false;
      moved = Date.now();
    }
  },
  { passive: true },
);
const watch = new ResizeObserver(() => {
  if (app.pinned && app.talk && away() > 1) bottom();
});
watch.observe($('log'));
watch.observe(scroll);
