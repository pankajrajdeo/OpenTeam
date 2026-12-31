// The tab "Set-up": the folder and its branch, who works here, what they may do, how their work is checked.
import { h, icon } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { button, copyButton, submit } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { face } from '../../parts/face.js';
import { keyed } from '../../parts/keyed.js';
import { state } from '../../parts/state.js';
import { clock, count, label, list } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';
import { api } from '../../app/server.js';
import { waitsHere } from './remembered.js';
import { hooks } from '../../app/hooks.js';
import { editChecks } from '../panel/checks.js';
import { sayBad, byHand } from '../said.js';
import { editFormat, sayFormat } from './formatting.js';
import { allowChanges, branches, endChanges, removeProject } from './projects.js';

export async function load(project) {
  const at = encodeURIComponent(project);
  const [{ crew }, git, memory, asked, format] = await Promise.all([
    api(`/api/todo?project=${at}`),
    branches(project, true),
    api(`/api/memory?project=${at}`),
    api('/api/github-in'),
    api(`/api/projects/${at}/format`).catch(() => null), // a daemon from before it
  ]);
  return {
    crew,
    git,
    inside: memory.inside,
    waiting: waitsHere(memory.proposals, project).length,
    fromGitHub: asked[project] ?? null,
    format,
  };
}

const everybody = () => [...new Set([...named().map((m) => m.name), ...ready()])];

function changeCrew(project, crew, again) {
  const lead = h(
    'select',
    { name: 'lead' },
    h('option', { value: '' }, 'As in the settings'),
    everybody().map((n) => h('option', { value: n }, label(n))),
  );
  lead.value = crew.lead ?? '';
  const people = h(
    'textarea',
    { name: 'people', rows: 3, dir: 'auto', placeholder: 'Mara, runs the shop…' },
    crew.people.map((p) => [p.name, p.about].filter(Boolean).join(', ')).join('\n'),
  );
  dialog(
    `Who works on ${project}`,
    form(
      async (data) => {
        await api(`/api/projects/${encodeURIComponent(project)}/crew`, {
          lead: data.get('lead') || null,
          members: data.getAll('member'),
          plan_first: crew.plan_first,
          people: data
            .get('people')
            .split('\n')
            .filter((l) => l.trim())
            .map((l) => {
              const [name, ...about] = l.split(',');
              return { name: name.trim(), about: about.join(',').trim() };
            }),
        });
        close();
        await again();
      },
      field('Team lead', lead, 'Answers when you name nobody, and shares larger work among the team.'),
      h(
        'fieldset',
        { class: 'f' },
        h('legend', { class: 'label' }, 'Members who can get a task'),
        everybody().map((n) =>
          h(
            'label',
            { class: 'pick' },
            h('input', { type: 'checkbox', name: 'member', value: n, checked: crew.members.includes(n) }),
            h('span', {}, label(n)),
          ),
        ),
        h('small', {}, 'Without a choice, everybody can.'),
      ),
      field(
        'People',
        people,
        'One in each line: the name, then what they do. The lead can give them a task, and you tick it off for them.',
      ),
      h('div', { class: 'acts' }, cancel(), submit('Save')),
    ),
  );
}

// One setting: its sign, its name, how it stands, and what changes it.
const line = (glyph, title, about, ...acts) =>
  h(
    'li',
    { class: 'r' },
    typeof glyph === 'string' ? icon(glyph) : glyph,
    h('div', { class: 'what' }, h('b', {}, title), h('small', {}, about)),
    h('div', { class: 'acts' }, acts),
  );

// Which organization the project belongs to: what is remembered for all of it, and its goal, reach every member here.
function belongs(p, here, after) {
  const pick = h(
    'select',
    {
      'aria-label': `Organization of ${p.name}`,
      disabled: !here,
      onchange: async (e) => {
        const el = e.currentTarget; // it keeps the focus while it is saved
        try {
          await api('/api/organizations/link', { project: p.name, organization: el.value || null });
        } catch (error) {
          el.value = p.organization ?? '';
          sayBad(error.message);
        }
        await after();
      },
    },
    h('option', { value: '' }, 'None'),
    app.me.organizations.map((o) => h('option', { value: o.name }, o.name)),
  );
  pick.value = p.organization ?? '';
  const goal = app.me.organizations.find((o) => o.name === p.organization)?.goal;
  return line(
    'goal',
    'Organization',
    p.organization
      ? goal
        ? h('span', { dir: 'auto' }, goal)
        : `Its goal is not written yet.`
      : 'It belongs to no organization.',
    pick,
  );
}

export function draw(box, { crew, git, inside, fromGitHub, format }, again, project) {
  const p = app.me.projects.find((x) => x.name === project);
  const here = !app.me.device; // a phone looks at these, the computer changes them
  const after = async () => {
    await hooks.reload();
    await again();
  };
  const asked = (app.me.check_proposals ?? []).filter((n) => n === project).length;
  const write = p.write && p.until;
  const group = (key, title, ...rows) => ({
    key,
    sign: '',
    make: () => {
      const ul = h('ul', { class: 'rows' });
      const el = h('section', {}, h('h2', {}, title), ul);
      el.rows = ul;
      return el;
    },
    rows,
  });
  const item = (key, sign, make) => ({ key, sign: JSON.stringify([sign, here]), make });
  const flip = (name, on, work) =>
    toggle(name, on, async (e) => {
      const el = e.currentTarget;
      el.disabled = true;
      try {
        await work(!on);
      } catch (error) {
        sayBad(error.message);
      }
      el.disabled = false;
      await after();
    });
  const groups = [
    group(
      'files',
      'Files',
      item('folder', p.folder, () =>
        line('folder', 'Folder', h('span', { class: 'mono', dir: 'ltr' }, p.folder), copyButton(p.folder)),
      ),
      ...(app.me.organizations?.length
        ? [
            item('organization', [p.organization, app.me.organizations.map((o) => o.name)], () =>
              belongs(p, here, after),
            ),
          ]
        : []),
      item('branch', git, () =>
        line(
          'branch',
          'Branch',
          git.git
            ? [
                git.current ?? 'On no branch',
                git.changed
                  ? `, ${count(git.changed, 'file is', 'files are')} changed and not committed`
                  : ', everything is committed',
              ]
            : 'This folder does not use git. Members work in it one after the other, and there are no separate copies.',
        ),
      ),
      ...(format
        ? [
            item('format', [format, here], () =>
              line(
                'compose',
                'When you save a file',
                sayFormat(format),
                here
                  ? button('Change', () => editFormat(project, after), {
                      class: 'low',
                      'aria-label': 'Change what happens when you save a file',
                    })
                  : '',
              ),
            ),
          ]
        : []),
      ...(git.git || p.checks?.length || asked
        ? [
            item('checks', [p.checks, asked], () =>
              line(
                'done',
                'Automatic tests',
                [
                  p.checks?.length ? list(p.checks) : 'None yet. Members run them before they hand in changes.',
                  asked
                    ? state('yours', asked === 1 ? 'A member proposes a check' : `Members propose ${asked} checks`)
                    : '',
                ],
                here
                  ? button('Change', () => editChecks(project, after), {
                      class: 'low',
                      'aria-label': 'Change automatic tests',
                    })
                  : '',
              ),
            ),
          ]
        : []),
    ),
    group(
      'crew',
      'Who works here',
      item('lead', crew.lead, () =>
        line(
          face('lead'),
          'Team lead',
          crew.lead ? label(crew.lead) : 'As in the settings',
          here
            ? button('Change', () => changeCrew(project, crew, again), {
                class: 'low',
                'aria-label': 'Change who works here',
              })
            : '',
        ),
      ),
      item('members', crew.members, () =>
        line(
          'agent',
          'Members',
          crew.members.length
            ? [
                h(
                  'span',
                  { class: 'faces' },
                  crew.members.map((n) => face(n, 'tiny')),
                ),
                h('span', {}, list(crew.members.map(label))),
              ]
            : 'Everybody in OpenTeam',
        ),
      ),
      ...crew.people.map((one) =>
        item(`person ${one.name}`, one.about, () => line(face(one.name, '', true), one.name, one.about ?? 'Person')),
      ),
      item('plan', crew, () =>
        line(
          'plan',
          'Show me the plan first',
          crew.plan_first
            ? 'Nobody begins before you said yes to it.'
            : 'The team begins by itself when the lead has split the work.',
          here
            ? flip('Show me the plan first', crew.plan_first, (on) =>
                api(`/api/projects/${encodeURIComponent(project)}/crew`, { ...crew, plan_first: on }),
              )
            : '',
        ),
      ),
    ),
    group(
      'may',
      'What members may do',
      item('write', [write, p.until], () =>
        line(
          write ? 'edit' : 'asks',
          write ? 'Work without asking' : 'Ask before changes',
          write
            ? `Until ${clock.format(p.until * 1000)}, in conversations where you choose it.`
            : 'You say yes or no in the conversation.',
          !here
            ? ''
            : write
              ? button(
                  'End it now',
                  async () => {
                    await endChanges(project).catch((error) => sayBad(error.message));
                    await again();
                  },
                  { class: 'low' },
                )
              : button('Work without asking…', () => allowChanges(project, again), { class: 'low' }),
        ),
      ),
    ),
  ];
  const rare = here
    ? [
        item('inside', inside, () =>
          line(
            'read',
            'Keep what is remembered in the folder too',
            'In .openteam/memory, for people who use the same repository. Put nothing private in it.',
            flip('Keep what is remembered in the folder too', inside, (on) =>
              api('/api/memory/inside', { project, on }),
            ),
          ),
        ),
      ]
    : [];
  if (here && git.git) {
    rare.push(
      item('github-in', fromGitHub, () =>
        line(
          brand('github'),
          'Take requests from issues and pull requests',
          [
            fromGitHub ? `On for ${fromGitHub.repo}. ` : '',
            'A comment that begins with /openteam, or the label openteam, from the owner, members and collaborators is kept here until you run it. Looked for every few minutes; an answer is sent only when you send it.',
            fromGitHub?.problem ? h('span', { class: 'error' }, ` ${fromGitHub.problem}`) : '',
          ],
          flip('Take requests from GitHub', !!fromGitHub, (on) => api('/api/github-in', { project, on })),
        ),
      ),
    );
  }
  if (rare.length)
    groups.push({
      key: 'rare',
      sign: '',
      make: () => {
        const ul = h('ul', { class: 'rows' });
        const el = h('details', { class: 'more', open: !!(inside || fromGitHub) }, h('summary', {}, 'Advanced'), ul);
        el.rows = ul;
        return el;
      },
      rows: rare,
    });
  keyed(box, [
    ...groups,
    ...(here
      ? [
          {
            key: 'end',
            sign: `${p.own}`,
            make: () =>
              h(
                'section',
                { class: 'project-end' },
                p.own
                  ? button(
                      'Remove from the list…',
                      () =>
                        removeProject(p, () => {
                          location.hash = 'new';
                        }),
                      { class: 'bad' },
                    )
                  : byHand(),
              ),
          },
        ]
      : []),
  ]);
  for (const g of groups) keyed(box.kept.get(g.key).el.rows, g.rows);
}
