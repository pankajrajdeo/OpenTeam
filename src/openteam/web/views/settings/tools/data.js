// The tool servers as the page knows them, and services with a tool server of their own.
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { brand } from '../../../parts/brand.js';
import { address, redraw } from '../page.js';

// Every address is of a server that the maker runs itself (Playwright: a program that the maker publishes), and stood in the maker's
// own documents on 30 December 2026; the page it stood on is written beside it. `how` is how one signs in:
//   browser  in the browser, the service registers OpenTeam by itself
//   app      one has to register an app at the service first (`steps`)
//   key      a key made at the service
//   local    a program on this computer, no sign-in
// `at`: the page of the service where the app or the key is made; the form opens it.
// `scope`: what is asked for when one signs in with an app of one's own; else it is all that the service has.
// `also` holds further words that find it. Left out, because their documents let only clients they chose sign in: Figma, Canva, Vercel.
const own = (name, about, url, also, more) => ({ title: name, about, url, also, how: 'browser', ...more });
const BACK = 'Add the return address shown below under Redirect URLs.';
const GOOGLE_AT = 'https://console.cloud.google.com/auth/clients';
const GOOGLE = (api) => [
  'In the Google Cloud console, make or choose a project and set up the consent screen of Google Auth Platform. Add yourself as a test user if the audience is External.',
  `Enable ${api} and its MCP service for the project.`,
  'Under Google Auth Platform, Clients, create a client of the type Web application.',
  'Add the return address shown below under Authorized redirect URIs, then copy the client ID and the secret here.',
  'Under Data Access, add the scopes that stand below.',
];

// The groups in which the page shows them.
export const KINDS = [
  ['plan', 'Projects and tickets', ['atlassian', 'linear', 'asana', 'monday', 'clickup']],
  ['write', 'Messages, documents and files', ['slack', 'gmail', 'calendar', 'drive', 'notion', 'box', 'dropbox']],
  [
    'code',
    'Code and data',
    ['github', 'gitlab', 'sentry', 'supabase', 'neon', 'cloudflare', 'huggingface', 'playwright'],
  ],
  ['sell', 'Customers and payments', ['hubspot', 'intercom', 'close', 'attio', 'stripe', 'paypal']],
  ['count', 'Use of your product', ['posthog', 'mixpanel', 'amplitude']],
];

const google = (...names) => names.map((n) => `https://www.googleapis.com/auth/${n}`).join(' ');

export const SERVICES = [
  // https://support.atlassian.com/atlassian-rovo-mcp-server/docs/getting-started-with-the-atlassian-remote-mcp-server/
  own('Atlassian', 'Jira and Confluence', 'https://mcp.atlassian.com/v2/mcp', 'tickets issues wiki pages sprint'),
  // https://docs.github.com/en/copilot/how-tos/context/model-context-protocol/using-the-github-mcp-server
  own('GitHub', 'Issues and pull requests', 'https://api.githubcopilot.com/mcp/', 'code repositories reviews tickets', {
    how: 'key',
    gh: true,
    at: 'https://github.com/settings/personal-access-tokens/new',
    key: 'Make a personal access token on GitHub and paste it here.',
  }),
  // https://docs.gitlab.com/user/model_context_protocol/mcp_server/
  own(
    'GitLab',
    'Issues and merge requests',
    'https://gitlab.com/api/v4/mcp',
    'code repositories reviews tickets pipelines',
  ),
  // https://linear.app/docs/mcp
  own('Linear', 'Issues and projects', 'https://mcp.linear.app/mcp', 'tickets tasks sprint'),
  // https://developers.notion.com/docs/mcp
  own('Notion', 'Pages and databases', 'https://mcp.notion.com/mcp', 'wiki documents notes'),
  // https://developers.asana.com/docs/integrating-with-asanas-mcp-server
  own('Asana', 'Tasks and projects', 'https://mcp.asana.com/v2/mcp', 'tickets to-do planning', {
    how: 'app',
    at: 'https://app.asana.com/0/my-apps',
    steps: [
      'Under My apps, choose Create new app, and choose MCP app as its type.',
      `In the app, under OAuth: ${BACK}`,
      'Under Manage distribution, choose the workspaces that may use it.',
      'Copy the client ID and the secret here.',
    ],
  }),
  // https://developer.monday.com/api-reference/docs/mondaycom-mcp
  own('monday.com', 'Boards and items', 'https://mcp.monday.com/mcp', 'tasks planning tickets', { name: 'monday' }),
  // https://developer.clickup.com/docs/connect-an-ai-assistant-to-clickups-mcp-server
  own('ClickUp', 'Tasks and documents', 'https://mcp.clickup.com/mcp', 'tickets to-do planning'),
  // https://docs.slack.dev/ai/slack-mcp-server/ and https://docs.slack.dev/authentication/using-pkce
  own('Slack', 'Messages and channels', 'https://mcp.slack.com/mcp', 'chat search', {
    how: 'app',
    at: 'https://api.slack.com/apps',
    scope:
      'search:read.public search:read.private search:read.mpim search:read.im search:read.files search:read.users channels:history groups:history mpim:history im:history channels:read groups:read users:read chat:write',
    steps: [
      'Create an app for your own workspace. It may stay unlisted only as an internal app.',
      'Turn on MCP and PKCE for the app. Under OAuth & Permissions, add the user token scopes that stand below. Leave out what members should not do, here and there.',
      `There as well: ${BACK}`,
      'Copy the client ID and the secret from Basic Information here.',
    ],
  }),
  // https://developers.google.com/workspace/guides/configure-mcp-servers
  own('Gmail', 'Mail of your Google account', 'https://gmailmcp.googleapis.com/mcp/v1', 'google email inbox', {
    how: 'app',
    at: GOOGLE_AT,
    scope: google('gmail.readonly', 'gmail.compose', 'gmail.modify'),
    steps: GOOGLE('the Gmail API'),
  }),
  own(
    'Google Calendar',
    'Events and free times',
    'https://calendarmcp.googleapis.com/mcp/v1',
    'meetings schedule appointments',
    {
      name: 'calendar',
      how: 'app',
      at: GOOGLE_AT,
      scope: google(
        'calendar.calendarlist.readonly',
        'calendar.events.freebusy',
        'calendar.events.readonly',
        'calendar.events',
      ),
      steps: GOOGLE('the Google Calendar API'),
    },
  ),
  own(
    'Google Drive',
    'Files of your Google account',
    'https://drivemcp.googleapis.com/mcp/v1',
    'documents sheets slides',
    {
      name: 'drive',
      how: 'app',
      at: GOOGLE_AT,
      scope: google('drive.readonly', 'drive.file'),
      steps: GOOGLE('the Google Drive API'),
    },
  ),
  // https://developers.hubspot.com/docs/apps/developer-platform/build-apps/create-a-custom-mcp-connector
  own('HubSpot', 'Contacts, companies and deals', 'https://mcp.hubspot.com', 'crm sales customers', {
    how: 'app',
    at: 'https://app.hubspot.com/',
    steps: [
      'In HubSpot, go to Development, MCP Connectors, and choose Create MCP connector.',
      BACK,
      'Copy the client ID and the secret from the connector here.',
    ],
  }),
  // https://developer.box.com/guides/box-mcp/setup
  own('Box', 'Files and folders', 'https://mcp.box.com', 'documents storage', {
    how: 'app',
    at: 'https://app.box.com/master',
    steps: [
      'In the Box Admin Console (an administrator is needed), open Integrations, search for Box MCP server and choose Configure.',
      'Under Additional Configuration, add integration credentials.',
      `There: ${BACK}`,
      'Copy the client ID and the secret here.',
    ],
  }),
  // https://help.dropbox.com/integrations/connect-dropbox-mcp-server
  own('Dropbox', 'Files and folders', 'https://mcp.dropbox.com/mcp', 'documents storage', {
    how: 'app',
    at: 'https://www.dropbox.com/developers/apps',
    steps: [
      'In the Dropbox App Console, create an app with scoped access.',
      'Under Permissions, turn on the scopes for reading and writing files and sharing.',
      BACK,
      'Copy the app key and the app secret here.',
    ],
  }),
  // https://docs.stripe.com/mcp
  own('Stripe', 'Payments, customers and invoices', 'https://mcp.stripe.com', 'billing money subscriptions'),
  // https://developer.paypal.com/ai-tools/mcp-server
  own('PayPal', 'Payments and invoices', 'https://mcp.paypal.com/mcp', 'billing money orders'),
  // https://developers.intercom.com/docs/guides/mcp
  own('Intercom', 'Conversations with customers', 'https://mcp.intercom.com/mcp', 'support helpdesk tickets'),
  // https://developer.close.com/mcp
  own('Close', 'Sales leads and deals', 'https://mcp.close.com/mcp', 'crm customers'),
  // https://docs.attio.com/mcp/overview
  own('Attio', 'Records of your CRM', 'https://mcp.attio.com/mcp', 'sales customers deals'),
  // https://docs.sentry.io/ai/mcp/
  own('Sentry', 'Errors of your apps', 'https://mcp.sentry.dev/mcp', 'crashes monitoring bugs'),
  // https://posthog.com/docs/model-context-protocol
  own('PostHog', 'Product analytics and flags', 'https://mcp.posthog.com/mcp', 'events metrics errors'),
  // https://docs.mixpanel.com/docs/mcp
  own('Mixpanel', 'Product analytics', 'https://mcp.mixpanel.com/mcp', 'events metrics funnels'),
  // https://amplitude.com/docs/amplitude-ai/amplitude-mcp
  own('Amplitude', 'Product analytics', 'https://mcp.amplitude.com/mcp', 'events metrics charts'),
  // https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare/
  own('Cloudflare', 'Workers, storage and domains', 'https://mcp.cloudflare.com/mcp', 'hosting dns deploy'),
  // https://supabase.com/docs/guides/ai-tools/mcp
  own('Supabase', 'Databases', 'https://mcp.supabase.com/mcp', 'sql postgres'),
  // https://neon.com/docs/ai/neon-mcp-server
  own('Neon', 'Postgres databases', 'https://mcp.neon.tech/mcp', 'sql'),
  // https://huggingface.co/docs/hub/hf-mcp-server
  own('Hugging Face', 'Models, data sets and papers', 'https://huggingface.co/mcp', 'research machine learning', {
    name: 'huggingface',
  }),
  // https://playwright.dev/docs/getting-started-mcp
  own('Playwright', 'A browser that members can steer', undefined, 'web test screenshot', {
    how: 'local',
    command: 'npx -y @playwright/mcp@latest',
  }),
]
  .map((s) => ({ name: s.title.toLowerCase(), ...s }))
  .map((s) => ({ ...s, kind: KINDS.find(([, , names]) => names.includes(s.name))[0] }));

// Every word typed has to be found somewhere: in the name, in what it is, or in the further words.
export const matching = (words) => {
  const asked = words.toLowerCase().split(/\s+/).filter(Boolean);
  return SERVICES.filter((s) => {
    const all = `${s.title} ${s.about} ${s.also}`.toLowerCase();
    return asked.every((w) => all.includes(w));
  });
};
// The service that a member means when it asks for a tool by name.
export const serviceFor = (name) =>
  SERVICES.find((s) => [s.name, s.title.toLowerCase()].includes(name.toLowerCase())) ?? matching(name)[0];

// The mark of the service behind a tool server, known by its address or its name.
const serviceOf = (tool) =>
  SERVICES.find((s) => s.url && s.url === tool.url) ?? SERVICES.find((s) => s.name === tool.name);
export const markOf = (tool) => brand(serviceOf(tool)?.name);
export const nameOf = (tool) => tool.title ?? serviceOf(tool)?.title ?? tool.name;

export const tools = { all: null, error: null };
export const known = (name) => tools.all?.find((t) => t.name === name);
export const show = (name) => {
  location.hash = address('tools', name ? { of: name } : {});
};

export async function load() {
  try {
    Object.assign(tools, { all: await api('/api/tools'), error: null });
  } catch (error) {
    tools.error = error;
  }
  redraw();
}

// One of them has changed: the settings of the crew must know it as well.
export async function changed() {
  await Promise.all([load(), hooks.reload()]);
}

// Ask one of them once more what it can do. If it does not answer, the list says why.
export async function attempt(name) {
  await api(`/api/tools/${name}/try`, {}).catch(() => {});
  await changed();
  return known(name);
}
