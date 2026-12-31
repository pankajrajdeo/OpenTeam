# Front-end standard

Binding for everyone who changes the page, people and agents alike. It joins the rules of 30 public design, accessibility, movement and code skills (listed at the end) and settles where they disagree. A change to the page is finished when the checks in section 10 were made in a browser and their result is written down.

The page is plain HTML, CSS and JavaScript modules, without a framework, a build step or a package. That stays.

## 1. What the page is for

People and agents work together on a project. The page shows who works on what, what waits for a person, and what came out of it. Every view answers three questions within a few seconds: where am I, what is going on, what is wanted from me.

- The work comes first. No welcome screen, no figures for show, no text about how OpenTeam is built.
- One view has one main action. It is the only filled button.
- At a point of decision at most four choices are in sight. More are grouped, with a sensible one chosen beforehand.
- The same thing has the same word, icon and place everywhere, also on the phone and in the chat apps.

## 2. Words

- **The team** is all members together and the lead who answers for them: "your team" where the page speaks to the person, "the team" elsewhere. The lead's answers are labelled "Team"; one writes to it as `@team` (`@crew` still works, and the server still calls it `crew`). The page never shows "crew".
- **A group** is a saved set of members who work together the same way each time.
- **Microsoft Teams** is always written in full, never "Teams" alone. Its commands stay as they are.
- Members, conversation, project, task, separate copy, sub-agent, channel agent, person. Never: harness, seat, run, turn, daemon, grant, worktree, room id.
- Sentence case. Verb and object on buttons: "Delete project", "Allow once", "Bring into the project". Never "OK", "Yes", "Submit" or "Confirm" for something that has an effect.
- One verb per operation: Delete is for good, Remove takes out of a list, Archive can be undone, Cancel leaves without a change, Stop ends work.
- An error says what failed, why if known, and what to do. No codes, no exception text, no "Something went wrong". It stands beside what caused it.
- An empty place says what will appear here and offers one action. Never had anything, nothing found, and could not be loaded are three different texts.
- No exclamation marks, sales words, dashes as a habit, emoji or typed arrows. "…" is one character. Curly quotes. 1 file, 2 files: never "file(s)".
- Nothing is said that is not so: no success before the server answered, no feature that does not exist, no guessed progress.
- Say a thing once. A label, its hint and its placeholder never repeat each other.

## 3. Type

- Inter for everything, IBM Plex Mono for code, commands, paths and output only. (The two faces are the owner's choice; they come with the page, with their licences.)
- Sizes are tokens in rem: 12, 13, 14, 16, 20, 24 px. Messages and results 16 px; controls and lists 14; secondary 13; 12 only for text nobody has to act on. Nothing smaller. Fields are 16 px on touch screens.
- Line height 1.5 to 1.6 for text, 1.25 to 1.35 for headings. Lines of text at most 72 characters; tables, code and differences may be wider.
- Weights 400, 500 and 600. Weight never changes on hover or selection. No letter spacing on text, none on mono, no capitals for effect.
- Headings follow the order h1, h2, h3 and use `text-wrap: balance`; text uses `pretty`.
- Figures that change or stand in columns are tabular and right-aligned. Numbers, dates and sizes go through `Intl`; a number stays with its unit.
- Ligatures are off in code.

## 4. Colour and surface

- Every colour is a named token with a light and a dark value. No literal colour outside the token file.
- Nine tenths grey, and the grey has no tint. The one main action of a view is black, or white in the dark. Blue is work going on, the current choice, links and focus. Gold says one thing only: this waits for you (in a dialog, the soft gold box holds what to read before deciding). Green and red only for a state. Each of them always together with a word or a sign.
- A state colours a pale surface and its sign, never a whole block: solid blue or gold is for signs of at most 24 px.
- The colour of a member marks its avatar and nothing else, one of eight, each dark enough for white letters. The mark of OpenTeam is an O of two halves that hold each other: one warm (a person), one blue (an agent). As an app and in a tab it lies on dark blue (`icon.svg`), on the page it stands without a ground (`mark.svg`), and the lead carries it on their picture (`icons.svg#crew`, in flat colours). `icon-tiny.svg` is drawn for 16 pixels. The two colours belong to the mark alone. People are round, members are square with soft corners. A program (Claude, Codex, Antigravity) shows its official mark, never letters in a circle.
- **Official marks.** Every outside service, chat app and program stands beside its official mark, in its own colours and untouched: `brand(name)` in `parts/brand.js`, files in `assets/brands`, each with its source in `SOURCES.md` there. A new integration is finished only with its mark, and with a second file for the dark theme if the mark is black. The name always stands beside it. It is never redrawn, tinted or used as decoration.
- Text 4.5:1 (24 px and more 3:1), including placeholders and quiet text. Edges of empty fields and boxes to tick, icons with a meaning and the focus ring 3:1. A button with words, a choice with a value and the message box have a thin line only (`--rim`), because their content shows them. Both themes, each measured.
- Dark: ground not black, text not white, raised surfaces lighter. Changing the theme is not animated.
- Group with space first, then a line, then a box. No box inside a box, no coloured bar down a side, no gradient, glow or glass. A shadow only on what floats and on the message box, with a thin line at most.
- Radii are tokens: 4 for the smallest (marks, keys, bars), 6 for small things inside others, 9 for controls, 14 for surfaces, 20 for the message box and the card over it, full for people and counts. Inside a rounded box the inner radius is the outer one less the gap.
- Space comes from 4, 8, 12, 16, 24, 32, 48. Tight inside a group, wide between groups, more above a heading than below. Inside a control (a button, a chip, a row) 2, 6, 10 and 14 may stand between them.

## 5. Controls

- Native elements first: `button` for doing, `a` with a real address for going, `dialog`, `details`, `select`. No click handler on a `div`.
- Heights 32 and 36 px with a mouse, 44 on touch. Small ones get an invisible larger target. 8 px between targets.
- Every control has these states: at rest, hover, focus, pressed, busy, disabled, wrong. It looks usable at rest, not only on hover. Nothing is reachable by hover alone.
- Two or three exclusive choices of a word or two are all visible (segments). Four to seven, or fewer when each needs a sentence, are a radio list; more are a menu. An instant setting is a switch and acts at once; a form has one save button. It is clear which of the two it is.
- A busy button keeps its words and width, and a second click does nothing. A new question never appears under the pointer of the last click.
- Reversible: do it and offer "Undo". Not reversible: a dialog that names the object and the consequence, with the action on the button. No dialog opens a dialog.
- Icons come from `icons.svg`: one set, one stroke, one colour (the official marks of others are not icons, see 4). An icon alone has a name for screen readers and a tooltip. No icon as decoration, no sparkles for AI.
- A disabled control says why nearby. What a person can never do is not shown.
- Something that is useful elsewhere (command, address, id, code) has a copy button that says "Copied" in its own place.

## 6. Movement

- Movement explains a change or answers a press. Nothing moves on load, on refresh, by keyboard use or for things seen a hundred times a day.
- Only `transform` and `opacity`, by transition, from tokens: press 100 ms, small things 150, panels and dialogs 220; leaving is faster than coming. The list and the panel are large and take 300 to come and 220 to leave. What a key does is there at once. Ease-out for coming and going. No bounce, nothing from scale 0, no `transition: all`.
- Menus grow from their button; a panel leaves the way it came. Each movement can be turned round half way, and no state waits for the end of one.
- Endless movement only while something really loads or works, and not off screen. Placeholders only after 300 ms.
- With reduced movement, fades stay and travel goes.

## 7. Live work

- What an agent does is seen while it does it: named steps, sub-agents, what it waits for and why. Never a bare "Thinking…".
- "Stop" is always in reach while something runs, and stops it.
- An approval shows all that will happen: the command, the whole change, the receiver, the text as it will be sent. Long content folds, but is never cut without saying so. A command folds only where the server says so (`detail.fold`): a short, everyday one. The sentence on what it touches comes from the server too; the reason of the agent is quoted as its own. Silence, closing and Escape are never a yes. Afterwards the answer stays in the history.
- The strength of a question matches what is at stake. Reading is not asked about; sending, deleting and paying always.
- Done, stopped, failed and cut off are four different things and look different.
- New text follows only a reader who is at the bottom; others get "New below". A live update never takes focus, typed text, selection, scroll position or an open part away, and never rebuilds a region for one changed value.
- What is remembered, which folders, accounts and tools a member may use: each is shown in plain words and can be taken back alone.

## 8. Layout, phone and address

- In a conversation the person’s own message stands at the right on a soft surface, without face and name. Everyone else, people and members, stands at the left with both, as plain text. What can be done with a message is signs under it; under older ones and the person’s own they show on hover and focus, and always on touch.
- A section of the list folds, and the whole list can be hidden (⌘B or Ctrl+B) with a button at the head to bring it back. Both are remembered in the browser. A row has at most one sign: a ring for work going on, or a dot for something not read.
- List, work, and one panel on the right. The panel shows differences, files, documents and details; it never covers the message box, and on a phone it is a full view with a way back.
- Works from 320 px to 2560 px, upright and across, at 200 % zoom and with wider text spacing, without sideways scrolling of the page. Wide tables and code scroll in themselves.
- Long names wrap or are cut with the full text in reach; paths are cut in the middle; numbers and dates never. Flex children with text have `min-width: 0`; icons and avatars do not shrink.
- `100dvh`, `env(safe-area-inset-*)`, `overscroll-behavior: contain` in lists and panels, `interactive-widget=resizes-content`. Zooming is never blocked.
- Conversation, project, settings section, open panel and filter are in the address. Back, reload, a second tab and a link lead to the same place. What was typed is still there.
- Lists above 50 rows are loaded in parts or use `content-visibility`.

## 9. Access

- WCAG 2.2 A and AA. Everything works by keyboard, in the order it is seen, with a visible focus ring of 2 px that no bar covers. `:focus-visible`, never `outline: none` alone.
- A dialog takes focus, keeps it, closes on Escape and gives it back. After a change of view the focus is on its heading.
- Fields have a visible label, a name, the right type and `autocomplete`; errors are tied to them with `aria-describedby` and `aria-invalid`. Pasting is never blocked. Enter during text composition does not send. Single-key shortcuts can be turned off.
- One polite live region says what changed (an answer arrived, a question waits, saved). Errors do not vanish by themselves.
- Lists, tables and headings are real ones. The page title names the view. User text gets `dir="auto"`.

## 10. Code

- `web/` holds `app/` (start, state, address, server), `views/` (what fills a place on the page), `parts/` (things used by several views), `styles/` (tokens, base, parts, views), `voice/` and `assets/`. A part knows nothing of the server or of a view: it gets its data and calls back. A view is built from parts. There is one button, one field, one dialog, one menu, one row.
- No pile of true/false switches on a part: two modes are two builders that share pieces.
- One owner for each piece of state; what can be computed is not stored. Requests that do not need each other start together; an old answer never overwrites a newer one; a pending state is cleared in `finally`.
- Text from people, agents and files goes in as text. The strict content policy stays: no inline script or style, nothing from another address.
- Views that are rarely opened are loaded when needed. Listeners, timers and observers end with what they belong to. Stored browser values have a version and hold no secrets.
- No new part where an old one serves. Unused styles and modules are deleted in the same change.

**Before a change to the page is finished**

1. Seen in a browser at 1440, 1024, 390 and 320 px, light and dark, with a mouse, by keyboard, and with touch at 390.
2. Seen with nothing, with one, with many; with a 200-character name, a 60-character word, Arabic and Chinese text; while loading, after an error, offline.
3. No script error, no failed request, no sideways scrolling; `axe` reports nothing.
4. Contrast measured for every new pair of colours.
5. Clicked twice quickly, closed while opening, reloaded in the middle, opened in two tabs.
6. The words read aloud once: does a person who has never seen OpenTeam understand them?
7. Written down: what was looked at, what was not.

## Where the skills disagree

| Question | Settled |
|---|---|
| Capitals in headings and buttons | Sentence case |
| Confirm or undo | Undo where it can be undone; a named question for the rest, and always for what an agent sends out |
| Smallest target | 44 px on touch, 24 with a mouse at the very least |
| Press feedback | 100 ms, scale .98 |
| Text size | 16 px for reading, 14 for controls; other minimum sizes are lower |
| Inter | Kept: it is the owner's choice and tells I, l and 1 apart with `cv05` and `ss03` |
| Long lists | Load in parts; `content-visibility` inside one long conversation |
| Shimmer and pulse while an agent writes | No; a word and the running time |

## Sources

Impeccable, Baseline UI, Improve UI, Frontend Design Deslop, Taste, Frontend Design (Anthropic), Frontend guidance (OpenAI), UI UX Pro Max, UI Design, Product Design, Web Interface Guidelines (Vercel), Ten usability heuristics (Nielsen Norman), AX Audit, Typography Audit, Fixing Accessibility, WCAG 2.2, Emil Design Engineering, Improve Animations, UI Animation, Fixing Motion Performance, Apple Design, Mobile Native, Break UI, UI Verification, App Verification, Create Design MD, Component Canvas, React Best Practices and Composition Patterns (their ideas, without React), AI Elements. Read on 30 December 2026.
