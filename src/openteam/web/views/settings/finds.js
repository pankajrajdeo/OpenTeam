// What can be found by a word in the settings: each setting with other words for it. The search of the settings and the
// palette (views/find/) read the same list.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { app, named } from '../../app/state.js';
import { address } from './page.js';
import { colours, keySwitch } from './here.js';

// [title, what it is, page, other words, more of the address or a control]
const SETTINGS = [
  [
    'Members',
    'Who works here, with which program and model',
    'members',
    'agent people name role model effort team crew',
  ],
  [
    'New member',
    'Give a program a name, a model and something it is good at',
    'members',
    'add member agent create',
    { do: 'new' },
    true,
  ],
  [
    'Team lead',
    'Who answers when you name nobody',
    'members',
    'lead leader leads crew first orchestrator manager supervisor coordinator',
    { of: 'lead' },
  ],
  ['Groups', 'Members who work together the same way each time', 'groups', 'group team review relay opinion saved'],
  ['New group', 'Choose who works together and how', 'groups', 'add group team create', { do: 'new' }, true],
  [
    'Accounts',
    'Which login your team works with, and what is left of it',
    'usage',
    'login logout sign in account subscription api key bedrock aws vertex organization company claude codex gemini console plan',
  ],
  ['Usage limits', 'What is used of each account', 'usage', 'limit usage tokens cost quota week hours money spent'],
  ['Projects', 'The folders your team may work in', 'projects', 'folder directory repository path add project'],
  [
    'Checks of a project',
    'The commands that show whether a change is good',
    'projects',
    'test lint build setup command check',
  ],
  [
    'Work without asking',
    'Let members change files of a project for some hours',
    'projects',
    'allow permission write rights access grant yes',
  ],
  [
    'Services',
    'Other services the members can use',
    'tools',
    'mcp server connector linear jira github notion sentry database tool',
    {},
    true,
  ],
  ['Skills', 'Instructions for one kind of work', 'skills', 'skill instructions skill.md how', {}, true],
  ['Memory', 'What every member knows when it begins', 'memory', 'remember forget facts knowledge note'],
  ['Routines', 'Tasks that run by themselves', 'routines', 'schedule cron daily weekly goal automatic every day time'],
  ['Your phone', 'Use this page from your phone', 'phone', 'mobile iphone android tailscale pair qr remote', {}, true],
  ['Slack', 'Write to your team from Slack', 'chat', 'chat app connect channel bot', { of: 'slack' }, true],
  [
    'Microsoft Teams',
    'Write to your team from Microsoft Teams',
    'chat',
    'chat app connect channel bot office',
    { of: 'teams' },
    true,
  ],
  ['Telegram', 'Write to your team from Telegram', 'chat', 'chat app connect bot', { of: 'telegram' }, true],
  [
    'Say yes from a chat app',
    'Allow single steps from Slack, Microsoft Teams or Telegram',
    'chat',
    'decide approve allow permission',
    {},
    true,
  ],
  [
    'Channel agents',
    'Answer questions of other people in a channel',
    'channel-agents',
    'support questions helper answer bot faq',
    {},
    true,
  ],
  [
    'Colours',
    'Light, dark, or like the system',
    'page',
    'theme dark light night appearance mode color',
    () => colours(),
  ],
  ['Notices', 'Say when something waits for you', 'notices', 'notification alert push sound night quiet bell'],
  ['Keys of one letter', 'Such as ? for the list of keys', 'page', 'keyboard shortcut key hotkey', () => keySwitch()],
  [
    'Agents',
    'The programs your team works with',
    'programs',
    'claude codex antigravity copilot opencode gemini cursor goose pi deep agents langchain langgraph langsmith qwen kimi grok droid cline mistral vibe acp a2a coding agent version switch off program install add harness provider',
    {},
    true,
  ],
  [
    'An agent of your own',
    'By a command or an address',
    'programs',
    'custom url address command langsmith langgraph a2a acp server',
    { do: 'own' },
    true,
  ],
];

function all() {
  const away = !!app.me?.device;
  const own = (title, about, page, words, more) => ({
    title,
    about,
    page,
    words,
    href: address(page, more),
    own: true,
  });
  return [
    ...SETTINGS.filter(([, , , , , here]) => !(here && away)).map(([title, about, page, words, more]) => ({
      title,
      about,
      page,
      words,
      href: address(page, typeof more === 'function' ? {} : more),
      control: typeof more === 'function' ? more : null,
    })),
    ...(away
      ? []
      : [
          ...named().map((m) =>
            own(label(m.name), 'Member', 'members', `member ${m.name} ${m.role ?? ''}`, { of: m.name }),
          ),
          ...(app.me?.teams ?? []).map((t) =>
            own(label(t.name), 'Group', 'groups', `group team ${t.name} ${t.about ?? ''}`, { of: t.name }),
          ),
          ...(app.me?.tools ?? []).map((t) =>
            own(t.name, 'Tool server', 'tools', `tool ${t.about ?? ''}`, { of: t.name }),
          ),
        ]),
  ];
}

// How well a text fits what was typed: every word must be in it somewhere. Lower is better, null does not fit.
export function fits(typed, title, words = '') {
  const plain = (x) => x.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
  const [name, rest] = [plain(title), ` ${plain(words)}`];
  let worst = 0;
  for (const word of plain(typed).split(/\s+/).filter(Boolean)) {
    const rank = name.startsWith(word)
      ? 0
      : name.includes(` ${word}`)
        ? 1
        : rest.includes(` ${word}`)
          ? 2
          : word.length > 2 && name.includes(word)
            ? 3
            : null;
    if (rank === null) return null;
    worst = Math.max(worst, rank);
  }
  return worst;
}

export const found = (typed) =>
  all()
    .map((f) => [fits(typed, f.title, `${f.words} ${f.about}`), f])
    .filter(([rank]) => rank !== null)
    .sort((a, b) => a[0] - b[0])
    .map(([, f]) => f);

// One hit: the setting itself where it is one choice, else the way to it.
export function stands(f, leave) {
  if (f.control)
    return h(
      'li',
      {},
      h(
        'div',
        { class: 'r bare' },
        h('span', { class: 'what' }, h('b', {}, f.title), h('small', {}, f.about)),
        f.control(),
      ),
    );
  return h(
    'li',
    {},
    h(
      'a',
      { class: 'r bare', href: f.href, onclick: leave },
      h('span', { class: 'what' }, h('b', { dir: 'auto' }, f.title), h('small', {}, f.about)),
      h('span', { class: 'quiet', 'aria-hidden': 'true' }, 'Open'),
    ),
  );
}
