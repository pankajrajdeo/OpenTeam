// Settings > General: this browser and this computer.
import { h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { showKeys } from '../find/keys.js';
import { noticeRows, readPhone } from './alerts.js';
import { store } from '../../app/store.js';
import { colours, font, keySwitch, SEND_KEY, sendWith, textSize, textWidth } from './here.js';
import { act, address, line, part, wrongAt } from './page.js';

export const live = true;
export const enter = () => {
  readPhone();
};
export const title = (at) => (app.me?.device ? 'This phone' : at.page === 'notices' ? 'Notices' : 'General');

export function draw() {
  const away = app.me.device;
  return [
    part(
      away ? 'This phone' : 'This browser',
      null,
      line('Colours', '', colours()),
      line('Text size', '', textSize()),
      line('Width of text', 'Wide gives tables, code and changes more room.', textWidth()),
      line('Font', 'The easier one tells letters that look alike apart.', font()),
      away
        ? ''
        : line(
            'Send with',
            store.get('openteam.send') === 'mod'
              ? `${SEND_KEY} sends. Enter makes a new line.`
              : 'Enter sends. Shift Enter makes a new line.',
            sendWith(),
          ),
      h('div', { id: 'set-notices' }, h('h2', { class: 'sr', tabindex: '-1' }, 'Notices'), noticeRows()),
      away
        ? ''
        : [
            line(
              'Keys of one letter',
              'Such as ? for the list of keys. Switch them off if you write by voice.',
              keySwitch(),
            ),
            line('All keys', '', button('Show keys', showKeys)),
          ],
    ),
    away
      ? ''
      : part(
          'This computer',
          null,
          line(
            'Agents',
            'Which programs your team works with stands under Team.',
            h('a', { class: 'b', href: address('programs') }, 'Open Agents'),
          ),
          app.me.keep_awake == null
            ? ''
            : line(
                'Stay awake while somebody works',
                'The Mac does not fall asleep by itself then. Closing the lid still does it, and the work goes on afterwards.',
                toggle('Stay awake while somebody works', app.me.keep_awake, () =>
                  act('awake', () => api('/api/keep-awake', { on: !app.me.keep_awake }), hooks.reload),
                ),
              ),
          wrongAt('awake'),
        ),
    h('p', { class: 'quiet small version' }, `OpenTeam ${app.me.version}`),
  ];
}
