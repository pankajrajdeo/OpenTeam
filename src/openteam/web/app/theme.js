// Before the page is drawn, so that it does not flash in the other theme. `theme()` also colours the bar of the browser.
window.theme = (chosen) => {
  const root = document.documentElement;
  if (chosen === 'light' || chosen === 'dark') root.dataset.theme = chosen;
  else delete root.dataset.theme;
  let meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement('meta');
    meta.name = 'theme-color';
    document.head.append(meta);
  }
  const dark = chosen === 'dark' || (chosen !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
  meta.content = dark ? '#17181b' : '#ffffff';
  root.dataset.turning = ''; // all of it at once, nothing fades behind
  requestAnimationFrame(() => requestAnimationFrame(() => delete root.dataset.turning));
};
{
  const kept = () => {
    try {
      return localStorage.getItem('theme');
    } catch {
      return null;
    }
  }; // null: the system's theme
  window.theme(kept());
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => window.theme(kept()));
}
// How the person reads: the size of the text, how wide it runs and which letters, set on the root before the page is drawn.
// Kept in this browser; the sizes themselves are in styles/tokens.css.
window.reading = () => {
  const root = document.documentElement;
  for (const [name, values] of [
    ['text', ['small', 'large']],
    ['width', ['wide']],
    ['font', ['easy']],
  ]) {
    let kept = null;
    try {
      kept = localStorage.getItem(`openteam.${name}`);
    } catch {
      /* storage is off */
    }
    if (values.includes(kept)) root.dataset[name] = kept;
    else delete root.dataset[name];
  }
};
window.reading();
