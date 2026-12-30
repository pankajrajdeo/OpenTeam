"""The Slack process: one linked person, in direct messages and in private channels they connected; a client of the local /api.

It decides no policy and never touches the database. One thread does all the work, so messages are handled
in order; only the socket library uses others, and those just fill a queue.
"""
import contextlib
import http.client
import json
import logging
import queue
import re
import time
import urllib.parse

from . import config, door  # noqa: F401  the tests use `config` and `pick_project` from here
from .door import Down, Refused, names_in, pick_project  # noqa: F401

log = logging.getLogger("crewroom.slack")

TICK = 2.0            # seconds between looks at the daemon
EDIT_EVERY = 4.0      # least seconds between edits of a progress message
PART, PARTS = 3500, 3  # characters per message, messages per reply
# Slack answers after which the same call may work later. Any other error is final for that message.
LATER = ("ratelimited", "internal_error", "fatal_error", "service_unavailable", "request_timeout", "team_added_to_org",
         "invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired")

MANIFEST = {
    "display_information": {"name": "Crewroom", "description": "Talk to the coding agents on your own computer."},
    "features": {
        "app_home": {"home_tab_enabled": False, "messages_tab_enabled": True, "messages_tab_read_only_enabled": False},
        "bot_user": {"display_name": "Crewroom", "always_online": False}},
    "oauth_config": {"scopes": {"bot": ["chat:write", "chat:write.customize", "groups:history", "groups:read",
                                        "im:history", "im:read", "im:write", "reactions:write"]}},
    "settings": {
        "event_subscriptions": {"bot_events": ["message.groups", "message.im"]}, "interactivity": {"is_enabled": False},
        "org_deploy_enabled": False, "socket_mode_enabled": True, "token_rotation_enabled": False}}

ICONS = {"claude": ":large_orange_circle:", "codex": ":large_green_circle:", "antigravity": ":large_blue_circle:"}
HELP = """Send me a task. Its thread is the conversation about it.
• The lead of the crew reads it and asks others if it helps. Reply in the thread to go on or to answer a question.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@crew` to the lead. Several names ask each of them.
• In a private channel, invite me and send `project NAME` to connect it. There, only messages with `@crew` or a member's name are for us.
• Start with a project name to choose the folder, for example `my-app: why does the login test fail?`
• `rooms` lists recent rooms, and `status` shows what is running. In a thread it shows that room.
• `stop` stops the work of this thread.
• `projects` lists the projects you can name."""


_store = door.Store("slack")
_load, _save, _only_one = _store.load, _store.save, _store.only_one


# ---- text ----------------------------------------------------------------------------------------------------

def _plain(text):
    """What the person typed, from Slack's encoded form."""
    text = re.sub(r"<((?:https?|mailto):[^>|]+)(?:\|[^>]*)?>", r"\1", text or "")
    text = re.sub(r"<#\w+\|([^>]*)>", r"#\1", text)
    text = re.sub(r"<@\w+(?:\|[^>]*)?>", "(a person)", text)   # its id must not be taken for a member's name
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()


def _style(line, code):
    line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if not code:
        line = re.sub(r"^&gt; ?", "> ", line)
        line = re.sub(r"^#{1,6} +(.+?)[ #]*$", lambda m: f"*{m[1].replace('**', '')}*", line)
        line = re.sub(r"^(\s*)[-*] +", r"\1• ", line)
        line = re.sub(r"!?\[([^\]]+)\]\((\S+?)\)", r"\1 (\2)", line)   # the real target stays visible
        line = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"*\1*", line)
    return line


def to_slack(text):
    """Markdown to a list of Slack messages. Escaping & < > makes mentions and disguised links impossible."""
    return door.pages(text, _style, PART, PARTS, 1000, "\n_Shortened. The rest is on the Crewroom page on your computer._")


# ---- the bot -------------------------------------------------------------------------------------------------

def _later(e):
    """Seconds to wait before trying Slack again, or None if this error is final."""
    reply = getattr(e, "response", None)
    if reply is None:
        return 15 if isinstance(e, (OSError, http.client.HTTPException)) else None     # the network
    if reply.get("error") not in LATER:
        return None
    return int((getattr(reply, "headers", None) or {}).get("Retry-After", 60))


class Bot(door.Bot):
    name, help, store = "slack", HELP, _store
    edit_every = property(lambda self: EDIT_EVERY)

    def __init__(self, web):
        self.web = web
        self.inbox = queue.Queue()
        self.gap = True                  # messages may have been missed: read the history before anything else
        self.quiet_until = 0.0
        self.session = None

    # Called from the socket library's threads.
    def on_request(self, client, request):
        client.send_socket_mode_response({"envelope_id": request.envelope_id})
        if client.session_id() != self.session:     # the first event may be handled before the "hello"
            self.session, self.gap = client.session_id(), True
        if request.type == "events_api":
            self.inbox.put(request.payload)

    def on_raw(self, client, message, raw=None):
        if message.get("type") == "hello":     # sent on every new connection, so after every gap
            self.gap = True

    def step(self, wait=None):
        wait, payload = TICK if wait is None else wait, None
        if self.gap and time.time() < self.quiet_until:
            time.sleep(wait)
        elif not self.gap:
            with contextlib.suppress(queue.Empty):
                payload = self.inbox.get(timeout=wait)
        if not _load().get("on"):
            return
        if payload and self.gap:         # a new connection meanwhile: what was missed comes first
            self.inbox.put(payload)
        elif payload:
            self.receive(payload)
        if time.time() < self.quiet_until:
            return
        try:
            if self.gap:
                self.gap = False
                try:
                    self.catch_up()
                except Exception as e:
                    self.gap = _later(e) is not None
                    raise
            self.progress()
            self.deliver()
        except Down as e:
            log.warning("the daemon does not answer: %s", e)
        except Exception as e:
            self.quiet_until = time.time() + (_later(e) or 5)
            log.warning("Slack: %s", _reason(e))

    # ---- incoming

    def receive(self, payload):
        event, team = payload.get("event") or {}, _load().get("team")
        if (team and payload.get("team_id") == team and event.get("team", team) == team
                and event.get("type") == "message" and event.get("channel_type") in ("im", "group")):
            self.handle(event)

    def catch_up(self):
        """Handle what was sent while there was no connection: new messages, and new replies in recent threads."""
        s = _load()
        if not s.get("link"):
            return
        after = max([s["since"], *map(float, s.get("seen", []))]) - 60      # `seen` removes the overlap
        missed = []
        for channel in (s["link"]["channel"], *s.get("channels", {})):
            try:
                for m in self.web.conversations_history(channel=channel, limit=100)["messages"]:
                    if float(m["ts"]) > after:
                        missed.append({**m, "channel": channel})
                    if float(m.get("latest_reply") or 0) > after:
                        missed += [{**r, "channel": channel} for r in self.web.conversations_replies(
                            channel=channel, ts=m["ts"], oldest=f"{after:.6f}", limit=100)["messages"]]
            except Exception as e:
                if channel == s["link"]["channel"] or _later(e) is not None:
                    raise
                log.warning("cannot read a connected channel: %s", _reason(e))       # the bot was removed from it
        for m in sorted(missed, key=lambda m: float(m["ts"])):
            if m.get("type") == "message" and m.get("team", s["team"]) == s["team"]:
                self.handle(m)

    def handle(self, event):
        s, ts = _load(), event.get("ts") or "0"
        link, who = s.get("link") or {}, {"user": event.get("user"), "channel": event.get("channel")}
        if (not s.get("on") or event.get("bot_id") or not all(who.values()) or float(ts) <= s.get("since", 0) or ts in s.get("seen", [])
                or event.get("subtype") not in (None, "thread_broadcast", "file_share")):
            return
        raw, me = event.get("text") or "", s.get("bot_user")
        text = _plain(raw.replace(f"<@{me}>", "@crew") if me else raw)
        code = door.link_code(text)
        direct = event.get("channel_type", "im") == "im" and who["channel"] not in s.get("channels", {})
        if code and direct:
            return self.link(s, who, ts, code)
        if link.get("user") != who["user"] or (direct and link != who):
            return
        thread, channel = event.get("thread_ts") or ts, who["channel"]
        if self.attempt(lambda: self.take(event, text, ts, thread) if direct else self.in_channel(s, event, text, ts, thread),
                        channel, thread):  # otherwise it was talk between people: not even noted
            _save(seen=[*s.get("seen", []), ts][-500:])

    def link(self, s, who, ts, code):
        """One person, by the code shown on the computer. Strangers get no reply unless a code is waiting."""
        right = self.store.try_code(code)
        if right:
            _save(link=who, code=None, since=float(ts), seen=[], progress={}, channels={})
            text = "Linked. Only you can use me.\n\n" + HELP
        elif right is False or s.get("link") == who:
            _save(seen=[*s.get("seen", []), ts][-500:])
            text = "That code is not valid or has expired. `crewroom slack setup` on your computer shows a new one."
        else:
            return
        try:
            self.post(who["channel"], None, text)
        except Exception as e:
            log.warning("could not reply: %s", _reason(e))

    def in_channel(self, s, event, text, ts, thread):
        """A private channel is one project. People talk there too: only what names a member, or answers an open
        question, is for the crew. Returns whether it was."""
        channel, project = event["channel"], s.get("channels", {}).get(event["channel"])
        names, inside = names_in(text), thread != ts
        connect = re.fullmatch(r"(?:@crew\s+)?project\s+`?([\w.-]+)`?", text, re.I)
        if connect:
            known = {n.lower(): n for n in self.projects()}
            name = known.get(connect[1].lower())
            if not name:
                raise Refused(f"There is no project `{connect[1]}`. Projects: {', '.join(known.values()) or 'none; add one on your computer'}.")
            _save(channels={**s.get("channels", {}), channel: name})
            self.say(channel, f"This channel is now the project `{name}`. Write `@crew` and a task, or name one member, such as "
                              "`@codex`. Everyone in this channel can read what we post; only you can give us work.", thread)
            return True
        if not project:
            if "crew" in names:
                self.say(channel, "This channel is not connected yet. Send `project NAME` here to choose its project.", thread)
            return "crew" in names
        if not names:
            command = text.lower().strip(" .!") in ("stop", "status")
            here = inside and self.thread_of(channel, thread)
            if not here or not (here["waiting"] or (command and here["rooms"])):
                return False
        elif not set(names) & {"crew", *self.members(channel, thread)} and not text.startswith("@"):
            return False
        return self.take(event, text, ts, thread, project)

    def take(self, event, text, ts, thread, only=None):
        """One message for the crew. `only` is the project of the channel it was written in. Returns True."""
        channel = event["channel"]
        with contextlib.suppress(Exception):
            self.web.reactions_add(channel=channel, name="eyes", timestamp=ts)
        if event.get("subtype") == "file_share":
            return self.say(channel, "I read text only and ignored that file. Send the task as text.", thread)
        return self.act(channel, thread, ts, text, thread == ts, only) if text else True

    # ---- outgoing

    def post(self, channel, thread, text, **more):
        return self.web.chat_postMessage(channel=channel, thread_ts=thread, text=self.checked(text), link_names=False,
                                         unfurl_links=False, unfurl_media=False, **more)["ts"]

    def edit(self, channel, ts, text):
        self.web.chat_update(channel=channel, ts=ts, text=text, parse="none")

    def parts(self, text):
        return to_slack(text)

    def later(self, e):
        return _later(e)

    def reason(self, e):
        return _reason(e)

    def known(self, channel):
        s = _load()
        return channel in (s["link"]["channel"], *s.get("channels", {}))

    def post_delivery(self, d, channel, thread):
        text = self.wording(d, thread)
        # If an earlier attempt broke off, its outcome is unknown: look at what arrived before posting again.
        before = _load().get("posting") or {}
        sent = self.arrived(d, channel, thread, before["at"]) if before.get("id") == d["id"] else []
        if not sent:
            _save(posting={"id": d["id"], "at": time.time()})
        who = {"username": d["sender"], "icon_emoji": ICONS.get(d.get("harness"), ":white_circle:")} if d["kind"] == "said" else {}
        mark = {"event_type": "crewroom_delivery", "event_payload": {"id": str(d["id"])}}
        for part in to_slack(text)[len(sent):]:
            sent.append(self.post(channel, thread or (sent[0] if sent else None), part, metadata=mark, **who))
        return sent[0]

    def arrived(self, d, channel, thread, since):
        def ours(reply):
            return [m["ts"] for m in reply["messages"]
                    if ((m.get("metadata") or {}).get("event_payload") or {}).get("id") == str(d["id"])]
        options = {"channel": channel, "oldest": f"{since - 60:.6f}", "limit": 100, "include_all_metadata": True}
        if not thread:
            first = ours(self.web.conversations_history(**options))
            if not first:
                return []
            thread = first[0]
        return ours(self.web.conversations_replies(ts=thread, **options))


def _reason(e):
    reply = getattr(e, "response", None)
    return str(reply.get("error")) if reply is not None else f"{type(e).__name__}: {e}"


# ---- commands ------------------------------------------------------------------------------------------------

def _sdk():
    try:
        from slack_sdk.socket_mode import SocketModeClient
        from slack_sdk.web import WebClient
    except ImportError:
        raise SystemExit("Slack needs one more package. Install it with: pip install 'crewroom[slack]'") from None
    return WebClient, SocketModeClient


def setup():
    """Ask for the two tokens, check them with Slack, and show a one-time link code."""
    from getpass import getpass
    WebClient, _ = _sdk()
    s, manifest = _load(), json.dumps(MANIFEST)
    if not s.get("bot_token"):
        print("1. Open this link, choose your workspace and create the app:\n\n   https://api.slack.com/apps?new_app=1&manifest_json="
              + urllib.parse.quote(manifest) + "\n\n   If the link does not work: Create New App, From a manifest, JSON, and paste:\n\n" + manifest
              + "\n\n2. Basic Information, App-Level Tokens: generate one with the scope connections:write."
                "\n3. Install App: install it and copy the Bot User OAuth Token.\n")
    keep = " (Enter keeps the saved one)" if s.get("bot_token") else ""
    app = getpass(f"App-level token, xapp-...{keep}: ").strip() or s.get("app_token", "")
    bot = getpass(f"Bot token, xoxb-...{keep}: ").strip() or s.get("bot_token", "")
    if not app.startswith("xapp-") or not bot.startswith("xoxb-"):
        raise SystemExit("Those do not look right: the app-level token starts with xapp- and the bot token with xoxb-.")
    web = WebClient(token=bot, timeout=15)
    try:
        me = web.auth_test()
        web.apps_connections_open(app_token=app)
    except Exception as e:
        raise SystemExit(f"Slack did not accept the tokens: {_reason(e)}") from None
    code, waiting = door.new_code()
    same = s.get("team") == me["team_id"] and s.get("bot_token") == bot
    _save(bot_token=bot, app_token=app, team=me["team_id"], bot_user=me.get("user_id"), on=True,
          since=s["since"] if same and s.get("on") else time.time(),
          link=s.get("link") if same else None, channels=s.get("channels", {}) if same else {},
          code=waiting)
    print("\nThe tokens work and are saved for this user only.\nRun `crewroom slack on` if it is not running yet. Then, in "
          f"Slack, open Crewroom under Apps and send it this within ten minutes:\n\n   link {code}\n")


def link_status():
    return _store.status("bot_token")


def on():
    if not _load().get("on"):
        _save(on=True, since=time.time())      # what was sent while Slack was off is never run


def off():
    _save(on=False)


def run():
    """Stay connected until stopped. Survives sleep, network loss and restarts of the daemon."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    WebClient, SocketModeClient = _sdk()
    with _only_one() as free:
        if not free:
            raise SystemExit("The Slack process is already running.")
        while True:
            s = _load()
            if s.get("on") and s.get("bot_token"):
                # No retry inside the library: it could post a message twice.
                bot = Bot(WebClient(token=s["bot_token"], timeout=15, retry_handlers=[]))
                _serve(bot, SocketModeClient, s["bot_token"], s["app_token"])
            time.sleep(TICK)


def _serve(bot, SocketModeClient, bot_token, app_token, patience=60):
    """Until Slack is turned off or the tokens change. The library reconnects by itself; if it has not managed
    to for a minute, it is replaced."""
    def current():
        s = _load()
        return s.get("on") and (s.get("bot_token"), s.get("app_token")) == (bot_token, app_token)

    while current():
        socket = SocketModeClient(app_token=app_token, web_client=bot.web)
        socket.message_listeners.append(bot.on_raw)
        socket.socket_mode_request_listeners.append(bot.on_request)
        try:
            try:
                socket.connect()
            except Exception as e:
                log.warning("no connection to Slack: %s", _reason(e))
            seen = time.time()
            while current() and time.time() - seen < patience:
                bot.step()
                if socket.is_connected():
                    seen = time.time()
        finally:
            socket.close()
