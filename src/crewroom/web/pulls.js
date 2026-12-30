// Pull requests: a dialog that shows everything that would leave this computer, and one button that sends it.
import { h } from './text.js';
import { api, app, cancel, close, dialog, hooks, icon, label, visible } from './ui.js';
import { checkWords, olderWords } from './checks.js';
import { diffView, plusMinus } from './work.js';

const kept = new Map();       // what was typed for a branch, also when its dialog was closed
const WHY = { workflow: 'runs on GitHub with the rights of the repository', guarded: 'is hidden, or tells agents what to do', unread: 'could not be looked through for keys: it is no text, or too long' };
const wait = (ms) => new Promise((done) => { setTimeout(done, ms); });
const out = (url, words) => h('a', { class: 'button', href: url, target: '_blank', rel: 'noopener noreferrer' }, words);
const few = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

export const pullOf = () => (app.talk?.pulls ?? []).find((p) => p.state === 'open');

/* ---------- opening one ---------- */

export async function openPull(room, base) {
  const path = `/api/rooms/${encodeURIComponent(room)}/pull`;
  const heading = pullOf() ? `Send new commits to #${pullOf().number}` : 'Open a pull request';
  const note = h('p', { class: 'note', role: 'status' }, 'Looking at the branch and at GitHub…');
  const box = dialog(heading, note, h('div', { class: 'row' }, cancel()));
  const here = () => box.open && note.isConnected;
  let seen;
  try {
    for (let text = await api(`${path}/text`); text?.state === 'working'; text = await api(`${path}/text`)) {
      note.textContent = `${label(text.seat)} writes the title and the text…`;
      await wait(1500);
      if (!here()) return;
    }
    note.textContent = 'Looking at the branch and at GitHub…';
    seen = await api(`${path}${base ? `?base=${encodeURIComponent(base)}` : ''}`);
  } catch (error) {
    if (here()) dialog(heading, h('p', { class: 'error', role: 'alert' }, error.message), h('div', { class: 'row' }, h('button', { type: 'button', onclick: close }, 'Close'), h('button', { type: 'button', class: 'primary', onclick: () => openPull(room, base) }, 'Try again')));
    return;
  }
  if (here()) draw(room, path, seen);
}

function draw(room, path, seen) {
  const { pull } = seen;
  const typed = kept.get(seen.branch) ?? { title: seen.title, text: seen.text, draft: true };
  if (seen.written?.state === 'done' && typed.run !== seen.written.run) Object.assign(typed, seen.written);
  kept.set(seen.branch, typed);
  const request = crypto.randomUUID();
  const loose = seen.commits.length && seen.commits[0].startsWith('What is not');
  const title = h('input', { name: 'title', required: true, maxlength: 256, value: pull ? 'More work on this' : typed.title, autocomplete: 'off', oninput: () => { if (!pull) typed.title = title.value; } });
  const text = h('textarea', { name: 'text', rows: 7, maxlength: 60000, oninput: () => { typed.text = text.value; } });
  text.value = typed.text;
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const fail = (words) => { error.textContent = words; error.hidden = !words; if (words) error.scrollIntoView({ block: 'nearest' }); };

  const writing = h('span', { class: 'note', role: 'status' }, seen.written?.state === 'failed' ? `${label(seen.written.seat)} did not give a title and a text. Write them yourself, or ask again.` : '');
  const ask = seen.writer ? h('button', { type: 'button', class: 'unfold', onclick: async () => {
    ask.disabled = true;
    fail('');
    try { await api(`${path}/write`, { request_id: crypto.randomUUID() }); } catch (problem) { ask.disabled = false; return fail(problem.message); }
    openPull(room, seen.base);
  } }, `Let ${label(seen.writer)} write it${typed.run ? ' again' : ''}`) : '';

  const bases = h('select', { name: 'base', onchange: () => openPull(room, bases.value) }, seen.bases.map((b) => h('option', { value: b, selected: b === seen.base }, b)));
  const draft = h('input', { type: 'checkbox', name: 'draft', checked: typed.draft, onchange: () => { typed.draft = draft.checked; words(); } });
  const looked = h('input', { type: 'checkbox', required: true });
  const send = h('button', { type: 'submit', class: 'primary', disabled: seen.secrets.length > 0 });
  const sentence = h('p', {});
  const words = () => {
    const what = pull ? `to pull request #${pull.number}` : `and opens ${draft.checked ? 'a draft' : 'a pull request'} there`;
    sentence.replaceChildren('This sends the branch ', h('code', {}, seen.branch), ` to ${seen.repo} ${what}, as `, h('strong', {}, seen.login), '.', seen.public ? ' Everyone can read it there.' : '');
    send.textContent = pull ? 'Send the new commits' : draft.checked ? 'Send and open the draft' : 'Send and open it';
  };
  words();

  const form = h('form', { method: 'dialog', class: 'pull-form' },
    pull && !loose ? '' : h('label', { class: 'field' }, pull ? 'What changed, for the commit' : 'Title', title),
    pull ? '' : h('div', { class: 'pull-text' }, h('label', { class: 'field' }, 'Text', text), h('div', { class: 'under' }, ask, writing)),
    pull ? '' : h('div', { class: 'pull-line' }, h('label', { class: 'field' }, 'Goes into', bases), h('label', { class: 'check' }, draft, h('span', {}, 'Draft', h('small', {}, 'Nobody is asked for a review yet')))),
    h('section', { class: 'pull-files' }, h('h3', {}, `${few(seen.files.length, 'file')} in ${few(seen.commits.length, 'commit')}`), seen.files.map(fileRow)),
    seen.checks.length ? h('section', {}, h('h3', {}, 'Checks'), h('ul', { class: 'pull-checks' }, seen.checks.map(({ name, last }) => h('li', { class: 'checkup' }, h('span', { class: `sign ${olderWords(last) ? 'old' : last?.state ?? 'none'}`, 'aria-hidden': 'true' }, last?.state === 'passed' ? icon('done') : ['failed', 'timeout'].includes(last?.state) ? icon('close') : ''), h('span', { class: 'what' }, name), h('span', { class: 'came' }, [checkWords(last), olderWords(last).toLowerCase()].filter(Boolean).join(', ')))))) : '',
    seen.secrets.length ? h('div', { class: 'pull-stop', role: 'alert' }, h('h3', {}, icon('warn'), 'This cannot be sent'), h('ul', {}, seen.secrets.map((s) => h('li', {}, h('code', {}, visible(s.file)), ` holds something that looks like a ${s.kind}`, s.commit ? [', in the commit ', h('code', {}, s.commit), '. Taking it out of the file now is not enough'] : '', '.'))), h('p', { class: 'note' }, 'Take it out, then open this again. If it was ever real, replace it where it was made.')) : '',
    seen.careful.length ? h('div', { class: 'pull-careful' }, h('h3', {}, icon('warn'), 'Look twice'), h('ul', {}, seen.careful.map((c) => h('li', {}, h('code', {}, visible(c.name)), ` ${WHY[c.why]}`))), h('label', { class: 'check' }, looked, h('span', {}, seen.careful.length === 1 ? 'I looked at this file' : 'I looked at these files'))) : '',
    h('div', { class: 'pull-end' }, sentence,
      seen.address ? h('p', { class: 'note' }, 'Your git settings send it to ', h('code', {}, visible(seen.address)), '.') : '',
      seen.ssh ? h('p', { class: 'note' }, 'The branch goes over SSH, so with the key of this computer.') : '',
      h('p', { class: 'note' }, 'Crewroom does not run the git hooks of this repository.')),
    error,
    h('div', { class: 'row' }, cancel(), send));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (send.disabled) return;
    send.disabled = true;
    fail('');
    const before = send.textContent;
    send.textContent = 'Sending…';
    try {
      const done = await api(path, { head: seen.head, tree: seen.tree, title: title.value, text: text.value, base: seen.base, draft: draft.checked, careful: looked.checked, pull: pull?.number, request_id: request });
      if (!pull) kept.delete(seen.branch);
      hooks.refresh();
      dialog(done.new ? `${done.draft ? 'Draft' : 'Pull request'} #${done.number} is open` : `Sent to #${done.number}`,
        h('p', {}, done.new ? done.draft ? `It is on ${seen.repo} as a draft. Mark it as ready there when others should look at it.` : `It is on ${seen.repo}.` : 'The new commits are in the pull request.'),
        h('div', { class: 'row' }, h('button', { type: 'button', onclick: close }, 'Close'), out(done.url, 'Open on GitHub')));
      for (const b of document.querySelectorAll('.to-pull')) b.textContent = `Send new commits to #${done.number}…`;
    } catch (problem) {
      fail(problem.message);
      send.textContent = before;
      send.disabled = false;
    }
  });
  dialog(pull ? `Send new commits to #${pull.number}` : 'Open a pull request', form);
  (pull ? send : title).focus();
}

function fileRow(f) {
  const body = h('div', {});
  const row = h('details', { class: 'file' }, h('summary', {}, icon('chevron'), h('span', { class: 'mono' }, visible(f.name)), f.new ? h('span', { class: 'tag' }, 'new') : f.gone ? h('span', { class: 'tag' }, 'deleted') : '', plusMinus(f)), body);
  row.addEventListener('toggle', () => { if (!body.childElementCount) body.append(f.patch ? diffView(f.patch) : h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.')); });
  return row;
}

/* ---------- beside the changes ---------- */

function pullsPart(box, room, changes) {
  if (!changes.copy || !changes.git || !changes.files.length || app.me?.device) return;
  const pull = pullOf();
  box.querySelector('.row.wrap')?.append(h('button', { type: 'button', class: 'to-pull', onclick: () => openPull(room) }, pull ? `Send new commits to #${pull.number}…` : 'Open a pull request…'));
}

hooks.changesParts.push(pullsPart);
