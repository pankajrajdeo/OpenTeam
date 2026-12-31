// How names, times and figures are said.
import { h } from './element.js';

// The page opens things only on the computer it runs on, so this browser's system is that computer's.
export const SHOW_FOLDER = /Mac/i.test(navigator.platform) ? 'Show in Finder' : 'Show in folder';

export const clock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
const DAY = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });
export const YEAR = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
export const date = {
  format: (at) => (new Date(at).getFullYear() === new Date().getFullYear() ? DAY : YEAR).format(at),
};
export const weekday = new Intl.DateTimeFormat(undefined, { weekday: 'long' });
export const size = (bytes) =>
  bytes == null
    ? ''
    : bytes < 1000
      ? `${bytes} bytes`
      : bytes < 1e6
        ? `${Math.round(bytes / 1000)} KB`
        : bytes < 1e9
          ? `${(bytes / 1e6).toFixed(1)} MB`
          : `${(bytes / 1e9).toFixed(1)} GB`;
export const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
// The agents that the person added have a name of their own beside the one that is written after @.
const titles = new Map();
export const entitle = (agents) => {
  titles.clear();
  for (const [name, a] of Object.entries(agents)) if (a.kind && a.kind !== 'cli') titles.set(name, a.label);
};
export const label = (name) =>
  ({ lead: 'Team', crew: 'Team', human: 'You', openteam: 'OpenTeam' })[name] ??
  titles.get(name) ??
  (name ? name[0].toUpperCase() + name.slice(1) : '');
export const list = (names) => new Intl.ListFormat('en').format(names);
// The lead answers as "Team". Inside a sentence that is "the team", or "your team" where the page speaks of it to the person.
export const who = (name, team = 'the team') => (name === 'lead' || name === 'crew' ? team : label(name));
export const everyone = (names) => list(names.map((n) => who(n)));
export const capital = (words) => words.replace(/^./, (c) => c.toUpperCase());
export const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return 'now';
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return s < 604800 ? `${Math.floor(s / 86400)}d` : date.format(t * 1000);
}

// The same in a sentence.
export function since(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60
    ? 'just now'
    : s < 3600
      ? `${Math.floor(s / 60)} min ago`
      : s < 86400
        ? `${Math.floor(s / 3600)} h ago`
        : `on ${date.format(t * 1000)}`;
}

export function when(t) {
  const at = new Date(t * 1000);
  const today = at.toDateString() === new Date().toDateString();
  return h(
    'time',
    { datetime: at.toISOString(), title: at.toLocaleString() },
    today ? clock.format(at) : `${date.format(at)}, ${clock.format(at)}`,
  );
}

// How long something took: "1 min 50 s". What still runs is said the same way; start.js keeps those with data-since going.
export function lasted(from, to) {
  const s = Math.max(0, Math.round(to - from));
  return s < 60
    ? `${s} s`
    : s < 3600
      ? `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ''}`
      : `${Math.floor(s / 3600)} h ${Math.floor(s / 60) % 60} min`;
}
export const running = (from) => lasted(from, Date.now() / 1000);
export const ticking = (from) => h('time', { 'data-since': from }, running(from));

export const tokens = (u) =>
  [
    u.input != null && `${compact.format(u.input)} read`,
    u.cached ? `${compact.format(u.cached)} of it cached` : '',
    u.output != null && `${compact.format(u.output)} written`,
    u.helpers ? `${compact.format(u.helpers)} by sub-agents` : '',
    u.cost_usd >= 0.01 ? `about $${u.cost_usd.toFixed(2)} if it were paid by use` : '',
  ]
    .filter(Boolean)
    .join(', ');

// What a piece of work used. Some programs do not tell it, and that is said and not guessed.
export function used(u) {
  if (!u || !(u.parts || u.input || u.output)) return '';
  const { untold, parts } = u;
  const told =
    parts && untold === parts
      ? 'not told by the program'
      : tokens({ ...u, input: u.input || null, output: u.output || null }) || 'not told yet';
  return `Tokens: ${told}.${untold && untold < parts ? ` Not told for ${untold} of ${parts} answers.` : ''} Work: ${lasted(0, u.seconds)}.`;
}

// Characters that are not seen, or that turn the order of a line around, are written out: what is approved must be what is read.
export const visible = (text) =>
  String(text ?? '').replace(
    /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g,
    (c) => `\u27e8U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}\u27e9`,
  );
// In a text for reading only what turns letters around by force: Arabic, Hebrew and joined emoji need the others.
export const straight = (text) => String(text ?? '').replace(/[\u202d\u202e]/g, visible);
// The colours a program puts into its output for a terminal say nothing here.
export const output = (text) =>
  visible(String(text ?? '').replace(/\u001b\[[0-9;:?]*[A-Za-z]|\u001b\][^\u0007\u001b]*(?:\u0007|\u001b\\)/g, ''));
