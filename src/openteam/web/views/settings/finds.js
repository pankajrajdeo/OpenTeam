// What can be found by a word in the settings: each setting with other words for it. The search of the settings and the
// palette (views/find/) read the same list.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { app, named } from '../../app/state.js';
import { address } from './page.js';
import { colours, font, keySwitch, sendWith, textSize, textWidth } from './here.js';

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
  [
    'Saved keys',
    'Where keys and chat tokens are kept on this computer',
    'usage',
    'key keys token tokens password secret keychain keyring vault 1password aws stored saved reference',
    {},
    true,
  ],
  ['Projects', 'The folders your team may work in', 'projects', 'folder directory repository path add project'],
  [
    'Organizations',
    'Projects that work toward one goal, with what the team remembers for all of them',
    'organizations',
    'organization organisation company client workspace goal group of projects move delete remembered all',
  ],
  [
    'New organization',
    'Name it, give it a goal and choose its projects',
    'organizations',
    'add organization organisation create company goal',
    { do: 'new' },
    true,
  ],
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
  [
    'Memory',
    'What every member knows when it begins',
    'memory',
    'remember remembered forget facts knowledge note notes instructions rules preferences custom guidance organization all projects group place',
  ],
  ['Skills', 'Instructions for one kind of work', 'skills', 'skill instructions skill.md how', {}, true],
  ['Routines', 'Tasks that run by themselves', 'routines', 'schedule cron daily weekly goal automatic every day time'],
  [
    'Your phone',
    'Use this page from your phone',
    'phone',
    'mobile iphone android tailscale pair qr remote control',
    {},
    true,
  ],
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
    'theme dark light night appearance mode color contrast look',
    () => colours(),
  ],
  ['Text size', 'Small, usual or large', 'page', 'font bigger smaller larger zoom letters reading', () => textSize()],
  ['Width of text', 'Usual or wide', 'page', 'wider full column line reading screen', () => textWidth()],
  [
    'Font',
    'The usual one, or one that is easier to read',
    'page',
    'typeface letters dyslexia dyslexic legible accessibility atkinson reading',
    () => font(),
  ],
  [
    'Send with',
    'Which key sends a message',
    'page',
    'enter return command ctrl shortcut shortcuts key keys keyboard newline line',
    () => sendWith(),
    true,
  ],
  [
    'Dictation',
    'The language you speak, and its speech model',
    'page',
    'voice speech talk speak microphone mic dictate asr whisper tinyasr transcribe language model download remove delete',
    { of: 'dictation' },
    true,
  ],
  [
    'Notices',
    'Say when something waits for you',
    'notices',
    'notification notifications alert alerts push sound sounds volume night quiet bell test',
  ],
  [
    'Keys of one letter',
    'Such as ? for the list of keys',
    'page',
    'keyboard shortcut shortcuts key keys hotkey hotkeys all list',
    () => keySwitch(),
  ],
  ['General', 'Colours, text, keys, notices and this computer', 'page', 'preferences options settings'],
  [
    'Check everything',
    'Find what is wrong and how to fix it',
    'page',
    'doctor diagnostics health broken problem error help logs troubleshoot support',
    { of: 'computer' },
    true,
  ],
  [
    'Updates',
    'Look for a newer OpenTeam',
    'page',
    'update upgrade version new newer release install',
    { of: 'computer' },
    true,
  ],
  [
    'Privacy',
    'What leaves this computer',
    'page',
    'private data telemetry tracking analytics collect send security training',
    { of: 'computer' },
    true,
  ],
  [
    'Where everything is kept',
    'The folder with your conversations and settings',
    'page',
    'data storage folder directory files backup location disk finder path home',
    { of: 'computer' },
    true,
  ],
  [
    'Backups',
    'A backup a day, one now, or put one back',
    'page',
    'backup restore copy save recover recovery lost undo history database export import archive',
    { of: 'computer' },
    true,
  ],
  [
    'Space that OpenTeam uses',
    'Take old output out of OpenTeam’s data and make it smaller',
    'page',
    'disk space storage size clean cleanup free up reclaim shrink vacuum compact full',
    { of: 'computer' },
    true,
  ],
  [
    'Stay awake',
    'The computer does not sleep while somebody works',
    'page',
    'sleep keep awake lid power caffeinate',
    { of: 'computer' },
    true,
  ],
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

// What people look for that is no setting here: one sentence that says how it is done.
const ANSWERS = [
  [
    'Language',
    'OpenTeam is in English only. The language you speak for dictation is chosen under Dictation.',
    'languages translate translation locale german french spanish hindi chinese',
  ],
  [
    'Delete, archive or export',
    'Open a conversation and press the button with three dots at its top.',
    'delete remove erase archive export download history clear conversation chats data',
  ],
  [
    'Earlier sessions',
    'Go on with a session of Claude Code, Codex or Antigravity that you began in a terminal',
    'earlier session sessions terminal resume continue history import began claude code codex antigravity',
    false,
    '#earlier',
  ],
  [
    'Start with the computer',
    'In OpenTeam for the Mac, choose “Open at login” from the menu at the top of the screen.',
    'open at login startup start automatically menu bar boot launch',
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
    ...ANSWERS.filter(([, , , here]) => !(here && away)).map(([title, about, words, , href]) => ({
      title,
      about,
      page: 'page',
      words,
      href: href ?? address('page'),
      answer: !href,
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
          ...(app.me?.organizations ?? []).map((o) =>
            own(o.name, 'Organization', 'organizations', `organization ${o.goal ?? ''}`, { of: o.name }),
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
    .map((f) => [fits(typed, f.title, f.answer ? f.words : `${f.words} ${f.about}`), f])
    .filter(([rank]) => rank !== null)
    .sort((a, b) => a[0] - b[0])
    .map(([, f]) => f);

// One hit: the setting itself where it is one choice, else the way to it.
export function stands(f, leave) {
  if (f.answer)
    return h(
      'li',
      {},
      h('div', { class: 'r bare' }, h('span', { class: 'what' }, h('b', {}, f.title), h('small', {}, f.about))),
    );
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
