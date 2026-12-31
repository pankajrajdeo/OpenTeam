// Runs inside the sandboxed frame only. A classic script: a module cannot be loaded without an origin.
(() => {
  const say = (message) => parent.postMessage(message, '*');
  let turn = Promise.resolve();
  let count = 0;

  const mermaidLoaded = () =>
    new Promise((resolve, reject) => {
      if (window.mermaid) {
        resolve();
        return;
      }
      const script = document.createElement('script');
      script.src = '/assets/vendor/mermaid-13.0.0.min.js';
      script.onload = resolve;
      script.onerror = () => reject(new Error('The diagram library did not load.'));
      document.head.append(script);
    });

  const report = (svg) => say({ height: Math.ceil(document.body.getBoundingClientRect().height), svg });

  async function draw({ kind, text, dark }) {
    if (kind === 'html') {
      // A page is white, as in a browser, unless the page itself asks for dark. What this frame says of itself would stay.
      document.querySelector('meta[name="color-scheme"]').content = 'light';
      // The page's own scripts may run here: no origin, no network. Writing the document also ends our listening.
      delete window.RTCPeerConnection;
      delete window.webkitRTCPeerConnection;
      document.open();
      document.write(text);
      document.close();
      return;
    }
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
    document.body.className = 'drawing';
    if (kind === 'svg') {
      // As a picture, so that nothing in it runs.
      const picture = new Image();
      picture.alt = 'SVG picture';
      picture.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(text)}`;
      await picture.decode().catch(() => {
        throw new Error('It is not a complete SVG.');
      });
      document.body.replaceChildren(picture);
      report(text);
      return;
    }
    await mermaidLoaded();
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      theme: dark ? 'dark' : 'neutral',
      htmlLabels: false,
      flowchart: { htmlLabels: false },
      suppressErrorRendering: true,
    });
    const { svg } = await window.mermaid.render(`d${++count}`, text);
    document.body.innerHTML = svg; // inside the sandbox only
    report(svg);
  }

  addEventListener('message', (event) => {
    const data = event.data;
    if (event.source !== parent || !data || typeof data.text !== 'string') return;
    turn = turn
      .then(() => draw(data))
      .catch((error) =>
        say({
          error: String(error.message ?? error)
            .split('\n')
            .slice(0, 4)
            .join(' ')
            .slice(0, 400),
        }),
      );
  });
  addEventListener('DOMContentLoaded', () => say({ ready: true }));
})();
