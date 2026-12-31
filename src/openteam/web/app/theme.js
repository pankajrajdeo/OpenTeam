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
