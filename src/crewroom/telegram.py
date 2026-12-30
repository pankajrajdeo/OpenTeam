"""The Telegram process: one linked person in the private chat with their own bot; a client of the local /api.

It asks Telegram for messages (long polling, no public address) and needs only the standard library. One thread does all
the work, so messages are handled in order; a poll lasts TICK at most, so posts are not held up. Telegram keeps what it
was sent for 24 hours, so a message sent while the computer sleeps is handled when it wakes.

A conversation is named `BOT-MESSAGE`, after the message it began with: the bot's id keeps two bots apart, whose message
numbers start alike. A private chat has no threads here, so `posts` says which conversation each message belongs to.
"""
import contextlib
import html
import json
import logging
import re
import socket
import ssl
import time
import urllib.error
import urllib.request

from . import door

log = logging.getLogger("crewroom.telegram")

API = "https://api.telegram.org"
TICK = 2               # seconds a poll may wait, and so the longest a post waits for one
EDIT_EVERY = 4.0       # least seconds between edits of a progress message
PART, PARTS = 3900, 3  # UTF-16 units per message (Telegram takes 4096), messages per reply
HOURS = 4              # a new message goes on with the latest conversation if that is younger than this
TOKEN = re.compile(r"\d{3,}:[A-Za-z0-9_-]{30,}")
COMMANDS = {"new": "Start a new conversation", "status": "What is running", "stop": "Stop work",
            "rooms": "Recent rooms", "projects": "The projects you can name", "help": "How to use this bot"}

HELP = """Send me a task.
• The lead of the crew reads it and asks others if it helps.
• Reply to a message to go on with its conversation. A message that is not a reply goes on with the latest one, if that is less than 4 hours old.
• /new and a task, or `new: ` and a task, starts another conversation.
• `my-app: why does the login test fail?` starts a new one in the project my-app.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@crew` to the lead. Several names ask each of them.
• /status shows what is running, and /stop stops it. Sent as a reply, they mean that conversation.
• /rooms lists recent rooms, and /projects the projects you can name.
I read text only. This chat is not end-to-end encrypted: it passes through Telegram's servers."""

_store = door.Store("telegram")
_load, _save, _only_one = _store.load, _store.save, _store.only_one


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
    return door.pages(text, lambda line, code: line, PART, PARTS, 1000,
                      "\n_Shortened. The rest is on the Crewroom page on your computer._", size=_units)


# ---- Telegram ------------------------------------------------------------------------------------------------

class Failed(Exception):
    """A call to Telegram did not succeed. The token is part of the address, so nothing here may quote that."""

    def __init__(self, description, code=None, retry_after=None, unsure=False):
        super().__init__(_scrub(description))
        self.code, self.retry_after, self.unsure = code, retry_after, unsure


def _scrub(text):
    return TOKEN.sub("(token)", str(text))


def call(token, method, wait=15, **params):
    request = urllib.request.Request(f"{API}/bot{token}/{method}", data=json.dumps(params).encode(),
                                     headers={"Content-Type": "application/json"})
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
        return "Telegram did not accept the token. Run `crewroom telegram setup` with the token that @BotFather shows now."
    if e.code == 409 and "webhook" in str(e).lower():
        return ("This bot sends its messages to a web address (a webhook) that another program set. Stop that program, or make "
                "a new bot for Crewroom with @BotFather.")
    if e.code == 409:
        return ("Another program is reading this bot's messages, maybe Crewroom on another computer. Stop it, or give this "
                "computer its own bot.")
    return _scrub(e)


# ---- the bot -------------------------------------------------------------------------------------------------

class Bot(door.Bot):
    name, help, store = "telegram", HELP, _store
    which_to_stop = "To stop one, reply /stop to a message of its conversation."
    edit_every = property(lambda self: EDIT_EVERY)

    def __init__(self, token):
        self.token = token
        self.quiet_until = 0.0     # no posts before this
        self.poll_after = 0.0      # no polls before this
        self.date = 0              # when the message in hand was written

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
        except door.Down as e:
            log.warning("the daemon does not answer: %s", e)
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
            updates = call(self.token, "getUpdates", wait=wait + 15, offset=offset, timeout=wait, allowed_updates=["message"])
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
            except door.Down as e:           # not confirmed: Telegram gives it again when the daemon is back
                self.poll_after = time.time() + 5
                return log.warning("the daemon does not answer: %s", e)
            except Exception as e:           # one odd message does not end the process
                log.warning("a message was not understood: %s: %s", type(e).__name__, self.reason(e))
            _save(offset=update["update_id"] + 1, offset_at=time.time())

    def handle(self, message):
        s = _load()
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        number, date = message.get("message_id"), message.get("date", 0)
        if (not s.get("on") or chat.get("type") != "private" or sender.get("is_bot") or chat.get("id") != sender.get("id")
                or not number or date < s.get("since", 0) or number in s.get("seen", [])):
            return
        who = {"user": sender["id"], "channel": str(chat["id"])}
        text = (message.get("text") or "").strip()
        start = re.fullmatch(r"/start\s+(\w{4}-\w{4})", text)       # the link that setup shows sends this
        code = start[1].upper() if start else door.link_code(text)
        if code:
            self.link(s, who, number, date, code)
        elif (s.get("link") or {}) == who:
            self.date = date
            try:
                try:
                    self.take(s, who["channel"], message, text)
                except door.Refused as e:
                    self.say(who["channel"], str(e), f"{s['bot_id']}-{number}")
            except door.Down:
                raise
            except Exception as e:           # Telegram failed; the room itself is safe and its result still comes
                log.warning("could not reply: %s", self.reason(e))
        else:
            return
        _save(seen=[*_load().get("seen", []), number][-500:])

    def link(self, s, who, number, date, code):
        """One person, by the code shown on the computer. Nobody else gets a reply."""
        right = self.store.try_code(code)
        if right:
            _save(link=who, code=None, since=date, seen=[], progress={}, posts={}, current=None, posting=None)
            text = "Linked. Only you can use me.\n\n" + HELP
        elif s.get("link") == who:
            text = "That code is not valid or has expired. `crewroom telegram setup` on your computer shows a new one."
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
        if "text" not in message:
            return self.say(chat, "I read text only and ignored that. Send the task as text.", own)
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
            name = "help" if command[1].lower() == "start" else command[1].lower()
            if name not in COMMANDS:
                return self.say(chat, f"I do not know /{command[1]}. /help lists what I know.", None)
            text = name                      # words after a command are not a task
        if not text:
            return True
        replied = (message.get("reply_to_message") or {}).get("message_id")
        quoted = s.get("posts", {}).get(str(replied))
        current = s.get("current") or {}
        if new:
            thread, fresh = own, True
        elif re.sub(r"^@crew\s+", "", text.lower()).strip(" .!") in COMMANDS:
            thread, fresh = quoted, not quoted          # without a reply a command means all rooms
        elif quoted:
            thread, fresh = quoted, False
        elif (current.get("thread", "").startswith(f"{s['bot_id']}-") and self.date - current["at"] < HOURS * 3600
              and not door.before_colon(text, self.projects())[0]):
            thread, fresh = current["thread"], False
        else:
            thread, fresh = own, True
        if thread:
            self.remember(number, thread)
            with contextlib.suppress(Failed):           # "seen", also when a busy room posts nothing new
                self.call("setMessageReaction", chat_id=chat, message_id=number,
                          reaction=[{"type": "emoji", "emoji": "\N{EYES}"}])
        return self.act(chat, thread, own, text, fresh)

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

    def parts(self, text):
        return to_telegram(text)

    def later(self, e):
        return _later(e)

    def reason(self, e):
        return _scrub(e)

    def known(self, channel):
        return channel == _load()["link"]["channel"]

    def post_delivery(self, d, channel, thread):
        text = self.wording(d, thread, "Reply to answer.")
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
    {bot, code, url, topics}. Used by `setup`, and fit for a page. Raises door.Refused with words for the person."""
    token, s = (token or "").strip(), _load()
    if not TOKEN.fullmatch(token):
        raise door.Refused("That does not look like a bot token. @BotFather shows it as numbers, a colon and letters.")
    try:
        me = call(token, "getMe")
        if call(token, "getWebhookInfo").get("url"):
            raise door.Refused(_problem(Failed("webhook", 409)) + " Nothing was saved.")
    except Failed as e:
        raise door.Refused(f"{_problem(e)} Nothing was saved.") from None
    with contextlib.suppress(Failed):         # only the menu in the app
        call(token, "setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS.items()])
    code, waiting = door.new_code()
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
    except door.Refused as e:
        raise SystemExit(str(e)) from None
    if done["topics"]:
        print("\nThis bot has topics turned on. Turn them off in @BotFather's Mini App: Crewroom does not use them.")
    print(f"\nThe token works and is saved for this user only. Run `crewroom telegram on` if it is not running yet.\n"
          f"Then, within ten minutes, open this link on your phone or computer and press Start:\n\n   {done['url']}\n\n"
          f"Or send @{done['bot']} this message:\n\n   link {done['code']}\n")


def link_status():
    return {**_store.status("token"), "problem": _load().get("problem")}


def on():
    if not _load().get("on"):
        _save(on=True, since=int(time.time()), problem=None)      # what was sent while it was off is never run


def off():
    _save(on=False)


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


def _note(problem):
    """For `status` and `doctor`."""
    if _load().get("problem") != problem:
        _save(problem=problem)
        if problem:
            log.warning("%s", problem)
