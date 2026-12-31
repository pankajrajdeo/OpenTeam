// The official mark of a service or a program, in its own colours. It stands beside the name and never instead of it, so it
// has no words of its own. The files are in assets/brands (where each comes from: SOURCES.md there); nothing is loaded from elsewhere.
import { asset, h, icon } from './element.js';

const DARK = new Set([
  'github',
  'codex',
  'copilot',
  'attio',
  'aws',
  'sentry',
  'anthropic',
  'opencode',
  'cursor',
  'qwen',
  'grok',
  'pi',
  'goose',
  'cline',
  'droid',
]); // black marks have a second file for the dark theme
const PNG = new Set(['monday', 'close', 'amplitude']);
const SVG = new Set([
  'claude',
  'codex',
  'antigravity',
  'copilot',
  'github',
  'slack',
  'teams',
  'telegram',
  'whatsapp',
  'aws',
  'atlassian',
  'gitlab',
  'linear',
  'notion',
  'asana',
  'clickup',
  'gmail',
  'calendar',
  'drive',
  'hubspot',
  'box',
  'dropbox',
  'stripe',
  'paypal',
  'intercom',
  'attio',
  'sentry',
  'posthog',
  'mixpanel',
  'cloudflare',
  'supabase',
  'neon',
  'huggingface',
  'playwright',
  'googlecloud',
  'anthropic',
  'opencode',
  'gemini-cli',
  'cursor',
  'deepagents',
  'qwen',
  'kimi',
  'grok',
  'vibe',
  'pi',
  'goose',
  'cline',
  'droid',
]);
const ALSO = {
  jira: 'atlassian',
  confluence: 'atlassian',
  'google calendar': 'calendar',
  'google drive': 'drive',
  'hugging face': 'huggingface',
  'monday.com': 'monday',
};
export const brandOf = (name) => ALSO[name?.toLowerCase()] ?? name?.toLowerCase();
export const hasBrand = (name) => SVG.has(name) || PNG.has(name);

const mark = (file, theme) =>
  h('img', {
    src: asset(`brands/${file}`),
    alt: '',
    class: theme,
    width: 24,
    height: 24,
    loading: 'lazy',
    decoding: 'async',
  });
// size: "" beside a row, "in" within a line of text. Something without a known mark gets the sign of a tool, or the one that is given.
export const brand = (name, size = '', other = 'tool') =>
  h(
    'span',
    { class: `official ${size}`.trim(), 'aria-hidden': 'true' },
    !hasBrand(name)
      ? icon(other)
      : PNG.has(name)
        ? mark(`${name}.png`)
        : DARK.has(name)
          ? [mark(`${name}.svg`, 'by-day'), mark(`${name}-dark.svg`, 'by-night')]
          : mark(`${name}.svg`),
  );
