// The pages by name. Three of them are places of their own in the list at the left (Team, Routines, Tools), with a tab for each of
// their pages; the others are the settings, in four groups. A page is read when it is opened. An address that worked once goes on
// working: a page may move, its id stays.
export const PLACES = {
  team: { title: 'Team', tabs: ['crew', 'programs', 'teams', 'memory'] },
  routines: { title: 'Routines', tabs: ['routines'] },
  tools: { title: 'Tools', tabs: ['tools', 'skills'], here: true },
};
export const GROUPS = [
  { id: 'usage', title: 'Accounts' },
  { id: 'projects', title: 'Projects' },
  { id: 'chat', title: 'Phone and chat apps', here: true },
  { id: 'page', title: 'This browser and computer', away: 'This phone' },
];

export const PAGES = {
  crew: { title: 'Members', group: 'team', load: () => import('./crew.js') },
  programs: { title: 'Agents', group: 'team', load: () => import('./programs/programs.js') },
  teams: { title: 'Groups', group: 'team', load: () => import('./teams.js') },
  memory: { title: 'Memory', group: 'team', load: () => import('./memory.js') },
  routines: { title: 'Routines', group: 'routines', load: () => import('./routines.js') },
  tools: { title: 'Services', group: 'tools', load: () => import('./tools/tools.js') },
  skills: { title: 'Skills', group: 'tools', load: () => import('./skills/skills.js') },
  usage: { title: 'Accounts', group: 'usage', load: () => import('./accounts.js') },
  projects: { title: 'Projects', group: 'projects', load: () => import('./projects.js') },
  chat: { title: 'Phone and chat apps', group: 'chat', load: () => import('./chats.js') },
  phone: { title: 'Your phone', group: 'chat', load: () => import('./phone.js') },
  agents: { title: 'Channel agents', group: 'chat', load: () => import('./agents/agents.js') },
  page: { title: 'This browser and computer', group: 'page', load: () => import('./browser.js') },
  notices: { title: 'Notices', group: 'page', load: () => import('./browser.js') },
};
