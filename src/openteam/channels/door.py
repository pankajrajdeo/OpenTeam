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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from ..agents import adapters
from ..projects import files
from ..system import config, redact
from ..system.callers import called
from .waiting_cards import WaitingCards

log = logging.getLogger("openteam.door")

CODE_TTL = 600        # seconds a link code is valid
CODE_TRIES = 5
ACTIVE = ("queued", "running", "needs_input")
ALIASES = {alias: a.name for a in adapters.ADAPTERS.built_in.values() for alias in a.aliases}
CODE, CODE_LINES = 2500, 40     # of an action in a card; what is longer is allowed on the page only
STEPS_SHOWN, PLAN_SHOWN = 3, 15
VERBS = {"command": "Ran", "read": "Read", "edit": "Changed", "search": "Searched", "web": "Looked up", "agent": "Asked",
         "image": "Looked at"}
SAID = {"Read", "Ran", "Edited", "Changed", "Searched", "Looked", "Used", "Wrote", "Created", "Fetched", "Asked", "Deleted"}
RESULTS = {"allowed": "Allowed once.", "denied": "Denied.", "expired": "Nobody answered in time, so it was refused.",
           "void": "No longer needed: the work that asked has ended."}


# ---- saved state: tokens, link, and what was already handled -------------------------------------------------

class Store:
    """NAME.json in the OpenTeam folder (mode 0600)."""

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
    data = json.dumps(body).encode() if body else None
    return json.loads(_send(door, method, path, data, {"Content-Type": "application/json"}) or b"null")


def fetch(door, ident):
    """The bytes of a file that the daemon keeps."""
    return _send(door, "GET", f"/api/files/{ident}", None, {})


def upload(door, name, data):
    """Hand a file that the person sent to the daemon. Returns its id."""
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": urllib.parse.quote(name)}
    return json.loads(_send(door, "POST", "/api/files", data, headers))["id"]


def _send(door, method, path, data, headers):
    try:
        token = os.environ.get("OPENTEAM_TOKEN") or (config.home() / f"{door}-token").read_text().strip()
    except FileNotFoundError:
        raise Down(f"no {door}-token yet") from None
    request = urllib.request.Request(config.url() + path, method=method, data=data,
                                     headers={"Authorization": f"Bearer {token}", **headers})
    for pause in (0.5, 1, 2, None):     # repeating a POST is safe: each carries a request_id
        try:
            with _local.open(request, timeout=15) as reply:
                return reply.read()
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


def multipart(fields, name, filename, data):
    """(body, content type) of a form with one file."""
    edge = secrets.token_hex(16)
    out = [f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    filename = re.sub(r'[\r\n"\\]', "_", filename)
    out.append(f'--{edge}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
               "Content-Type: application/octet-stream\r\n\r\n".encode())
    return b"".join([*out, data, f"\r\n--{edge}--\r\n".encode()]), f"multipart/form-data; boundary={edge}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):      # a redirect would take the token to another host
        return None


def download(url, headers=None, wait=60):
    """(bytes, content type) of a file at a chat app. Stops after the size that files.py takes."""
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(urllib.request.Request(url, headers=headers or {}), timeout=wait) as reply:
        data = reply.read(files.MAX_FILE + 1)
        if len(data) > files.MAX_FILE:
            raise Refused(too_large("That file"))
        return data, reply.headers.get_content_type()


def too_large(name, most=None):
    return f"{name} is larger than {(most or files.MAX_FILE) // 1_000_000} MB, so I did not take it."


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


def split_tables(text):
    """Markdown as [("text", str) | ("table", rows)], the tables of code blocks left alone."""
    lines, out, plain, fence, i = text.split("\n"), [], [], False, 0

    def cells(line):
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]

    while i < len(lines):
        line = lines[i]
        fence ^= line.lstrip().startswith("```")
        rule = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if not fence and "|" in line and "|" in rule and "-" in rule and re.fullmatch(r"[|:\- ]+", rule):
            rows, i = [cells(line)], i + 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i]))
                i += 1
            width = len(rows[0])
            rows = [[re.sub(r"\*\*|`", "", c) for c in (row + [""] * width)[:width]] for row in rows]
            if "\n".join(plain).strip():
                out.append(("text", "\n".join(plain)))
            out.append(("table", rows))
            plain = []
            continue
        plain.append(line)
        i += 1
    if "\n".join(plain).strip() or not out:
        out.append(("text", "\n".join(plain)))
    return out


def aligned(rows):
    """A table as a code block with columns under each other, for apps without tables."""
    widths = [max(len(row[n]) for row in rows) for n in range(len(rows[0]))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "```\n" + "\n".join(lines) + "\n```"


def flat_tables(text):
    return "\n".join(part if kind == "text" else aligned(part) for kind, part in split_tables(text))


def visible(text):
    """Characters that hide or reorder text are written out, so that what is allowed is what is read."""
    def show(c):
        hidden = c not in "\n\t " and (unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp", "Zs") or c in "\u115f\u1160\u3164\uffa0")
        return f"\u27e8U+{ord(c):04X}\u27e9" if hidden else c
    return "".join(map(show, text))


def _line(text, most=90):
    text = " ".join(str(text).replace("`", "'").split())
    return text if len(text) <= most else text[:most - 1] + "\u2026"


def step_words(step):
    """One step in plain words: "Read price.py", "Ran pytest: failed"."""
    title, verb = _line(step.get("title") or step["kind"]), VERBS.get(step["kind"], "Used")
    if title.split(" ", 1)[0] not in SAID:
        title = f"{verb} {title}"
    end = {"failed": ": failed", "denied": ": not allowed", "stopped": ": stopped", "running": " \u2026"}
    return title + end.get(step.get("state"), "")


def lasted(seconds):
    s = max(0, int(seconds))
    if s < 60:
        return f"{s} s"
    return f"{s // 60} min {s % 60} s" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def action(approval):
    """(what would be done as text, whether all of it is there)"""
    detail = approval.get("detail") or {}
    body = detail.get("command") or ""
    if detail.get("diff"):
        body = "\n".join(filter(None, [str(detail.get("path") or ""), str(detail["diff"])]))
    if not body:
        rest = {k: v for k, v in detail.items() if k not in ("step", "edited", "hidden", "touches", "alarm", "fold", "does") and v}
        body = "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1)}" for k, v in rest.items())
    body = visible(str(body))
    whole = not detail.get("hidden") and not detail.get("secret") and len(body) <= CODE and body.count("\n") < CODE_LINES and not re.search(r"\[[^\]\n]{0,40} removed\]|characters left out", body)
    return "\n".join(body[:CODE].split("\n")[:CODE_LINES]), whole


def names_in(text):
    """The @names of a message, lower case. Addresses and paths such as me@site.org or @types/node do not count."""
    found = [n.lower() for n in re.findall(r"(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)", text)]
    return list(dict.fromkeys(called(ALIASES.get(n, n)) for n in found))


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


# ---- a conversation with the team ----------------------------------------------------------------------------

class Bot(WaitingCards):
    """One door. A place is (channel, thread); `ref` and `place` turn it into the origin_ref of a room and back.

    A door adds: `post(channel, thread, text)`, which returns the id of the new message and is the only way out for
    new text, `edit(channel, id, text)`, `parts(text)`, `later(error)` (seconds until a retry, or None when the error is
    final), `reason(error)`, `known(channel)` and `post_delivery(delivery, channel, thread)`. For cards and files:
    `post_card(channel, thread, card)`, `edit_card(channel, id, card)`, `upload_file(channel, thread, name, kind, data)`
    (False when the app cannot take it). A card is {"text": Markdown, "code", "foot", "buttons": [(label, data, style)]}."""
    name = help = store = None
    edit_every = 3.0      # least seconds between edits of a progress message
    most_upload = files.MAX_FILE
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
                self.say(channel, "OpenTeam on your computer is not answering. Please send that again in a minute.", thread)
        except Exception as e:             # the chat app failed; the room itself is safe and its result still comes
            log.warning("%s: could not reply: %s", self.name, self.reason(e))
        return True

    def began(self, channel, thread):
        """The team has taken a message of this thread."""

    def act(self, channel, thread, message, text, new, only=None, usual=None, files=None, access=None, earlier=None):
        """One message for the team. `new` says that it begins its thread. `only` is the one project of the channel it
        was written in, `usual` the project when the text names none. Returns True."""
        request_id = f"{self.name}:{channel}:{message}"
        here = {"rooms": []} if new else self.thread_of(channel, thread)
        command = re.sub(r"^@(?:team|crew)\s+", "", text.lower()).strip(" .!")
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
            if command == "status" and only and not here["rooms"]:
                return self.say(channel, self.standing(only), thread)
            if not rooms:
                return self.say(channel, "Nothing is running.", thread)
            if command == "status":
                return self.say(channel, "\n\n".join(self.describe(r, named=not here["rooms"])[0] for r in rooms[:10]), thread)
            if len(rooms) > 1 and not here["rooms"]:
                return self.say(channel, f"{len(rooms)} rooms are running. {self.which_to_stop}", thread)
            for room in rooms:
                self.api("POST", f"/api/rooms/{room}/cancel", request_id=f"{request_id}:{room}")
            return True                     # the daemon queues a post about the end of the run

        ticked = re.match(r"(?:@(?:team|crew)\s+)?done\s+#?(\d{1,3})\b[\s:.,-]*(.*)", text, re.I | re.S)
        if ticked and here["rooms"]:
            task = self.api("POST", "/api/todo/done", origin_ref=self.ref(channel, thread), number=int(ticked[1]), result=ticked[2].strip() or None)
            return self.say(channel, f"Task {task['number']} is done: {task['title']}", thread)
        fact = re.match(r"(?:@(?:team|crew)\s+)?remember(?:\s*:\s*|\s+that\s+)(\S.*)", text, re.I | re.S)
        if fact and not files:            # the person's own words: kept without a model in between
            project = only or usual or next((r["project"] for r in here["rooms"] if r.get("project")), None)
            kept = self.api("POST", "/api/memory/add", project=project, text=fact[1])
            return self.say(channel, f"Remembered for {'`' + project + '`' if project else 'every project'}: {kept['line'].removeprefix('- ')}", thread)
        names = [n for n in names_in(text) if n != "crew"]
        members = self.members(channel, thread) if names else []
        to = [n for n in names if n in members]
        if names and not to and text.startswith("@") and not re.match(r"@(?:team|crew)(?![\w-])", text, re.I):
            raise Refused(f"There is no `@{names[0]}` here. You can name: {', '.join('@' + m for m in ['team', *members])}.")
        project, task = (only, text) if only else pick_project(text, self.projects()) if not here["rooms"] else (None, text)
        project = project or (usual if not here["rooms"] else None)
        to = to or (["crew"] if "crew" in names_in(text) else [])
        body = {**({"to": to} if to else {}), **({"project": project} if project else {}), **({"files": files} if files else {}),
                **({"access": access} if access else {}), **({"earlier": earlier} if earlier else {})}
        room = self.api("POST", "/api/thread", text=task, origin_ref=self.ref(channel, thread), request_id=request_id, **body)["room"]
        self.began(channel, thread)
        return self.follow(channel, thread, room)

    def standing(self, project):
        """Where a project stands, for its channel."""
        now = self.api("GET", "/api/overview?project=" + urllib.parse.quote(project))
        work = [f"• {r['name'][:80]}: {', '.join(r['members'])}" + (f". {r['questions'][0]['by']} asks: {r['questions'][0]['question'][:200]}" if r.get("questions") else "")
                for r in now["at_work"][:10]]
        done = [f"• {time.strftime('%d %b', time.localtime(r['at']))}, {r['name'][:80]}: {r['result'][:160]}" for r in now["finished_lately"][:5]]
        return "\n".join(["At work:", *(work or ["• nobody"]), "", "Finished lately:", *(done or ["• nothing yet"])])

    def follow(self, channel, thread, room):
        """The one message that shows how the work on this room goes."""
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
        return f"{what} was held back because it seems to contain a secret. Read it on the OpenTeam page on your computer."

    def mention(self, user):
        """How a message names a person, where a reply alone does not notify them."""
        return ""

    def say(self, channel, text, thread):
        for part in self.parts(text):
            self.post(channel, thread, part)
        return True

    def describe(self, room, began=None, named=False):
        """(progress text, finished) of a room and the teams it started. A blank line parts the steps from the rest."""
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
        finished = state not in ("queued", "running")
        shown = [data]
        for team in [c for c in data.get("children", []) if c in teams or began]:
            with contextlib.suppress(Refused):       # not visible from here
                other = self.api("GET", f"/api/rooms/{team['id']}")
                if team in teams or (other["runs"] and other["runs"][-1].get("started", 0) >= (began or 0) - 1):
                    shown.append(other)
        steps, plan, waits = [], [], False
        listed = self.api("GET", f"/api/todo?room={room}")["tasks"] if data["room"].get("tasks") else []
        for team in shown:
            last = team["runs"][-1]["id"] if team["runs"] else None
            for step in team.get("steps", []):
                if step["run"] != last:
                    continue
                if step["kind"] == "plan":
                    plan = step.get("items") or plan
                elif step["kind"] not in ("think", "say"):
                    steps.append(step)
            waits = waits or any(a["state"] == "pending" for a in team.get("approvals", []))
        if waits and not finished:
            head = f"Waiting for your yes{project}{took}."
        if named:
            head = f"**{(data['room'].get('name') or 'Room')[:80]}**\n{head}"
        if state == "done" and steps:         # the whole of it in one line
            changed = {s["title"] for s in steps if s["kind"] == "edit" and s["state"] == "done"}
            helped = sum(s["kind"] == "agent" for s in steps)
            words = [_count(len(steps) - helped, "step"), *([_count(helped, "sub-agent")] if helped else []), *([f"{_count(len(changed), 'file')} changed"] if changed else []),
                     lasted((run.get("ended") or time.time()) - (run.get("started") or began or time.time()))]
            return f"{head.replace(took, '') if took else head}\n{' · '.join(words)}", True
        lines = [head]
        for team in shown:
            if team is not data and team["room"]["id"] not in {c["id"] for c in teams}:
                continue
            last = team["runs"][-1]["id"] if team["runs"] else None
            turns = {t["seat"]: t["state"] for t in team["turns"] if t["run"] == last}
            for seat in team["seats"]:
                if seat["name"] in turns:
                    what = " ".join(filter(None, [seat.get("harness"), seat.get("model")]))
                    helped = [s["state"] for s in team.get("steps", []) if s["run"] == last and s["seat"] == seat["name"] and s["kind"] == "agent"]
                    busy = helped.count("running")
                    more = f", {_count(len(helped), 'sub-agent')}{f' ({busy} at work)' if busy else ''}" if helped else ""
                    lines.append(f"• {seat['name']}{f' ({what})' if what else ''}: {turns[seat['name']]}{more}")
        if listed and not finished:
            for t in listed[:PLAN_SHOWN]:
                word = "for you" if t["yours"] else t["word"]
                lines.append(f"{chr(0x2611) if t['state'] == 'done' else chr(0x2610)} {t['number']}. {_line(t['title'], 90)} ({t['who'] or 'a person'}, {word})")
            if len(listed) > PLAN_SHOWN:
                lines.append(f"+{len(listed) - PLAN_SHOWN} more tasks")
        elif not finished:
            for item in plan[:PLAN_SHOWN]:
                done = str(item.get("state", "")).lower() in ("done", "completed", "complete")
                lines.append(f"{chr(0x2611) if done else chr(0x2610)} {_line(item.get('text', ''), 100)}")
            if len(plan) > PLAN_SHOWN:
                lines.append(f"+{len(plan) - PLAN_SHOWN} more in the plan")
        out = "\n".join(lines)
        if steps and not finished:
            steps.sort(key=lambda s: s.get("started") or 0)
            many = len({s["seat"] for s in steps}) > 1
            earlier = len(steps) - STEPS_SHOWN
            recent = [f"{s['seat']}: {step_words(s)}" if many else step_words(s) for s in steps[-STEPS_SHOWN:]]
            out += "\n\n" + "\n".join([*([f"+{_count(earlier, 'earlier step')}"] if earlier > 0 else []), *recent])
        return self.checked(out, "What is going on"), finished

    def progress(self):
        """Bring cards up to date, then edit the one progress message of each active room, when it changed and not too often."""
        self.follow_cards()
        self.follow_waiting()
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
                    handled, first = self.card_delivery(d, channel, thread)
                    if not handled:
                        first = self.post_delivery(d, channel, thread)
                except Exception as e:
                    if isinstance(e, Down) or self.later(e) is not None:
                        raise              # stays queued, tried again
                    self.settle(d, "failed", error=self.reason(e))
                else:
                    self.settle(d, "sent", remote_id=first and self.ref_of_delivery(channel, first))
                    if first:
                        self.send_files(d, channel, thread or self.place(self.ref_of_delivery(channel, first))[1])
                    if not thread and first:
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

    # ---- cards: what waits for a yes, and questions with choices

    def decides(self):
        return self.name in (self.api("GET", "/api/state").get("decide_from") or [])

    def page(self, room):
        return f"{config.url()}/#room={room}"

    def card_delivery(self, d, channel, thread):
        """(whether this delivery is a card or the word about one, the id of what was posted)"""
        if d["kind"] == "approval":
            data = self.api("GET", f"/api/rooms/{d['room']}")
            found = next((a for a in data.get("approvals", []) if a["id"] == d.get("about")), None)
            if not found or found["state"] != "pending":
                return True, None                   # answered before it could be told
            if not self.decides():
                return True, self.post(channel, thread, f"Something waits for your yes. Open the OpenTeam page on your computer: {self.page(d['room'])}")
            body, whole = action(found)
            title = _line(visible(found["title"]), 300)
            project = f" in `{data['room']['project']}`" if data["room"].get("project") else ""
            says = (found.get("detail") or {}).get("touches")
            text = f"**{found['seat']}** asks to do this{project}:\n{title}" + (f"\n{says}." if says else "")
            if redact.redact(f"{title}\n{body}") != f"{title}\n{body}":
                text, body, whole, title = f"**{found['seat']}** asks to do this{project}, and it seems to contain a secret.", "", False, ""
            buttons = [("Don't allow", f"a:{found['id']}:0", "danger")]
            foot = None
            if whole:
                buttons.insert(0, ("Allow once", f"a:{found['id']}:1", "primary"))
            else:
                foot = f"Not all of it is shown. Open the page to see all, and to allow it: {self.page(d['room'])}"
            card = {"text": text, "code": body, "foot": foot, "buttons": buttons}
            return True, self.put_card(f"a:{found['id']}", d, channel, thread, card, cut=not whole, title=title)
        if d["kind"] == "question":
            data = self.api("GET", f"/api/rooms/{d['room']}")
            answered = {m.get("reply_to") for m in data.get("messages", []) if m["kind"] != "question"}
            question = next((m for m in data.get("messages", []) if m["kind"] == "question" and m.get("options") and m["seq"] not in answered
                             and m["run"] == d["run"] and m["text"] in d["text"]), None)
            if not question:
                return False, None
            options = [_line(visible(o), 200) for o in question["options"]]
            text = self.wording(d, thread, "Choose one, or reply with your own words.")
            buttons = [(f"{n}. {o}", f"q:{question['seq']}:{n - 1}", "") for n, o in enumerate(options, 1)]
            card = {"text": text, "code": None, "foot": None, "buttons": buttons}
            return True, self.put_card(f"q:{question['seq']}", d, channel, thread, card, options=question["options"], title=_line(question["text"], 300))
        return False, None

    def put_card(self, key, d, channel, thread, card, **more):
        cards = self.store.load().get("cards", {})
        if key in cards and cards[key]["channel"] == channel:      # posted, and only the settling was lost
            return cards[key]["ts"]
        sent = self.post_card(channel, thread, card)
        thread = thread or self.place(self.ref_of_delivery(channel, sent))[1]
        cards = {**cards, key: {"channel": channel, "ts": sent, "thread": thread, "room": d["room"], **more}}
        self.store.save(cards=dict(list(cards.items())[-100:]))
        return sent

    def follow_cards(self):
        """A card whose matter is settled, here or elsewhere, is replaced by the outcome, without buttons."""
        cards = self.store.load().get("cards", {})
        if not cards:
            return
        seen, decides = {}, self.decides()
        for key, card in list(cards.items()):
            if key.startswith("w:"):
                continue
            try:
                if card["room"] not in seen:
                    seen[card["room"]] = self.api("GET", f"/api/rooms/{card['room']}")
                data = seen[card["room"]]
            except Refused:
                data = None
            outcome = self.outcome(key, card, data, decides)
            if not outcome:
                continue
            try:
                self.edit_card(card["channel"], card["ts"], {"text": outcome, "code": None, "foot": None, "buttons": []})
            except Exception as e:
                if self.later(e) is not None:
                    raise
            self.store.save(cards={k: v for k, v in self.store.load()["cards"].items() if k != key})

    def outcome(self, key, card, data, decides):
        """What became of a card, or None while it still waits."""
        kind, ident = key.split(":")
        if data is None:
            return "This conversation is no longer here."
        if kind == "a":
            found = next((a for a in data.get("approvals", []) if a["id"] == int(ident)), None)
            if found and found["state"] == "pending":
                return None if decides else f"Decide this on the OpenTeam page on your computer: {self.page(card['room'])}"
            where = " It was decided on the OpenTeam page." if found and found.get("door") == "web" else ""
            return f"**{RESULTS.get(found and found['state'], RESULTS['void'])}**{where}\n{card['title']}"
        answers = [m for m in data.get("messages", []) if m.get("reply_to") == int(ident) and m["kind"] != "question"]
        if answers:
            return f"{card['title']}\n**Answered:** {_line(answers[-1]['text'], 300)}"
        run = data["runs"][-1] if data["runs"] else None
        asked = next((m for m in data.get("messages", []) if m["seq"] == int(ident)), None)
        if not run or run["state"] not in ACTIVE or (asked and asked.get("run") != run["id"]):
            return f"{card['title']}\nThis question is closed."
        return None

    def press(self, data, channel):
        """A button of a card, pressed by the linked person. Returns a note for them, or "" when the card says it all."""
        kind, _, rest = str(data).partition(":")
        ident, _, choice = rest.partition(":")
        if kind == "w":
            return self.press_waiting(ident, choice, channel)
        card = self.store.load().get("cards", {}).get(f"{kind}:{ident}")
        if not card or card["channel"] != channel or kind not in ("a", "q"):
            return "This is no longer open. Look at the OpenTeam page on your computer."
        try:
            if kind == "a":
                if choice == "1" and card.get("cut"):
                    return "Open the page to see all of it before you allow it."
                self.api("POST", f"/api/approvals/{int(ident)}", allow=choice == "1", request_id=f"{self.name}:approval:{ident}:{choice}")
            else:
                room = self.api("GET", f"/api/rooms/{card['room']}")
                if self.outcome(f"q:{ident}", card, room, True):
                    self.follow_cards()
                    return "That question was answered already."
                reply = self.api("POST", "/api/thread", text=card["options"][int(choice)], origin_ref=self.ref(channel, card["thread"]),
                                 request_id=f"{self.name}:{channel}:q{ident}")
                self.follow(channel, card["thread"], reply["room"])
        except Refused as e:
            self.follow_cards()
            return str(e)
        except Down:
            return "OpenTeam on your computer is not answering. Please try again in a minute."
        except (ValueError, IndexError):
            return "That button is not known."
        self.follow_cards()
        return ""

    # ---- files, both ways

    def receive_files(self, items):
        """Give the daemon what the person attached: [(name, size, get)]; `get()` downloads. Returns the ids."""
        if len(items) > files.PER_MESSAGE:
            raise Refused(f"A message can have up to {files.PER_MESSAGE} files. Nothing was run; send fewer.")
        ids = []
        for name, size, get in items:
            name = files.clean_name(name)
            if (size or 0) > files.MAX_FILE:
                raise Refused(too_large(name))
            try:
                data = get()
            except Refused:
                raise
            except Exception as e:
                log.warning("%s: could not fetch a file: %s", self.name, self.reason(e))
                raise Refused(f"I could not fetch {name}, so nothing was run. Please send it again.") from None
            if not data:
                raise Refused(f"{name} is empty, so nothing was run.")
            ids.append(upload(self.name, name, data))
        return ids

    def send_files(self, d, channel, thread):
        """What the members showed with this post goes into the thread, once."""
        if d["kind"] not in ("result", "said", "question"):
            return
        try:
            messages = self.api("GET", f"/api/rooms/{d['room']}").get("messages", [])
        except (Refused, Down):
            return
        shown = [f for m in messages if m.get("run") == d["run"] and (d["kind"] != "said" or m["sender"] == d.get("sender"))
                 for f in m.get("files") or () if f.get("source") == "agent"]
        for one in shown:
            sent, key = self.store.load().get("sent_files", []), f"{one['id']}:{channel}:{thread}"
            if key in sent:
                continue
            self.store.save(sent_files=[*sent, key][-500:])
            name = visible(one["name"].partition("-")[2] or one["name"])
            try:
                data = fetch(self.name, one["id"]) if one["size"] <= self.most_upload else None
                if data is not None and redact.redact(text := data.decode("utf-8", "replace")) != text:
                    self.say(channel, f"{name} was held back because it seems to contain a secret. See it on the OpenTeam page.", thread)
                elif data is None or not self.upload_file(channel, thread, name, one["kind"], data):
                    self.say(channel, f"`{name}` is on the OpenTeam page on your computer.", thread)
            except Exception as e:
                log.warning("%s: could not send a file: %s", self.name, self.reason(e))
                with contextlib.suppress(Exception):
                    self.say(channel, f"`{name}` could not be sent here. It is on the OpenTeam page on your computer.", thread)

    def settle(self, d, state, **more):
        self.api("POST", f"/api/deliveries/{d['id']}", state=state, request_id=f"{self.name}:delivery:{d['id']}:{state}",
                 **{k: v for k, v in more.items() if v})
