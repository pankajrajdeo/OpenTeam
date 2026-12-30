// What a view may ask of the page around it. start.js and the shell fill these in, so that a view imports none of them.
export const hooks = {
  signedOut() {}, async reload() {}, refresh() {}, redraw() {}, sent() {}, stream() {}, reconnect() {}, choose() {},
  tell() {},            // tell(key, words, ...actions): a note over the view; without words it goes away
  showPanel() {}, panelBack() {}, closePanel() {},      // the panel at the right, see views/panel/frame.js
  panels: {},           // kind: (...parts) => opens the panel with the id "kind:part:part", for an address that names it
  panelTabs: [],        // { id, words, count(), open(), offered() }: filled by views/panel/tabs.js
  projectParts: [],     // (project, overview) => an element for the page of a project
};
