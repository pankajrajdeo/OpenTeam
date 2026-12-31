# The page on a phone

The same page, on your phone, over your own [Tailscale](https://tailscale.com) network. There is no app to install from a store and no public address. The computer has to be awake.

## Set it up

On the computer, open Settings > Phone and chat apps > Your phone. It shows four steps with a tick each, opens the first one that does not hold yet, says what to do there, and checks again by itself while the page is open.

1. **Tailscale is installed** on the computer.
2. **Signed in to Tailscale.** Install it on the phone too, and sign in on both with the same account.
3. **Name and certificate ready.** In the Tailscale admin console, under DNS, switch on **MagicDNS** and **HTTPS certificates**.
4. **Scan this code.** Switch **Open for your phone** on (or run `openteam remote on`), choose **Show a code** and scan it with the phone, or open the address there and type the code. A code works once, for ten minutes, and ends after five wrong tries.

Then, if you like:

5. To have it on the home screen: on an iPhone press Share, then Add to Home Screen; on Android use Install app in the browser menu. An iPhone does not share the sign-in between Safari and the home screen, so add it first and pair from inside.

Switching it on runs `tailscale serve --bg --https=443 http://127.0.0.1:8791`. Switching it off (`openteam remote off`) closes the listener and removes only that entry. Paired phones stay paired for the next time. `openteam remote status` shows the address and the phones. Another port is set in `config.toml`:

```toml
[remote]
port = 8791
```

## What a phone may do

Write, rename, pin and archive conversations, write from the address of an issue or a pull request, answer questions, stop work, attach files, allow one action once or refuse it, and ask for a repair of a pull request. Nothing is sent to GitHub from a phone.

It cannot allow something for a whole task or change a command before allowing it, let the team change files (it can only lower that to read only), connect chat apps, sign in or out, add projects, change members or groups, manage phones, or delete conversations. Every change that is not on the list above is refused, also one that a later version adds. A conversation that the computer already set to change files stays so for messages from the phone.

## Notices

Settings > This phone, and on the computer Settings > This browser and computer. They say when something waits for you, and when a task that took more than a minute has ended.

On a phone they use Web Push **without content**: the push service of Apple, Google or Mozilla gets an empty message and the address of your subscription, signed with a key that is made on your computer (`~/.openteam/vapid.pem`). The phone then asks your computer what happened, over Tailscale. OpenTeam sends to no other host. This needs the `openssl` command. On an iPhone, notices work only for the page on the home screen.

On the computer they are the browser's own notices, while the page is open and out of sight.

## What the listener checks

It listens on 127.0.0.1 only, and only while phone access is on. On every request:

- the `Host` is exactly this computer's `ts.net` name, and the `Origin`, which a change must send, is the same;
- Tailscale says who is asking (`Tailscale-User-Login`), and it is the account that paired the first phone;
- nothing that came through Tailscale Funnel is answered;
- only the phone's own cookie counts (`__Host-openteam`, Secure, HttpOnly, SameSite=Strict). The cookie of the computer's page and the tokens of agents and chat apps do not work there, and the phone's cookie works nowhere else.

An unpaired device sees only the page where the code is typed. A phone that is removed loses its live connection at once, and one that is not used for 30 days is signed out.

A program that runs as you on the computer could send these headers itself. It still needs a code from the page or a phone's cookie, and it can already read your token files.

## Other ways

- **SSH tunnel.** From a device with an SSH client, `ssh -L 8790:127.0.0.1:8790 you@computer`, then open the link of `openteam open` there. It is the computer's own page with all its rights, so do this only from a device of your own. Phone access can stay off.
- **Not a public address.** Do not put OpenTeam behind a port forward, a public tunnel or Tailscale Funnel. Whoever gets past the sign-in can give work to agents that read your files and, where you allowed it, run commands as you. A private network keeps strangers from even reaching the sign-in.
