"""The Microsoft Teams process, a preview: one linked person in the one-to-one chat with the bot, and the channels and
group chats of teams_places.py; a client of the local /api.

Microsoft Teams delivers over sockets that Microsoft's SDK opens from here. The SDK runs in a thread of its own and only fills a
queue; one thread does all the work, so messages are handled in order. Microsoft Teams keeps nothing for later: what is sent while
no socket is open is lost.
"""
import asyncio
import base64
import contextlib
import functools
import logging
import os
import queue
import re
import threading
import time
import urllib.parse

from . import deskdoor, door
from .project_channel import ProjectChannel
from .teams_places import Places

log = logging.getLogger("openteam.teams")

TICK = 2.0             # seconds between looks at the daemon
EDIT_EVERY = 3.0       # least seconds between edits of a progress message
PART, PARTS = 10_000, 3  # characters per message, messages per reply; Microsoft Teams takes about 80 KB in UTF-16
CONNECT_S = 45         # the SDK gives up on a first connection after 30
INLINE = 1_000_000     # a picture up to this size goes inside a message; other files need more than a bot like this has
FILE_HOSTS = (".sharepoint.com", ".sharepoint-df.com", ".sharepoint.us")   # where Microsoft Teams keeps what a person attaches
FILE_INFO = "application/vnd.microsoft.teams.file.download.info"

LIMITS = """This is a preview:
• Microsoft calls this way of connecting ("socket mode") a public preview, and recommends it for development and testing only.
• A message sent while your computer is asleep, off or offline is not delivered later. Send it again.
• It needs a Microsoft 365 work or school account that may upload custom apps. An administrator may have to allow that.
• The team has one name here, so a member's name stands in bold above what it says."""
HELP = """Send me a task. The replies to it are a conversation with your team.
• The lead of the team reads it and asks others if it helps. Reply to go on or to answer a question.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@team` to the lead. Several names ask each of them.
• `project NAME` chooses the folder for new conversations and starts a new one. `project none` works without a folder.
• `my-app: why does the login test fail?` starts a new conversation in the project my-app.
• Where Microsoft Teams has no threads in this chat, the whole chat is one conversation. Quote an older message of mine to go on with that one.
• `remember: ` and a sentence keeps it for every member and every later conversation.
• `done 3: what came out` ticks off a task that the team left for you.
• `rooms` lists recent rooms, and `status` shows what is running. In a conversation it shows that one.
• `stop` stops the work of this conversation.
• `projects` lists the projects you can name.
Attach a file to your message and the team reads it. A pasted picture has to be attached as a file.

""" + LIMITS
ADMIN = """I would like to use a small private Microsoft Teams app, a bot that only I talk to. It runs on my own computer and connects out to
Microsoft on port 443. It has no public endpoint, requests no Microsoft Graph permissions and no single sign-on, and is not
published to the store. Its replies can quote files from my own projects, and they are stored in Microsoft Teams like any chat message.
I need three things:
1. To upload one custom app for my own account: "Upload custom apps" in an app setup policy assigned to me, and "Let users
   interact with custom apps in preview" in the org-wide app settings. If you prefer, I send you the app package, you upload it
   in the Microsoft Teams admin center and allow it for my account only.
2. To register one Microsoft Entra application with a client secret (Microsoft's Teams developer CLI does this), or that you
   create it and give me the application id, the tenant id and the secret.
3. If outgoing traffic is filtered: HTTPS and WebSocket to login.microsoftonline.com, *.botapi.skype.com,
   *.service.signalr.net and smba.trafficmanager.net.
The bot uses the "socket mode" delivery method, which Microsoft lists as a public preview."""

_store = door.Store("teams")
_load, _save, _only_one = _store.load, _store.save, _store.only_one


# ---- text ----------------------------------------------------------------------------------------------------

def _plain(activity, bot="@team"):
    """What the person typed. A mention of the bot is `@team`; one of a person must not be taken for a member's name."""
    text, me = activity.text or "", getattr(activity.recipient, "id", None)
    for entity in activity.entities or []:
        if entity.type == "mention" and entity.text and entity.mentioned.id == me:
            text = text.replace(entity.text, bot)
    text = re.sub(r"<at[^>]*>.*?</at>", "(a person)", text, flags=re.S)
    text = re.sub(r"<quoted [^>]*/>", "", text)
    return text.replace("&nbsp;", " ").replace("\xa0", " ").strip()


# A link shows its real target and an image is not loaded, also where Microsoft Teams and we disagree on what is code.
_LINK = re.compile(r"\]\((?=\s*<?(?:[a-z][\w+.-]*:|//|www\.))", re.I)
_TARGET = re.compile(r"^(\s*\[[^\]]+\]):", re.M)


def _style(line, code):
    if code:
        return _TARGET.sub(r"\1 :", _LINK.sub("] (", line))
    done = []
    for number, piece in enumerate(re.split(r"((?<![\\`])(`+)(?!`).+?(?<!`)\2(?!`))", line)):
        if number % 3 == 0:                # text; 1 is a code span and 2 its marks
            piece = re.sub(r"!?\[([^\[\]]+)\]\((\S+?)\)", r"\1 (\2)", piece)
            piece = re.sub(r"\[(?![ xX]\] )", r"\\[", piece)
            piece = piece.replace("&", "&amp;").replace("<", "&lt;").replace("$", r"\$")
        elif number % 3 == 1:
            piece = _LINK.sub("] (", piece)
        else:
            continue
        done.append(piece)
    line = "".join(done)
    return line + "  " if line.strip() else line       # a line ends where the writer ended it


def adaptive(card):
    """An Adaptive Card. Every word is a TextRun, which is shown as it is: no formatting and no hidden link."""
    def block(text, **more):
        return {"type": "RichTextBlock", "inlines": [{"type": "TextRun", "text": text or " ", **more}]}
    plain = [re.sub(r"^_(.*)_$", r"\1", line.replace("**", "").replace("`", "'")) for line in card["text"].split("\n")]
    body = [block(line) for line in plain if line.strip()]
    if card["code"]:
        body.append({"type": "Container", "style": "emphasis",
                     "items": [block(line, fontType="Monospace") for line in card["code"].split("\n")]})
    if card["foot"]:
        body.append(block(card["foot"], isSubtle=True))
    styles = {"primary": "positive", "danger": "destructive"}
    actions = [{"type": "Action.Submit", "title": label[:80], "data": {"openteam": data},
                **({"style": styles[style]} if style else {})} for label, data, style in card["buttons"]]
    content = {"type": "AdaptiveCard", "version": "1.4", "body": body, **({"actions": actions} if actions else {})}
    return [{"content_type": "application/vnd.microsoft.card.adaptive", "content": content}]


def to_teams(text):
    """Markdown to a list of Microsoft Teams messages in "extendedmarkdown". Nothing an agent writes can hide where a link goes."""
    return door.pages(text, _style, PART, PARTS, PART // 2, "\n\n_Shortened. The rest is on the OpenTeam page on your computer._")


# ---- the connection ------------------------------------------------------------------------------------------

class Offline(Exception):
    """There is no connection to Microsoft Teams now."""


def _status(e):
    return getattr(getattr(e, "response", None), "status_code", None)


def _reason(e):
    code = getattr(e, "status_code", None)
    if code == 401 or type(e) is ValueError and re.fullmatch(r"\w+", str(e)):
        return f"Microsoft did not accept the application id, tenant id or secret ({code or e})."
    if code == 403:
        return ("Microsoft refused socket mode for this bot (403): it is not turned on in the bot's registration, or it is "
                "not available for your organization yet.")
    return f"{type(e).__name__}: {e}"[:500]


def _later(e):
    """Seconds to wait before trying again, or None if this error is final."""
    status = _status(e)
    if status is None:                     # the network, or no token for the bot (a plain ValueError)
        near = isinstance(e, (Offline, OSError)) or type(e).__module__.partition(".")[0] in ("httpx", "httpx2", "httpcore", "httpcore2")
        return 15 if near else 60 if type(e) is ValueError else None
    if status not in (401, 408, 412, 429) and status < 500:
        return None
    wait = str((getattr(e.response, "headers", None) or {}).get("Retry-After", ""))
    return int(wait) if wait.isdigit() else 60


def _unsure(e):
    """Whether the message may have been posted although the call failed."""
    status = _status(e)
    return status >= 500 if status else type(e).__name__ in ("TimeoutError", "ReadTimeout", "WriteTimeout", "ReadError", "WriteError",
                                                             "RemoteProtocolError")


class Connection:
    """Microsoft's SDK on a thread and event loop of its own, used through plain calls."""

    def __init__(self, sdk, client_id, tenant_id, secret, heard):
        self.sdk, self.options, self.heard = sdk, {"client_id": client_id, "tenant_id": tenant_id, "client_secret": secret}, heard
        self.up, self.over = threading.Event(), threading.Event()
        self.app = self.loop = self.problem = None
        self.ready = set()
        self.missed = True                 # something may have been written while no socket was open
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception as e:
            self.problem = self.problem or _reason(e)
        finally:
            self.up.clear()
            self.over.set()

    async def _serve(self):
        App, ClientOptions, _ = self.sdk
        self.loop = asyncio.get_running_loop()
        app = App(**self.options, socket_mode=True, client=ClientOptions(timeout=15))

        async def hear(ctx):               # answers Microsoft Teams at once; the work comes later
            self.heard(ctx.activity)

        def ready(event):
            self.ready.add(event.geo)
            if self.ready >= set(app.socket_mode.geo_list):
                self.problem = None
                self.up.set()

        def lost(event):
            self.ready.discard(event.geo)
            self.up.clear()
            self.missed = True
            self.problem = _reason(event.error) if event.error else "The connection to Microsoft was lost."
            if event.terminal:             # the SDK does not try this one again
                self.loop.create_task(app.stop())
        app.on_message(hear)
        app.on_conversation_update(hear)
        app.socket_mode.events.on("ready", ready)
        app.socket_mode.events.on("disconnected", lost)
        self.app = app
        await app.start()

    def stop(self):
        if self.app and not self.over.is_set():
            with contextlib.suppress(Exception):
                asyncio.run_coroutine_threadsafe(self.app.stop(), self.loop).result(10)
        self.over.wait(10)

    def _call(self, make):
        if not self.up.is_set():
            raise Offline("no connection to Microsoft Teams")
        call = asyncio.run_coroutine_threadsafe(make(), self.loop)
        try:
            return call.result(40)
        finally:
            call.cancel()

    def send(self, chat, text, service_url, thread=None, replace=None, attachments=None, entities=None):
        """Post a message, or replace one of ours. Returns its id."""
        def make():
            message = self.sdk[2](text=text, text_format="extendedmarkdown", id=replace,
                                  **({"attachments": attachments} if attachments else {}), **({"entities": entities} if entities else {}))
            if thread and not replace:
                return self.app.reply(chat, thread, message, service_url=service_url)
            return self.app.send(chat, message, service_url=service_url)
        return self._call(make).id

    def team(self, ident, service_url):
        """(what a team is, its channels)"""
        async def ask():
            teams = self.app.api.clone(service_url=service_url).teams
            return await teams.get_by_id(ident), await teams.get_conversations(ident)
        return self._call(ask)


# ---- the bot -------------------------------------------------------------------------------------------------

class Bot(Places, ProjectChannel, door.Bot):
    """A chat with threads has one conversation per thread, as in Slack. Threads in one-to-one chats are a preview of
    their own that many accounts do not have: there the chat is one conversation, `current`, until a new one starts.
    `flat` in the saved state says so: "absent" when messages name no thread, "refused" when Microsoft Teams took no reply in one."""
    name, help, store, called = "teams", HELP, _store, "@OpenTeam"
    most_upload = INLINE
    edit_every = property(lambda self: EDIT_EVERY)

    def __init__(self, connection=None):
        super().__init__()
        self.connection = connection
        self.desk = deskdoor.Link(self)    # channel agents
        self.inbox = queue.Queue()
        self.quiet_until = 0.0

    def ref(self, channel, thread):
        return f"{channel};messageid={thread}"

    def place(self, ref):
        channel, _, thread = ref.partition(";messageid=")
        return channel, thread or None

    def step(self, wait=None):
        activity = None
        with contextlib.suppress(queue.Empty):
            activity = self.inbox.get(timeout=TICK if wait is None else wait)
        if not _load().get("on"):
            return
        with contextlib.suppress(door.Down):
            self.catch_up()                # before anything newer
        if activity is not None:
            try:
                self.handle(activity)
            except door.Down:              # a channel agent has to get it
                self.inbox.put(activity)
            except Exception as e:         # one odd message does not end the process
                log.warning("a message was not understood: %s", _reason(e))
        if not self.connection.up.is_set() or time.time() < self.quiet_until:
            return
        try:
            self.progress()
            self.deliver()
            self.desk.deliver()
            self.look_around()
        except door.Down as e:
            log.warning("the daemon does not answer: %s", e)
        except Exception as e:
            self.quiet_until = time.time() + (_later(e) or 5)
            log.warning("Microsoft Teams: %s", _reason(e))

    # ---- incoming

    def handle(self, activity):
        s, data, seen = _load(), activity.channel_data, activity.id
        if str(activity.service_url).startswith("https://"):
            if activity.type == "conversationUpdate":
                return self.moved(s, activity)
            if activity.conversation.conversation_type in ("channel", "groupChat"):
                return self.in_place(s, activity)
        tenants = {t for t in (activity.conversation.tenant_id, data and data.tenant and data.tenant.id) if t}
        user, chat = activity.from_.aad_object_id, data and data.chat and data.chat.id or activity.conversation.id
        if (not s.get("on") or not user or not seen or tenants != {s.get("tenant_id")} or seen in s.get("seen", [])
                or activity.conversation.conversation_type != "personal" or not str(activity.service_url).startswith("https://")):
            return
        who = {"user": user, "channel": chat, "service_url": activity.service_url}
        link, text, code = s.get("link") or {}, _plain(activity), None
        value = getattr(activity, "value", None)
        if isinstance(value, dict) and value.get("openteam"):
            return self.pressed(who, link, seen, value["openteam"])
        attached = [a for a in activity.attachments or [] if (a.content_type or "") != "text/html"]   # that one repeats the text
        if any(a.content_type != FILE_INFO for a in attached):
            text = None
        elif not attached:
            code = door.link_code(text)
        if code:
            return self.link(who, link, seen, code)
        if link.get("user") != user:
            return
        if link != who:                    # the same person; Microsoft Teams moved the chat
            _save(link=who)
        _save(seen=[*s.get("seen", []), seen][-500:])      # before the work: Microsoft Teams may send a message twice
        root = data and data.reply_chain and data.reply_chain.id
        flat = "absent" if not root else None if root != seen or s.get("flat") == "absent" else s.get("flat")
        if flat != s.get("flat"):          # a message in a thread, or one that names its thread, shows that there are threads
            s = _save(flat=flat)
        self.attempt(lambda: self.take(s, chat, root, seen, text, activity, attached), chat, root or seen)

    def pressed(self, who, link, seen, data):
        """A button of a card: Microsoft Teams hands it over as a message with a value."""
        if link.get("user") != who["user"]:
            note = "Only the person who linked OpenTeam can answer this."
        else:
            _save(seen=[*_load().get("seen", []), seen][-500:])
            note = self.press(data, who["channel"])
        if note:
            try:
                self.connection.send(who["channel"], to_teams(note)[0], who["service_url"])
            except Exception as e:
                log.warning("could not reply: %s", _reason(e))

    def link(self, who, link, seen, code):
        """One person, by the code shown on the computer. Strangers get no reply unless a code is waiting."""
        right = self.store.try_code(code)
        if right:
            _save(link=who, code=None, seen=[seen], progress={}, posts={}, current=None, project=None, flat=None, cards={})
            text = "Linked. Only you can use me.\n\n" + HELP
        elif right is False or link.get("user") == who["user"]:
            text = "That code is not valid or has expired. `openteam teams setup` on your computer shows a new one."
        else:
            return
        try:
            for part in to_teams(text):
                self.connection.send(who["channel"], part, who["service_url"])
        except Exception as e:
            log.warning("could not reply: %s", _reason(e))

    def take(self, s, chat, root, seen, text, activity, attached=()):
        """Find the conversation a message belongs to, and pass it on."""
        if text is None:
            return self.say(chat, "I could not read what came with that, so nothing was run. Attach it as a file (the paperclip), "
                                  "or send the task as text.", root)
        if not text and not attached:
            return True
        text = text or "Please look at the attached file."
        choice = re.fullmatch(r"(?:@(?:team|crew)\s+)?project\s+`?([\w.-]+)`?", text, re.I)
        if choice:
            return self.choose(chat, root, choice[1])
        posts = s.get("posts", {})
        quoted = next((posts[q] for q in (e.quoted_reply.message_id for e in activity.entities or [] if e.type == "quotedReply")
                       if q in posts), None)
        if root and root != seen:
            thread, new = root, False
        elif quoted:
            thread, new = quoted, False
        elif not s.get("flat"):
            thread, new = root, True
        else:                              # no threads here: the chat goes on with its current conversation
            fresh = not s.get("current") or door.before_colon(text, self.projects())[0]
            thread, new = (seen, True) if fresh else (s["current"], False)
        ids = self.receive_files([(a.name or "file", None, functools.partial(self.fetch_file, a)) for a in attached])
        return self.act(chat, thread, seen, text, new, usual=s.get("project"), files=ids)

    def fetch_file(self, attachment):
        content = attachment.content if isinstance(attachment.content, dict) else {}
        url = urllib.parse.urlsplit(str(content.get("downloadUrl") or ""))
        if url.scheme != "https" or not (url.hostname or "").endswith(FILE_HOSTS):
            raise door.Refused("That file is not kept by Microsoft 365, so I did not fetch it.")
        return door.download(url.geturl())[0]      # the address is its own permission

    def choose(self, chat, root, wanted):
        known = {n.lower(): n for n in self.projects()}
        name = known.get(wanted.lower())
        if not name and wanted.lower() != "none":
            raise door.Refused(f"There is no project `{wanted}`. Projects: {', '.join(known.values()) or 'none; add one on your computer'}.")
        _save(project=name, current=None)
        return self.say(chat, (f"New conversations now work in the project `{name}`." if name else
                               "New conversations now work without a project: the team can talk, but reads no files.")
                        + " Your next message starts one.", root)

    def began(self, channel, thread):
        _save(current=thread)

    def typed(self, activity, bot):
        return _plain(activity, bot)

    # ---- outgoing

    def drawn(self, card):
        return adaptive({**card, "text": re.sub(r"^\*([^*\n]+)\*", r"\1", card["text"])})

    def post(self, channel, thread, text, attachments=None):
        text, place = self.checked(text), self.place_of(channel)
        if place:
            return self.post_here(place, channel, thread, text, attachments)
        where = _load()["link"]["service_url"]
        more = {"attachments": attachments} if attachments else {}
        sent = refused = None
        if thread and not _load().get("flat"):
            try:
                sent = self.connection.send(channel, text, where, thread=thread, **more)
            except Exception as e:
                if _status(e) not in (400, 403, 404):
                    raise
                refused = e                # no threads in this chat, or the first message was deleted
        if sent is None:
            sent = self.connection.send(channel, text, where, **more)
            if _status(refused) in (400, 403):
                log.warning("this chat takes no replies in a thread: %s", _reason(refused))
                _save(flat="refused")
        posts = {**_load().get("posts", {}), sent: thread or sent}
        _save(posts=dict(list(posts.items())[-300:]))
        return sent

    def place_of(self, channel):
        """What is known of a channel or group chat; None for the one-to-one chat."""
        s = _load()
        if channel == (s.get("link") or {}).get("channel"):
            return None
        found = (s.get("places") or {}).get(channel)
        if not found:
            raise door.Refused("OpenTeam is not in that channel any more.")
        return found

    def edit(self, channel, ts, text):
        self.connection.send(channel, self.checked(text), (self.place_of(channel) or _load()["link"])["service_url"], replace=ts)

    def post_card(self, channel, thread, card):
        place = self.place_of(channel)
        return self.card_here(place, channel, thread, card) if place else self.post(channel, thread, "", attachments=adaptive(card))

    def edit_card(self, channel, ts, card):
        place = self.place_of(channel)
        if place:
            return self.change_here(place, channel, ts, card)
        self.connection.send(channel, "", _load()["link"]["service_url"], replace=ts, attachments=adaptive(card))

    def upload_file(self, channel, thread, name, kind, data):
        if kind not in ("image/png", "image/jpeg", "image/gif") or len(data) > INLINE:
            return False
        url = f"data:{kind};base64,{base64.b64encode(data).decode()}"
        self.post(channel, thread, "", attachments=[{"content_type": kind, "content_url": url, "name": name}])
        return True

    def parts(self, text):
        return to_teams(text)

    def later(self, e):
        return _later(e)

    def reason(self, e):
        return _reason(e)

    def known(self, channel):
        s = _load()
        return channel == s["link"]["channel"] or channel in (s.get("channels") or {})

    def post_delivery(self, d, channel, thread):
        text = door.flat_tables(self.wording(d, thread, "Reply to answer."))
        if d["kind"] == "said":
            text = f"**{d['sender']}**\n\n{text}"
        # Microsoft Teams cannot be asked what arrived. After an attempt that broke off, what was surely posted is not posted again,
        # and the part whose outcome is unknown is posted with a word about it.
        before = _load().get("posting") or {}
        sent, unsure = (before["sent"], before["unsure"]) if before.get("id") == d["id"] else ([], False)
        for part in to_teams(text)[len(sent):]:
            if unsure:
                part = "_You may have this message already._\n\n" + part
            _save(posting={"id": d["id"], "sent": sent, "unsure": True})
            try:
                sent = [*sent, self.post(channel, thread or (sent[0] if sent else None), part)]
            except Exception as e:
                _save(posting={"id": d["id"], "sent": sent, "unsure": unsure or _unsure(e)})
                raise
            unsure = False
            _save(posting={"id": d["id"], "sent": sent, "unsure": False})
        return sent[0]


# ---- commands ------------------------------------------------------------------------------------------------

def _sdk():
    before = dict(os.environ)
    try:
        from microsoft_teams.api import MessageActivityInput
        from microsoft_teams.apps import App
        from microsoft_teams.common import ClientOptions
    except ImportError:
        raise SystemExit("Microsoft Teams needs one more package. Install it with: pip install 'openteam[teams]'") from None
    finally:                               # the SDK loads the .env file of whatever folder this runs in
        for name in set(os.environ) - set(before):
            del os.environ[name]
    return App, ClientOptions, MessageActivityInput


def setup():
    """Ask for the bot's three values, connect once to check them, and show a one-time link code."""
    from getpass import getpass
    sdk, s = _sdk(), _load()
    print(LIMITS + "\n")
    if not s.get("client_secret"):
        print("1. Install Microsoft's Teams CLI (it needs Node.js 22.12 or later) and sign in with your work or school account:\n\n"
              '   npm install -g "@microsoft/teams.cli@>=3.1.0"\n   teams login\n\n'
              '   It says whether you may upload custom apps ("Sideloading"). If not, send your administrator the text below.\n\n'
              "2. Create the bot:\n\n   teams app create --name OpenTeam --messaging-mode socket --sign-in-audience myOrg\n\n"
              "   It prints CLIENT_ID, CLIENT_SECRET and TENANT_ID, and a link that installs the app in Microsoft Teams.\n\n"
              "For your administrator, if you need one:\n\n" + ADMIN + "\n")
    values = {}
    for key, label, ask in (("client_id", "CLIENT_ID", input), ("tenant_id", "TENANT_ID", input), ("client_secret", "CLIENT_SECRET", getpass)):
        keep = " (Enter keeps the saved one)" if s.get(key) else ""
        values[key] = ask(f"{label}{keep}: ").strip() or s.get(key, "")
    print("Connecting to Microsoft to check them. This can take half a minute.")
    try:
        done = connect(**values, sdk=sdk)
    except door.Refused as e:
        raise SystemExit(str(e)) from None
    print("\nThe bot can connect. The values are saved for this user only.\nRun `openteam teams on` if it is not running yet. Then "
          f"open the chat with OpenTeam in Microsoft Teams and send it this within ten minutes:\n\n   link {done['code']}\n")


def connect(client_id, tenant_id, client_secret, sdk=None):
    """Connect once with the bot's three values and save them. Returns {code}. Raises door.Refused with words for
    the person."""
    s = _load()
    values = {"client_id": str(client_id or "").strip().lower(), "tenant_id": str(tenant_id or "").strip().lower(),
              "client_secret": str(client_secret or "").strip()}
    for key in ("client_id", "tenant_id"):
        if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", values[key]):
            raise door.Refused(f"That does not look right: {key.upper()} has the form 00000000-0000-0000-0000-000000000000.")
    if not values["client_secret"]:
        raise door.Refused("CLIENT_SECRET is needed.")
    if sdk is None:
        try:
            sdk = _sdk()
        except SystemExit as e:
            raise door.Refused(str(e)) from None
    connection = Connection(sdk, values["client_id"], values["tenant_id"], values["client_secret"], lambda activity: None)
    try:
        end = time.time() + CONNECT_S
        while not connection.up.is_set() and not connection.over.is_set() and time.time() < end:
            time.sleep(0.05)
        if not connection.up.is_set():
            raise door.Refused(f"The bot could not connect. {connection.problem or 'Microsoft did not answer in time.'}\nNothing was saved.")
    finally:
        connection.stop()
    code, waiting = door.new_code()
    same = all(s.get(k) == values[k] for k in ("client_id", "tenant_id"))
    _save(**values, on=True, code=waiting, problem=None, link=s.get("link") if same else None,
          **({} if same else {"channels": {}, "places": {}, "in_teams": {}, "people": {}, "desk_at": {}}))
    return {"code": code}


def link_status():
    return {**_store.status("client_secret"), "problem": _load().get("problem")}


def on():
    if not _load().get("on"):
        _save(on=True, flat=None)       # maybe the account has threads by now


def off():
    _save(on=False)


def run():
    """Stay connected until stopped. Survives sleep, network loss and restarts of the daemon."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    sdk = _sdk()
    with _only_one() as free:
        if not free:
            raise SystemExit("The Microsoft Teams process is already running.")
        while True:
            s = _load()
            if s.get("on") and s.get("client_secret"):
                _serve(sdk, s["client_id"], s["tenant_id"], s["client_secret"])
            time.sleep(TICK)


def _serve(sdk, client_id, tenant_id, secret, pause=30):
    """Until Microsoft Teams is turned off or the values change. The SDK reconnects by itself; when it gives up, it is started anew."""
    def current():
        s = _load()
        return s.get("on") and (s.get("client_id"), s.get("tenant_id"), s.get("client_secret")) == (client_id, tenant_id, secret)

    bot = Bot()
    while current():
        bot.connection = connection = Connection(sdk, client_id, tenant_id, secret, bot.inbox.put)
        try:
            while current() and not connection.over.is_set():
                bot.step()
                _note(None if connection.up.is_set() else connection.problem or "Connecting to Microsoft.")
        finally:
            connection.stop()
        if current():
            _note(connection.problem or "The connection to Microsoft ended.")
            again = time.time() + pause
            while current() and time.time() < again:
                time.sleep(TICK)


def _note(problem):
    """For `status` and `doctor`."""
    if _load().get("problem") != problem:
        _save(problem=problem)
        if problem:
            log.warning("%s", problem)
