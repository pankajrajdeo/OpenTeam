"""The Slack process: one linked person, in direct messages and in private channels they connected; a client of the local /api.

It decides no policy and never touches the database. One thread does all the work, so messages are handled
in order; only the socket library uses others, and those just fill a queue.
"""
import contextlib
import functools
import http.client
import json
import logging
import queue
import re
import time
import urllib.parse

from ..agents import adapters  # noqa: F401
from ..system import config  # noqa: F401  the tests use `config` and `pick_project` from here
from . import deskdoor, door  # noqa: F401
from .door import Down, Refused, names_in, pick_project  # noqa: F401
from .project_channel import ProjectChannel

log = logging.getLogger("openteam.slack")

TICK = 2.0            # seconds between looks at the daemon
EDIT_EVERY = 3.0      # least seconds between edits of a progress message
PART, PARTS = 3500, 3  # characters per message, messages per reply
BLOCK = 3000           # characters Slack takes in one block of text
API = None             # another address for the Web API, for trials
FILE_HOSTS = ("https://files.slack.com/",)     # the bot token goes to no other place
# Errors that only the person can repair, kept for the settings page and `doctor`.
BROKEN = ("invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired")
# Slack answers after which the same call may work later. Any other error is final for that message.
LATER = ("ratelimited", "internal_error", "fatal_error", "service_unavailable", "request_timeout", "team_added_to_org",
         "invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired")

MANIFEST = {
    "display_information": {"name": "OpenTeam", "description": "Talk to the coding agents on your own computer."},
    "features": {
        "app_home": {"home_tab_enabled": False, "messages_tab_enabled": True, "messages_tab_read_only_enabled": False},
        "bot_user": {"display_name": "OpenTeam", "always_online": False}},
    "oauth_config": {"scopes": {"bot": ["chat:write", "chat:write.customize", "channels:history", "channels:read", "groups:history", "groups:read",
                                        "im:history", "im:read", "im:write", "reactions:write", "files:read", "files:write", "users:read"]}},
    "settings": {
        "event_subscriptions": {"bot_events": ["message.channels", "message.groups", "message.im"]}, "interactivity": {"is_enabled": True},
        "org_deploy_enabled": False, "socket_mode_enabled": True, "token_rotation_enabled": False}}

ICONS = {a.name: a.icon for a in adapters.ADAPTERS.values()}
HELP = """Send me a task. Its thread is the conversation about it.
• The lead of the crew reads it and asks others if it helps. Reply in the thread to go on or to answer a question.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@crew` to the lead. Several names ask each of them.
• In a private channel, invite me and send `project NAME` to connect it. There, only messages with `@crew` or a member's name are for us.
• Start with a project name to choose the folder, for example `my-app: why does the login test fail?`
• `remember: ` and a sentence keeps it for every member and every later conversation.
• `done 3: what came out` ticks off a task that the crew left for you.
• `rooms` lists recent rooms, and `status` shows what is running. In a thread it shows that room.
• `stop` stops the work of this thread.
• `projects` lists the projects you can name.
• Send a file with your message and the crew reads it. Pictures and files they share are posted in the thread."""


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
    return door.pages(text, _style, PART, PARTS, 1000, "\n_Shortened. The rest is on the OpenTeam page on your computer._")


def _sections(mrkdwn):
    """Block Kit sections of already escaped text."""
    return [{"type": "section", "text": {"type": "mrkdwn", "text": mrkdwn[i:i + BLOCK], "verbatim": True}}
            for i in range(0, len(mrkdwn), BLOCK)]


def _context(mrkdwn):
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": mrkdwn[:BLOCK], "verbatim": True}]}


def card_blocks(card):
    blocks = [b for part in to_slack(card["text"]) for b in _sections(part)]
    if card["code"]:            # a rich_text block takes its text literally: nothing in it is formatting
        blocks.append({"type": "rich_text", "elements": [{"type": "rich_text_preformatted",
                                                          "elements": [{"type": "text", "text": card["code"]}]}]})
    if card["foot"]:
        blocks.append(_context(to_slack(card["foot"])[0]))
    if card["buttons"]:
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "action_id": f"openteam_{n}", "value": data, "text": {"type": "plain_text", "text": label[:75]},
             **({"style": style} if style else {})} for n, (label, data, style) in enumerate(card["buttons"])]})
    return blocks


def table_block(rows):
    """A table block, or None where Slack's limits (100 rows, 20 columns, 10,000 characters) do not allow one."""
    if len(rows) > 100 or len(rows[0]) > 20 or sum(len(c) for row in rows for c in row) > 10_000:
        return None
    return {"type": "table", "rows": [[{"type": "raw_text", "text": cell or " "} for cell in row] for row in rows]}


def _messages(text):
    """[(text, blocks or None)] of one reply. A table is a message of its own: Slack takes one per message."""
    pieces = door.split_tables(text)
    if all(kind == "text" for kind, _ in pieces):
        return [(part, None) for part in to_slack(text)]
    out = []
    for kind, piece in pieces[:8]:
        if kind == "text":
            out += [(part, None) for part in to_slack(piece)]
        else:
            block = table_block(piece)
            parts = to_slack(door.aligned(piece))
            out += [(parts[0], [block])] if block else [(part, None) for part in parts]
    return out


# ---- the bot -------------------------------------------------------------------------------------------------

def _later(e):
    """Seconds to wait before trying Slack again, or None if this error is final."""
    reply = getattr(e, "response", None)
    if reply is None:
        return 15 if isinstance(e, (OSError, http.client.HTTPException)) else None     # the network
    if reply.get("error") not in LATER:
        return None
    return int((getattr(reply, "headers", None) or {}).get("Retry-After", 60))


class Bot(ProjectChannel, door.Bot):
    name, help, store = "slack", HELP, _store
    edit_every = property(lambda self: EDIT_EVERY)

    def __init__(self, web):
        self.web = web
        self.inbox = queue.Queue()
        self.gap = True                  # messages may have been missed: read the history before anything else
        self.quiet_until = 0.0
        self.session = None
        self.desk = deskdoor.Link(self)     # channel agents

    # Called from the socket library's threads.
    def on_request(self, client, request):
        client.send_socket_mode_response({"envelope_id": request.envelope_id})
        if client.session_id() != self.session:     # the first event may be handled before the "hello"
            self.session, self.gap = client.session_id(), True
        if request.type in ("events_api", "interactive"):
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
            self.desk.deliver()
            _note(None)
        except Down as e:
            log.warning("the daemon does not answer: %s", e)
        except Exception as e:
            self.quiet_until = time.time() + (_later(e) or 5)
            log.warning("Slack: %s", _reason(e))
            if _reason(e) in BROKEN:
                _note("Slack did not accept the tokens any more.")

    # ---- incoming

    def receive(self, payload):
        if payload.get("type") == "block_actions":
            return self.pressed(payload)
        event, team = payload.get("event") or {}, _load().get("team")
        if (team and payload.get("team_id") == team and event.get("team", team) == team
                and event.get("type") == "message" and event.get("channel_type") in ("im", "group")):
            self.handle(event)
        elif team and payload.get("team_id") == team and event.get("type") == "message" and event.get("channel_type") in ("channel", "group"):
            self.for_agent(event)          # a public channel, or a guest of a shared one: only a channel agent reads it

    def for_agent(self, event):
        """A message of a channel that a channel agent watches. True when the agent took it."""
        channel, ts, raw = str(event.get("channel")), event.get("ts") or "0", event.get("text") or ""
        if channel not in self.desk.channels():
            return False
        if event.get("bot_id") or not event.get("user") or event.get("subtype") not in (None, "thread_broadcast", "file_share"):
            return channel not in self.desk.watch["core"]
        me = _load().get("bot_user")
        try:
            mine = self.desk.heard(channel=channel, msg=ts, thread=event.get("thread_ts") or ts, user=event["user"], at=float(ts),
                                   text=_plain(raw.replace(f"<@{me}>", "") if me else raw), mentioned=bool(me) and f"<@{me}>" in raw)
        except Down:
            self.gap = True              # read it again from the history
            return True
        except Refused as e:
            log.warning("a channel agent did not take a message: %s", e)
            return True
        _save(desk_at={**_load().get("desk_at", {}), channel: float(ts)})
        return mine

    def catch_up_agents(self):
        after = _load().get("desk_at", {})
        self.desk.refresh()
        for channel in self.desk.channels():
            since, missed = after.get(channel, time.time() - 3600) - 60, []
            try:
                for m in self.web.conversations_history(channel=channel, limit=100)["messages"]:
                    if float(m["ts"]) > since:
                        missed.append(m)
                    if float(m.get("latest_reply") or 0) > since:
                        missed += [r for r in self.web.conversations_replies(channel=channel, ts=m["ts"], oldest=f"{since:.6f}",
                                                                              limit=100)["messages"] if r["ts"] != m["ts"]]
            except Exception as e:
                if _later(e) is not None:
                    raise
                log.warning("cannot read a channel of a channel agent: %s", _reason(e))
            for m in sorted(missed, key=lambda m: float(m["ts"])):
                if m.get("type") == "message":
                    self.for_agent({**m, "channel": channel})

    def pressed(self, payload):
        """A button. Only the linked person's counts; anybody else in the channel is told so, and only they see it."""
        s = _load()
        user, team = (payload.get("user") or {}).get("id"), (payload.get("team") or {}).get("id")
        channel, message = (payload.get("channel") or {}).get("id"), payload.get("message") or {}
        actions = payload.get("actions") or []
        if actions and self.desk.ours(actions[0].get("value")):      # who may decide is the channel agent's own list
            if not (s.get("on") and user and channel) or team != s.get("team"):
                return
            note = self.desk.press(actions[0].get("value"), channel, user)
            if note:
                try:
                    self.web.chat_postEphemeral(channel=channel, user=user, text=to_slack(note)[0], thread_ts=message.get("thread_ts"))
                except Exception as e:
                    log.warning("could not reply: %s", _reason(e))
            return
        if not (s.get("on") and s.get("link") and user and channel and actions) or team != s.get("team") or not self.known(channel):
            return
        if user != s["link"]["user"]:
            note = "Only the person who linked OpenTeam can answer this."
        else:
            try:
                note = self.press(actions[0].get("value"), channel)
            except Exception as e:          # Slack failed; the card is brought up to date on a later look
                return log.warning("could not show the answer: %s", _reason(e))
        if note:
            try:
                self.web.chat_postEphemeral(channel=channel, user=user, text=to_slack(note)[0],
                                            thread_ts=message.get("thread_ts"))
            except Exception as e:
                log.warning("could not reply: %s", _reason(e))

    def catch_up(self):
        """Handle what was sent while there was no connection: new messages, and new replies in recent threads."""
        self.catch_up_agents()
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
        if self.for_agent(event):
            return
        raw, me = event.get("text") or "", s.get("bot_user")
        text = _plain(raw.replace(f"<@{me}>", "@crew") if me else raw)
        code = door.link_code(text)
        direct = event.get("channel_type", "im") == "im" and who["channel"] not in s.get("channels", {})
        if code and direct:
            return self.link(s, who, ts, code)
        thread, channel = event.get("thread_ts") or ts, who["channel"]
        if link and link.get("user") != who["user"] and not direct and channel in s.get("channels", {}):
            def keep():
                return self.colleague(channel, thread, ts, self.name_of(who["user"]), text, self.lines(channel, thread, ts))
            if text and self.attempt(keep, channel, thread):
                _save(seen=[*_load().get("seen", []), ts][-500:])
            return
        if link.get("user") != who["user"] or (direct and link != who):
            return

        def work():
            found = None if direct else self.in_channel(channel, text, thread, thread != ts)
            return self.take(event, text, ts, thread, found) if direct or isinstance(found, str) else found
        if self.attempt(work, channel, thread):  # otherwise it was talk between people: not even noted
            _save(seen=[*s.get("seen", []), ts][-500:])

    def link(self, s, who, ts, code):
        """One person, by the code shown on the computer. Strangers get no reply unless a code is waiting."""
        right = self.store.try_code(code)
        if right:
            _save(link=who, code=None, since=float(ts), seen=[], progress={}, channels={}, access={}, cards={})
            text = "Linked. Only you can use me.\n\n" + HELP
        elif right is False or s.get("link") == who:
            _save(seen=[*s.get("seen", []), ts][-500:])
            text = "That code is not valid or has expired. `openteam slack setup` on your computer shows a new one."
        else:
            return
        try:
            self.post(who["channel"], None, text)
        except Exception as e:
            log.warning("could not reply: %s", _reason(e))

    def name_of(self, user):
        """How somebody is called there. An app made before it could ask says so in neutral words."""
        try:
            found = self.web.users_info(user=user)["user"]
            return (found.get("profile") or {}).get("display_name") or found.get("real_name") or found.get("name") or "a colleague"
        except Exception as e:
            if _later(e) is not None:
                raise
            return "a colleague"

    def lines(self, channel, thread, ts):
        """The last few messages of a thread before this one, as [who, text]."""
        if thread == ts:
            return []
        try:
            found = self.web.conversations_replies(channel=channel, ts=thread, limit=100)["messages"]
        except Exception as e:
            if _later(e) is not None:
                raise
            return []
        before = [m for m in found if float(m["ts"]) < float(ts) and m.get("text")][-6:]
        names = {u: self.name_of(u) for u in {m.get("user") for m in before if not m.get("bot_id") and m.get("user")}}
        return [["OpenTeam" if m.get("bot_id") else names.get(m.get("user"), "somebody"), _plain(m["text"])] for m in before]

    def take(self, event, text, ts, thread, only=None):
        """One message for the crew. `only` is the project of the channel it was written in. Returns True."""
        channel = event["channel"]
        with contextlib.suppress(Exception):
            self.web.reactions_add(channel=channel, name="eyes", timestamp=ts)
        sent = event.get("files") or []
        ids = self.receive_files([(f.get("name") or "file", f.get("size"), functools.partial(self.fetch_file, f)) for f in sent])
        if not text and not ids:
            return True
        access = None
        if only:          # read only unless the person chose otherwise for this channel on the computer
            access = _load().get("access", {}).get(channel, "read")
            access = access if self.decides() else "read"
        earlier = self.lines(channel, thread, ts) if only and thread != ts and not self.thread_of(channel, thread)["rooms"] else None
        return self.act(channel, thread, ts, text or "Please look at the attached file.", thread == ts, only,
                        files=ids, access=access, earlier=earlier)

    def fetch_file(self, found):
        url = found.get("url_private_download") or found.get("url_private") or ""
        if not url.startswith(FILE_HOSTS):
            raise Refused("That file is kept outside Slack, so I did not fetch it. Attach the file itself.")
        data, kind = door.download(url, {"Authorization": f"Bearer {self.web.token}"})
        if kind == "text/html" and found.get("mimetype") != "text/html":       # Slack's sign-in page
            raise Refused("Slack did not hand over the file. The app needs to be updated: see Settings, Phone and chat apps on the OpenTeam page.")
        return data

    # ---- outgoing

    def desk_thread(self, ident):
        return ident

    def mention(self, user):
        return f"<@{user}> " if re.fullmatch(r"\w+", user) else ""

    def post(self, channel, thread, text, **more):
        return self.web.chat_postMessage(channel=channel, thread_ts=thread, text=self.checked(text), link_names=False,
                                         unfurl_links=False, unfurl_media=False, **more)["ts"]

    def edit(self, channel, ts, text):
        """The progress message: who works and the plan, then the last steps in small print."""
        main, _, small = text.partition("\n\n")
        blocks = _sections(main) + ([_context(small)] if small else [])
        self.web.chat_update(channel=channel, ts=ts, text=self.checked(text), blocks=blocks, parse="none")

    def post_card(self, channel, thread, card, **more):
        return self.post(channel, thread, to_slack(card["text"])[0], blocks=card_blocks(card), **more)

    def edit_card(self, channel, ts, card):
        text = self.checked(to_slack(card["text"])[0])
        self.web.chat_update(channel=channel, ts=ts, text=text, blocks=_sections(text), parse="none")

    def upload_file(self, channel, thread, name, kind, data):
        self.web.files_upload_v2(channel=channel, thread_ts=thread, content=data, filename=name, title=name,
                                 request_file_info=False)
        return True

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
        mark = {"event_type": "openteam_delivery", "event_payload": {"id": str(d["id"])}}
        for part, blocks in _messages(text)[len(sent):]:
            where = thread or (sent[0] if sent else None)
            try:
                sent.append(self.post(channel, where, part, metadata=mark, **({"blocks": blocks} if blocks else {}), **who))
            except Exception as e:
                reply = getattr(e, "response", None)
                if not blocks or reply is None or reply.get("error") != "invalid_blocks":
                    raise
                sent.append(self.post(channel, where, part, metadata=mark, **who))      # the columns as plain text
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
        raise SystemExit("Slack needs one more package. Install it with: pip install 'openteam[slack]'") from None
    return WebClient, SocketModeClient


def client(token):
    WebClient, _ = _sdk()
    return WebClient(token=token, timeout=15, retry_handlers=[], **({"base_url": API} if API else {}))


def connect(app, bot):
    """Check the two tokens with Slack and save them. Returns {code, bot, workspace}. Used by `setup` and by the
    settings page; raises door.Refused with words for the person."""
    app, bot, s = (app or "").strip(), (bot or "").strip(), _load()
    if not app.startswith("xapp-") or not bot.startswith("xoxb-"):
        raise Refused("Those do not look right: the app-level token starts with xapp- and the bot token with xoxb-.")
    web = client(bot)
    try:
        me = web.auth_test()
        web.apps_connections_open(app_token=app)
    except Exception as e:
        raise Refused(f"Slack did not accept the tokens: {_reason(e)}") from None
    code, waiting = door.new_code()
    same = s.get("team") == me["team_id"] and s.get("bot_token") == bot
    scopes = str((getattr(me, "headers", None) or {}).get("x-oauth-scopes") or "")
    _save(bot_token=bot, app_token=app, team=me["team_id"], bot_user=me.get("user_id"), on=True, problem=None,
          bot=me.get("user"), workspace=me.get("team"), scopes=[x.strip() for x in scopes.split(",") if x.strip()],
          since=s["since"] if same and s.get("on") else time.time(),
          link=s.get("link") if same else None, channels=s.get("channels", {}) if same else {},
          access=s.get("access", {}) if same else {}, code=waiting)
    return {"code": code, "bot": me.get("user"), "workspace": me.get("team")}


def manifest_link():
    return "https://api.slack.com/apps?new_app=1&manifest_json=" + urllib.parse.quote(json.dumps(MANIFEST))


def setup():
    """Ask for the two tokens, check them with Slack, and show a one-time link code."""
    from getpass import getpass
    _sdk()
    s, manifest = _load(), json.dumps(MANIFEST)
    if not s.get("bot_token"):
        print("1. Open this link, choose your workspace and create the app:\n\n   " + manifest_link()
              + "\n\n   If the link does not work: Create New App, From a manifest, JSON, and paste:\n\n" + manifest
              + "\n\n2. Basic Information, App-Level Tokens: generate one with the scope connections:write."
                "\n3. Install App: install it and copy the Bot User OAuth Token.\n")
    keep = " (Enter keeps the saved one)" if s.get("bot_token") else ""
    app = getpass(f"App-level token, xapp-...{keep}: ").strip() or s.get("app_token", "")
    bot = getpass(f"Bot token, xoxb-...{keep}: ").strip() or s.get("bot_token", "")
    try:
        done = connect(app, bot)
    except Refused as e:
        raise SystemExit(str(e)) from None
    print("\nThe tokens work and are saved for this user only.\nRun `openteam slack on` if it is not running yet. Then, in "
          f"Slack, open OpenTeam under Apps and send it this within ten minutes:\n\n   link {done['code']}\n")


def link_status():
    return {**_store.status("bot_token"), "problem": _load().get("problem")}


def on():
    if not _load().get("on"):
        _save(on=True, since=time.time(), problem=None)      # what was sent while Slack was off is never run


def off():
    _save(on=False)


def run():
    """Stay connected until stopped. Survives sleep, network loss and restarts of the daemon."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    _, SocketModeClient = _sdk()
    with _only_one() as free:
        if not free:
            raise SystemExit("The Slack process is already running.")
        while True:
            s = _load()
            if s.get("on") and s.get("bot_token"):
                # No retry inside the library: it could post a message twice.
                bot = Bot(client(s["bot_token"]))
                _serve(bot, SocketModeClient, s["bot_token"], s["app_token"])
            time.sleep(TICK)


def _note(problem):
    """For `status`, `doctor` and the settings page."""
    if _load().get("problem") != problem:
        _save(problem=problem)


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
