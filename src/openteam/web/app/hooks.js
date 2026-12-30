// What a view may ask of the page around it. start.js and the shell fill these in, so that a view imports none of them.
export const hooks = {
  signedOut() {}, async reload() {}, refresh() {}, redraw() {}, sent() {}, stream() {}, reconnect() {}, choose() {},
  tell() {},            // tell(key, words, ...actions): a note over the view; without words it goes away
  showPanel() {},       // showPanel({ id, title, tab, draw(box), update(box) }): the panel at the right, see views/panel/frame.js
  closePanel() {},
  panels: {},           // kind: (...parts) => opens the panel with the id "kind:part:part", for an address that names it
  panelTabs: [],        // { id, words, count(), open() }: what the panel offers beside what it shows now
  projectParts: [],     // (project, overview) => an element for the page of a project
  changesParts: [],     // (box, room, changes) fills a box of its own in the panel of changes
};
