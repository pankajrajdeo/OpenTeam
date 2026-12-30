// What every part of the page uses: requests, words, faces and dialogs.
import { h } from './text.js';

export const $ = (id) => document.getElementById(id);
// What a module may ask of the page around it. app.js fills these in.
export const hooks = { signedOut() {}, async reload() {}, refresh() {}, redraw() {}, sent() {}, showPanel() {}, closePanel() {}, stream() {}, reconnect() {}, choose() {},
  projectParts: [], changesParts: [] };    // projectParts: (project, overview) => an element for the page of a project

// What asks for a decision comes up where the last one was. The second half of a double click must not answer it unread.
export const unread = () => { const born = performance.now(); return (e) => e.detail > 1 || performance.now() - born < 700; };

export const icon = (name) => { const NS = 'http://www.w3.org/2000/svg'; const svg = document.createElementNS(NS, 'svg'); const use = document.createElementNS(NS, 'use'); use.setAttribute('href', `/assets/icons.svg#${name}`); svg.setAttribute('aria-hidden', 'true'); svg.append(use); return svg; };

export const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch { /* storage is off */ } },
};

export const app = {
  me: null, rooms: null, roomsError: '', limit: 100, view: 'list', id: null, talk: null, talkError: '',
  online: false, source: null, last: '', retry: 0, sending: null, sent: null,
  drafts: new Map(JSON.parse(store.get('drafts') || '[]')), open: new Set(), nodes: new Map(), seen: 0, find: '',
};

export const ready = () => Object.entries(app.me?.harnesses ?? {}).filter(([, s]) => s.ok).map(([n]) => n);
export const named = () => app.me?.members ?? [];

export async function api(path, body) {
  let reply;
  try {
    reply = await fetch(path, { credentials: 'same-origin', ...(body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  } catch {
    throw new Error(app.me?.device ? 'The computer cannot be reached. Check that it is awake and that Tailscale is on, then try again.' : 'Crewroom does not answer. Check that it is running on this computer, then try again.');
  }
  const data = await reply.json().catch(() => null);
  if (reply.ok) return data;
  const e = data?.error ?? {};
  const allowed = e.allowed ? ` Possible: ${[].concat(Array.isArray(e.allowed) ? e.allowed : Object.keys(e.allowed)).join(', ')}.` : '';
  const error = new Error(`${e.message ?? `The request failed (${reply.status}).`}${allowed}${e.next ? ` ${e.next}` : ''}`);
  Object.assign(error, { status: reply.status, code: e.code });
  if (reply.status === 401) hooks.signedOut();
  throw error;
}

/* ---------- words ---------- */

export const clock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
export const date = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });
export const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
export const label = (name) => ({ lead: 'Crew', crew: 'Crew', human: 'You', crewroom: 'Crewroom' }[name] ?? (name ? name[0].toUpperCase() + name.slice(1) : ''));
export const list = (names) => new Intl.ListFormat('en').format(names);

export function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return 'now';
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return s < 604800 ? `${Math.floor(s / 86400)}d` : date.format(t * 1000);
}

export function when(t) {
  const at = new Date(t * 1000);
  const today = at.toDateString() === new Date().toDateString();
  return h('time', { datetime: at.toISOString(), title: at.toLocaleString() }, today ? clock.format(at) : `${date.format(at)}, ${clock.format(at)}`);
}

export function lasted(from, to = Date.now() / 1000) {
  const s = Math.max(0, Math.round(to - from));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor(s / 60) % 60}m`;
}

export const tokens = (u) => [u.input != null && `${compact.format(u.input)} read`, u.cached ? `${compact.format(u.cached)} of it cached` : '', u.output != null && `${compact.format(u.output)} written`,
  u.helpers ? `${compact.format(u.helpers)} by sub-agents` : '', u.cost_usd >= 0.01 ? `$${u.cost_usd.toFixed(2)} at API prices` : ''].filter(Boolean).join(', ');

export function face(name, harness, extra = '') {
  return h('span', { class: `face t-${harness} ${name === 'lead' || name === 'crew' ? 'lead' : ''} ${extra}`, 'aria-hidden': 'true' }, name === 'lead' || name === 'crew' ? h('i') : { claude: 'Cl', codex: 'Cx', antigravity: 'Ag' }[name] ?? label(name).slice(0, 1));
}

/* ---------- dialogs ---------- */

export function dialog(heading, ...content) {
  const box = $('dialog');
  box.replaceChildren(h('h2', { id: 'dialog-title' }, heading), ...content);
  if (!box.open) box.showModal();
  return box;
}
export const close = () => $('dialog').close();
export const cancel = () => h('button', { type: 'button', onclick: close }, 'Cancel');

export function form(submit, ...content) {
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const el = h('form', { method: 'dialog' }, ...content.slice(0, -1), error, content.at(-1));
  el.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = el.querySelector('[type=submit]');
    if (button.disabled) return;
    button.disabled = true;
    error.hidden = true;
    try { await submit(new FormData(el)); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
    button.disabled = false;
  });
  return el;
}

/* ---------- menus ---------- */

// A list of choices at a button: { title, about, icon, checked, off, act } or { heading }. The arrow keys move in it.
export function pick(anchor, name, items) {
  document.querySelector('.choices')?.remove();
  const box = h('div', { class: 'menu choices', popover: 'auto', role: 'menu', 'aria-label': name }, items.filter(Boolean).map((i) => (i.heading
    ? h('p', { class: 'menu-heading' }, i.heading)
    : h('button', { type: 'button', role: i.checked === undefined ? 'menuitem' : 'menuitemradio', 'aria-checked': i.checked === undefined ? null : String(!!i.checked),
      disabled: !!i.off, onclick: () => { box.hidePopover(); i.act?.(); } },
    i.icon ? icon(i.icon) : i.face ?? '', h('span', {}, i.title, i.about ? h('small', {}, i.about) : ''), i.checked ? icon('done') : ''))));
  document.body.append(box);
  box.addEventListener('toggle', (e) => { if (e.newState === 'closed') { box.remove(); anchor.setAttribute('aria-expanded', 'false'); if (!document.activeElement || document.activeElement === document.body) anchor.focus(); } });
  box.addEventListener('keydown', (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const all = [...box.querySelectorAll('button:enabled')];
    all[(all.indexOf(document.activeElement) + step + all.length) % all.length]?.focus();
  });
  box.showPopover();
  anchor.setAttribute('aria-expanded', 'true');
  const at = anchor.getBoundingClientRect();
  const { offsetWidth: w, offsetHeight: tall } = box;
  box.style.left = `${Math.max(8, Math.min(at.left, innerWidth - w - 8))}px`;
  box.style.top = `${at.top > tall + 12 ? at.top - tall - 6 : Math.min(at.bottom + 6, Math.max(8, innerHeight - tall - 8))}px`;
  (box.querySelector('[aria-checked="true"]') ?? box.querySelector('button:enabled'))?.focus();
}

// Characters that are not seen, or that turn the order of a line around, are written out: what is approved must be what is read.
export const visible = (text) => String(text ?? '').replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g, (c) => `\u27e8U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}\u27e9`);

export function copy(text, name = 'Copy') {
  const button = h('button', { type: 'button', class: 'quiet small', onclick: async () => {
    try { await navigator.clipboard.writeText(text); button.textContent = 'Copied'; } catch { button.textContent = 'Select it to copy'; }
    setTimeout(() => { button.textContent = name; }, 1600);
  } }, name);
  return button;
}
