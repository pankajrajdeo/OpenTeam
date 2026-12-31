// Notes over the view: the connection is lost, a message was not sent. Each has a key and stays until its cause is gone.
import { $ } from '../parts/element.js';
import { badNote, note } from '../parts/notice.js';
import { hooks } from '../app/hooks.js';

export function tell(key, words, ...actions) {
  const box = $('notices');
  const old = box.querySelector(`[data-key="${CSS.escape(key)}"]`);
  if (old && words && old.dataset.words === words) return;
  const el = words ? (['connection', 'team'].includes(key) ? note : badNote)(words, ...actions) : null;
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
