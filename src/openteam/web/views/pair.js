// The one thing a phone can do before it is paired: send the code from the computer.
const $ = (id) => document.getElementById(id);

async function pair(code) {
  const button = $('pair').querySelector('button');
  button.disabled = true;
  $('problem').hidden = true;
  let message = 'The computer cannot be reached. Check that it is awake and that Tailscale is on, then try again.';
  try {
    const reply = await fetch('/api/pair', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    });
    if (reply.ok) return location.replace('/');
    const error = (await reply.json()).error;
    message = [error.message, error.next].filter(Boolean).join(' ');
  } catch {
    /* the message above */
  }
  $('problem').textContent = message;
  $('problem').hidden = false;
  button.disabled = false;
}

$('pair').addEventListener('submit', (e) => {
  e.preventDefault();
  pair($('code').value);
});

// The link of the QR code holds the code after the #, which is never sent to a server.
const given = new URLSearchParams(location.hash.slice(1)).get('pair');
if (given) {
  history.replaceState(null, '', location.pathname);
  $('code').value = given;
  pair(given);
}
