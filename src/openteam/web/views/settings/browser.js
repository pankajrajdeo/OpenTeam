// Settings > This browser and computer: what counts only here, and which coding agents the team may use.
import { h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { face } from '../../parts/face.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { label } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { showKeys } from '../find/keys.js';
import { noticeLine, readPhone } from './alerts.js';
import { colours, keySwitch } from './here.js';
import { act, line, part, wrongAt } from './page.js';

export const live = true;
export const enter = () => { readPhone(); };
export const title = (at) => (app.me?.device ? 'This phone' : at.page === 'notices' ? 'Notices' : 'This browser and computer');

function agent([name, s]) {
  const turn = () => act(name, () => api('/api/crew', { off: Object.entries(app.me.harnesses).filter(([n, o]) => (n === name ? !o.off : o.off)).map(([n]) => n) }), hooks.reload);
  const about = s.off ? 'Not used' : s.ok ? `Version ${s.version ?? 'unknown'}` : state('failed', s.reason ?? 'Not found on this computer');
  return row({ front: face(name), title: label(name), about: [about, wrongAt(name)], end: s.ok || s.off ? toggle(`Use ${label(name)}`, !s.off, turn) : '' });
}

export function draw() {
  const away = app.me.device;
  return [
    part(away ? 'This phone' : 'This browser', null,
      line('Colours', '', colours()),
      h('div', { id: 'set-notices' }, h('h2', { class: 'sr', tabindex: '-1' }, 'Notices'), noticeLine()),
      away ? '' : [line('Keys of one letter', 'Such as ? for the list of keys. Switch them off if you write by voice.', keySwitch()),
        line('All keys', '', button('Show keys', showKeys))]),
    away ? '' : part('Coding agents on this computer', null,
      h('p', { class: 'quiet' }, 'Your team uses those that are switched on. One is enough.'),
      rows(Object.entries(app.me.harnesses).map(agent)),
      app.me.keep_awake == null ? '' : line('Stay awake while somebody works', 'The Mac does not fall asleep by itself then. Closing the lid still does it, and the work goes on afterwards.',
        toggle('Stay awake while somebody works', app.me.keep_awake, () => act('awake', () => api('/api/keep-awake', { on: !app.me.keep_awake }), hooks.reload))), wrongAt('awake')),
    h('p', { class: 'quiet small version' }, `OpenTeam ${app.me.version}`),
  ];
}
