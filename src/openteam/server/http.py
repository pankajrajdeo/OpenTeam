"""HTTP on 127.0.0.1: /mcp, /api, /health and the web page. Thin: every rule is in core.py."""
from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import logging.handlers
import os
import re
import shutil
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .. import __version__  # noqa: F401
from ..agents import accounts, added, bring, signin  # noqa: F401
from ..channels import settings as channels  # noqa: F401
from ..crew import desk, memory, orders, proposals, recall, routines, saved_teams, skills, tasks  # noqa: F401
from ..engine import approvals, awake, steps, toolasks, waiting  # noqa: F401
from ..engine.core import Core, open_core
from ..engine.scheduler import Scheduler
from ..engine.sessions import WEB_SESSION_S
from ..projects import begin, checks as projectchecks, files, folders as projects, github_in, links, opening, preview, pulls, pullwatch, search  # noqa: F401
from ..system import config, routes, trust  # noqa: F401  the last ones add routes
from ..system.callers import Principal, Refused
from . import mcp, voice  # noqa: F401

log = logging.getLogger("openteam")
WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".woff2": "font/woff2",
         ".png": "image/png", ".webp": "image/webp", ".webmanifest": "application/manifest+json"}
MAX_BODY = 2_000_000
PING_S = 15
# 'wasm-unsafe-eval' lets the speech engine start; it does not let text run as script.
POLICY = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; "
          "font-src 'self'; manifest-src 'self'; frame-src 'self' blob:; "
          "worker-src 'self'; base-uri 'none'; "
          "form-action 'self'; frame-ancestors 'none'")
# web/frame.html: what runs there may be written by an agent. It reaches no server, ours included.
FRAME_POLICY = ("sandbox allow-scripts; default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; frame-src 'none'; worker-src 'none'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


_seen = {"at": -9.0, "mark": ""}


def _mark() -> str:
    """Another one as soon as a file of the page is another. It is looked up once a second at most."""
    if time.monotonic() - _seen["at"] > 1:
        _seen.update(at=time.monotonic(), mark=hashlib.sha256("".join(f"{p}{s.st_mtime_ns}{s.st_size}" for p in sorted(WEB.rglob("*.*")) for s in [p.stat()]).encode()).hexdigest()[:12])
    return _seen["mark"]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, core: Core, port: int):
        super().__init__(("127.0.0.1", port), Handler)
        self.core = core
        self.voice = voice.Voice()
        self.scheduler: Scheduler | None = None
        self.hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    def server_bind(self):
        """Without asking the network for the name of this computer, as Python's own does: on some Macs that takes half a minute."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):  # a client that went away is normal
            log.exception("request failed")

    def health(self) -> dict:
        """Answers only while the database lock can be had and the scheduler turns."""
        lock = self.core.db.changed
        got = lock.acquire(timeout=5)
        if got:
            try:
                self.core.db.value("SELECT 1")
            finally:
                lock.release()
        beat = time.monotonic() - self.scheduler.beat if self.scheduler else 0
        return {"ok": got and beat < 60, "version": __version__, "pid": os.getpid(), "scheduler_age_s": round(beat, 1)}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server
    crumb: str | None = None
    timeout = 120  # an idle or stalled connection does not hold a thread for ever

    def log_message(self, *args):
        pass

    # ---- answers

    def _send(self, status: int, body, kind="application/json", cookie: str | None = None, keep: bool = False,
              more: dict | None = None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        more = more or {}
        self.send_header("Content-Security-Policy", more.pop("Content-Security-Policy", POLICY))
        for name, value in more.items():
            self.send_header(name, value)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
        # Together these let the page share memory between the threads of the speech engine.
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cache-Control", "private, max-age=31536000, immutable" if keep else "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if status >= 400:  # a body that was not read would be taken for the next request
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _check(self):
        # Host stops DNS rebinding; Origin stops other pages, also those on another local port.
        if self.headers.get("Host") not in self.server.hosts:
            raise Refused("bad_host", "This address is not served.", 403)
        origin = self.headers.get("Origin")
        if origin is not None and origin.removeprefix("http://") not in self.server.hosts:
            raise Refused("bad_origin", "Requests from other pages are not accepted.", 403)

    def _guarded(self, route):
        try:
            self._check()
            route()
        except Refused as error:
            self._send(error.status, {"error": error.body()})
        except OSError:
            self.close_connection = True
        except Exception as error:
            log.exception("%s %s failed", self.command, urlsplit(self.path).path)
            self._send(500, {"error": {"code": "internal", "message": f"{type(error).__name__}: {error}"}})

    def do_GET(self):
        self._guarded(self._get)

    def do_POST(self):
        self._guarded(self._post)

    def _answer(self, found):
        """What a function of routes.TABLE returned: a file, or something for JSON."""
        if isinstance(found, preview.Bytes):                # a picture out of a document
            return self._send(200, found.data, found.kind)
        if not isinstance(found, routes.Download):
            return self._send(200, found)
        size = found.path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", found.kind)
        self.send_header("Content-Length", str(size))
        name = quote(found.name)
        self.send_header("Content-Disposition", f"{'inline' if found.inline else 'attachment'}; filename*=UTF-8''{name}")
        # A sandbox stops the PDF viewer of a browser; a PDF runs no script of ours, and only the page may frame it.
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; object-src 'self'; frame-ancestors 'self'"
                         if found.framed else "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        with open(found.path, "rb") as file:
            shutil.copyfileobj(file, self.wfile, 1 << 20)

    def _routed(self, p: Principal, method: str, path: str, args: dict):
        found = routes.find(method, path)
        if not found:
            raise Refused("not_found", "No such route.", 404)
        function, scopes, here, groups = found
        self.server.core._allow(p, *scopes)
        if here and p.device:
            raise Refused("only_here", "This can only be done on the computer that OpenTeam runs on.", 403)
        self._answer(function(routes.Call(self.server, self.server.core, p, args), *map(unquote, groups)))

    # ---- who asks

    def _principal(self, via: str = "api") -> Principal:
        kind, _, token = (self.headers.get("Authorization") or "").partition(" ")
        self.crumb = None          # the sign-in of the page, when that is how it asks
        if kind.lower() == "bearer":
            found = self.server.core.principal(token.strip(), via)
        else:
            # By hand: SimpleCookie drops every cookie when another local site has set one that it does not understand.
            jar = dict(part.strip().partition("=")[::2] for part in (self.headers.get("Cookie") or "").split(";"))
            found = self.server.core.principal(jar["openteam"]) if "openteam" in jar and via == "api" else None
            found = found if found and found.scope == "web" else None
            self.crumb = jar["openteam"] if found else None
            if found and self.command == "POST" and not self.headers.get("Origin"):   # a browser always sends it
                raise Refused("bad_origin", "Requests of the page must say where they come from.", 403)
        if not found:
            raise Refused("unauthorized", "Not signed in, or the token is no longer valid.", 401,
                          next="For the web page, run `openteam open`.")
        return found

    def _web_cookie(self, token: str) -> str:
        return f"openteam={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={WEB_SESSION_S}"

    def _body(self):
        if "json" not in (self.headers.get("Content-Type") or ""):
            raise Refused("invalid", "Send JSON with Content-Type application/json.", 415)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            raise Refused("too_long", f"The request must have a length of at most {MAX_BODY} bytes.", 413)
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            raise Refused("invalid", "The request is not valid JSON.") from None

    # ---- routes

    def _get(self):
        url = urlsplit(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        core, path = self.server.core, url.path

        def number(name: str, default):
            try:
                return int(query[name]) if name in query else default
            except ValueError:
                raise Refused("invalid", f"{name} must be a whole number.") from None

        if path == "/health":
            state = self.server.health()
            return self._send(200 if state["ok"] else 503, state)
        if path == "/mcp":
            return self._send(405, {"error": {"code": "method", "message": "Use POST."}})
        if path == signin.BACK:          # from the page of another service, so without the cookie of ours; the state proves it
            try:
                name = signin.finish(query)
                done, said = 200, signin.page("Signed in", f"OpenTeam can now use {name}. You can close this window and go back to it.")
            except signin.Trouble as error:
                done, said = 400, signin.page("Not signed in", str(error))
            return self._send(done, said, "text/html")
        if not path.startswith("/api/"):
            return self._static(path)
        p = self._principal()
        if path == "/api/state":          # the page reads it when it starts and as work goes on
            renewed = self.crumb if self.crumb and core.sessions.renew(self.crumb) else None
            return self._send(200, core.state(p), cookie=self._web_cookie(renewed) if renewed else None)
        if path == "/api/rooms":
            return self._send(200, core.rooms(p, number("limit", 50), query.get("archived") == "1"))
        if path == "/api/models":
            return self._send(200, core.models(p, query.get("harness")))
        if path == "/api/thread":
            return self._send(200, core.thread(p, query.get("origin_ref", "")))
        if path == "/api/deliveries":
            return self._send(200, core.deliveries(p))
        if path == "/api/events":
            last = self.headers.get("Last-Event-ID") or ""
            return self._stream(p, int(last) if last.isdigit() else number("after", None), query.get("room"))
        if path == "/api/voice":
            return self._send(200, self.server.voice.state(query.get("language") or "en"))
        if path.startswith("/api/voice/"):
            # The name says which pinned file it is, so the browser may keep it.
            return self._send(200, voice.Voice.file(unquote(path.removeprefix("/api/voice/"))).read_bytes(), "application/octet-stream", keep=True)
        found = re.fullmatch(r"/api/(rooms|conversations)/([^/]+)", path)
        if found:
            show = core.room if found.group(1) == "rooms" else core.conversation
            return self._send(200, show(p, unquote(found.group(2))))
        self._routed(p, "GET", path, query)

    def _post(self):
        core, path = self.server.core, urlsplit(self.path).path
        if path == "/mcp":
            p = self._principal("mcp")
            if p.scope not in mcp.TOOLS:
                raise Refused("not_allowed", f"A {p.scope} token has no MCP tools.", 403)
            body = self._body()
            many = isinstance(body, list)
            replies = [r for r in (mcp.handle(core, p, m, self.headers) for m in (body if many else [body])) if r is not None]
            if not replies:
                return self._send(202, b"")
            status = 200
            if not many and "error" in replies[0] and mcp.modern(body, self.headers.get("MCP-Protocol-Version")):
                status = 404 if replies[0]["error"]["code"] == -32601 else 400
            return self._send(status, replies if many else replies[0])
        if path == "/api/session":
            token = core.session((self._object()).get("code"))
            return self._send(200, {"ok": True}, cookie=self._web_cookie(token))
        p = self._principal()
        if path == "/api/files":      # the file itself is the body
            core._allow(p, "owner", "web", *config.CHATS)
            length = self.headers.get("Content-Length") or ""
            name = unquote(self.headers.get("X-File-Name") or "file")
            return self._send(200, core.files.receive(name, self.rfile, int(length) if length.isdigit() else 0))
        body = self._object()
        request_id = body.get("request_id")
        more = {k: body.get(k) for k in ("files", "access")}
        if path == "/api/tasks":
            return self._send(200, core.start_task(p, text=body.get("text"), project=body.get("project"),
                                                   request_id=request_id))
        if path == "/api/thread":
            return self._send(200, core.say_in_thread(p, origin_ref=body.get("origin_ref"), room=body.get("room"), text=body.get("text"), to=body.get("to"),
                                                      project=body.get("project"), request_id=request_id, place=body.get("place"),
                                                      lead=body.get("lead"), now=body.get("now") is True, web=body.get("web"),
                                                      way=body.get("way"), earlier=body.get("earlier") if p.scope in config.CHATS else None, **more))
        if path == "/api/voice":
            if p.scope not in ("owner", "web"):
                raise Refused("not_allowed", "Only the page can ask for this.", 403)
            return self._send(200, self.server.voice.fetch(body.get("language") or "en"))
        if path == "/api/members":
            return self._send(200, core.save_member(p, **{k: body.get(k) for k in ("name", "harness", "model", "effort", "role", "account", "skills", "tools", "sub", "web", "was")}))
        if path == "/api/crew":
            return self._send(200, core.set_crew(p, **{k: body[k] for k in ("lead", "off") if k in body}))
        found = re.fullmatch(r"/api/members/([^/]+)/delete", path)
        if found:
            return self._send(200, core.remove_member(p, unquote(found.group(1))))
        found = re.fullmatch(r"/api/conversations/([^/]+)/access", path)
        if found:
            return self._send(200, core.set_access(p, unquote(found.group(1)), body.get("access")))
        found = re.fullmatch(r"/api/conversations/([^/]+)/web", path)
        if found:
            return self._send(200, core.set_web(p, unquote(found.group(1)), body.get("on")))
        found = re.fullmatch(r"/api/rooms/([^/]+)/model", path)
        if found:
            return self._send(200, core.conversations.set_model(p, unquote(found.group(1)), body.get("seat"), body.get("model"), body.get("effort")))
        found = re.fullmatch(r"/api/conversations/([^/]+)/(rename|delete)", path)
        if found and found.group(2) == "rename":
            return self._send(200, core.rename(p, unquote(found.group(1)), body.get("name")))
        if found:
            return self._send(200, core.forget(p, unquote(found.group(1))))
        found = re.fullmatch(r"/api/rooms/([^/]+)/(say|cancel)", path)
        if found and found.group(2) == "say":
            return self._send(200, core.say(p, unquote(found.group(1)), text=body.get("text"), to=body.get("to") or None,
                                            request_id=request_id, now=body.get("now") is True, **more))
        if found:
            return self._send(200, core.cancel(p, unquote(found.group(1)), request_id, body.get("run"), body.get("seat")))
        found = re.fullmatch(r"/api/deliveries/(\d+)", path)
        if found:
            return self._send(200, core.settle(p, int(found.group(1)), body.get("state"), body.get("remote_id"), body.get("error")))
        self._routed(p, "POST", path, body)

    def _object(self) -> dict:
        body = self._body()
        if not isinstance(body, dict):
            raise Refused("invalid", "Send a JSON object.")
        return body

    def _static(self, path: str):
        # A page names its own files with the mark of this state of them, so a browser may keep them until one changes.
        found = re.fullmatch(r"/v/([0-9a-f]{12})(/.+)", path)
        path = found.group(2) if found else path
        file = (WEB / ("index.html" if path == "/" else unquote(path).lstrip("/"))).resolve()
        if not file.is_relative_to(WEB) or file.suffix not in TYPES or not file.is_file():
            raise Refused("not_found", "No such page.", 404)
        more = {}
        # The frame for diagrams and previews: sandboxed, so it has no origin of its own and no way to /api. Its two
        # scripts are public code, and without an origin it may only load them when they say anyone may.
        if file.name == "frame.html":
            more = {"Content-Security-Policy": FRAME_POLICY, "X-DNS-Prefetch-Control": "off"}
        elif file.name == "frame.js" or file.name.startswith("mermaid-"):
            more = {"Cross-Origin-Resource-Policy": "cross-origin"}
        body = file.read_bytes()
        if file.suffix == ".html" and file.name not in ("frame.html", "offline.html"):
            body = re.sub(rb'"/(app|views|styles|assets)/', rb'"/v/%s/\1/' % _mark().encode(), body)
        keep = found.group(1) == _mark() if found else file.parent.name in ("vendor", "fonts", "faces")
        self._send(200, body, TYPES[file.suffix], keep=keep, more=more)

    def _stream(self, p: Principal, after: int | None, room: str | None):
        core = self.server.core
        live = {} if p.scope not in config.CHATS else None
        batch, after = core.events(p, after, room, live=live)  # refuses before the headers are out
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b"retry: 2000\n\n")
        while not core.closing:
            for event in batch:
                self.wfile.write(f"{'' if event['id'] is None else 'id: ' + str(event['id']) + chr(10)}event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            if not batch:
                self.wfile.write(b": still here\n\n")
            self.wfile.flush()
            batch, after = core.events(p, after, room, PING_S, live)
            if batch and batch[0]["id"] is None:
                time.sleep(0.08)         # some words at a time, not every letter


def _watch(server: Server, every: float = 30, limit: float = 300) -> None:
    """Exit when the daemon is frozen, so that launchd starts a new one."""
    since = None
    while True:
        time.sleep(every)
        if server.health()["ok"]:
            since = None
        else:
            since = since or time.monotonic()
            log.error("health check failed")
            if time.monotonic() - since >= limit:
                os._exit(70)


def main() -> int:
    home = config.home()
    (home / "logs").mkdir(parents=True, exist_ok=True, mode=0o700)
    handler = logging.handlers.RotatingFileHandler(home / "logs" / "daemon.log", maxBytes=2_000_000, backupCount=3)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[handler, *([logging.StreamHandler()] if sys.stderr.isatty() else [])])
    lock = open(home / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # before recovery: it would end the turns of a living daemon
    except OSError:
        print("openteam: a daemon is running already for this folder", file=sys.stderr)
        return 1
    core = open_core()
    added.carried_over(core)
    core.ensure_token_files()
    try:
        trust.use()
        server = Server(core, config.load()["port"])
    except OSError as error:
        print(f"openteam: cannot listen on port {config.load()['port']}: {error}", file=sys.stderr)
        return 1
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    server.scheduler = Scheduler(core, f"http://127.0.0.1:{server.server_port}/mcp")
    server.scheduler.start()
    desk.of(core).start(f"http://127.0.0.1:{server.server_port}/mcp")
    phone = remote.start(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=_watch, args=(server,), daemon=True).start()
    log.info("openteam %s listens on http://127.0.0.1:%s", __version__, server.server_port)
    stop.wait()
    log.info("stopping")
    phone.stop()
    server.scheduler.stop()
    desk.of(core).stop()
    server.shutdown()
    core.db.close()
    return 0


from . import remote  # noqa: E402,F401  adds routes; at the end, because it builds on the classes above

if __name__ == "__main__":
    sys.exit(main())
