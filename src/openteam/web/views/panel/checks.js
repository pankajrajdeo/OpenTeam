// How a project is set up and checked: the commands the person saves, and what came of running them, beside the changes.
import { h, icon } from '../../parts/element.js';
import { label, lasted, ticking, visible } from '../../parts/words.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';

/* ---------- what is saved for a project ---------- */

export async function editChecks(project, done = () => {}) {
  let found;
  try { found = await api(`/api/projects/${encodeURIComponent(project)}/checks`); } catch (error) { return dialog('Setup and checks', h('p', { class: 'error' }, error.message), h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b', onclick: close }, 'Close'))); }
  const setup = h('input', { name: 'setup', class: 'mono', maxlength: 1000, value: found.setup, autocomplete: 'off', spellcheck: 'false', placeholder: 'npm install' });
  const list = h('ul', { class: 'check-rows' });
  const more = h('button', { type: 'button', class: 'b plain', onclick: () => row().querySelector('input').focus() }, icon('plus'), 'Add a check');
  const count = () => { more.hidden = list.children.length >= found.most; };
  const row = (name = '', command = '') => {
    const el = h('li', {}, h('input', { value: name, maxlength: 40, 'aria-label': 'Name of the check', placeholder: 'Tests', autocomplete: 'off' }),
      h('input', { class: 'mono', value: command, maxlength: 1000, 'aria-label': 'Its command', placeholder: 'make test', autocomplete: 'off', spellcheck: 'false' }),
      h('button', { type: 'button', class: 'b plain only', 'aria-label': `Remove ${name || 'this check'}`, onclick: () => { el.remove(); count(); more.focus(); } }, icon('close')));
    list.append(el);
    count();
    return el;
  };
  found.checks.forEach((c) => row(c.name, c.command));
  if (!found.checks.length) row();
  const waiting = h('div', {});
  const drawWaiting = (proposals) => waiting.replaceChildren(...(proposals.length ? [h('h3', {}, 'Proposed by the crew'), ...proposals.map((p) => {
    const gone = (e) => { e.currentTarget.closest('.proposal').remove(); };
    return h('div', { class: 'proposal' }, h('p', {}, `${p.name}: `, h('code', {}, visible(p.command))),
      h('p', { class: 'quiet small' }, `${label(p.by)} proposes it. Read the command before you keep it: “Run checks” runs it with your rights.`),
      h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b', onclick: (e) => {
        if (p.name.toLowerCase() === 'setup') setup.value = p.command;
        else { const empty = [...list.children].find((el) => ![...el.querySelectorAll('input')].some((i) => i.value.trim())); empty?.remove(); if (list.children.length < found.most) row(p.name, p.command); }
        gone(e);
      } }, 'Put it in'), h('button', { type: 'button', class: 'b plain', onclick: (e) => { gone(e); api(`/api/projects/${encodeURIComponent(project)}/checks`, { forget: p.id }).then(hooks.reload).catch(() => {}); } }, 'Forget it')));
  })] : []));
  drawWaiting(found.proposals);
  const alone = h('input', { type: 'checkbox', checked: found.after_join, 'aria-describedby': 'checks-alone' });
  dialog(`Setup and checks of ${project}`, form(async () => {
    const checks = [...list.children].map((el) => { const [name, command] = [...el.querySelectorAll('input')].map((i) => i.value.trim()); return { name, command }; }).filter((c) => c.name || c.command);
    await api(`/api/projects/${encodeURIComponent(project)}/checks`, { setup: setup.value, checks, after_join: alone.checked });
    close();
    await hooks.reload();
    done();
  }, waiting,
  h('label', { class: 'f' }, 'Setup', setup, h('span', { class: 'quiet small' }, 'What a new separate copy needs first, such as its packages.')),
  h('fieldset', { class: 'check-set' }, h('legend', {}, 'Checks'), h('p', { class: 'quiet small' }, 'Members run these before they hand in changes. You can run them beside the changed files.'), list, more,
    h('label', { class: 'check' }, alone, 'Run these checks by themselves when the crew joins its work'),
    h('p', { class: 'quiet small', id: 'checks-alone' }, 'They run code that a member may just have written, with your rights and without asking you. Work that breaks a check goes back to its member. The setup runs once before them.')),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Save'))));
}

/* ---------- beside the changes ---------- */

const WORDS = { running: 'Runs now', stopped: 'Stopped', timeout: 'Stopped, because it took more than 20 minutes', lost: 'Not known: OpenTeam stopped while it ran' };
const SIGN = { passed: 'done', failed: 'close', timeout: 'close', running: 'command' };
const opened = new Set();

export function checkWords(last) {
  if (!last) return 'Not run yet';
  const spent = lasted(last.started, last.ended ?? Date.now() / 1000);
  return last.state === 'passed' ? spent === '0s' ? 'Passed' : `Passed in ${spent}` : last.state === 'failed' ? last.exit == null ? 'Could not start' : `Failed, ended with ${last.exit}` : WORDS[last.state];
}
export const olderWords = (last) => (last?.current === false && last.state !== 'running' ? 'For an earlier state of the files' : '');

function line(name, command, last) {
  const state = last?.state ?? 'none';
  const old = olderWords(last);
  const head = [h('span', { class: `sign ${old ? 'old' : state}`, 'aria-hidden': 'true' }, SIGN[state] ? icon(SIGN[state]) : ''), h('span', { class: 'what' }, name),
    h('span', { class: 'came' }, state === 'running' ? [WORDS.running, ' · ', ticking(last.started)] : checkWords(last), old ? h('span', { class: 'older' }, old) : '')];
  if (!last || state === 'running') return h('li', { class: 'checkup' }, h('div', { class: 'head-of' }, head));
  const box = h('details', opened.has(last.id) ? { open: true } : {}, h('summary', {}, head, icon('chevron')),
    h('div', { class: 'inside' }, h('p', { class: 'quiet small' }, 'It ran ', h('code', {}, visible(last.command)), last.command === command ? '' : '. The saved command is another one now.'),
      last.output ? h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, visible(last.output))) : h('p', { class: 'quiet small' }, 'It wrote nothing.')));
  box.addEventListener('toggle', () => (box.open ? opened.add(last.id) : opened.delete(last.id)));
  return h('li', { class: 'checkup' }, box);
}

export function checksPart(box, room) {
  const spot = h('section', { class: 'checkups', 'aria-label': 'Checks', hidden: true });
  box.append(spot);
  const path = `/api/rooms/${encodeURIComponent(room.id)}/checks`;
  const here = !app.me?.device;
  let failed = '';
  const act = (what, body = {}) => async (e) => {
    e.currentTarget.disabled = true;
    failed = '';
    try { await api(`${path}/${what}`, body); } catch (error) { failed = error.message; }
    load();
  };
  async function load() {
    let found;
    try { found = await api(path); } catch { return; }
    if (!found.project) return;
    spot.hidden = false;
    const { setup, checks, running } = found;
    const unset = setup && found.copy && setup.last?.state !== 'passed';
    const bad = checks.filter((c) => ['failed', 'timeout'].includes(c.last?.state) && c.last.current !== false);
    const buttons = !here || found.closed ? '' : running ? h('button', { type: 'button', class: 'b', onclick: act('stop') }, 'Stop') : [
      unset ? h('button', { type: 'button', class: 'b', onclick: act('run', { setup: true }) }, 'Set up this copy') : '',
      checks.length ? h('button', { type: 'button', class: 'b', onclick: act('run') }, checks.some((c) => c.last) ? 'Run checks again' : 'Run checks') : ''];
    const focused = spot.contains(document.activeElement);
    spot.replaceChildren(
      h('div', { class: 'head-of' }, h('h3', {}, 'Checks'), buttons),
      setup && found.copy && !found.closed ? h('ul', {}, line('Setup', setup.command, setup.last)) : '',
      checks.length && !found.closed ? h('ul', {}, checks.map((c) => line(c.name, c.command, c.last))) : '',
      failed ? h('p', { class: 'error', role: 'alert' }, failed) : '',
      found.closed ? h('p', { class: 'quiet small' }, found.closed)
        : checks.length || (setup && found.copy) ? h('p', { class: 'quiet small' }, here ? 'This runs the project’s own code, with your rights.' : 'Checks are run on the computer that OpenTeam runs on.',
          bad.length && !running ? h('button', { type: 'button', class: 'linkish', onclick: () => ask(bad) }, 'Ask for a repair') : '')
          : here ? h('p', { class: 'quiet small' }, 'This project has no checks yet. ', h('button', { type: 'button', class: 'linkish', onclick: () => editChecks(found.project, load) }, 'Add its tests…')) : h('p', { class: 'quiet small' }, 'This project has no checks yet.'));
    if (focused && !spot.contains(document.activeElement)) spot.querySelector('button')?.focus({ preventScroll: true });
    if (running) setTimeout(() => { if (spot.isConnected) load(); }, 1000);
  }
  load();
}

// It fills the message box. The person reads it and sends it.
async function ask(bad) {
  const { write } = await import('../conversation/compose.js');
  if (matchMedia('(max-width: 860px)').matches) hooks.closePanel();
  write(`${bad.length === 1 ? 'This check fails' : 'These checks fail'}: ${bad.map((c) => `${c.name} (\`${c.command}\`)`).join(', ')}. Run ${bad.length === 1 ? 'it' : 'them'}, find out why, and repair it.`);
}

hooks.changesParts.push(checksPart);
