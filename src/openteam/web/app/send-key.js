// The key that sends the message in the box, chosen in this browser: 'enter' (usual) or 'mod', ⌘ Enter on a Mac and Ctrl Enter elsewhere.
import { store } from './store.js';

const KEY = 'openteam.send';
export const sendsWith = () => (store.get(KEY) === 'mod' ? 'mod' : 'enter');
export const setSendsWith = (value) => store.set(KEY, value === 'mod' ? 'mod' : null);

// How the key is written for a person.
const MAC = /Mac|iP/.test(navigator.platform);
export const sendKey = () => (sendsWith() === 'mod' ? (MAC ? '⌘\u202fEnter' : 'Ctrl Enter') : 'Enter');
