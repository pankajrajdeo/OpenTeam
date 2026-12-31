// The width of the panel: its left edge can be dragged, or moved with the arrows, and this browser remembers it. The style sheet holds
// the limits too (styles/shell.css), so that a width kept in a wide window never squeezes the conversation in a narrower one.
import { $ } from '../../parts/element.js';
import { store } from '../../app/store.js';

const LEAST = 360;       // the panel
const ROOM = 480;        // what the conversation keeps
const STEP = 16;
const app = $('app');
const grip = $('panel-grip');

const most = () => app.clientWidth - $('side').offsetWidth - ROOM;
const wide = () => $('panel').offsetWidth;

function set(px) {
  if (px) app.style.setProperty('--panel-w', `${Math.round(Math.max(LEAST, Math.min(px, most())))}px`);
  else app.style.removeProperty('--panel-w');
}
const keep = () => store.set('panel-width', app.style.getPropertyValue('--panel-w').replace('px', '') || null);

const kept = Number(store.get('panel-width'));
if (kept >= LEAST) app.style.setProperty('--panel-w', `${kept}px`);

let from = null;          // where the drag began
grip.addEventListener('pointerdown', (e) => {
  if (e.button) return;
  e.preventDefault();          // no text is selected on the way
  grip.setPointerCapture(e.pointerId);
  from = { x: e.clientX, width: wide(), moved: false };
  app.classList.add('sizing');
});
grip.addEventListener('pointermove', (e) => {
  if (!from || (!from.moved && e.clientX === from.x)) return;
  from.moved = true;
  set(from.width + from.x - e.clientX);
});
grip.addEventListener('lostpointercapture', () => {
  app.classList.remove('sizing');
  if (from?.moved) keep();          // a mere press does not pin the usual width
  from = null;
});
grip.addEventListener('dblclick', () => { set(null); keep(); });
grip.addEventListener('keydown', (e) => {
  const to = { ArrowLeft: wide() + STEP, ArrowRight: wide() - STEP, Home: LEAST, End: most(), Enter: null }[e.key];
  if (to === undefined || e.ctrlKey || e.metaKey || e.altKey) return;
  e.preventDefault();
  set(to);
  keep();
});

new ResizeObserver(() => {
  const now = wide();
  if (!now) return;
  grip.setAttribute('aria-valuemin', String(LEAST));
  grip.setAttribute('aria-valuemax', String(Math.max(LEAST, most())));
  grip.setAttribute('aria-valuenow', String(now));
  grip.setAttribute('aria-valuetext', `${now} pixels`);
}).observe($('panel'));
