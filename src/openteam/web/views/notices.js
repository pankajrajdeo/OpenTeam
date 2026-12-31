// Notes over the view: the connection is lost, a message was not sent. Each has a key and stays until its cause is gone.
import { $, h } from '../parts/element.js';
import { badNote, note } from '../parts/notice.js';
import { size } from '../parts/words.js';
import { hooks } from '../app/hooks.js';

export function tell(key, words, ...actions) {
  const box = $('notices');
  const old = box.querySelector(`[data-key="${CSS.escape(key)}"]`);
  if (old && words && old.dataset.words === words) return;
  const el = words ? (['connection', 'team', 'copy', 'disk'].includes(key) ? note : badNote)(words, ...actions) : null;
  if (el) Object.assign(el.dataset, { key, words });
  if (old) el ? old.replaceWith(el) : old.remove();
  else if (el) box.append(el);
}
hooks.tell = tell;

// What changed, for those who do not see it. The same words said twice are read twice.
export function announce(words) {
  $('announce').textContent = '';
  requestAnimationFrame(() => {
    $('announce').textContent = words;
  });
}

// The disk is getting full: first a quiet note, and when almost nothing is left one that must be read. The way out is in Settings.
export function diskNote(disk) {
  const free = disk && size(disk.free);
  const way = (words) => h('a', { class: 'b low', href: '#settings=page&of=computer' }, words);
  tell(
    'disk',
    disk?.level === 1
      ? `The disk with ${disk.what} has ${free} free. That is getting low: work and backups need room.`
      : '',
    way('Free up space'),
  );
  tell(
    'disk-full',
    disk?.level === 2
      ? `Only ${free} is free on the disk with ${disk.what}. Saving conversations, backups and the work of your team may fail.`
      : '',
    way('Free up space'),
  );
}
