// What the keys, the mouse and dropped files do in the message box, and how the conversation follows its newest message.
import { $ } from '../../parts/element.js';
import { app } from '../../app/state.js';
import { dictate, dropDictation, endDictation } from '../../voice/dictate.js';
import { attach, menu, send, suggest, take, typed } from './compose.js';
import { bottom } from './log.js';

const touch = matchMedia('(pointer: coarse)');
const text = $('text');

$('composer').addEventListener('submit', (e) => { e.preventDefault(); send(); });
text.addEventListener('input', () => { menu.closed = undefined; typed(); suggest(); });
text.addEventListener('click', suggest);
text.addEventListener('blur', () => { $('mentions').hidden = true; menu.found = []; });
text.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (app.dictating) {
    if (e.key === 'Enter') { e.preventDefault(); endDictation(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); dropDictation(); }
    return;
  }
  if (menu.found.length && !$('mentions').hidden) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) { e.preventDefault(); menu.at = (menu.at + step + menu.found.length) % menu.found.length; suggest(); return; }
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); take(menu.at); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); menu.closed = menu.from; suggest(); return; }
  }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || (!e.shiftKey && !e.altKey && !touch.matches))) { e.preventDefault(); send(undefined, e.ctrlKey || e.metaKey); }
});
$('mic').addEventListener('click', dictate);
$('voice-cancel').addEventListener('click', dropDictation);
$('clip').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', (e) => { attach([...e.target.files]); e.target.value = ''; text.focus(); });
text.addEventListener('paste', (e) => {
  const brought = [...e.clipboardData?.files ?? []];
  if (brought.length && !e.clipboardData.getData('text/plain')) { e.preventDefault(); attach(brought); }
});

// Files may be dropped anywhere on the conversation.
let over = 0;
const dropping = (on) => $('main').classList.toggle('dropping', on && !$('dock').hidden);
const brings = (e) => [...e.dataTransfer?.types ?? []].includes('Files');
document.addEventListener('dragenter', (e) => { if (brings(e)) { over++; dropping(true); } });
document.addEventListener('dragleave', (e) => { if (brings(e) && --over <= 0) { over = 0; dropping(false); } });
document.addEventListener('dragover', (e) => { if (brings(e)) e.preventDefault(); });
document.addEventListener('drop', (e) => { if (!brings(e)) return; e.preventDefault(); over = 0; dropping(false); if (!$('dock').hidden) attach([...e.dataTransfer.files]); });

/* ---------- following ---------- */

const scroll = $('scroll');
const away = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight;
let moved = 0;           // when the person last scrolled by hand
$('jump').addEventListener('click', () => { bottom(); text.focus({ preventScroll: true }); });
for (const kind of ['wheel', 'touchmove', 'keydown', 'pointerdown']) scroll.addEventListener(kind, () => { moved = Date.now(); }, { passive: true });
scroll.addEventListener('scroll', () => {
  if (away() < 80) { app.pinned = true; $('jump').hidden = true; } else if (Date.now() - moved < 1500) { app.pinned = false; moved = Date.now(); }
}, { passive: true });
const watch = new ResizeObserver(() => { if (app.pinned && app.talk && away() > 1) bottom(); });
watch.observe($('log'));
watch.observe(scroll);
