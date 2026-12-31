# Front-end standard

Binding for everyone who changes the page, people and agents alike. A change is finished when the checks at the end were made in a browser and their result is written down. The page is plain HTML, CSS and JavaScript modules, without a framework, build step or package, and stays so.

## What the page is for

People and agents work together on a project. Every view answers within seconds: where am I, what is going on, what is wanted from me.

- The work comes first: no welcome screen, figures for show or text about how OpenTeam is built.
- One view has one main action, and it is the only filled button.
- At a decision at most four choices are in sight; more are grouped, with a sensible one preselected.
- A thing has the same word, icon and place everywhere, also on the phone and in chat apps.

## Words

- **The team** is all members and the lead who answers for them: "your team" to the person, "the team" elsewhere. The lead's answers are labelled "Team"; one writes to it as `@team` (`@crew` still works). The page never shows "crew".
- **A group** is a saved set of members who work together the same way each time.
- **Microsoft Teams** is always written in full.
- Say members, conversation, project, task, separate copy, sub-agent, channel agent, person. Never harness, seat, run, turn, daemon, grant, worktree, room id.
- Sentence case. Verb and object on buttons ("Delete project", "Allow once"). Never "OK", "Yes", "Submit" or "Confirm" for something with an effect.
- Delete is for good, Remove takes out of a list, Archive can be undone, Cancel leaves unchanged, Stop ends work.
- An error says what failed, why if known and what to do, beside what caused it. No codes, exception text or "Something went wrong".
- An empty place says what will appear and offers one action. Never had anything, nothing found and could not load are different texts.
- No exclamation marks, sales words, habitual dashes, emoji or typed arrows. "…" is one character, quotes are curly, "1 file, 2 files" (never "file(s)").
- Say nothing that is not so: no success before the server answered, no missing feature, no guessed progress. Say a thing once.

## Type

- Inter for everything; IBM Plex Mono only for code, commands, paths and output. Both ship with the page. So does Atkinson Hyperlegible, the easier font a person may choose; it is fetched only then.
- Sizes are tokens: 12, 13, 14, 16, 20, 24 px (rem). Messages and results 16, controls and lists 14, secondary 13, 12 only for text nobody must act on. Fields are 16 px on touch.
- A person's reading choices (Text size, Width of text, Font, `views/settings/here.js`) are set on the root by `app/theme.js` before the first paint, and `styles/tokens.css` alone says what they change. New text takes a size token, so that Small and Large work. The system's "Increase contrast" strengthens lines and quiet text there, without a setting.
- Line height 1.5 to 1.6 for text, 1.25 to 1.35 for headings. Lines at most 72 characters; tables, code and diffs may be wider.
- Weights 400, 500, 600; weight never changes on hover or selection. No letter spacing, no capitals for effect.
- Headings go h1, h2, h3, use `text-wrap: balance`; text uses `pretty`.
- Changing or columnar figures are tabular and right-aligned. Numbers, dates and sizes go through `Intl` and keep their unit. No ligatures in code.
- `cv05` and `ss03` are on, so I, l and 1 are told apart.

## Colour and surface

- Every colour is a named token with light and dark value (`styles/tokens.css`); no literal colour elsewhere.
- Grey without tint for most of the page. The one main action is black (white in dark). Blue is work going on, the current choice, links and focus. Gold means only "this waits for you" (also the soft gold box in a dialog, for what to read before deciding). Green and red only for states. Each comes with a word or sign.
- A state colours a pale surface and its sign, never a whole block; solid blue or gold only for signs up to 24 px.
- A member's colour marks its avatar only (eight, each dark enough for white letters). People are round, members square with soft corners. A program shows its official mark, never letters in a circle.
- The OpenTeam mark is an O of two halves holding each other, warm (person) and blue (agent); the two colours belong to the mark alone. Files: `icon.svg` (on dark blue, app and tab), `mark.svg` (on the page), `icons.svg#crew` (flat, the lead's picture), `icon-tiny.svg` (16 px).
- **Official marks.** Every outside service, chat app and program stands beside its mark in its own colours: `brand(name)` in `parts/brand.js`, files in `assets/brands` with sources in `SOURCES.md`. A new integration needs one, plus a dark-theme file if the mark is black. The name always stands beside it; never redraw, tint or decorate with it.
- Contrast 4.5:1 (24 px and up 3:1), placeholders and quiet text included. 3:1 for edges of empty fields and tick boxes, meaningful icons and the focus ring. A button with words, a choice with a value and the message box have only a thin line (`--rim`). Measure both themes.
- Dark: ground not black, text not white, raised surfaces lighter. Theme change is not animated.
- Group with space, then a line, then a box. No box in a box, side bar, gradient, glow or glass. Shadow only on what floats and the message box.
- Radii: 4 (marks, keys, bars), 6 (small things inside others), 9 (controls), 14 (surfaces), 20 (message box and card over it), full (people, counts). The inner radius is the outer minus the gap.
- Space: 4, 8, 12, 16, 24, 32, 48; inside a control also 2, 6, 10, 14. Tight inside a group, wide between, more above a heading than below.

## Controls

- Native elements first: `button` to do, `a` with a real address to go, `dialog`, `details`, `select`. No click handler on a `div`.
- Heights 32 and 36 px with a mouse, 44 on touch. Small ones get an invisible larger target. 8 px between targets.
- Every control has rest, hover, focus, pressed, busy, disabled and wrong states, looks usable at rest, and nothing is reachable by hover alone.
- Two or three short exclusive choices are segments; four to seven (or fewer needing a sentence each) a radio list; more a menu. An instant setting is a switch that acts at once; a form has one save button.
- A busy button keeps words and width and ignores a second click. A new question never appears under the pointer of the last click.
- Reversible: do it and offer "Undo". Not reversible: a dialog naming the object and consequence, the action on the button. No dialog opens a dialog.
- Icons come from `icons.svg` (one set, one stroke, one colour). An icon alone has a screen-reader name and a tooltip. No decorative icons, no sparkles for AI.
- A disabled control says why nearby. What a person can never do is not shown.
- Commands, addresses, ids and code have a copy button that says "Copied" in place.

## Movement

- Movement explains a change or answers a press. Nothing moves on load, refresh, keyboard use or for things seen a hundred times a day.
- Only `transform` and `opacity` with tokens: press 100 ms, small things 150, dialogs 220 (160 out). The list and panel take 300 to come and 220 to leave. Ease-out. No bounce, scale from 0 or `transition: all`. Press feedback is scale .98.
- Menus grow from their button, a panel leaves the way it came; every movement can be reversed half way, and no state waits for one to end.
- Endless movement only while something loads or works, and not off screen. Placeholders only after 300 ms.
- With reduced motion, fades stay and travel goes.
- No shimmer or pulse while an agent writes: a word and the running time, said with units ("2 min 11 s"), never like a time of day.
- Where it is certain what a command is for (`outcome.says`), the live line says so ("Runs the tests"), and the command stands in the step.
- A used-up limit is "limit used up until 11:35 AM" everywhere. At the upper right it stands only where work can be started: a conversation, Home and At work.

## Live work

- What an agent does is seen as it does it: named steps, sub-agents, what it waits for and why. Never a bare "Thinking…".
- "Stop" is always in reach while something runs.
- An approval shows all that will happen (command, whole change, receiver, text as sent). Long content folds but is never cut without saying so; a command folds only where the server says (`detail.fold`). The sentence on what it touches comes from the server; the agent's reason is quoted as its own. Silence, closing and Escape are never a yes. No single key allows or answers anything: A or a number goes to the button, Enter presses it. Whether it can be undone is said only as the server knows it (`detail.undo`). The answer stays in history.
- The strength of a question matches the stake: reading is not asked about; sending, deleting and paying always, and always what an agent sends out.
- Done, stopped, failed and cut off look different.
- New text follows only a reader at the bottom; others get "New below". A live update never takes focus, typed text, selection, scroll or an open part away, and never rebuilds a region for one value.
- What is remembered and which folders, accounts and tools a member may use are shown in plain words and can be taken back one by one.

## Layout, phone and address

- The person's message stands right on a soft surface, without face or name; everyone else left, with both, as plain text. Actions on a message are signs under it; on older and own messages they show on hover and focus, and always on touch.
- A list section folds; the whole list hides (⌘B or Ctrl+B) with a button to bring it back. Both are remembered. A row has at most one sign: a ring (working) or a dot (unread).
- A page does not repeat the word of the bar above it (its heading is for a screen reader only). Pages outside a conversation share one frame of 1016 px, so their left edge does not jump.
- List, work, one panel on the right. The panel (diffs, files, documents, details) never covers the message box; on a phone it is a full view with a way back. Its left edge can be dragged or moved with the arrows, the width is remembered, and the conversation keeps at least 480 px. One button that closes it is in view.
- The message box shows the team and at most three faces, then "+N" for all; who gets the message, works or waits always shows.
- How full a member's context is shows beside the model from 50 %, and in words from 80 %; only a figure that its program told.
- Works 320 to 2560 px, both orientations, at 200 % zoom and wider text spacing, without sideways page scroll; wide tables and code scroll in themselves.
- Long names wrap or are cut with the full text in reach; paths are cut in the middle, numbers and dates never. Flex children with text have `min-width: 0`; icons and avatars do not shrink.
- `100dvh`, `env(safe-area-inset-*)`, `overscroll-behavior: contain` in lists and panels, `interactive-widget=resizes-content`. Zoom is never blocked.
- Conversation, project, settings section, open panel and filter are in the address, so Back, reload, a second tab and links lead to the same place. Typed text stays.
- Lists over 50 rows load in parts or use `content-visibility` (a long conversation uses the latter).

## Access

- WCAG 2.2 A and AA. Everything works by keyboard in reading order, with a 2 px focus ring no bar covers. `:focus-visible`, never `outline: none` alone.
- A dialog takes, keeps and returns focus and closes on Escape. After a view change focus is on its heading.
- Fields have a visible label, a name, the right type and `autocomplete`; errors use `aria-describedby` and `aria-invalid`. Paste is never blocked, Enter during composition does not send, single-key shortcuts can be turned off.
- One polite live region says what changed. Errors do not vanish by themselves.
- Real lists, tables and headings; the page title names the view; user text gets `dir="auto"`.

## Code

- `web/` holds `app/`, `views/`, `parts/`, `styles/`, `voice/`, `assets/` ([AGENTS.md](../../AGENTS.md)). A part knows nothing of the server or a view: it gets data and calls back. A view is built from parts. There is one button, field, dialog, menu and row.
- No pile of boolean switches on a part: two modes are two builders sharing pieces. One owner per piece of state; computed values are not stored.
- Independent requests start together, an old answer never overwrites a newer one, a pending state clears in `finally`.
- Text from people, agents and files goes in as text. The strict content policy stays: no inline script or style, nothing from another address.
- Rarely opened views load when needed. Listeners, timers and observers end with their owner. Stored browser values have a version and hold no secrets.
- `views/conversation/quotes.js` owns the passages that go with a message: `quote({ where, text, path?, lines? })`, kept per conversation like the draft. `app/send-key.js` is the one place that says which key sends.
- `parts/selected.js` is the button at a selection: `selected(element, ask)`. `views/panel/editing.js` changes a file by hand and keeps unsaved text, `versions.js` shows earlier versions, `page-parts.js` puts the files beside a web page into its preview.
- `voice/voice.js` keeps sound until the engine has said its words for certain. After a broken connection or a stopped engine it starts a new one and lets it hear the rest again.
- `voice/setup.js` asks for the language and downloads its model, at the first dictation and from the settings.
- `voice/wave.js` draws what the microphone hears. It gets one level for every 80 ms of sound.
- The tab Files has three parts (`views/panel/files.js`): the conversation's files, `tree.js` (the project as a tree: roving focus, `aria-level` rows, one `keyed` list, a look for outside changes every 3.5 s that never takes focus away) and `grep.js` (search). `find/quick.js` is Cmd P, `outside.js` opens a file in an editor, `move.js` is "Move to…" (the way to move without dragging), `recent.js` remembers what was opened. A row's indent is set from script, because the content policy forbids a style attribute. What `tree.js` asks of the viewer goes through `hands`, so that it imports nothing of it.
- `composer/names.js` asks for the file names after `@`: it waits while the person types and drops old answers. Without the route, only members show.
- `views/conversation/steps-to-begin.js` is the list of a new person and `updated.js` the line after an update. Browser values: `openteam.began`, `openteam.version`.
- Settings > General is `views/settings/browser.js`; its rows about this computer are `computer.js`. A button there that needs a route the server does not have (404) is not offered.
- No new part where an old one serves. Unused styles and modules are deleted in the same change.

## Before a change is finished

1. Seen at 1440, 1024, 390 and 320 px, light and dark, by mouse, keyboard, and touch at 390.
2. Seen with nothing, one and many; with a 200-character name, a 60-character word, Arabic and Chinese; while loading, after an error, offline.
3. No script error, no failed request, no sideways scroll; `axe` reports nothing.
4. Contrast measured for every new colour pair.
5. Double-clicked, closed while opening, reloaded midway, opened in two tabs.
6. Words read aloud: would someone who never saw OpenTeam understand them?
7. Written down: what was looked at and what was not.
