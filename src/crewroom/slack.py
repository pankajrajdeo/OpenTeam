"""The Slack process: one linked person, in direct messages and in private channels they connected; a client of the local /api.

It decides no policy and never touches the database. One thread does all the work, so messages are handled
in order; only the socket library uses others, and those just fill a queue.
"""
import contextlib
import fcntl
import hashlib
import hmac
import http.client
import json
import logging
import os
import queue
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, redact

log = logging.getLogger("crewroom.slack")

TICK = 2.0            # seconds between looks at the daemon
EDIT_EVERY = 4.0      # least seconds between edits of a progress message
CODE_TTL = 600        # seconds a link code is valid
CODE_TRIES = 5
PART, PARTS = 3500, 3  # characters per message, messages per reply
ACTIVE = ("queued", "running", "needs_input")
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

ALIASES = {"agy": "antigravity", "gemini": "antigravity"}
ICONS = {"claude": ":large_orange_circle:", "codex": ":large_green_circle:", "antigravity": ":large_blue_circle:"}
HELP = """Send me a task. Its thread is the conversation about it.
• The lead of the crew reads it and asks others if it helps. Reply in the thread to go on or to answer a question.
• `@codex`, `@claude` or `@antigravity` goes straight to that member, and `@crew` to the lead. Several names ask each of them.
• In a private channel, invite me and send `project NAME` to connect it. There, only messages with `@crew` or a member's name are for us.
• Start with a project name to choose the folder, for example `my-app: why does the login test fail?`
• `rooms` lists recent rooms, and `status` shows what is running. In a thread it shows that room.
• `stop` stops the work of this thread.
• `projects` lists the projects you can name."""


# ---- saved state: tokens, link, and what was already handled -------------------------------------------------

def _load():
    try:
        return json.loads((config.home() / "slack.json").read_text())
    except FileNotFoundError:
        return {}


def _save(**changes):
    """Merge into slack.json (mode 0600). The lock keeps `setup`, `on` and `off` from racing with `run`."""
    config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(config.home() / "slack.json.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = {**_load(), **changes}
        config.write_private(config.home() / "slack.json", json.dumps(state))
    return state


@contextlib.contextmanager
def _only_one():
    """Yields True for the one Slack process, False if another holds the place."""
    config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(config.home() / "slack.run.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


# ---- the local API -------------------------------------------------------------------------------------------

class Refused(Exception):
    """The daemon said no. The text is meant for the person."""


class Down(Exception):
    """The daemon did not answer."""


_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy


def api(method, path, **body):
    try:
        token = os.environ.get("CREWROOM_TOKEN") or (config.home() / "slack-token").read_text().strip()
    except FileNotFoundError:
        raise Down("no slack-token yet") from None
    request = urllib.request.Request(config.url() + path, method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    for pause in (0.5, 1, 2, None):     # repeating a POST is safe: each carries a request_id
        try:
            with _local.open(request, timeout=15) as reply:
                return json.loads(reply.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code < 500:
                try:
                    error = json.loads(e.read())["error"]
                except (ValueError, KeyError, TypeError):
                    error = {"message": f"The daemon refused this ({e.code})."}
                allowed = error.get("allowed")
                extra = [error.get("next"), f"Allowed: {', '.join(map(str, allowed))}" if allowed else None]
                raise Refused("\n".join(filter(None, [error.get("message"), *extra]))) from None
            problem = e
        except (OSError, ValueError) as e:
            problem = e
        if pause:
            time.sleep(pause)
    raise Down(str(problem))


# ---- text ----------------------------------------------------------------------------------------------------

def _plain(text):
    """What the person typed, from Slack's encoded form."""
    text = re.sub(r"<((?:https?|mailto):[^>|]+)(?:\|[^>]*)?>", r"\1", text or "")
    text = re.sub(r"<#\w+\|([^>]*)>", r"#\1", text)
    text = re.sub(r"<@\w+(?:\|[^>]*)?>", "(a person)", text)   # its id must not be taken for a member's name
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()


def to_slack(text):
    """Markdown to a list of Slack messages. Escaping & < > makes mentions and disguised links impossible."""
    parts, now, fence = [], "", False
    lines = [line[i:i + 1000] for line in text.strip().split("\n") for i in range(0, max(len(line), 1), 1000)]
    for line in lines:
        mark = line.lstrip().startswith("```")
        if mark and not fence:
            line = "```"                                              # Slack would print the language name
        line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if not fence and not mark:
            line = re.sub(r"^&gt; ?", "> ", line)
            line = re.sub(r"^#{1,6} +(.+?)[ #]*$", lambda m: f"*{m[1].replace('**', '')}*", line)
            line = re.sub(r"^(\s*)[-*] +", r"\1• ", line)
            line = re.sub(r"!?\[([^\]]+)\]\((\S+?)\)", r"\1 (\2)", line)   # the real target stays visible
            line = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"*\1*", line)
        if len(now) + len(line) > PART and now.strip("`\n"):
            parts.append(now + ("\n```" if fence else ""))
            now = "```" if fence else ""
        fence ^= mark
        now += ("\n" if now else "") + line
    parts.append(now + ("\n```" if fence else ""))
    if len(parts) > PARTS:
        parts = parts[:PARTS]
        parts[-1] += "\n_Shortened. The rest is on the Crewroom page on your computer._"
    return parts


def names_in(text):
    """The @names of a message, lower case. Addresses and paths such as me@site.org or @types/node do not count."""
    found = [n.lower() for n in re.findall(r"(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)", text)]
    return list(dict.fromkeys(ALIASES.get(n, n) for n in found))


def pick_project(text, names):
    """`name: task`, or a single known project name anywhere in the text. Returns (project or None, task)."""
    head, _, rest = text.partition(":")
    for name in names:
        if head.strip().lower() == name.lower() and rest.strip():
            return name, rest.strip()
    found = [n for n in names if re.search(rf"(?<![\w./-]){re.escape(n)}(?![\w/-]|\.\w)", text, re.I)]
    return (found[0] if len(found) == 1 else None), text


# ---- the bot -------------------------------------------------------------------------------------------------

def _later(e):
    """Seconds to wait before trying Slack again, or None if this error is final."""
    reply = getattr(e, "response", None)
    if reply is None:
        return 15 if isinstance(e, (OSError, http.client.HTTPException)) else None     # the network
    if reply.get("error") not in LATER:
        return None
    return int((getattr(reply, "headers", None) or {}).get("Retry-After", 60))


class Bot:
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
        code = re.fullmatch(r"link\s+(\w{4}-\w{4})", text, re.I)
        direct = event.get("channel_type", "im") == "im" and who["channel"] not in s.get("channels", {})
        if code and direct:
            return self.link(s, who, ts, code[1].upper())
        if link.get("user") != who["user"] or (direct and link != who):
            return
        thread, channel = event.get("thread_ts") or ts, who["channel"]
        try:
            try:
                if not (self.act(event, text, ts, thread) if direct else self.in_channel(s, event, text, ts, thread)):
                    return                 # talk between people: not even noted
            except Refused as e:
                self.say(channel, str(e), thread)
            except Down:
                self.say(channel, "Crewroom on your computer is not answering. Please send that again in a minute.", thread)
        except Exception as e:             # Slack failed; the room itself is safe and its result still comes
            log.warning("could not reply: %s", _reason(e))
        _save(seen=[*s.get("seen", []), ts][-500:])

    def link(self, s, who, ts, code):
        """One person, by the code shown on the computer. Strangers get no reply unless a code is waiting."""
        waiting = s.get("code") or {}
        live = waiting and time.time() < waiting["until"] and waiting["tries"] < CODE_TRIES
        if live and hmac.compare_digest(waiting["hash"], hashlib.sha256(code.encode()).hexdigest()):
            _save(link=who, code=None, since=float(ts), seen=[], progress={}, channels={})
            text = "Linked. Only you can use me.\n\n" + HELP
        elif live or s.get("link") == who:
            if live:
                _save(code={**waiting, "tries": waiting["tries"] + 1})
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
        return self.act(event, text, ts, thread, project)

    def act(self, event, text, ts, thread, only=None):
        """One message for the crew. `only` is the project of the channel it was written in. Returns True."""
        channel, request_id = event["channel"], f"slack:{event['channel']}:{ts}"
        with contextlib.suppress(Exception):
            self.web.reactions_add(channel=channel, name="eyes", timestamp=ts)
        if event.get("subtype") == "file_share":
            return self.say(channel, "I read text only and ignored that file. Send the task as text.", thread)
        if not text:
            return True
        here = self.thread_of(channel, thread) if thread != ts else {"rooms": []}
        command = re.sub(r"^@crew\s+", "", text.lower()).strip(" .!")
        if command == "help":
            return self.say(channel, HELP, thread)
        if command == "projects" and not only:
            names = self.projects()
            return self.say(channel, "\n".join(f"• `{n}`" for n in names) or
                            "No projects are configured. Add one on your computer.", thread)
        if command == "rooms":
            rooms = self.rooms(only)
            rooms.sort(key=lambda r: r["state"] not in ACTIVE)      # stable: active first, then the most recent
            names = {"needs_input": "waiting for you", "done": "finished"}
            return self.say(channel, "\n".join(f"• {(r.get('name') or 'Room')[:80]}: {names.get(r['state'], r['state'])}"
                                               for r in rooms[:15]) or "No rooms yet.", thread)
        if command in ("status", "stop"):
            mine = {r["id"] for r in here["rooms"]}
            rooms = [r for r in here["rooms"] or self.rooms(only) if r.get("parent_room") not in mine]   # a lead's teams are shown with it
            busy = [r["id"] for r in rooms if r["state"] in ACTIVE]
            rooms = busy or [r["id"] for r in rooms if here["rooms"]][:1]
            if not rooms:
                return self.say(channel, "Nothing is running.", thread)
            if command == "status":
                return self.say(channel, "\n\n".join(self.describe(r, named=not here["rooms"])[0] for r in rooms[:10]), thread)
            if len(rooms) > 1 and not here["rooms"]:
                return self.say(channel, f"{len(rooms)} rooms are running. Reply `stop` in the thread of the one to stop.", thread)
            for room in rooms:
                api("POST", f"/api/rooms/{room}/cancel", request_id=f"{request_id}:{room}")
            return True                     # the daemon queues a post about the end of the run

        names = [n for n in names_in(text) if n != "crew"]
        members = self.members(channel, thread) if names else []
        to = [n for n in names if n in members]
        if names and not to and text.startswith("@") and not text.lower().startswith("@crew"):
            raise Refused(f"There is no `@{names[0]}` here. You can name: {', '.join('@' + m for m in ['crew', *members])}.")
        project, task = (only, text) if only else pick_project(text, self.projects()) if not here["rooms"] else (None, text)
        to = to or (["crew"] if "crew" in names_in(text) else [])
        body = {**({"to": to} if to else {}), **({"project": project} if project else {})}
        room = api("POST", "/api/thread", text=task, origin_ref=f"{channel}:{thread}", request_id=request_id, **body)["room"]
        progress = _load().get("progress", {})
        if str(room) not in progress:      # a message to a busy room keeps the progress message it has
            first = "Working on it."
            sent = self.post(channel, thread, first)
            _save(progress={**progress, str(room): {"channel": channel, "ts": sent, "text": first, "at": time.time(), "began": time.time()}})
        return True

    def projects(self):
        return [p["name"] for p in api("GET", "/api/state")["projects"]]

    def rooms(self, project=None):
        return [r for r in api("GET", "/api/rooms?limit=50") if not r.get("parent_room") and project in (None, r.get("project"))]

    def thread_of(self, channel, thread):
        return api("GET", "/api/thread?origin_ref=" + urllib.parse.quote(f"{channel}:{thread}"))

    def members(self, channel, thread):
        return [m.lower() for m in self.thread_of(channel, thread)["members"]]

    # ---- outgoing

    def post(self, channel, thread, text, **more):
        """The only way out for new text. Every caller goes through the secret filter here."""
        if redact.redact(text) != text:
            text = "This message was held back because it seems to contain a secret. Read it on the Crewroom page on your computer."
        return self.web.chat_postMessage(channel=channel, thread_ts=thread, text=text, link_names=False,
                                         unfurl_links=False, unfurl_media=False, **more)["ts"]

    def say(self, channel, text, thread):
        for part in to_slack(text):
            self.post(channel, thread, part)
        return True

    def describe(self, room, began=None, named=False):
        """(progress text, finished) of a room and the teams it started."""
        data = api("GET", f"/api/rooms/{room}")
        run = data["runs"][-1] if data["runs"] else {"id": None, "state": "queued"}
        teams = [c for c in data.get("children", []) if c["state"] in ACTIVE]
        state = "running" if teams and run["state"] != "needs_input" else run["state"]
        minutes = int((time.time() - (began or run.get("started") or time.time())) // 60)
        project = f" in `{data['room']['project']}`" if data["room"].get("project") else ""
        took = f", {minutes} min" if minutes else ""
        head = {"queued": f"Waiting for a free place{project}{took}.", "running": f"Working{project}{took}.",
                "needs_input": "Waiting for your answer.", "done": f"Finished{project}{took}.",
                "cancelled": "Stopped."}.get(state, f"Did not finish ({state}).")
        if named:
            head = f"*{(data['room'].get('name') or 'Room')[:80]}*\n{head}"
        lines, shown = [head], [data]
        for team in teams:
            with contextlib.suppress(Refused):       # not visible from here
                shown.append(api("GET", f"/api/rooms/{team['id']}"))
        for team in shown:
            last = team["runs"][-1]["id"] if team["runs"] else None
            turns = {t["seat"]: t["state"] for t in team["turns"] if t["run"] == last}
            for seat in team["seats"]:
                if seat["name"] in turns:
                    what = " ".join(filter(None, [seat.get("harness"), seat.get("model")]))
                    lines.append(f"• {seat['name']}{f' ({what})' if what else ''}: {turns[seat['name']]}")
        return "\n".join(lines), state not in ("queued", "running")

    def progress(self):
        """Edit the one progress message of each active room, when it changed and not too often."""
        s = _load()
        for room, p in list(s.get("progress", {}).items()):
            if time.time() - p["at"] < EDIT_EVERY:
                continue
            try:
                text, finished = self.describe(room, p["began"])
            except Refused:                # the room was deleted
                text, finished = "This room no longer exists.", True
            if text != p["text"]:
                try:
                    self.web.chat_update(channel=p["channel"], ts=p["ts"], text=to_slack(text)[0], parse="none")
                except Exception as e:
                    if _later(e) is not None:
                        raise
                    finished = True        # the message was deleted
            rest = {k: v for k, v in _load()["progress"].items() if k != room}
            _save(progress=rest if finished else {**rest, room: {**p, "text": text, "at": time.time()}})

    def deliver(self):
        """Post what the daemon has queued, once each, and tell it so."""
        s = _load()
        if not s.get("link"):
            return
        for d in api("GET", "/api/deliveries"):
            channel, _, thread = (d.get("origin_ref") or s["link"]["channel"]).partition(":")      # none yet: a room shared from elsewhere
            if channel not in (s["link"]["channel"], *s.get("channels", {})):
                self.settle(d, "failed", error="That conversation is no longer linked.")
            elif d["kind"] == "ack":       # the progress message already says it
                p = _load().get("progress", {}).get(str(d["room"]))
                self.settle(d, "sent", remote_id=p and f"{channel}:{p['ts']}")
            else:
                try:
                    first = self.post_delivery(d, channel, thread or None)
                except Exception as e:
                    if isinstance(e, Down) or _later(e) is not None:
                        raise              # stays queued, tried again
                    self.settle(d, "failed", error=_reason(e))
                else:
                    self.settle(d, "sent", remote_id=f"{channel}:{first}")
                    if not thread:
                        return             # the room has its thread now; the next look puts the rest there

    def post_delivery(self, d, channel, thread):
        text = d["text"]
        if redact.redact(text) != text:    # before the split, so that no half of a secret gets through
            text = "The reply was held back because it seems to contain a secret. Read it on the Crewroom page on your computer."
        if d["kind"] == "question":
            text += "\n\n_Reply in this thread to answer._"
        elif d["kind"] == "failure":
            text = "**This did not finish.**\n" + text
        if not thread:
            name = api("GET", f"/api/rooms/{d['room']}")["room"]["name"]
            text = text if name in text else f"**{name}**\n{text}"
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

    def settle(self, d, state, **more):
        api("POST", f"/api/deliveries/{d['id']}", state=state, request_id=f"slack:delivery:{d['id']}:{state}",
            **{k: v for k, v in more.items() if v})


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
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(2))
    same = s.get("team") == me["team_id"] and s.get("bot_token") == bot
    _save(bot_token=bot, app_token=app, team=me["team_id"], bot_user=me.get("user_id"), on=True,
          since=s["since"] if same and s.get("on") else time.time(),
          link=s.get("link") if same else None, channels=s.get("channels", {}) if same else {},
          code={"hash": hashlib.sha256(code.encode()).hexdigest(), "until": time.time() + CODE_TTL, "tries": 0})
    print("\nThe tokens work and are saved for this user only.\nRun `crewroom slack on` if it is not running yet. Then, in "
          f"Slack, open Crewroom under Apps and send it this within ten minutes:\n\n   link {code}\n")


def link_status():
    s = _load()
    with _only_one() as free:
        running = not free
    code = s.get("code") or {}
    return {"configured": bool(s.get("bot_token")), "on": bool(s.get("on")), "linked": bool(s.get("link")),
            "running": running, "code_waiting": bool(code) and time.time() < code["until"]}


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
