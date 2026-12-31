// Settings > General: this browser and this computer.
import { h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { showKeys } from '../find/keys.js';
import { noticeRows, readPhone } from './alerts.js';
import { readBackups } from './backups.js';
import { computerRows, dataRows } from './computer.js';
import { readVoice, voiceRows } from './dictation.js';
import { colours, font, keySwitch, SEND_KEY, sendWith, textSize, textWidth } from './here.js';
import { sendsWith } from '../../app/send-key.js';
import { act, address, line, part, wrongAt } from './page.js';

export const live = true;
export const enter = (at) => {
  readPhone();
  if (!app.me?.device) {
    readVoice();
    readBackups();
  }
  // An address may point at one part of the page.
  if (at.of) document.getElementById(`set-${at.of}`)?.scrollIntoView({ block: 'start' });
};
export const title = (at) => (app.me?.device ? 'This phone' : at.page === 'notices' ? 'Notices' : 'General');

// In the app for the Mac there is no browser to speak of.
const HERE = navigator.userAgent.includes('OpenTeamApp') ? 'This app' : 'This browser';

const section = (id, title, ...rows) => {
  const el = part(title, null, ...rows);
  el.id = `set-${id}`;
  return el;
};

export function draw() {
  const away = app.me.device;
  return [
    section(
      'browser',
      away ? 'This phone' : HERE,
      line('Colours', '', colours()),
      line('Text size', '', textSize()),
      line('Width of text', 'Wide gives tables, code and changes more room.', textWidth()),
      line('Font', 'The easier one tells letters that look alike apart.', font()),
    ),
    away
      ? ''
      : section(
          'writing',
          'Writing and keys',
          line(
            'Send with',
            sendsWith() === 'mod'
              ? `${SEND_KEY} sends. Enter makes a new line.`
              : 'Enter sends. Shift Enter makes a new line.',
            sendWith(),
          ),
          line(
            'Keys of one letter',
            'Such as ? for the list of keys. Switch them off if you write by voice.',
            keySwitch(),
          ),
          line('All keys', '', button('Show keys', showKeys, { class: 'low' })),
        ),
    away ? '' : section('dictation', 'Dictation', voiceRows()),
    section('notices', 'Notices', noticeRows()),
    away
      ? h('p', { class: 'quiet small version' }, `OpenTeam ${app.me.version}`)
      : section(
          'computer',
          'This computer',
          line(
            'Agents',
            'Which programs your team works with stands under Team.',
            h('a', { class: 'b low', href: address('programs') }, 'Open Agents'),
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
          computerRows(),
        ),
    away ? '' : section('data', 'Your data', dataRows()),
  ];
}
