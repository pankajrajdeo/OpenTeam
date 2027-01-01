# The page on a phone

Use the OpenTeam page on your phone, over your own [Tailscale](https://tailscale.com) network. There is no app from a store and no public address. The computer has to be awake.

## Set it up

On the computer, open Settings > Phone and chat apps > Your phone. The steps are ticked off as you complete them:

1. **Install Tailscale** on the computer.
2. **Sign in to Tailscale**, on the computer and on the phone, with the same account.
3. In the Tailscale admin console, under DNS, switch on **MagicDNS** and **HTTPS certificates**.
4. Switch on **Open for your phone** (or run `openteam remote on`), press **Show a code** and scan it with the phone, or open the address and type the code. A code works once, for ten minutes, and ends after five wrong tries.

To put it on the home screen, on an iPhone press Share > Add to Home Screen; on Android use Install app in the browser menu. An iPhone does not share the sign-in between Safari and the home screen, so add it first and pair from inside.

`openteam remote off` switches it off. Paired phones stay paired. `openteam remote status` shows the address and the phones. A phone that is not used for 30 days is signed out.

To change the port, add to `config.toml`:

```toml
[remote]
port = 8791
```

## What a phone may do

It can write and give tasks, rename, pin and archive conversations, start from the address of an issue or pull request, answer questions, stop one conversation or everything, pause everything, have a change checked, attach files, allow one action once or refuse it, ask for a repair of a pull request, and choose a conversation's model, hours, web reading and Read only or Ask before changes. Nothing is sent to GitHub from a phone.

It cannot switch on Work without asking, allow something for a whole task, change a command before allowing it, connect chat apps, sign in or out, add projects, change members or groups, manage phones or delete conversations. Every other change is refused too. A conversation that the computer set to change files stays so for messages from the phone, but each change then needs a yes.

## Notices

Turn them on under Settings > This phone (on the computer, Settings > General). They say when something waits for you, and when a task that took more than a minute has ended.

A phone notice carries **no content**: the push service of Apple, Google or Mozilla gets an empty message and your subscription address, and the phone then asks your computer what happened. This needs the `openssl` command. On an iPhone, notices work only for the page on the home screen. On the computer they are browser notices, while the page is open and out of sight.

## How it is protected

OpenTeam listens only on 127.0.0.1, and only while phone access is on. Tailscale passes requests on to it. It answers only the Tailscale account that paired the first phone, never requests that came through Tailscale Funnel, and only the phone's own sign-in. An unpaired device sees only the page where the code is typed.

A program that runs as you on the computer could imitate Tailscale. It still needs a code or a phone's sign-in, and it can already read your token files.

## Other ways

- **SSH tunnel.** `ssh -L 8790:127.0.0.1:8790 you@computer`, then open the link of `openteam open` on that device. It has all the rights of the computer's page, so use only a device of your own.
- **Never a public address.** Do not put OpenTeam behind a port forward, a public tunnel or Tailscale Funnel. Whoever gets past the sign-in can give work to agents that read your files and, where you allowed it, run commands as you.
