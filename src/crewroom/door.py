"""What the chat apps share: the client of the local /api, saved state and linking, names and commands, and the
delivery of posts. A door decides no policy and never touches the database.
"""
import contextlib
import fcntl
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import adapters, config, redact

log = logging.getLogger("crewroom.door")

CODE_TTL = 600        # seconds a link code is valid
CODE_TRIES = 5
ACTIVE = ("queued", "running", "needs_input")
ALIASES = {alias: a.name for a in adapters.ADAPTERS.values() for alias in a.aliases}


# ---- saved state: tokens, link, and what was already handled -------------------------------------------------

class Store:
    """NAME.json in the Crewroom folder (mode 0600)."""

    def __init__(self, name):
        self.name = name

    def path(self, end):
        return config.home() / f"{self.name}{end}"

    def load(self):
        try:
            return json.loads(self.path(".json").read_text())
        except FileNotFoundError:
            return {}

    def save(self, **changes):
        """Merge. The lock keeps `setup`, `on` and `off` from racing with `run`."""
        config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(self.path(".json.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = {**self.load(), **changes}
            config.write_private(self.path(".json"), json.dumps(state))
        return state

    @contextlib.contextmanager
    def only_one(self):
        """Yields True for the one process of this door, False if another holds the place."""
        config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(self.path(".run.lock"), "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True

    def status(self, configured):
        """`configured` names the value that only `setup` saves."""
        s = self.load()
        with self.only_one() as free:
            running = not free
        code = s.get("code") or {}
        return {"configured": bool(s.get(configured)), "on": bool(s.get("on")), "linked": bool(s.get("link")),
                "running": running, "code_waiting": bool(code) and time.time() < code["until"]}

    def try_code(self, code):
        """True for the waiting code, False for a wrong one, None when no code is waiting."""
        waiting = self.load().get("code") or {}
        if not waiting or time.time() >= waiting["until"] or waiting["tries"] >= CODE_TRIES:
            return None
        if hmac.compare_digest(waiting["hash"], hashlib.sha256(code.encode()).hexdigest()):
            return True
        self.save(code={**waiting, "tries": waiting["tries"] + 1})
        return False


def new_code():
    """(the code to show, what to save)"""
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(2))
    return code, {"hash": hashlib.sha256(code.encode()).hexdigest(), "until": time.time() + CODE_TTL, "tries": 0}


def link_code(text):
    found = re.fullmatch(r"link\s+(\w{4}-\w{4})", text, re.I)
    return found and found[1].upper()


# ---- the local API -------------------------------------------------------------------------------------------

class Refused(Exception):
    """The daemon said no. The text is meant for the person."""


class Down(Exception):
    """The daemon did not answer."""


_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy


def api(door, method, path, **body):
    try:
        token = os.environ.get("CREWROOM_TOKEN") or (config.home() / f"{door}-token").read_text().strip()
    except FileNotFoundError:
        raise Down(f"no {door}-token yet") from None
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

def pages(text, style, part, most, width, cut, size=len):
    """Markdown to a list of messages: at most `most` of `part` characters, each with its code fences closed.
    `style(line, code)` writes one line in the way of the chat app, and `size` counts as it does."""
    parts, now, fence = [], "", False
    lines = [line[i:i + width] for line in text.strip().split("\n") for i in range(0, max(len(line), 1), width)]
    for line in lines:
        mark = line.lstrip().startswith("```")
        line = style("```" if mark and not fence else line, fence or mark)     # some apps would print the language name
        if size(now) + size(line) > part and now.strip("`\n"):
            parts.append(now + ("\n```" if fence else ""))
            now = "```" if fence else ""
        fence ^= mark
        now += ("\n" if now else "") + line
    parts.append(now + ("\n```" if fence else ""))
    if len(parts) > most:
        parts = parts[:most]
        parts[-1] += cut
    return parts


def names_in(text):
    """The @names of a message, lower case. Addresses and paths such as me@site.org or @types/node do not count."""
    found = [n.lower() for n in re.findall(r"(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)", text)]
    return list(dict.fromkeys(ALIASES.get(n, n) for n in found))


def before_colon(text, names):
    """`name: task` with a known project name. Returns (project or None, task)."""
    head, _, rest = text.partition(":")
    name = next((n for n in names if head.strip().lower() == n.lower() and rest.strip()), None)
    return (name, rest.strip()) if name else (None, text)


def pick_project(text, names):
    """`name: task`, or a single known project name anywhere in the text. Returns (project or None, task)."""
    name, task = before_colon(text, names)
    if name:
        return name, task
    found = [n for n in names if re.search(rf"(?<![\w./-]){re.escape(n)}(?![\w/-]|\.\w)", text, re.I)]
    return (found[0] if len(found) == 1 else None), text


# ---- a conversation with the crew ----------------------------------------------------------------------------

class Bot:
    """One door. A place is (channel, thread); `ref` and `place` turn it into the origin_ref of a room and back.

    A door adds: `post(channel, thread, text)`, which returns the id of the new message and is the only way out for
    new text, `edit(channel, id, text)`, `parts(text)`, `later(error)` (seconds until a retry, or None when the error is
    final), `reason(error)`, `known(channel)` and `post_delivery(delivery, channel, thread)`."""
    name = help = store = None
    edit_every = 4.0      # least seconds between edits of a progress message
    which_to_stop = "Reply `stop` in the thread of the one to stop."

    def api(self, method, path, **body):
        return api(self.name, method, path, **body)

    def ref(self, channel, thread):
        return f"{channel}:{thread}"

    def place(self, ref):
        channel, _, thread = ref.partition(":")
        return channel, thread or None

    # ---- incoming

    def attempt(self, work, channel, thread):
        """Do what a message asks and return the outcome; tell the person when it cannot be done."""
        try:
            try:
                return work()
            except Refused as e:
                self.say(channel, str(e), thread)
            except Down:
                self.say(channel, "Crewroom on your computer is not answering. Please send that again in a minute.", thread)
        except Exception as e:             # the chat app failed; the room itself is safe and its result still comes
            log.warning("%s: could not reply: %s", self.name, self.reason(e))
        return True

    def began(self, channel, thread):
        """The crew has taken a message of this thread."""

    def act(self, channel, thread, message, text, new, only=None, usual=None):
        """One message for the crew. `new` says that it begins its thread. `only` is the one project of the channel it
        was written in, `usual` the project when the text names none. Returns True."""
        request_id = f"{self.name}:{channel}:{message}"
        here = {"rooms": []} if new else self.thread_of(channel, thread)
        command = re.sub(r"^@crew\s+", "", text.lower()).strip(" .!")
        if command == "help":
            return self.say(channel, self.help, thread)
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
                return self.say(channel, f"{len(rooms)} rooms are running. {self.which_to_stop}", thread)
            for room in rooms:
                self.api("POST", f"/api/rooms/{room}/cancel", request_id=f"{request_id}:{room}")
            return True                     # the daemon queues a post about the end of the run

        names = [n for n in names_in(text) if n != "crew"]
        members = self.members(channel, thread) if names else []
        to = [n for n in names if n in members]
        if names and not to and text.startswith("@") and not text.lower().startswith("@crew"):
            raise Refused(f"There is no `@{names[0]}` here. You can name: {', '.join('@' + m for m in ['crew', *members])}.")
        project, task = (only, text) if only else pick_project(text, self.projects()) if not here["rooms"] else (None, text)
        project = project or (usual if not here["rooms"] else None)
        to = to or (["crew"] if "crew" in names_in(text) else [])
        body = {**({"to": to} if to else {}), **({"project": project} if project else {})}
        room = self.api("POST", "/api/thread", text=task, origin_ref=self.ref(channel, thread), request_id=request_id, **body)["room"]
        self.began(channel, thread)
        progress = self.store.load().get("progress", {})
        if str(room) not in progress:      # a message to a busy room keeps the progress message it has
            first = "Working on it."
            sent = self.post(channel, thread, first)
            self.store.save(progress={**progress, str(room): {"channel": channel, "ts": sent, "text": first, "at": time.time(),
                                                              "began": time.time()}})
        return True

    def projects(self):
        return [p["name"] for p in self.api("GET", "/api/state")["projects"]]

    def rooms(self, project=None):
        return [r for r in self.api("GET", "/api/rooms?limit=50") if not r.get("parent_room") and project in (None, r.get("project"))]

    def thread_of(self, channel, thread):
        return self.api("GET", "/api/thread?origin_ref=" + urllib.parse.quote(self.ref(channel, thread)))

    def members(self, channel, thread):
        return [m.lower() for m in self.thread_of(channel, thread)["members"]]

    # ---- outgoing

    def checked(self, text, what="This message"):
        """The secret filter. Every text goes through it before it leaves this computer."""
        if redact.redact(text) == text:
            return text
        return f"{what} was held back because it seems to contain a secret. Read it on the Crewroom page on your computer."

    def say(self, channel, text, thread):
        for part in self.parts(text):
            self.post(channel, thread, part)
        return True

    def describe(self, room, began=None, named=False):
        """(progress text, finished) of a room and the teams it started."""
        data = self.api("GET", f"/api/rooms/{room}")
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
            head = f"**{(data['room'].get('name') or 'Room')[:80]}**\n{head}"
        lines, shown = [head], [data]
        for team in teams:
            with contextlib.suppress(Refused):       # not visible from here
                shown.append(self.api("GET", f"/api/rooms/{team['id']}"))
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
        for room, p in list(self.store.load().get("progress", {}).items()):
            if time.time() - p["at"] < self.edit_every:
                continue
            try:
                text, finished = self.describe(room, p["began"])
            except Refused:                # the room was deleted
                text, finished = "This room no longer exists.", True
            if text != p["text"]:
                try:
                    self.edit(p["channel"], p["ts"], self.parts(text)[0])
                except Exception as e:
                    if self.later(e) is not None:
                        raise
                    finished = True        # the message was deleted
            rest = {k: v for k, v in self.store.load()["progress"].items() if k != room}
            self.store.save(progress=rest if finished else {**rest, room: {**p, "text": text, "at": time.time()}})

    def deliver(self):
        """Post what the daemon has queued, once each, and tell it so."""
        home = (self.store.load().get("link") or {}).get("channel")
        if not home:
            return
        for d in self.api("GET", "/api/deliveries"):
            channel, thread = self.place(d.get("origin_ref") or home)      # none yet: a room shared from elsewhere
            if not self.known(channel):
                self.settle(d, "failed", error="That conversation is no longer linked.")
            elif d["kind"] == "ack":       # the progress message already says it
                p = self.store.load().get("progress", {}).get(str(d["room"]))
                self.settle(d, "sent", remote_id=p and self.ref_of_delivery(channel, p["ts"]))
            else:
                try:
                    first = self.post_delivery(d, channel, thread)
                except Exception as e:
                    if isinstance(e, Down) or self.later(e) is not None:
                        raise              # stays queued, tried again
                    self.settle(d, "failed", error=self.reason(e))
                else:
                    self.settle(d, "sent", remote_id=self.ref_of_delivery(channel, first))
                    if not thread:
                        return             # the room has its thread now; the next look puts the rest there

    def ref_of_delivery(self, channel, first):
        """The reference of a room whose thread a delivery has just opened."""
        return self.ref(channel, first)

    def wording(self, d, thread, hint="Reply in this thread to answer."):
        text = self.checked(d["text"], "The reply")      # before the split, so that no half of a secret gets through
        if d["kind"] == "question":
            text += f"\n\n_{hint}_"
        elif d["kind"] == "failure":
            text = "**This did not finish.**\n" + text
        if not thread:
            name = self.api("GET", f"/api/rooms/{d['room']}")["room"]["name"]
            text = text if name in text else f"**{name}**\n{text}"
        return text

    def settle(self, d, state, **more):
        self.api("POST", f"/api/deliveries/{d['id']}", state=state, request_id=f"{self.name}:delivery:{d['id']}:{state}",
                 **{k: v for k, v in more.items() if v})
