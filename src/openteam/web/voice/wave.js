// What the microphone hears, as bars that run from right to left while one dictates, with the time beside them.
import { $ } from '../parts/element.js';

const PIECE = 80; // ms of sound in one bar, as voice-mic.js sends it
const BAR = 3;
const STEP = 5; // a bar and the gap after it
const PATIENCE = 4000; // ms without any sound at all until it is said
const NOTHING = 0.00002; // a microphone that works is louder than this, also in a silent room

const calm = matchMedia('(prefers-reduced-motion: reduce)');
const box = $('wave');
const canvas = box.querySelector('canvas');
const time = box.querySelector('time');
const note = box.querySelector('p');

let bars = []; // the newest first, 0 to 1
let heard = 0; // pieces so far
let sound = false; // anything came in
let last = 0;
let frame = 0;

function paint(at) {
  frame = 0;
  const [width, height] = [canvas.clientWidth, canvas.clientHeight];
  const sharp = devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * sharp) || canvas.height !== Math.round(height * sharp))
    Object.assign(canvas, { width: Math.round(width * sharp), height: Math.round(height * sharp) });
  const pen = canvas.getContext('2d');
  pen.setTransform(sharp, 0, 0, sharp, 0, 0);
  pen.clearRect(0, 0, width, height);
  pen.fillStyle = getComputedStyle(canvas).color;
  const moved = calm.matches ? 1 : Math.min(1, (at - last) / PIECE);
  pen.beginPath();
  for (let i = 0; (i + moved) * STEP < width + STEP; i++) {
    const tall = Math.max(BAR, (bars[i] ?? 0) * height);
    pen.roundRect(width - (i + moved) * STEP, (height - tall) / 2, BAR, tall, BAR / 2);
  }
  pen.fill();
  if (moved < 1) frame = requestAnimationFrame(paint);
}
const soon = () => {
  frame ||= requestAnimationFrame(paint);
};

export function beginWave() {
  bars = [];
  heard = 0;
  sound = false;
  time.textContent = '0:00';
  note.hidden = true;
  canvas.hidden = false;
  soon();
}

export const waveRuns = () => heard > 0;

export function addToWave(level) {
  heard += 1;
  sound ||= level > NOTHING;
  bars.unshift(Math.min(1, Math.max(0, Math.sqrt(level) * 2.6 - 0.12)));
  bars.length = Math.min(bars.length, 600);
  const seconds = Math.floor((heard * PIECE) / 1000);
  time.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  const silent = !sound && heard * PIECE >= PATIENCE;
  if (note.hidden === silent) {
    note.hidden = !silent;
    canvas.hidden = silent;
    if (silent) $('announce').textContent = note.textContent;
  }
  last = performance.now();
  soon();
}
new ResizeObserver(soon).observe(canvas);
