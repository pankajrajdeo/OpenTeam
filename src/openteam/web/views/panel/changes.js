// The tab "Changes": the files that were changed, with their lines, what was said about them, the project's own checks, and
// the way of it all into the project. In a folder that is no git repository (`git` is false) it shows what the team did in this
// conversation, as far as OpenTeam keeps copies of the files (`kept`), and what it keeps no copy of.
import { $, h, icon } from '../../parts/element.js';
import { button, busy, iconButton, linkButton, plainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { plusMinus } from '../../parts/diff.js';
import { form } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { pick } from '../../parts/menu.js';
import { bones, failed, note } from '../../parts/notice.js';
import { named, path } from '../../parts/path.js';
import { state } from '../../parts/state.js';
import { count, label, when } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { active, homeOf, rooms } from '../conversation/talk.js';
import { blank } from './blank.js';
import { beside, toolsActs } from '../project/blocked.js';
import { bringButton, outcome, outcomeOf } from './bring.js';
import { fold } from '../conversation/message.js';
import { changed, lookAgain, readChanged, workRoom, markYours } from './changed.js';
import { checksPart } from './checks.js';
import { compareButton } from '../conversation/branches.js';
import { fileView } from './file-change.js';
import { findingCards, isOpen, meant, tally } from './findings.js';
import { large, stepView } from './order.js';
import { openPull, pullOf } from './pulls.js';
import { changer, dropRemark, keepRemarks, message, remarksOf, seats, spoken, tell } from './remarks.js';
import { lookAtTodo, todo } from './todo.js';

const reading = new Map(); // conversation and piece of work: { on, step, wanted }, for reading in order
let made = 0;

// Only the list of files scrolls, never the page around it.
const toTop = (el) => {
  const box = el.closest('.fill');
  box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top;
};
const sum = (files, what) => files.reduce((n, f) => n + (f[what] ?? 0), 0);

// Everything, or one task or piece of work that changed files, the newest first.
function scope(roomId, run, recorded = []) {
  const wrote = new Set(
    recorded
      .map(([, id]) => id)
      .concat(
        rooms().flatMap((r) =>
          (r.steps ?? []).filter((x) => x.kind === 'edit' && x.state === 'done').map((x) => x.run),
        ),
      ),
  );
  const works = rooms()
    .flatMap((r) => r.runs.filter((x) => wrote.has(x.id)).map((x) => ({ r, x })))
    .sort((a, b) => b.x.id - a.x.id);
  const whole = workRoom()?.room.id ?? roomId;
  if (!works.length || (works.length === 1 && !run)) return '';
  const words = ({ r, x }) => {
    const task = todo().tasks.find((t) => t.child_run === x.id);
    const said =
      task?.title ??
      r.messages
        .find((m) => m.run === x.id && m.kind === 'ask')
        ?.text.replace(/^@\S+\s+/, '')
        .split('\n')[0]
        .replace(/[`*#]/g, '')
        .trim();
    const who = task?.by ?? changer(x.id);
    return `${label(who)}: ${said ? said.slice(0, 70) : x.started ? when(x.started).textContent : ''}`;
  };
  const value = run ? `${roomId}:${run}` : '';
  return h(
    'select',
    {
      'aria-label': 'Which changes to show',
      onchange: (e) => {
        const [room, one] = e.target.value.split(':');
        changesPanel(room || whole, one ? Number(one) : undefined);
      },
    },
    h('option', { value: '', selected: !run }, 'All changes'),
    works.map((w) => {
      const at = `${w.r.room.id}:${w.x.id}`;
      return h('option', { value: at, selected: at === value }, words(w));
    }),
  );
}

function build(box, roomId, run) {
  const place = `/api/rooms/${encodeURIComponent(roomId)}`;
  const key = `${roomId}:${run ?? ''}`;
  const steps = reading.get(key) ?? {};
  reading.set(key, steps);
  let found = null;
  let to = null; // who gets the remarks
  let files = new Map();
  let stepped = null;
  let wrong = '';
  const lead = h('div', { class: 'lead' });
  const top = h('div', { class: 'loose' });
  const list = h('div', { class: 'files' });
  const end = h('div', { class: 'loose' });
  const side = h('nav', { class: 'file-list', 'aria-label': 'Changed files' });
  const checks = checksPart(roomId);
  const scroll = h('div', { class: 'fill' }, top, checks.el, list, end);
  const foot = h('div', { class: 'sheet-foot', role: 'group', 'aria-label': 'What to do with these changes' });
  box.classList.add('parted', 'changes');
  box.append(lead, h('div', { class: 'beside' }, side, scroll), foot);

  const items = () => (stepped ? stepped.items : [...files.values()]);
  const view = {
    roomId,
    key: ++made,
    findings: [],
    mine: (name) => !!found?.mine?.some((m) => m.name === name), // changed by hand in this conversation
    to: () => to ?? changer(run),
    fail: (words) => {
      wrong = words;
      drawTop();
    },
    notes: () => {
      items().forEach((f) => f.redraw());
      drawTop();
      drawFoot();
    },
    remarks: () => {
      items().forEach((f) => f.redraw());
      drawFoot();
    },
    count: () => {
      drawLead();
      drawSide();
    },
  };
  const open = () => items().some((f) => !f.folded());
  const redraw = (focus) => {
    drawAll();
    if (focus) box.querySelector(focus)?.focus();
  };

  function drawLead() {
    const all = found?.files ?? [];
    const { room } = homeOf(roomId) ?? { room: {} };
    const about =
      !found?.git && !found?.kept
        ? null
        : [
            h('span', { class: 'num' }, count(all.length, 'file')),
            ', ',
            h('span', { class: 'num' }, plusMinus({ added: sum(all, 'added'), removed: sum(all, 'removed') })),
            run
              ? ' changed by this work.'
              : !found.git
                ? [
                    ' changed by your team in ',
                    named('folder', room.project ?? 'the folder'),
                    ' since this conversation began.',
                  ]
                : found.copy
                  ? [
                      ' in ',
                      named('sheets', 'a separate copy'),
                      '. Not in ',
                      named('folder', room.project ?? 'the project'),
                      ' yet.',
                    ]
                  : [' in ', named('folder', room.project ?? 'the project'), ', not committed yet.'],
          ];
    const works = scope(roomId, run, found?.runs);
    keyed(lead, [
      ...(works ? [{ key: 'scope', sign: works.textContent + key, make: () => works }] : []),
      ...(about && all.length
        ? [{ key: 'about', sign: h('p', {}, about).textContent, make: () => h('p', { class: 'about' }, about) }]
        : []),
      ...(all.length
        ? [
            {
              key: 'seen',
              sign: all.map((f) => f.seen).join(),
              make: () =>
                h(
                  'p',
                  { class: 'quiet small num', role: 'status' },
                  `${all.filter((f) => f.seen).length} of ${all.length} seen`,
                ),
            },
          ]
        : []),
      ...(all.length > 1 && !stepped && files.size
        ? [
            {
              key: 'fold',
              sign: String(open()),
              make: () =>
                plainButton(
                  open() ? 'Fold all' : 'Open all',
                  () => {
                    const on = open();
                    items().forEach((f) => f.fold(on));
                    drawLead();
                  },
                  { class: 'low' },
                ),
            },
          ]
        : []),
    ]);
    lead.hidden = !lead.childElementCount;
  }

  const askOrder = (words) =>
    button(
      words,
      (e) =>
        busy(e.currentTarget, async () => {
          view.fail('');
          try {
            await api(`${place}/order`, { to: changer(run), run: run ?? undefined });
            steps.wanted = true;
            hooks.refresh();
            await readChanged(roomId, run);
          } catch (problem) {
            view.fail(problem.message);
          }
        }),
      { class: 'low ask-order' },
    );
  const turnTo = (on, words) =>
    button(
      words,
      () => {
        steps.on = on;
        steps.step = null;
        redraw('.turn-order');
      },
      { class: 'low turn-order' },
    );

  function tools() {
    const { order } = found;
    const read = order?.pending
      ? state('doing', `${label(order.seat)} puts it in order`)
      : order?.steps
        ? [turnTo(!steps.on, steps.on ? 'All files' : 'Read in order'), order.current ? '' : askOrder('Order it again')]
        : large(found.files)
          ? askOrder('Read in order')
          : '';
    const about = order?.pending
      ? ''
      : order?.steps
        ? order.current
          ? ''
          : 'This order is for an earlier state.'
        : order
          ? `${label(order.seat)} did not hand in an order.`
          : read
            ? `${label(changer(run))} sorts it into steps.`
            : '';
    return read ? h('div', { class: 'acts' }, read, about ? h('span', { class: 'quiet small' }, about) : '') : null;
  }

  function drawTop() {
    if (!found) return;
    const elsewhere = view.findings.filter((x) => !found.files.some((f) => f.name === x.path));
    const more = found.files.length ? tools() : null;
    const result = run ? '' : outcome(roomId, drawAll);
    keyed(top, [
      ...(result ? [{ key: 'outcome', sign: JSON.stringify(outcomeOf(roomId)), make: () => result }] : []),
      ...(wrong
        ? [
            {
              key: 'wrong',
              sign: wrong,
              make: () =>
                note(
                  h('span', { class: 'error', role: 'alert' }, wrong),
                  plainButton('Close', () => view.fail(''), { class: 'low' }),
                ),
            },
          ]
        : []),
      ...(more ? [{ key: 'tools', sign: `${more.textContent}${steps.on}`, make: () => more }] : []),
      ...(view.findings.some((f) => !isOpen(f))
        ? [
            {
              key: 'tally',
              sign: tally(view.findings),
              make: () => h('p', { class: 'quiet small' }, `${tally(view.findings)}.`),
            },
          ]
        : []),
      ...elsewhere.map((f) => ({
        key: `finding ${f.id}`,
        sign: f.state,
        make: () => findingCards([f], view, meant)[0],
      })),
    ]);
  }

  function drawFiles() {
    const all = found.files;
    stepped = steps.on && found.order?.steps && all.length ? stepView(found, steps, view, redraw) : null;
    if (stepped) {
      files = new Map();
      list.kept = null;
      list.replaceChildren(stepped.el);
      return;
    }
    const old = files;
    files = new Map(
      all.map((f, i) => {
        const was = old.get(f.name);
        was?.update(f);
        return [f.name, was ?? fileView(f, i, all.length, view)];
      }),
    );
    if (list.querySelector(':scope > .step-view')) list.replaceChildren();
    keyed(
      list,
      [...files.values()].map((f) => ({ key: f.key, sign: 'file', make: () => f.el })),
    );
    markYours(files, view.mine);
  }

  function drawSide() {
    side.hidden = !!stepped || (found?.files.length ?? 0) < 3;
    if (side.hidden) return;
    keyed(
      side,
      found.files.map((f) => ({
        key: f.name,
        sign: `${f.seen}${f.added}${f.removed}${view.mine(f.name)}${view.findings.filter((x) => x.path === f.name && isOpen(x)).length}`,
        make: () => {
          const open = view.findings.some((x) => x.path === f.name && isOpen(x));
          return h(
            'button',
            { type: 'button', class: `file-row${f.seen ? ' seen' : ''}`, onclick: () => go(f.name) },
            path(f.name),
            view.mine(f.name) ? h('span', { class: 'tag' }, 'You') : '',
            open
              ? h('span', { class: 'st failed' }, icon('warn', 's'), h('span', { class: 'sr' }, 'has open findings'))
              : f.seen
                ? h('span', { class: 'st done' }, icon('done', 's'), h('span', { class: 'sr' }, 'seen'))
                : '',
            plusMinus(f),
          );
        },
      })),
    );
  }
  function go(name) {
    const file = files.get(name);
    file.fold(false);
    toTop(file.el);
    file.el.querySelector('.name').focus({ preventScroll: true });
  }

  // What OpenTeam keeps no copy of: what was changed there is said first, since it stays when the rest is undone.
  const listed = (some) =>
    h(
      'ul',
      { class: 'left-files' },
      some.map(([name, why]) => h('li', {}, h('code', {}, name), h('span', { class: 'quiet' }, why))),
    );
  function apart() {
    const { apart: did = [], left = [], more: rest = 0 } = found;
    return [
      ...(did.length
        ? [
            {
              key: 'apart',
              sign: JSON.stringify([did, !!found.files.length]),
              make: () =>
                h(
                  'div',
                  { class: 'not-kept' },
                  h(
                    'p',
                    {},
                    `${count(did.length, found.files.length ? 'more file' : 'file')} ${did.length === 1 ? 'was' : 'were'} changed, made or deleted. OpenTeam keeps no copy of ${did.length === 1 ? 'it, so this' : 'them, so these'} cannot be undone here:`,
                  ),
                  listed(did),
                ),
            },
          ]
        : []),
      ...(left.length
        ? [
            {
              key: 'left',
              sign: JSON.stringify([left, rest]),
              make: () =>
                h(
                  'div',
                  { class: 'few' },
                  fold(
                    `left-${roomId}`,
                    `No copies are kept of ${count(left.length + rest, 'item')} here`,
                    h(
                      'p',
                      { class: 'quiet small' },
                      'A change to these would not come back with “Undo these changes”. What happens inside a folder of this list is not shown.',
                    ),
                    listed(left),
                    rest ? h('p', { class: 'quiet small' }, `And ${rest} more.`) : '',
                  ),
                ),
            },
          ]
        : []),
    ];
  }

  function drawEnd() {
    const all = found.files;
    const { room } = homeOf(roomId) ?? { room: {} };
    keyed(end, [
      ...(!found.git && !found.kept
        ? [
            {
              key: 'none',
              sign: `${found.why}${app.me?.needs_tools}`,
              make: () =>
                blank(
                  'diff',
                  'Changes are not shown here',
                  found.why
                    ? `OpenTeam keeps no copies of this folder: ${beside(found.why)}. So nothing can be compared or undone. What was made here is under Files.`
                    : 'This conversation has no folder of yours to work in. What was made here is under Files.',
                  found.why ? toolsActs() : '',
                ),
            },
          ]
        : !all.length
          ? [
              {
                key: 'none',
                sign: `${run}${found.copy}`,
                make: () =>
                  blank(
                    'diff',
                    'No changed files',
                    run
                      ? 'What this work changed has been taken back or changed again since.'
                      : found.copy
                        ? `What your team changes in its separate copy of ${room.project ?? 'the project'} shows up here.`
                        : !found.git
                          ? 'What your team changes in this folder shows up here, and can be undone.'
                          : 'What your team changes, and has not committed, shows up here.',
                  ),
              },
            ]
          : []),
      ...apart(),
      ...(found.cut
        ? [
            {
              key: 'cut',
              sign: '',
              make: () => h('p', { class: 'quiet small' }, 'More was changed than can be shown here.'),
            },
          ]
        : []),
      ...(!found.git && !run && found.runs?.length > 1
        ? [
            {
              key: 'one',
              sign: '',
              make: () =>
                h(
                  'p',
                  { class: 'quiet small' },
                  'To undo one piece of work, choose it at the top. To undo everything since an answer, use “Go back to here…” at that answer.',
                ),
            },
          ]
        : []),
      ...(all.length
        ? [
            {
              key: 'help',
              sign: String(!!stepped),
              make: () =>
                h(
                  'p',
                  { class: 'quiet small keys' },
                  `Press a line number to write a remark on it. Keys: j and k for the next ${stepped ? 'step' : 'file'} and the one before, v for seen.`,
                ),
            },
          ]
        : []),
    ]);
  }

  // The remarks that wait, with the member who gets them.
  function sending(waiting) {
    const many = waiting.length === 1 ? 'remark' : `${waiting.length} remarks`;
    const send = button(`Send ${many} to ${label(view.to())}`, () =>
      busy(send, async () => {
        view.fail('');
        try {
          await tell(message(waiting), view.to());
        } catch (problem) {
          view.fail(problem.message);
          return;
        }
        keepRemarks(
          roomId,
          remarksOf(roomId).filter((r) => !waiting.some((w) => w.id === r.id)),
        );
        view.remarks();
      }),
    );
    const names = [...new Set([view.to(), ...seats()])];
    return [
      names.length > 1
        ? h(
            'select',
            {
              'aria-label': 'Who gets the remarks',
              onchange: (e) => {
                to = e.target.value;
                send.textContent = `Send ${many} to ${label(to)}`;
              },
            },
            names.map((name) => h('option', { value: name, selected: name === view.to() }, label(name))),
          )
        : '',
      send,
    ];
  }

  function more(at) {
    const anchor = iconButton(
      'more',
      'More for these changes',
      () =>
        pick(anchor, 'More for these changes', [
          {
            title: 'Save on the branch',
            about: `As a commit on ${found.branch}. The project stays as it is.`,
            icon: 'branch',
            off: at,
            act: save,
          },
          ...(!app.me?.device && !(app.talk?.pulls ?? []).some((p) => p.kind === 'review')
            ? [
                {
                  title: pullOf() ? `Send new commits to #${pullOf().number}…` : 'Open a pull request…',
                  about: 'You see first what would be sent to GitHub.',
                  icon: 'branch',
                  act: () => openPull(roomId),
                },
              ]
            : []),
        ]),
      { 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
    );
    return anchor;
  }
  async function save() {
    view.fail('');
    try {
      const done = await api(`${place}/copy`, { do: 'save' });
      saved = ['Saved on ', named('branch', done.branch), done.commit ? ` as ${done.commit}.` : '.'];
    } catch (problem) {
      view.fail(problem.message);
    }
    drawFoot();
  }
  let saved = null;

  // The work that is taken back: the one that is shown, or the only one there was.
  const sole = () =>
    run && found.undo ? [roomId, run] : !run && !found.git && found.runs?.length === 1 ? found.runs[0] : null;
  const undo = () =>
    dialog(
      'Undo these changes?',
      form(
        async () => {
          const [room, one] = sole();
          await api(`/api/rooms/${encodeURIComponent(room)}/undo`, { run: one });
          close();
          hooks.refresh();
          await readChanged(roomId, run);
        },
        h(
          'p',
          {},
          `${count(found.files.length, 'file')} ${found.files.length === 1 ? 'goes' : 'go'} back to how ${found.files.length === 1 ? 'it was' : 'they were'} before this work. If one of them was changed again since then, nothing is undone and you are told.`,
        ),
        found.apart?.length
          ? h(
              'p',
              {},
              `${count(found.apart.length, 'other file')} ${found.apart.length === 1 ? 'stays' : 'stay'} as ${found.apart.length === 1 ? 'it is' : 'they are'}, because no copy was kept: ${found.apart
                .slice(0, 5)
                .map(([name]) => name)
                .join(', ')}${found.apart.length > 5 ? ` and ${found.apart.length - 5} more` : ''}.`,
            )
          : '',
        h(
          'div',
          { class: 'acts' },
          cancel(),
          h('button', { type: 'submit', class: 'b main bad' }, 'Undo these changes'),
        ),
      ),
    );

  function drawFoot() {
    if (!found) {
      foot.hidden = true;
      return;
    }
    const waiting = remarksOf(roomId);
    const open = view.findings.filter(isOpen).length;
    const at = rooms().some(active);
    const copy = found.git && found.copy && found.files.length > 0 && !run;
    const bring =
      copy && app.talk?.branch?.files && !app.me?.device
        ? { el: compareButton() }
        : copy
          ? bringButton(
              roomId,
              { files: found.files.length, open, unseen: found.files.filter((f) => !f.seen).length, base: found.base },
              drawAll,
            )
          : null;
    const said =
      saved ||
      [
        open ? `${count(open, 'finding')} ${open === 1 ? 'is' : 'are'} open.` : '',
        bring && at && !app.talk?.branch ? 'It can be brought in when your team has stopped.' : '',
      ]
        .filter(Boolean)
        .join(' ');
    // Remarks on files that this view does not show are sent too, so say where they are.
    const lost = waiting.filter((r) => !found.files.some((f) => f.name === r.path));
    const sign = JSON.stringify([
      waiting.map((r) => r.id),
      view.to(),
      seats(),
      saved ? saved[1].textContent + saved[2] : said,
      copy,
      sole(),
      bring?.el.textContent,
      at,
      pullOf()?.number,
      open,
      found.files.map((f) => f.seen),
    ]);
    foot.hidden = !waiting.length && !copy && !(sole() && found.files.length);
    if (foot.dataset.sign === sign) return;
    foot.dataset.sign = sign;
    keyed(foot, [
      ...lost.map((r) => ({
        key: r.id,
        sign: '',
        make: () =>
          h(
            'p',
            { class: 'quiet small also' },
            `Also ${r.path}, ${spoken(r)}: ${r.words} `,
            linkButton('Remove', () => {
              dropRemark(roomId, r.id);
              view.remarks();
            }),
          ),
      })),
      {
        key: 'said',
        sign: String(saved ? saved[1].textContent + saved[2] : said),
        make: () => h('p', { class: 'small quiet said-of', id: 'bring-why', role: 'status' }, said),
      },
      {
        key: 'acts',
        sign,
        make: () =>
          h(
            'div',
            { class: 'acts' },
            waiting.length ? sending(waiting) : '',
            sole() && found.files.length ? button('Undo these changes…', undo, { disabled: at }) : '',
            copy ? more(at) : '',
            bring?.el ?? '',
          ),
      },
    ]);
  }

  function drawAll() {
    if (!found) return;
    drawFiles();
    drawLead();
    drawTop();
    drawSide();
    drawEnd();
    drawFoot();
  }

  let drawn = null;
  let last = '';
  return () => {
    lookAgain(roomId, run);
    lookAtTodo();
    checks.update();
    const now = changed(roomId, run);
    if (!now.found) {
      foot.hidden = true;
      drawLead();
      const sign = now.error ? now.error.message : 'loading';
      keyed(end, [
        {
          key: 'state',
          sign,
          make: () =>
            now.error
              ? failed(now.error, () => {
                  now.error = null;
                  readChanged(roomId, run);
                })
              : bones('Loading the changes', 6),
        },
      ]);
      return;
    }
    if (now.found !== drawn) {
      drawn = now.found;
      found = now.found;
      view.findings = found.findings ?? [];
      if (steps.wanted && found.order?.steps) Object.assign(steps, { on: true, step: null, wanted: false });
      drawAll();
      if (now.error) view.fail(now.error.message);
      return;
    }
    // Nothing new in the files: only what depends on who works.
    const sign = JSON.stringify([rooms().map((r) => active(r)?.id), todo(), pullOf()?.number]);
    if (sign !== last) {
      last = sign;
      drawLead();
      drawTop();
      drawFoot();
    }
  };
}

export function changesPanel(roomId, run) {
  let update = null;
  hooks.showPanel({
    id: panelId('changes', roomId, ...(run ? [run] : [])),
    title: 'Changes',
    tab: 'changes',
    draw: (box) => {
      update = build(box, roomId, run);
      update();
    },
    update: () => update(),
  });
}
hooks.panels.changes = (room, run) => changesPanel(room, /^\d+$/.test(run) ? Number(run) : run || undefined);

// j and k go from file to file, v marks the one that has the focus, anywhere in the panel.
document.addEventListener('keydown', (e) => {
  const view = document.querySelector('#panel .changes');
  if (
    !view ||
    e.defaultPrevented ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    !['j', 'k', 'v'].includes(e.key) ||
    !$('panel').contains(document.activeElement) ||
    document.activeElement.matches('textarea, select, input:not([type=checkbox])')
  )
    return;
  e.preventDefault();
  if (view.querySelector('.step-view')) {
    // there they go from step to step
    if (e.key === 'v') view.querySelector('.step-head input')?.click();
    else view.querySelector(`[data-go="${e.key === 'j' ? 1 : -1}"]`).click();
    return;
  }
  const files = [...view.querySelectorAll('.file')];
  const at = files.findIndex((f) => f.contains(document.activeElement));
  if (e.key === 'v') {
    files[at]?.querySelector('input').click();
    files[at]?.querySelector('.name').focus();
    return;
  }
  const next = files[at < 0 ? 0 : Math.max(0, Math.min(files.length - 1, at + (e.key === 'j' ? 1 : -1)))];
  if (next) toTop(next);
  next?.querySelector('.name').focus({ preventScroll: true });
});
