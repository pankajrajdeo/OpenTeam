"""The Telegram process: one linked person in the private chat with their own bot; a client of the local /api.

It asks Telegram for messages (long polling, no public address) and needs only the standard library. One thread does all
the work, so messages are handled in order; a poll lasts TICK at most, so posts are not held up. Telegram keeps what it
was sent for 24 hours, so a message sent while the computer sleeps is handled when it wakes.

A conversation is named `BOT-MESSAGE`, after the message it began with: the bot's id keeps two bots apart, whose message
numbers start alike. A private chat has no threads here, so `posts` says which conversation each message belongs to.
"""
import contextlib
import functools
import html
import json
import logging
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from . import deskdoor, door
from .calls import Down, Refused, download, multipart
from .formatting import before_colon, flat_tables, pages
from .saved import Store, link_code, new_code

log = logging.getLogger("openteam.telegram")

API = "https://api.telegram.org"
TICK = 2               # seconds a poll may wait, and so the longest a post waits for one
EDIT_EVERY = 3.0       # least seconds between edits of a progress message
PART, PARTS = 3900, 3  # UTF-16 units per message (Telegram takes 4096), messages per reply
HOURS = 4              # a new message goes on with the latest conversation if that is younger than this
TOKEN = re.compile(r"\d{3,}:[A-Za-z0-9_-]{30,}")
COMMANDS = {"new": "Start a new conversation", "status": "What is running", "stop": "Stop work",
            "pause": "Pause everything",
            "conversations": "Recent conversations", "projects": "The projects you can name", "help": "How to use this bot"}

HELP = """Send me a task.
• The lead of the team reads it and asks others if it helps.
• Reply to a message to go on with its conversation. A message that is not a reply goes on with the latest one, if that is less than 4 hours old.
• /new and a task, or `new: ` and a task, starts another conversation.
• `my-app: why does the login test fail?` starts a new one in the project my-app.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@team` to the lead. Several names ask each of them.
• /status shows what is running, and /stop stops it. Sent as a reply, they mean that conversation.
• `remember: ` and a sentence keeps it for every member and every later conversation.
• `pause` pauses everything OpenTeam does, and `go on` lets it go on.
• `done 3: what came out` ticks off a task that the team left for you.
• /conversations lists recent conversations, and /projects the projects you can name.
Send a photo or a document and the team reads it; files they share come back here.
This chat is not end-to-end encrypted: it passes through Telegram's servers."""

_store = Store("telegram")
_load, _save, _only_one = _store.load, _store.save, _store.only_one
off = _store.off
_note = functools.partial(_store.note, log=log)


# ---- text ----------------------------------------------------------------------------------------------------

def _units(text):
    """The length as Telegram counts it."""
    return len(text.encode("utf-16-le", "replace")) // 2


def _inline(line):
    """One line of Markdown as Telegram HTML. Bold and code never contain each other, as Telegram wants."""
    line = re.sub(r"!?\[([^\[\]]+)\]\((\S+?)\)", r"\1 (\2)", line)       # the real target stays visible
    done = []
    for number, piece in enumerate(re.split(r"`([^`\n]+)`", line)):
        piece = html.escape(piece, quote=False)
        done.append(f"<code>{piece}</code>" if number % 2 else re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"<b>\1</b>", piece))
    return "".join(done)


def to_html(text):
    """One message of Markdown as Telegram HTML. Everything the text itself holds is escaped."""
    done, code = [], None
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            if code is None:
                code = []
            else:
                done.append(f"<pre>{html.escape(chr(10).join(code), quote=False)}</pre>")
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        heading = re.match(r"#{1,6} +(.+?)[ #]*$", line)
        aside = re.fullmatch(r"_([^_].*)_", line)
        if heading:
            line = f"<b>{html.escape(heading[1].replace('**', '').replace('`', ''), quote=False)}</b>"
        elif aside:
            line = f"<i>{html.escape(aside[1], quote=False)}</i>"
        else:
            line = _inline(re.sub(r"^(\s*)[-*] +", r"\1• ", line))
        done.append(line)
    if code:
        done.append(f"<pre>{html.escape(chr(10).join(code), quote=False)}</pre>")
    return "\n".join(done)


def to_telegram(text):
    """Markdown cut into messages that fit. `to_html` formats each when it is sent."""
    return pages(text, lambda line, code: line, PART, PARTS, 1000,
                      "\n_Shortened. The rest is on the OpenTeam page on your computer._", size=_units)


# ---- Telegram ------------------------------------------------------------------------------------------------

class Failed(Exception):
    """A call to Telegram did not succeed. The token is part of the address, so nothing here may quote that."""

    def __init__(self, description, code=None, retry_after=None, unsure=False):
        super().__init__(_scrub(description))
        self.code, self.retry_after, self.unsure = code, retry_after, unsure


def _scrub(text):
    return TOKEN.sub("(token)", str(text))


def call(token, method, wait=15, upload=None, **params):
    """`upload` is (field, file name, bytes), for the methods that take a file."""
    data, kind = multipart(params, *upload) if upload else (json.dumps(params).encode(), "application/json")
    request = urllib.request.Request(f"{API}/bot{token}/{method}", data=data, headers={"Content-Type": kind})
    try:
        with urllib.request.urlopen(request, timeout=wait) as reply:
            answer = json.loads(reply.read())
        if answer["ok"]:
            return answer["result"]
        raise Failed(answer.get("description", "Telegram said no."), answer.get("error_code"))
    except Failed:
        raise
    except urllib.error.HTTPError as e:
        try:
            answer = json.loads(e.read())
            said, retry = str(answer["description"]), (answer.get("parameters") or {}).get("retry_after")
        except Exception:
            said, retry = f"Telegram answered {e.code}.", None
        raise Failed(said, e.code, retry, unsure=e.code >= 500) from None
    except Exception as e:
        # Unsure unless the request certainly never left: no such name, nobody listening, a certificate that is not trusted.
        unsent = isinstance(e, urllib.error.URLError) and isinstance(
            e.reason, (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError))
        said = getattr(e, "reason", e)
        raise Failed(f"Telegram cannot be reached: {type(said).__name__}: {said}"[:300], unsure=not unsent) from None


def _later(e):
    """Seconds to wait before trying again, or None if this error is final."""
    if not isinstance(e, Failed):
        return 5 if isinstance(e, OSError) else None
    if e.retry_after:
        return int(e.retry_after)
    if e.code is None:                                    # the network, or the Mac just woke
        return 5
    if e.code in (401, 404, 409):                         # the token or another program: the person has to act
        return 30
    return 10 if e.code == 429 or e.code >= 500 else None


def _problem(e):
    """What the person can do about it, or the error itself."""
    if e.code in (401, 404):
        return "Telegram did not accept the token. Run `openteam telegram setup` with the token that @BotFather shows now."
    if e.code == 409 and "webhook" in str(e).lower():
        return ("This bot sends its messages to a web address (a webhook) that another program set. Stop that program, or make "
                "a new bot for OpenTeam with @BotFather.")
    if e.code == 409:
        return ("Another program is reading this bot's messages, maybe OpenTeam on another computer. Stop it, or give this "
                "computer its own bot.")
    return _scrub(e)


# ---- the bot -------------------------------------------------------------------------------------------------

class Bot(door.Bot):
    name, help, store = "telegram", HELP, _store
    most_upload = 50_000_000                 # what a bot may send
    which_to_stop = "To stop one, reply /stop to a message of its conversation."
    edit_every = property(lambda self: EDIT_EVERY)

    def __init__(self, token):
        self.token = token
        self.quiet_until = 0.0     # no posts before this
        self.poll_after = 0.0      # no polls before this
        self.date = 0              # when the message in hand was written
        self.desk = deskdoor.Link(self)     # channel agents, in groups

    def call(self, method, **params):
        return call(self.token, method, **params)

    def step(self, wait=None):
        wait = TICK if wait is None else wait
        if not _load().get("on"):
            return time.sleep(wait)
        if time.time() < self.poll_after:
            time.sleep(wait)
        else:
            self.receive(int(wait))
        if time.time() < self.quiet_until or not _load().get("on"):
            return
        try:
            self.progress()
            self.deliver()
            self.desk.deliver()
        except Down as e:
            log.warning("OpenTeam does not answer: %s", e)
        except Exception as e:
            self.quiet_until = time.time() + (_later(e) or 5)
            log.warning("Telegram: %s", self.reason(e))

    # ---- incoming

    def receive(self, wait):
        """One poll. `offset` confirms what was handled; it is saved after each message, so none is run twice or lost."""
        s = _load()
        # After a week without any, Telegram numbers updates from a random place, which may be below the saved one.
        offset = s.get("offset", 0) if time.time() - s.get("offset_at", 0) < 6 * 86400 else 0
        try:
            updates = call(self.token, "getUpdates", wait=wait + 15, offset=offset, timeout=wait,
                           allowed_updates=["message", "callback_query"])
        except Failed as e:
            self.poll_after = time.time() + (_later(e) or 30)
            if e.code is None:
                self.quiet_until = self.poll_after
            return _note(_problem(e))
        _note(None)
        for update in updates:
            try:
                if update.get("message"):
                    self.handle(update["message"])
                elif update.get("callback_query"):
                    self.pressed(update["callback_query"])
            except Down as e:           # not confirmed: Telegram gives it again when the daemon is back
                self.poll_after = time.time() + 5
                return log.warning("OpenTeam does not answer: %s", e)
            except Exception as e:           # one odd message does not end the process
                log.warning("a message was not understood: %s: %s", type(e).__name__, self.reason(e))
            _save(offset=update["update_id"] + 1, offset_at=time.time())

    def handle(self, message):
        s = _load()
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        number, date = message.get("message_id"), message.get("date", 0)
        if chat.get("type") in ("group", "supergroup"):
            return self.group(s, message)
        if (not s.get("on") or chat.get("type") != "private" or sender.get("is_bot") or chat.get("id") != sender.get("id")
                or not number or date < s.get("since", 0) or number in s.get("seen", [])):
            return
        who = {"user": sender["id"], "channel": str(chat["id"])}
        text = (message.get("text") or "").strip()
        start = re.fullmatch(r"/start\s+(\w{4}-\w{4})", text)       # the link that setup shows sends this
        code = start[1].upper() if start else link_code(text)
        if code:
            self.link(s, who, number, date, code)
        elif (s.get("link") or {}) == who:
            self.date = date
            try:
                try:
                    self.take(s, who["channel"], message, text)
                except Refused as e:
                    self.say(who["channel"], str(e), f"{s['bot_id']}-{number}")
            except Down:
                raise
            except Exception as e:           # Telegram failed; the room itself is safe and its result still comes
                log.warning("could not reply: %s", self.reason(e))
        else:
            return
        _save(seen=[*_load().get("seen", []), number][-500:])

    def group(self, s, message):
        """A message in a group: only a channel agent reads it. The team never does."""
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        number, text = message.get("message_id"), message.get("text") or message.get("caption") or ""
        if not s.get("on") or sender.get("is_bot") or not number or not sender.get("id"):
            return
        watch = self.desk.refresh()
        if not (watch.get("learn") or str(chat.get("id")) in self.desk.channels()):
            return
        replied = message.get("reply_to_message") or {}
        name = f"@{s.get('bot') or ''}"
        mentioned = bool(s.get("bot")) and name.lower() in text.lower() or (replied.get("from") or {}).get("id") == s.get("bot_id")
        if s.get("bot"):
            text = re.sub(re.escape(name), "", text, flags=re.I).strip()
        self.api("POST", "/api/desk/door/message", channel=str(chat.get("id")), title=chat.get("title") or "", msg=str(number),
                 thread=str(replied.get("message_id") or number), user=str(sender["id"]), text=text, mentioned=bool(mentioned),
                 at=message.get("date", 0),
                 who=" ".join(filter(None, [sender.get("first_name"), sender.get("last_name")])))

    def pressed(self, query):
        """A button under a message. Only the linked person's counts."""
        s = _load()
        message = query.get("message") or {}
        chat = str((message.get("chat") or {}).get("id"))
        if s.get("on") and self.desk.ours(query.get("data")):      # who may decide is the channel agent's own list
            note = self.desk.press(query.get("data"), chat, (query.get("from") or {}).get("id"))
            with contextlib.suppress(Failed):
                self.call("answerCallbackQuery", callback_query_id=query.get("id"), **({"text": note[:200], "show_alert": True} if note else {}))
            return
        if not s.get("on") or not s.get("link"):
            return
        if (query.get("from") or {}).get("id") != s["link"]["user"] or chat != s["link"]["channel"]:
            note = "Only the person who linked OpenTeam can answer this."
        else:
            self.date = int(time.time())
            note = self.press(query.get("data"), chat)
        with contextlib.suppress(Failed):        # it also ends the waiting sign on the button
            self.call("answerCallbackQuery", callback_query_id=query.get("id"), **({"text": note[:200], "show_alert": True} if note else {}))

    def link(self, s, who, number, date, code):
        """One person, by the code shown on the computer. Nobody else gets a reply."""
        right = self.store.try_code(code)
        if right:
            _save(link=who, code=None, since=date, seen=[], progress={}, posts={}, current=None, posting=None, cards={})
            text = "Linked. Only you can use me.\n\n" + HELP
        elif s.get("link") == who:
            text = "That code is not valid or has expired. `openteam telegram setup` on your computer shows a new one."
        else:
            return
        try:
            self.say(who["channel"], text, None)
        except Exception as e:
            log.warning("could not reply: %s", self.reason(e))

    def take(self, s, chat, message, text):
        """Find the conversation a message belongs to, and pass it on."""
        number = message["message_id"]
        own = f"{s['bot_id']}-{number}"
        attached = self.attached(message)
        if attached:
            text = (message.get("caption") or "").strip()
        elif "text" not in message:
            return self.say(chat, "I read text, photos and documents, and ignored that. Send the task as text.", own)
        if message.get("forward_origin") or message.get("via_bot"):
            return self.say(chat, "That was forwarded or written by another bot, so I did not run it. Copy the text into a "
                                  "message of your own and say what to do with it.", own)
        new = re.match(r"(?:/new(?:@\w+)?(?=\s|$)|new:)\s*", text, re.I)
        if new:
            text = text[new.end():]
            if not text:
                _save(current=None)
                return self.say(chat, "Your next message starts a new conversation.", None)
        command = re.match(r"/(\w+)(?:@\w+)?(?=\s|$)", text)
        if command:
            name = command[1].lower()
            name = {"start": "help", "rooms": "conversations"}.get(name, name)
            if name not in COMMANDS:
                return self.say(chat, f"I do not know /{command[1]}. /help lists what I know.", None)
            text = name                      # words after a command are not a task
        if not text and not attached:
            return True
        text = text or "Please look at the attached file."
        replied = (message.get("reply_to_message") or {}).get("message_id")
        quoted = s.get("posts", {}).get(str(replied))
        current = s.get("current") or {}
        if new:
            thread, fresh = own, True
        elif re.sub(r"^@(?:team|crew)\s+", "", text.lower()).strip(" .!") in (*COMMANDS, "rooms"):
            thread, fresh = quoted, not quoted          # without a reply a command means all conversations
        elif quoted:
            thread, fresh = quoted, False
        elif (current.get("thread", "").startswith(f"{s['bot_id']}-") and self.date - current["at"] < HOURS * 3600
              and not before_colon(text, self.projects())[0]):
            thread, fresh = current["thread"], False
        else:
            thread, fresh = own, True
        if thread:
            self.remember(number, thread)
            with contextlib.suppress(Failed):           # "seen", also when a busy room posts nothing new
                self.call("setMessageReaction", chat_id=chat, message_id=number,
                          reaction=[{"type": "emoji", "emoji": "\N{EYES}"}])
        ids = self.receive_files([(name, size, functools.partial(self.fetch_file, ident)) for ident, name, size in attached])
        return self.act(chat, thread, own, text, fresh, files=ids)

    @staticmethod
    def attached(message):
        """[(file id, name, size)] of a message. A photo comes in several sizes: the last is the largest."""
        if message.get("forward_origin") or message.get("via_bot"):
            return []
        found = []
        photo = (message.get("photo") or [{}])[-1]
        if photo.get("file_id"):
            found.append((photo["file_id"], f"photo-{message['message_id']}.jpg", photo.get("file_size")))
        document = message.get("document") or {}
        if document.get("file_id"):
            found.append((document["file_id"], document.get("file_name") or "file", document.get("file_size")))
        return found

    def fetch_file(self, ident):
        try:
            path = self.call("getFile", file_id=ident)["file_path"]
            data, _ = download(f"{API}/file/bot{self.token}/{urllib.parse.quote(path)}")
        except Failed as e:
            if "too big" in str(e):
                raise Refused("That file is larger than 20 MB, which is the most Telegram hands to a bot.") from None
            raise
        except OSError as e:                      # the address holds the token
            raise Failed(f"Telegram cannot be reached: {type(e).__name__}") from None
        return data

    def began(self, channel, thread):
        _save(current={"thread": thread, "at": self.date})

    def remember(self, number, thread):
        posts = {**_load().get("posts", {}), str(number): thread}
        _save(posts=dict(list(posts.items())[-1000:]))

    # ---- outgoing

    def formatted(self, method, text, **params):
        """With formatting; as plain text if Telegram cannot read that."""
        params["link_preview_options"] = {"is_disabled": True}
        try:
            return self.call(method, text=to_html(text), parse_mode="HTML", **params)
        except Failed as e:
            if e.code != 400 or not re.search(r"parse|entit|tag|too long", str(e), re.I):
                raise
            return self.call(method, text=text, **params)

    def desk_thread(self, ident):
        return f"{_load()['bot_id']}-{ident}"

    def post(self, channel, thread, text):
        """A message in a conversation quotes the message that began it."""
        root = None
        if thread and thread.startswith(f"{_load()['bot_id']}-"):
            root = int(thread.rpartition("-")[2])
        more = {"reply_parameters": {"message_id": root, "allow_sending_without_reply": True}} if root else {}
        sent = self.formatted("sendMessage", self.checked(text), chat_id=channel, **more)["message_id"]
        if thread:
            self.remember(sent, thread)
        return sent

    def edit(self, channel, ts, text):
        try:
            self.formatted("editMessageText", self.checked(text), chat_id=channel, message_id=ts)
        except Failed as e:
            if "not modified" not in str(e):
                raise

    def card_html(self, card):
        text = to_html(to_telegram(card["text"])[0])
        if card["code"]:
            text += f"\n<pre>{html.escape(card['code'], quote=False)}</pre>"
        if card["foot"]:
            text += "\n" + to_html(card["foot"])
        rows = [[{"text": label[:60], "callback_data": data} for label, data, _ in card["buttons"]]]
        if card["buttons"] and card["buttons"][0][1].startswith("q:"):
            rows = [[button] for button in rows[0]]       # choices stand under each other
        return {"text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
                "reply_markup": {"inline_keyboard": rows if card["buttons"] else []}}

    def post_card(self, channel, thread, card):
        root = int(thread.rpartition("-")[2]) if thread and thread.startswith(f"{_load()['bot_id']}-") else None
        more = {"reply_parameters": {"message_id": root, "allow_sending_without_reply": True}} if root else {}
        sent = self.call("sendMessage", chat_id=channel, **self.card_html(card), **more)["message_id"]
        self.remember(sent, thread or f"{_load()['bot_id']}-{sent}")
        return sent

    def edit_card(self, channel, ts, card):
        try:
            self.call("editMessageText", chat_id=channel, message_id=int(ts), **self.card_html(card))
        except Failed as e:
            if "not modified" not in str(e):
                raise

    def upload_file(self, channel, thread, name, kind, data):
        photo = kind in ("image/png", "image/jpeg", "image/webp") and len(data) <= 10_000_000
        method, field = ("sendPhoto", "photo") if photo else ("sendDocument", "document")
        root = int(thread.rpartition("-")[2]) if thread and thread.startswith(f"{_load()['bot_id']}-") else None
        more = {"reply_parameters": json.dumps({"message_id": root, "allow_sending_without_reply": True})} if root else {}
        try:
            sent = self.call(method, wait=120, upload=(field, name, data), chat_id=channel, **more)
        except Failed as e:
            if not photo or e.code != 400:            # a picture Telegram will not show goes as a document
                raise
            sent = self.call("sendDocument", wait=120, upload=("document", name, data), chat_id=channel, **more)
        if thread:
            self.remember(sent["message_id"], thread)
        return True

    def parts(self, text):
        return to_telegram(text)

    def later(self, e):
        return _later(e)

    def reason(self, e):
        return _scrub(e)

    def known(self, channel):
        return channel == _load()["link"]["channel"]

    def post_delivery(self, d, channel, thread):
        text = flat_tables(self.wording(d, thread, "Reply to answer."))
        if d["kind"] == "said":
            text = f"**{d['sender']}**\n\n{text}"
        # Telegram cannot be asked what arrived. After an attempt that broke off, what was surely posted is not posted
        # again, and the part whose outcome is unknown is posted with a word about it.
        before = _load().get("posting") or {}
        sent, unsure = (before["sent"], before["unsure"]) if before.get("id") == d["id"] else ([], False)
        for part in to_telegram(text)[len(sent):]:
            if unsure:
                part = "_You may have this message already._\n" + part
            _save(posting={"id": d["id"], "sent": sent, "unsure": True})
            try:
                new = self.post(channel, thread or (f"{_load()['bot_id']}-{sent[0]}" if sent else None), part)
            except Exception as e:
                _save(posting={"id": d["id"], "sent": sent, "unsure": unsure or getattr(e, "unsure", True)})
                raise
            sent, unsure = [*sent, new], False
            _save(posting={"id": d["id"], "sent": sent, "unsure": False})
        root = thread or f"{_load()['bot_id']}-{sent[0]}"
        for number in sent:
            self.remember(number, root)
        _save(current={"thread": root, "at": time.time()})      # what stands last in the chat is what you answer
        return sent[0]

    def ref_of_delivery(self, channel, first):
        return self.ref(channel, f"{_load()['bot_id']}-{first}")


# ---- commands ------------------------------------------------------------------------------------------------

def connect(token):
    """Check a token from @BotFather with Telegram and save it. Returns what the person needs to link:
    {bot, code, url, topics}. Used by `setup`, and fit for a page. Raises Refused with words for the person."""
    token, s = (token or "").strip(), _load()
    if not TOKEN.fullmatch(token):
        raise Refused("That does not look like a bot token. @BotFather shows it as numbers, a colon and letters.")
    try:
        me = call(token, "getMe")
        if call(token, "getWebhookInfo").get("url"):
            raise Refused(_problem(Failed("webhook", 409)) + " Nothing was saved.")
    except Failed as e:
        raise Refused(f"{_problem(e)} Nothing was saved.") from None
    with contextlib.suppress(Failed):         # only the menu in the app
        call(token, "setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS.items()])
    code, waiting = new_code()
    same = s.get("bot_id") == me["id"]
    _save(token=token, bot_id=me["id"], bot=me["username"], on=True, code=waiting, problem=None,
          since=s["since"] if same and s.get("on") else int(time.time()) - 60, link=s.get("link") if same else None,
          **({} if same else {"offset": 0, "seen": [], "posts": {}, "progress": {}, "current": None, "posting": None}))
    return {"bot": me["username"], "code": code, "url": f"https://t.me/{me['username']}?start={code}",
            "topics": bool(me.get("has_topics_enabled"))}


def setup():
    """Ask for the token, check it, and show a one-time link."""
    from getpass import getpass
    saved = _load().get("token", "")
    if not saved:
        print("1. In Telegram, open a chat with @BotFather (it has a blue check mark) and send /newbot.\n"
              "2. Choose a name, and a username that ends in bot. BotFather shows a token.\n")
    keep = " (Enter keeps the saved one)" if saved else ""
    try:
        done = connect(getpass(f"Bot token{keep}: ").strip() or saved)
    except Refused as e:
        raise SystemExit(str(e)) from None
    if done["topics"]:
        print("\nThis bot has topics turned on. Turn them off in @BotFather's Mini App: OpenTeam does not use them.")
    print(f"\nThe token works and is saved for this user only. Run `openteam telegram on` if it is not running yet.\n"
          f"Then, within ten minutes, open this link on your phone or computer and press Start:\n\n   {done['url']}\n\n"
          f"Or send @{done['bot']} this message:\n\n   link {done['code']}\n")


def link_status():
    return {**_store.status("token"), "problem": _load().get("problem")}


def on():
    if not _load().get("on"):
        _save(on=True, since=int(time.time()), problem=None)      # what was sent while it was off is never run


def run():
    """Poll until stopped. Survives sleep, network loss and restarts of the daemon."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    with _only_one() as free:
        if not free:
            raise SystemExit("The Telegram process is already running.")
        while True:
            s = _load()
            if s.get("on") and s.get("token"):
                _serve(s["token"])
            time.sleep(TICK)


def _serve(token):
    """Until Telegram is turned off or the token changes."""
    bot = Bot(token)
    while (s := _load()).get("on") and s.get("token") == token:
        bot.step()
