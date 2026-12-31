"""The page on a phone: a second listener that exists only behind `tailscale serve`, the phones paired with it, and the
notices that tell them that something waits.

What a phone may not do is refused here (PHONE_POSTS, and `here=True` routes) and in core (Principal.device). A phone's
session is kept apart from every other token: only this listener knows it.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from ..engine.sessions import WEB_SESSION_S, _hash
from ..system import config
from ..system.callers import Principal, Refused
from ..system.routes import route
from . import qr
from .http import Handler, Server

log = logging.getLogger("openteam")

COOKIE = "__Host-openteam"
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"      # without 0 O 1 I L, which look alike
CODE_S, CODE_TRIES = 600, 5
APP_PATH = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
# Everything else that changes something is refused to a phone, also a route that is added later.
PHONE_POSTS = re.compile(r"/api/(pause|thread|link/start|pulls/\d+/(look|seen|ask)|tasks|files|push|stop-everything|rooms/[^/]+/(say|cancel|model|check)|conversations/[^/]+/(access|web|hours|shelf|rename|looked)|approvals/\d+)")
# What a phone sees before it is paired: the small page for the code, and what installing it needs.
OPEN_FILES = re.compile(r"(/v/[0-9a-f]{12})?/(views/pair\.js|app/theme\.js|styles/(tokens|base|parts|pair)\.css|assets/icon(-tiny)?\.svg|assets/icon-[\w-]+\.png|manifest\.webmanifest|sw\.js|offline\.html|assets/fonts/[\w.-]+\.woff2)")
PUSH_HOSTS = re.compile(r"(.+\.push\.apple\.com|fcm\.googleapis\.com|(.+\.)?push\.services\.mozilla\.com)")
LONG_S = 60                 # a run that took longer is worth a notice when it ends


# ---- tailscale ------------------------------------------------------------------------------------------------

def port() -> int:
    return int(config.load()["remote"]["port"])


def saved() -> dict:
    try:
        found = json.loads((config.home() / "remote.json").read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(**values) -> None:
    config.write_private(config.home() / "remote.json", json.dumps(values))


def binary() -> str | None:
    named = os.environ.get("OPENTEAM_TAILSCALE_BIN")
    if named:
        return named if os.path.isfile(named) else None
    # Under launchd the PATH is short, so the usual places are looked at too.
    return shutil.which("tailscale") or next((p for p in (APP_PATH, "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale") if os.path.isfile(p)), None)


def command(*args) -> str:
    return " ".join(["tailscale", *args])


def serve_args() -> list[str]:
    return ["serve", "--bg", "--https=443", f"http://127.0.0.1:{port()}"]


def _tailscale(*args) -> subprocess.CompletedProcess:
    found = binary()
    if not found:
        raise Refused("no_tailscale", "Tailscale is not installed on this computer.", 409,
                      next="Install it from tailscale.com/download, sign in, then try again.")
    try:
        return subprocess.run([found, *args], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as error:
        said = (error.stdout or b"").decode(errors="replace") if isinstance(error.stdout, bytes) else error.stdout or ""
        raise Refused("tailscale_slow", f"Tailscale did not answer `{command(*args)}`. {said.strip()[:500]}".strip(), 409,
                      next="Open Tailscale, follow what it asks, then try again.") from None
    except OSError as error:
        raise Refused("tailscale_failed", f"Tailscale could not be started: {error}", 409) from None


def _json(*args) -> dict:
    done = _tailscale(*args)
    try:
        return json.loads(done.stdout or "{}")
    except ValueError:
        raise Refused("tailscale_failed", f"Tailscale did not answer as expected: {(done.stderr or done.stdout).strip()[:300]}", 409,
                      next="Update Tailscale, then try again.") from None


def this_computer() -> str:
    """The ts.net name of this computer, when everything that phone access needs is there."""
    status = _json("status", "--json")
    if status.get("BackendState") != "Running":
        raise Refused("tailscale_off", "Tailscale is not signed in or not connected.", 409,
                      next="Open Tailscale, sign in and switch it on, then try again.")
    name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    if not name.endswith(".ts.net"):
        raise Refused("no_name", "This computer has no name in your Tailscale network.", 409,
                      next="Switch MagicDNS on at login.tailscale.com/admin/dns, then try again.")
    if not status.get("CertDomains"):
        raise Refused("no_https", "HTTPS certificates are not switched on for your Tailscale network.", 409,
                      next="Switch HTTPS certificates on at login.tailscale.com/admin/dns, then try again.")
    return name


def _served(name: str) -> tuple[dict, bool]:
    """What `tailscale serve` has on port 443 of this computer, and whether that port is open to the whole internet."""
    status = _json("serve", "status", "--json")
    key = f"{name}:443"
    return ((status.get("Web") or {}).get(key) or {}).get("Handlers") or {}, bool((status.get("AllowFunnel") or {}).get(key))


def _ours(handler) -> bool:
    return str((handler or {}).get("Proxy", "")).rstrip("/").endswith(f"127.0.0.1:{port()}")


def turn_on() -> dict:
    name = this_computer()
    handlers, funnel = _served(name)
    if funnel:
        raise Refused("funnel", "Tailscale Funnel is on for port 443, which opens it to the whole internet.", 409,
                      next="Run `tailscale funnel --https=443 off`, then try again.")
    if "/" in handlers and not _ours(handlers["/"]):
        raise Refused("port_taken", "Tailscale already serves something else at this computer's address.", 409,
                      next="See `tailscale serve status`, remove that entry if you no longer need it, then try again.")
    done = _tailscale(*serve_args())
    if done.returncode:
        raise Refused("serve_failed", f"`{command(*serve_args())}` failed: {(done.stderr or done.stdout).strip()[:500]}", 409,
                      next="Do what Tailscale says above, then try again.")
    _save(on=True, name=name)
    return {"name": name, "url": f"https://{name}/", "command": command(*serve_args())}


def turn_off() -> dict:
    """The door closes first; then only OpenTeam's own entry of `tailscale serve` is removed."""
    name = saved().get("name")
    _save(on=False, name=name)
    if not name:
        return {"on": False}
    try:
        handlers, _ = _served(name)
        if _ours(handlers.get("/")):
            args = ["serve", "--https=443", *(["--set-path=/"] if len(handlers) > 1 else []), "off"]
            done = _tailscale(*args)
            if done.returncode:
                return {"on": False, "note": f"`{command(*args)}` failed: {(done.stderr or done.stdout).strip()[:300]}"}
            return {"on": False, "command": command(*args)}
    except Refused as error:
        return {"on": False, "note": f"Phone access is off, but Tailscale could not be asked to stop serving: {error.message}"}
    return {"on": False}


# The steps of the setup that can fail: installed, signed in, name and certificate. Any other trouble is that of the second.
STEP_OF = {"no_tailscale": 0, "no_name": 2, "no_https": 2}


def status() -> dict:
    now = saved()
    out = {"on": bool(now.get("on")), "name": now.get("name"), "port": port(), "command": command(*serve_args()), "problem": None, "next": None,
           "step": 3}          # the first step that does not hold; 3: all do
    try:
        out["name"] = this_computer()
    except Refused as error:
        out.update(problem=error.message, next=error.next, step=STEP_OF.get(error.code, 1))
    out["url"] = f"https://{out['name']}/" if out["name"] else None
    return out


# ---- the code that pairs a phone ------------------------------------------------------------------------------

class Pairing:
    def __init__(self):
        self.lock = threading.Lock()
        self.code, self.until, self.tries = None, 0.0, 0

    def new(self) -> str:
        with self.lock:
            self.code = "".join(secrets.choice(ALPHABET) for _ in range(8))
            self.until, self.tries = time.time() + CODE_S, 0
            return self.code

    def claim(self, typed) -> None:
        with self.lock:
            typed = re.sub(r"[\s-]", "", str(typed or "")).upper()
            if not self.code or time.time() > self.until:
                raise Refused("code_over", "This code is no longer valid.", 401,
                              next="On the computer, open Settings > Phone and chat apps > Your phone and show a new code.")
            if not secrets.compare_digest(typed.encode(), self.code.encode()):
                self.tries += 1
                if self.tries >= CODE_TRIES:
                    self.code = None
                    raise Refused("code_over", "Too many wrong tries, so this code has ended.", 401,
                                  next="On the computer, open Settings > Phone and chat apps > Your phone and show a new code.")
                raise Refused("bad_code", "That code is not right. Check it and type it again.", 401)
            self.code = None


def pairing(core) -> Pairing:
    return core.__dict__.setdefault("pairing", Pairing())


# ---- the paired phones ----------------------------------------------------------------------------------------

def device_name(agent: str) -> str:
    kind = next((word for key, word in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Macintosh", "Mac"),
                                        ("Windows", "Windows computer"), ("Linux", "Linux computer")) if key in agent), "Phone")
    browser = next((word for key, word in (("Edg", "Edge"), ("Firefox", "Firefox"), ("FxiOS", "Firefox"), ("CriOS", "Chrome"),
                                           ("Chrome", "Chrome"), ("Safari", "Safari")) if key in agent), None)
    return f"{kind}, {browser}" if browser else kind


def pair(core, code, login: str, agent: str) -> str:
    pairing(core).claim(code)
    token = "crp_" + secrets.token_urlsafe(32)
    now = time.time()
    core.db.insert("devices", hash=_hash(token), name=device_name(agent), login=login, paired=now, seen=now)
    return token


def device(core, token: str) -> dict | None:
    """The phone that holds this session, and note that it was used. 30 days without use end it."""
    row = core.db.one("SELECT * FROM devices WHERE hash=?", _hash(token)) if token else None
    if not row:
        return None
    now = time.time()
    if now - row["seen"] > WEB_SESSION_S:
        core.db.run("DELETE FROM devices WHERE id=?", row["id"])
        return None
    if now - row["seen"] > 60:
        core.db.update("devices", row["id"], seen=now)
    return row


def devices(core) -> list[dict]:
    core.db.run("DELETE FROM devices WHERE seen<?", time.time() - WEB_SESSION_S)
    return core.db.all("SELECT id, name, login, paired, seen, push IS NOT NULL AS notices FROM devices ORDER BY paired")


def rename(core, ident: int, name) -> dict:
    name = re.sub(r"[\x00-\x1f\x7f]", " ", str(name or "")).strip()[:60]
    if not name:
        raise Refused("invalid", "Give the phone a name.")
    if not core.db.run("UPDATE devices SET name=? WHERE id=?", name, ident).rowcount:
        raise Refused("not_found", "This phone is not paired any more.", 404)
    return {"id": ident, "name": name}


def revoke(core, ident: int) -> dict:
    with core.db.tx():
        core.db.run("DELETE FROM devices WHERE id=?", ident)
    door = getattr(core, "phone_door", None)
    if door:
        door.cut(ident)
    return {"removed": ident}


# ---- the listener ---------------------------------------------------------------------------------------------

class PhoneHandler(Handler):
    server: "PhoneServer"
    renew: str | None = None

    def _check(self):
        """Only what `tailscale serve` passes on for this computer's own name, from the account that paired."""
        if self.headers.get("Tailscale-Funnel-Request") is not None:
            raise Refused("funnel", "OpenTeam does not answer requests from the internet.", 403)
        if self.headers.get("Host") != self.server.name:
            raise Refused("bad_host", "This address is not served.", 403)
        origin = self.headers.get("Origin")
        if origin != f"https://{self.server.name}" and (origin is not None or self.command == "POST"):
            raise Refused("bad_origin", "Requests from other pages are not accepted.", 403)
        login = self.headers.get("Tailscale-User-Login")
        if not login:
            raise Refused("no_identity", "Tailscale did not say who you are.", 403,
                          next="Open this address from a device that is signed in to Tailscale with your own account.")
        known = [row["login"] for row in self.server.core.db.all("SELECT DISTINCT login FROM devices")]
        if known and login not in known:
            raise Refused("other_account", "This computer is paired with another Tailscale account.", 403)

    def _device(self) -> dict | None:
        jar = dict(part.strip().partition("=")[::2] for part in (self.headers.get("Cookie") or "").split(";"))
        row = device(self.server.core, jar.get(COOKIE, ""))
        if not row or row["login"] != self.headers.get("Tailscale-User-Login"):
            return None
        self.server.open[self.connection] = row["id"]
        self.token = jar[COOKIE]
        return row

    def _principal(self, via: str = "api") -> Principal:
        row = self._device()
        if not row:
            raise Refused("unauthorized", "This phone is not paired.", 401,
                          next="On the computer, open Settings > Phone and chat apps > Your phone and show a code.")
        return Principal("web", device=row["id"])

    def _send(self, status, body, kind="application/json", cookie=None, **more):
        super()._send(status, body, kind, cookie or self.renew, **more)

    def _cookie(self, token: str) -> str:
        return f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={WEB_SESSION_S}"

    def _get(self):
        path = urlsplit(self.path).path
        self.renew = None
        if path in ("/health", "/mcp"):
            raise Refused("not_found", "No such page.", 404)
        if path == "/api/state" and self._device():
            self.renew = self._cookie(self.token)      # the 30 days count from the last use
        super()._get()

    def _static(self, path: str):
        if not OPEN_FILES.fullmatch(path) and not self._device():
            if path != "/":
                raise Refused("unauthorized", "This phone is not paired.", 401)
            path = "/pair.html"
        super()._static(path)

    def _post(self):
        path = urlsplit(self.path).path
        self.renew = None
        if path == "/api/pair":
            token = pair(self.server.core, self._object().get("code"), self.headers["Tailscale-User-Login"],
                         self.headers.get("User-Agent") or "")
            return self._send(200, {"ok": True}, cookie=self._cookie(token))
        self._principal()
        if not PHONE_POSTS.fullmatch(path):
            raise Refused("only_here", "This can only be done on the computer that OpenTeam runs on.", 403)
        super()._post()


class PhoneServer(Server):
    def __init__(self, main: Server, name: str):
        super().__init__(main.core, port())
        self.RequestHandlerClass = PhoneHandler
        self.name, self.voice, self.scheduler = name, main.voice, main.scheduler
        self.open: dict[socket.socket, int | None] = {}      # connection -> the phone that uses it

    def process_request(self, request, client_address):
        self.open[request] = None
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        self.open.pop(request, None)
        super().shutdown_request(request)

    def cut(self, device_id: int | None = None) -> None:
        """End the connections of one phone, or of all: a live stream stops at once."""
        for connection, holder in list(self.open.items()):
            if device_id is None or holder == device_id:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class Door:
    """Lives in the daemon: opens and closes the listener as the setting says, and turns what happens into notices."""

    def __init__(self, main: Server):
        self.main, self.core = main, main.core
        self.server: PhoneServer | None = None
        self.problem: str | None = None
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.last = self.core.db.value("SELECT coalesce(max(id),0) FROM events")
        self.core.phone_door = self
        self.thread = threading.Thread(target=self._loop, name="phone", daemon=True)

    def sync(self) -> None:
        """`openteam remote on` in a terminal only writes the setting; this is where the daemon follows it."""
        with self.lock:
            now = saved()
            want = now.get("name") if now.get("on") and not self.stopping.is_set() else None
            if self.server and (self.server.name != want or self.server.server_port != port()):
                self._close()
            if want and not self.server:
                try:
                    self.server = PhoneServer(self.main, want)
                except OSError as error:
                    self.problem = f"OpenTeam cannot listen on port {port()}: {error}. Set another under [remote] in config.toml."
                    return
                self.problem = None
                threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _close(self) -> None:
        self.server.shutdown()
        self.server.cut()
        self.server.server_close()
        self.server = None

    def cut(self, device_id: int) -> None:
        if self.server:
            self.server.cut(device_id)

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                self.sync()
                self.look()
            except Exception:
                log.exception("phone access failed; it goes on")
                self.stopping.wait(5)
            with self.core.db.changed:
                if not self.stopping.is_set() and self.core.db.value("SELECT coalesce(max(id),0) FROM events") == self.last:
                    self.core.db.changed.wait(1)

    def look(self) -> None:
        """Read the events after the last one looked at. Outside every transaction, so a slow push holds up nothing."""
        rows = self.core.db.all("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 500", self.last)
        for row in rows:
            self.last = row["id"]
            if row["type"] not in ("approval", "run", "room"):
                continue
            data = json.loads(row["data"])
            if row["type"] == "room":
                if data.get("news"):
                    notify(self.core, "pull", row["room"])
                elif data.get("failed"):
                    notify(self.core, "routine", row["room"], data["failed"])
                elif data.get("waits"):
                    notify(self.core, "waiting", row["room"])
                continue
            run = self.core.db.one("SELECT * FROM runs WHERE id=?", row["run"])
            if row["type"] == "approval" and data.get("state") == "pending":
                notify(self.core, "waiting", row["room"])
            elif not run or run["parent_run"] or row["type"] != "run":
                continue                       # a team's question stands in the lead's room too, and only that one counts
            elif data.get("state") == "needs_input" and data.get("question"):
                notify(self.core, "waiting", row["room"])
            elif data.get("state") in ("done", "partial", "failed", "timeout", "lost") and (run["ended"] or 0) - run["started"] > LONG_S \
                    and not self.core.routines.quiet(run["id"]):
                notify(self.core, "ended", row["room"])

    def stop(self) -> None:
        self.stopping.set()
        with self.core.db.changed:
            self.core.db.changed.notify_all()
        if self.thread.is_alive():
            self.thread.join(5)
        self.sync()


def start(main: Server) -> Door:
    door = Door(main)
    door.sync()
    door.thread.start()
    return door


# ---- notices --------------------------------------------------------------------------------------------------

NOTICES = {"waiting": "Something waits for your answer", "ended": "A long task has ended", "pull": "There is news on a pull request", "routine": "A routine failed and is tried again"}


def notify(core, kind: str, room: str, routine: str | None = None) -> None:
    """Say that something waits for the person ("waiting"), that long work ended ("ended"), that a pull request has news ("pull"),
    or that a routine failed ("routine"). Returns at once."""
    found = core.db.one("SELECT * FROM rooms WHERE id=?", room)
    if found and found["parent_room"]:
        room = found["parent_room"]
        found = core.db.one("SELECT * FROM rooms WHERE id=?", room)
    name = routine or (found or {}).get("name") or "a conversation"
    before = core.__dict__.get("notice")
    core.notice = {"id": max(int(time.time() * 1000), before["id"] + 1 if before else 0), "kind": "ended" if kind == "ended" else "waits", "title": "OpenTeam needs you",
                   "body": f"{NOTICES[kind]}: {name[:80]}",
                   "room": room, "url": "/#work" if kind == "waiting" else f"/#room={room}" if room else "/#settings=routines"}      # a phone opens what it can answer
    rows = core.db.all("SELECT id, push, seen FROM devices WHERE push IS NOT NULL AND seen>?", time.time() - WEB_SESSION_S)
    if rows:
        threading.Thread(target=_push_all, args=(core, rows), daemon=True).start()


def _push_all(core, rows: list[dict]) -> None:
    for row in rows:
        try:
            status = push(row["push"])
            if status in (404, 410):          # the phone gave the subscription up
                core.db.run("UPDATE devices SET push=NULL WHERE id=? AND push=?", row["id"], row["push"])
            elif status >= 300:
                log.warning("a push service answered %s", status)
        except Exception as error:
            log.warning("a notice could not be sent: %s", type(error).__name__)


def endpoint_ok(endpoint) -> bool:
    """Only the push services of Apple, Google and Mozilla: the address comes from the phone, and OpenTeam calls it."""
    if not isinstance(endpoint, str) or len(endpoint) > 1000 or not re.fullmatch(r"https://[a-z0-9.-]+(:443)?/[\w\-.~%!$&'()*+,;=:@/?]*", endpoint, re.A):
        return False
    return bool(PUSH_HOSTS.fullmatch(urlsplit(endpoint).hostname or ""))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _openssl(*args, data: bytes | None = None) -> bytes:
    try:
        done = subprocess.run(["openssl", *args], input=data, capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if not done or done.returncode:
        raise Refused("no_openssl", "Notices need the `openssl` command, and it did not work.", 409, next="Install OpenSSL, then try again.")
    return done.stdout


def vapid_key() -> str:
    """The file with this computer's key for push services, made on first use and readable by the owner only."""
    file = config.home() / "vapid.pem"
    if not file.is_file():
        config.write_private(file, _openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout").decode())
    return str(file)


def public_key() -> str:
    return _b64(_openssl("ec", "-in", vapid_key(), "-pubout", "-outform", "DER")[-65:])


def _raw(der: bytes) -> bytes:
    """openssl signs in DER; the token wants the two numbers side by side, 32 bytes each."""
    at, out = 2 + (der[1] == 0x81), b""
    for _ in range(2):
        length = der[at + 1]
        out += der[at + 2:at + 2 + length].lstrip(b"\0").rjust(32, b"\0")
        at += 2 + length
    return out


def token_for(endpoint: str) -> str:
    # `sub` must be a contact address. A made-up one: the push service learns nothing about the person or the computer.
    claims = {"aud": f"https://{urlsplit(endpoint).hostname}", "exp": int(time.time()) + 12 * 3600, "sub": "mailto:openteam@example.com"}
    signed = f"{_b64(json.dumps({'typ': 'JWT', 'alg': 'ES256'}).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{signed}.{_b64(_raw(_openssl('dgst', '-sha256', '-sign', vapid_key(), data=signed.encode())))}"


def push(endpoint: str) -> int:
    """A push without content: it wakes the phone, which then asks this computer what happened."""
    if not endpoint_ok(endpoint):
        return 410
    url = urlsplit(endpoint)
    headers = {"Authorization": f"vapid t={token_for(endpoint)}, k={public_key()}", "TTL": "86400", "Urgency": "high", "Content-Length": "0"}
    connection = HTTPSConnection(url.hostname, 443, timeout=10)      # no redirect is followed, and no proxy used
    try:
        connection.request("POST", url.path + (f"?{url.query}" if url.query else ""), headers=headers)
        return connection.getresponse().status
    finally:
        connection.close()


# ---- routes ---------------------------------------------------------------------------------------------------

def _page(core) -> dict:
    door = getattr(core, "phone_door", None)
    out = status()
    if out["on"] and door and door.problem:
        out.update(problem=door.problem, next=None)
    return {**out, "devices": devices(core)}


@route("GET", "/api/remote", "web", here=True)
def _state(call):
    return _page(call.core)


@route("POST", "/api/remote", "web", here=True)
def _switch(call):
    if not isinstance(call.args.get("on"), bool):
        raise Refused("invalid", "`on` must be true or false.")
    done = turn_on() if call.args["on"] else turn_off()
    door = getattr(call.core, "phone_door", None)
    if door:
        door.sync()
    return {**_page(call.core), "note": done.get("note")}


@route("POST", "/api/remote/code", "web", here=True)
def _code(call):
    now = saved()
    if not now.get("on") or not now.get("name"):
        raise Refused("phone_off", "Phone access is off.", 409, next="Switch it on first.")
    code = pairing(call.core).new()
    link = f"https://{now['name']}/#pair={code}"
    return {"code": code, "link": link, "minutes": CODE_S // 60, "qr": ["".join("1" if c else "0" for c in row) for row in qr.encode(link)]}


@route("POST", r"/api/remote/devices/(\d+)", "web", here=True)
def _rename(call, ident):
    return rename(call.core, int(ident), call.args.get("name"))


@route("POST", r"/api/remote/devices/(\d+)/revoke", "web", here=True)
def _revoke(call, ident):
    return revoke(call.core, int(ident))


@route("GET", "/api/notice", "web")
def _notice(call):
    return call.core.__dict__.get("notice") or {}


def _own(call) -> int:
    if not call.p.device:
        raise Refused("not_a_phone", "This is only for a paired phone.", 409)
    return call.p.device


@route("GET", "/api/push", "web")
def _push_state(call):
    ident = _own(call)
    return {"key": public_key(), "on": bool(call.core.db.value("SELECT push FROM devices WHERE id=?", ident))}


@route("POST", "/api/push", "web")
def _subscribe(call):
    ident, endpoint = _own(call), call.args.get("endpoint")
    if endpoint is not None and not endpoint_ok(endpoint):
        raise Refused("invalid", "This browser's notice service is not one that OpenTeam sends to.",
                      next="Use Safari, Chrome, Edge or Firefox.")
    call.core.db.run("UPDATE devices SET push=? WHERE id=?", endpoint, ident)
    return {"on": endpoint is not None}
