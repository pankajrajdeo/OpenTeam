// The settings by name: four groups, the pages behind them, and what the search can find. A page is read when it is opened.
// An address that worked once goes on working: a page may move to another group, its id stays.
export const GROUPS = [
  { id: 'crew', title: 'Crew' },
  { id: 'routines', title: 'Routines' },
  { id: 'chat', title: 'Phone and chat apps', here: true },
  { id: 'page', title: 'This browser and computer', away: 'This phone' },
];

export const PAGES = {
  crew: { title: 'Crew', group: 'crew', load: () => import('./crew.js') },
  teams: { title: 'Teams', group: 'crew', load: () => import('./teams.js') },
  usage: { title: 'Accounts and usage', group: 'crew', load: () => import('./accounts.js') },
  projects: { title: 'Projects', group: 'crew', load: () => import('./projects.js') },
  tools: { title: 'Tools', group: 'crew', load: () => import('./tools/tools.js') },
  skills: { title: 'Skills', group: 'crew', load: () => import('./skills/skills.js') },
  memory: { title: 'Memory', group: 'crew', load: () => import('./memory.js') },
  routines: { title: 'Routines', group: 'routines', load: () => import('./routines.js') },
  chat: { title: 'Phone and chat apps', group: 'chat', load: () => import('./chats.js') },
  phone: { title: 'Your phone', group: 'chat', load: () => import('./phone.js') },
  agents: { title: 'Channel agents', group: 'chat', load: () => import('./agents/agents.js') },
  page: { title: 'This browser and computer', group: 'page', load: () => import('./browser.js') },
  notices: { title: 'Notices', group: 'page', load: () => import('./browser.js') },
};
