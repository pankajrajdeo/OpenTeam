// The pages by name. Three of them are places of their own in the list at the left (Team, Routines, Tools), with a tab for each of
// their pages; the others are the settings, in four groups. A page is read when it is opened. An address that worked once goes on
// working: a page may move, its id stays.
export const PLACES = {
  team: { title: 'Team', tabs: ['members', 'programs', 'groups', 'memory'] },
  routines: { title: 'Routines', tabs: ['routines'] },
  tools: { title: 'Tools', tabs: ['tools', 'skills'], here: true },
};
export const GROUPS = [
  { id: 'page', title: 'General', away: 'This phone' }, // first: the one most often looked for
  { id: 'usage', title: 'Accounts' },
  { id: 'projects', title: 'Projects' },
  { id: 'organizations', title: 'Organizations' },
  { id: 'chat', title: 'Phone and chat apps', here: true },
];

export const PAGES = {
  members: { title: 'Members', group: 'team', load: () => import('./members.js') },
  programs: { title: 'Agents', group: 'team', load: () => import('./programs/programs.js') },
  groups: { title: 'Groups', group: 'team', load: () => import('./groups.js') },
  memory: { title: 'Memory', group: 'team', load: () => import('./memory.js') },
  routines: { title: 'Routines', group: 'routines', load: () => import('./routines.js') },
  tools: { title: 'Services', group: 'tools', load: () => import('./tools/tools.js') },
  skills: { title: 'Skills', group: 'tools', load: () => import('./skills/skills.js') },
  usage: { title: 'Accounts', group: 'usage', load: () => import('./accounts.js') },
  projects: { title: 'Projects', group: 'projects', load: () => import('./projects.js') },
  organizations: { title: 'Organizations', group: 'organizations', load: () => import('./organizations.js') },
  chat: { title: 'Phone and chat apps', group: 'chat', load: () => import('./chats.js') },
  phone: { title: 'Your phone', group: 'chat', load: () => import('./phone.js') },
  'channel-agents': { title: 'Channel agents', group: 'chat', load: () => import('./channel-agents/agents.js') },
  page: { title: 'General', group: 'page', load: () => import('./browser.js') },
  notices: { title: 'Notices', group: 'page', load: () => import('./browser.js') },
};
