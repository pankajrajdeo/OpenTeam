// The tool servers as the page knows them, and services with a tool server of their own.
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { address } from '../inside.js';

// Each address stood in the maker's own documents on 30 December 2026. All but GitHub let you sign in in the browser.
export const SERVICES = [
  { title: 'Atlassian', name: 'atlassian', url: 'https://mcp.atlassian.com/v2/mcp', about: 'Jira and Confluence' },
  { title: 'Cloudflare', name: 'cloudflare', url: 'https://mcp.cloudflare.com/mcp', about: 'Workers, storage and domains' },
  { title: 'GitHub', name: 'github', url: 'https://api.githubcopilot.com/mcp/', about: 'Issues and pull requests',
    key: 'GitHub needs a personal access token. Make one in GitHub under Settings, Developer settings, and write it here after the word Bearer and a space.' },
  { title: 'Hugging Face', name: 'huggingface', url: 'https://huggingface.co/mcp', about: 'Models, data sets and papers' },
  { title: 'Linear', name: 'linear', url: 'https://mcp.linear.app/mcp', about: 'Issues and projects' },
  { title: 'Notion', name: 'notion', url: 'https://mcp.notion.com/mcp', about: 'Pages and databases' },
  { title: 'Sentry', name: 'sentry', url: 'https://mcp.sentry.dev/mcp', about: 'Errors of your apps' },
  { title: 'Supabase', name: 'supabase', url: 'https://mcp.supabase.com/mcp', about: 'Databases' },
];

export const tools = { all: null, error: null };
export const page = { again() {} };      // draws the section once more; tools.js fills it in
export const known = (name) => tools.all?.find((t) => t.name === name);
export const show = (name) => { location.hash = address('tools', name ? { of: name } : {}); };

export async function load() {
  try { Object.assign(tools, { all: await api('/api/tools'), error: null }); } catch (error) { tools.error = error; }
  page.again();
}

// One of them has changed: the settings of the crew must know it as well.
export async function changed() { await Promise.all([load(), hooks.reload()]); }

// Ask one of them once more what it can do. If it does not answer, the list says why.
export async function attempt(name) {
  await api(`/api/tools/${name}/try`, {}).catch(() => {});
  await changed();
  return known(name);
}
