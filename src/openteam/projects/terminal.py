"""Shells in the page: a terminal of the person at this computer, in the folder of a conversation or of a project.

A shell runs every command with the person's own rights and outside every sandbox, so it is only for the page on this computer: never a
phone, a chat app, a token of the command line or an agent (SECURITY.md). It starts only in a project's folder or one of its copies. Each
shell belongs to one page, named by a key that the page made and keeps for itself; the sandboxed preview frame knows neither that key nor
the shell's id, and its requests are refused by their Origin and Sec-Fetch-Site.

Output goes into a kept tail (5,000 lines, 8 MiB) and out over one stream per page (`GET /api/terminals/out`), so a reload or a broken
connection picks up where it was. Keys and sizes come by POST. Closing a shell, archiving or deleting its conversation, or a page that does
not come back within GRACE_S stops the shell and everything that descends from it.
"""
from __future__ import annotations

import atexit
import base64
import fcntl
import json
import logging
import os
import re
import secrets
import select
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

from ..system import config
from ..system.callers import Refused, refuse
from ..system.processes import kill_group
from ..system.routes import route
from ..system.shellenv import START, _login_shell
from . import terminal_commands

log = logging.getLogger("openteam")

KEPT_BYTES, KEPT_LINES = 8 << 20, 5000
MOST = 16                 # shells open at once, on all pages together
PANES = 4                 # side by side in one tab
CHUNK = 1 << 16
GRACE_S = 20.0            # a page that went away may come back, after a reload or a lost connection
LOOK_S = 1.5              # how often what runs in the foreground is looked at
PING_S = 5                # also how soon a page that went away is noticed
PAGE = re.compile(r"[A-Za-z0-9_-]{16,64}")
# Started on the far side of the terminal, so that the shell has it as its controlling terminal (job control, Ctrl C). It is only Python
# that the daemon itself runs, and nothing runs between fork and exec of the daemon.
LAUNCH = "import fcntl,os,sys,termios;fcntl.ioctl(0,termios.TIOCSCTTY,0);os.execvp(sys.argv[1],sys.argv[1:])"


def _here(p) -> None:
    if p.scope != "web" or p.device:
        raise refuse("only_here", "A terminal can only be opened in the page on the computer that OpenTeam runs on.", 403)


def _page(value) -> str:
    if not isinstance(value, str) or not PAGE.fullmatch(value):
        raise refuse("invalid", "Say which page asks, with `page`.")
    return value


def _size(cols, rows) -> tuple[int, int]:
    def ok(n, top):
        return isinstance(n, int) and not isinstance(n, bool) and 2 <= n <= top
    return (cols if ok(cols, 1000) else 80), (rows if ok(rows, 500) else 24)


def shown(folder: str) -> str:
    path, user = Path(folder), Path.home()
    return f"~/{path.relative_to(user).as_posix()}" if path.is_relative_to(user) else folder


def shell_env(cwd: str) -> dict:
    """What a person's own terminal starts with. The login shell reads the person's files and sets the rest; nothing of the daemon's own
    secrets or of the session it was started in comes along."""
    env = {key: os.environ[key] for key in START if os.environ.get(key)}
    for key in ("OPENTEAM_HOME", "OPENTEAM_PORT"):     # so that `openteam` in it speaks to this OpenTeam
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.setdefault("LANG", "en_US.UTF-8")
    env.update(TERM="xterm-256color", COLORTERM="truecolor", TERM_PROGRAM="OpenTeam", PWD=cwd)
    return env


class Shell:
    def __init__(self, ident: str, page: str, tab: str, where: dict, cwd: str, proc: subprocess.Popen, fd: int, size: tuple[int, int]):
        self.id, self.page, self.tab, self.where, self.cwd, self.proc, self.fd = ident, page, tab, where, cwd, proc, fd
        self.cols, self.rows = size
        self.kept, self.start, self.lines = bytearray(), 0, 0   # start: the place of kept[0] in all that it ever wrote
        self.pending = bytearray()      # keys that the shell did not take yet
        self.code: int | None = None    # how it ended
        self.running: str | None = None  # the program in the foreground, when it is not the shell
        self.front = proc.pid
        self.closing = False

    @property
    def end(self) -> int:
        return self.start + len(self.kept)

    def add(self, data: bytes) -> None:
        self.kept += data
        self.lines += data.count(b"\n")
        # Cut only now and then, a tenth more than is kept, and at the start of a line, so that what is shown again begins cleanly.
        if len(self.kept) > KEPT_BYTES * 1.1 or self.lines > KEPT_LINES * 1.1:
            cut = max(0, len(self.kept) - KEPT_BYTES)
            if self.lines > KEPT_LINES:
                at = len(self.kept)
                for _ in range(KEPT_LINES):
                    at = self.kept.rfind(b"\n", 0, at)
                cut = max(cut, at + 1)
            line = self.kept.find(b"\n", cut)
            cut = line + 1 if 0 <= line < cut + 4096 else cut
            self.lines -= self.kept.count(b"\n", 0, cut)
            del self.kept[:cut]
            self.start += cut

    def since(self, at: int | None, most: int) -> tuple[int, bytes]:
        begin = self.start if at is None or at < self.start or at > self.end else at
        return begin, bytes(self.kept[begin - self.start: begin - self.start + most])

    def shown(self) -> dict:
        return {"id": self.id, "tab": self.tab, **self.where, "folder": shown(self.cwd),
                "shell": Path(self.proc.args[-2]).name, "alive": self.fd is not None, "code": self.code, "running": self.running}


class Terminals:
    """Every shell of the daemon. One thread reads them all; the streams of the pages wait on `changed`."""

    def __init__(self, core):
        self.core = core
        self.shells: dict[str, Shell] = {}
        self.pages: dict[str, list] = {}         # page: [streams open now, when the last one ended or the page began]
        self.changed = threading.Condition()
        self.tick = 0                             # one more for each change of output or state
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_w, False)
        self.stopped = False
        self.thread: threading.Thread | None = None
        atexit.register(self.stop_all)

    # ---- where a shell may start

    def _where(self, p, room=None, project=None) -> tuple[dict, str]:
        if room:
            found = self.core._room(p, room)
            name = self.core._project(found)
            if not name:
                raise refuse("no_project", "A terminal opens only in a project's folder or one of its copies, and this conversation has neither.", 409)
            return {"room": found["id"], "project": name}, found["cwd"]
        folder = config.load()["projects"].get(project) if isinstance(project, str) else None
        if not folder:
            raise refuse("unknown_project", "Choose one of your projects for the terminal.", 404)
        return {"room": None, "project": project}, str(Path(str(folder)).expanduser().resolve())

    def open(self, p, page, *, room=None, project=None, tab=None, cols=None, rows=None, run=None) -> dict:
        _here(p)
        page = _page(page)
        where, cwd = self._where(p, room, project)
        if not Path(cwd).is_dir():
            raise refuse("no_folder", f"The folder {shown(cwd)} is not there any more.", 409)
        shell = _login_shell()
        if not shell:
            raise refuse("no_shell", "No login shell was found for your account, so no terminal can start.", 409,
                         next="Set your shell in the settings of your computer, then try again.")
        with self.changed:
            mine = [s for s in self.shells.values() if s.page == page and s.tab == tab]
            if len(self.shells) >= MOST:
                raise refuse("too_many", f"{MOST} terminals are open. Close one first.", 409)
            if tab is not None and (not isinstance(tab, str) or not mine or len(mine) >= PANES):
                raise refuse("invalid", f"A tab holds at most {PANES} terminals side by side.", 409)
        size = _size(cols, rows)
        master, slave = os.openpty()
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", size[1], size[0], 0, 0))
        try:
            proc = subprocess.Popen([sys.executable, "-I", "-S", "-c", LAUNCH, shell, "-l"], stdin=slave, stdout=slave, stderr=slave,
                                    cwd=cwd, env=shell_env(cwd), start_new_session=True, close_fds=True)
        except OSError as error:
            os.close(master)
            raise refuse("not_started", f"The shell did not start: {error.strerror or error}.", 409) from None
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        made = Shell(secrets.token_urlsafe(12), page, tab or secrets.token_urlsafe(6), where, cwd, proc, master, size)
        if run:
            made.pending += run.encode() + b"\r"     # it waits in the terminal until the shell reads it, as typed ahead
        with self.changed:
            self.shells[made.id] = made
            self.pages.setdefault(page, [0, time.monotonic()])
            self._changed()
        self._start()
        log.info("terminal %s opened in %s", made.id, where["project"])
        return made.shown()

    # ---- what the page sends

    def _mine(self, p, ident, page) -> Shell:
        _here(p)
        found = self.shells.get(ident) if isinstance(ident, str) else None
        if not found or found.page != _page(page):
            raise refuse("not_found", "This terminal is not open any more.", 404)
        return found

    def keys(self, p, ident, page, data) -> dict:
        shell = self._mine(p, ident, page)
        if not isinstance(data, str) or len(data) > 200_000:
            raise refuse("invalid", "Send at most 200,000 characters at once.")
        if shell.fd is None:
            raise refuse("ended", "This terminal has ended.", 409)
        with self.changed:
            shell.pending += data.encode("utf-8", "surrogateescape")
        self._wake()
        return {"ok": True}

    def size(self, p, ident, page, cols, rows) -> dict:
        shell = self._mine(p, ident, page)
        shell.cols, shell.rows = _size(cols, rows)
        with self.changed:
            if shell.fd is not None:
                try:
                    fcntl.ioctl(shell.fd, termios.TIOCSWINSZ, struct.pack("HHHH", shell.rows, shell.cols, 0, 0))
                except OSError:
                    pass
        return {"ok": True}

    def close(self, p, ident, page) -> dict:
        self._stop(self._mine(p, ident, page))
        return {"ok": True}

    def listed(self, p, page) -> dict:
        _here(p)
        page = _page(page)
        with self.changed:
            self.pages.setdefault(page, [0, time.monotonic()])
            return {"terminals": [s.shown() for s in self.shells.values() if s.page == page], "most": MOST, "panes": PANES}

    # ---- the stream of a page

    def stream(self, handler, p, query: dict) -> None:
        _here(p)
        # The sandboxed frame has no origin of its own: what it asks for comes from another site, also when it opens an address itself.
        if (handler.headers.get("Sec-Fetch-Site") or "same-origin") != "same-origin":
            raise Refused("bad_origin", "Requests from other pages are not accepted.", 403)
        page = _page(query.get("page"))
        at = {}
        for part in str(query.get("at") or "").split(","):
            ident, _, place = part.partition(":")
            if place.isdigit():
                at[ident] = int(place)
        handler.close_connection = True
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Connection", "close")
        handler.end_headers()
        handler.wfile.write(b"retry: 2000\n\n")
        with self.changed:
            self.pages.setdefault(page, [0, time.monotonic()])[0] += 1
        seen, said = -1, None
        try:
            while not (self.stopped or self.core.closing):
                with self.changed:
                    self.changed.wait_for(lambda: self.tick != seen or self.stopped, timeout=PING_S)
                    seen = self.tick
                    mine = [s for s in self.shells.values() if s.page == page]
                    state = [s.shown() for s in mine]
                    out = []
                    for s in mine:
                        begin, data = s.since(at.get(s.id), CHUNK * 4)
                        if data:
                            out.append({"id": s.id, "from": begin, "data": base64.b64encode(data).decode()})
                            at[s.id] = begin + len(data)
                            if at[s.id] < s.end:
                                self.tick += 1          # more is there: the next round sends it
                text = "".join(f"event: out\ndata: {json.dumps(o)}\n\n" for o in out)
                if state != said:
                    text += f"event: state\ndata: {json.dumps({'terminals': state})}\n\n"
                    said = state
                handler.wfile.write(text.encode() if text else b": still here\n\n")
                handler.wfile.flush()
        finally:
            with self.changed:
                self.pages[page] = [self.pages[page][0] - 1, time.monotonic()]

    # ---- the one thread that reads them

    def _changed(self) -> None:
        self.tick += 1
        self.changed.notify_all()

    def _wake(self) -> None:
        try:
            os.write(self.wake_w, b".")
        except OSError:
            pass

    def _start(self) -> None:
        with self.changed:
            if self.thread and self.thread.is_alive():
                return
            self.thread = threading.Thread(target=self._loop, name="terminals", daemon=True)
            self.thread.start()

    def _loop(self) -> None:
        looked = 0.0
        while not self.stopped:
            with self.changed:
                reading = {s.fd: s for s in self.shells.values() if s.fd is not None}
                writing = [s.fd for s in reading.values() if s.pending]
            try:
                ready, free, _ = select.select([self.wake_r, *reading], writing, [], LOOK_S)
            except (OSError, ValueError):       # a terminal was closed meanwhile
                ready, free = [], []
            if self.wake_r in ready:
                os.read(self.wake_r, 4096)
            with self.changed:
                # One that was closed since: its number may be that of another open file by now.
                reading = {fd: shell for fd, shell in reading.items() if shell.fd == fd}
                for fd in free:
                    shell = reading.get(fd)
                    if not shell:
                        continue
                    try:
                        done = os.write(fd, shell.pending[:CHUNK])
                        del shell.pending[:done]
                    except BlockingIOError:
                        pass
                    except OSError:
                        shell.pending.clear()
                for fd in ready:
                    shell = reading.get(fd)
                    if not shell:
                        continue
                    try:
                        data = os.read(fd, CHUNK)
                    except BlockingIOError:
                        continue
                    except OSError:              # EIO: nothing holds the other side any more
                        data = b""
                    if data:
                        shell.add(data)
                    else:
                        self._ended(shell)
                    self._changed()
            if time.monotonic() - looked >= LOOK_S:
                looked = time.monotonic()
                try:
                    self._look()
                except Exception:               # this thread serves every terminal, so it goes on
                    log.exception("the terminals could not be looked at")

    def _ended(self, shell: Shell) -> None:
        if shell.fd is not None:
            os.close(shell.fd)
            shell.fd = None
        shell.pending.clear()
        shell.running = None
        try:
            shell.code = shell.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            shell.code = None

    def _look(self) -> None:
        """What runs in each one, and which have to stop: their page went away, or their conversation was archived or deleted."""
        now, gone = time.monotonic(), []
        with self.changed:
            shells = list(self.shells.values())
            for page, (streams, since) in list(self.pages.items()):
                if streams <= 0 and now - since > GRACE_S:
                    gone += [s for s in shells if s.page == page]
                    del self.pages[page]
        for shell in shells:
            if shell.where["room"] and shell not in gone:
                row = self.core.db.one("SELECT archived FROM rooms WHERE id=?", shell.where["room"])
                if not row or row["archived"]:
                    gone.append(shell)
            with self.changed:
                if shell.fd is None or shell in gone:
                    continue
                try:
                    front = os.tcgetpgrp(shell.fd)
                except OSError:
                    continue
            if front != shell.front:
                shell.front = front
                running = None if front == shell.proc.pid else _name(front)
                if running != shell.running:
                    with self.changed:
                        shell.running = running
                        self._changed()
        for shell in gone:
            self._stop(shell)

    def _stop(self, shell: Shell) -> threading.Thread | None:
        """Hang up its terminal, which ends the shell and the jobs it started, then stop whatever of its tree is left."""
        with self.changed:
            if shell.closing:
                return None
            shell.closing = True
            self.shells.pop(shell.id, None)
            fd, shell.fd = shell.fd, None
            self._changed()
        self._wake()
        hang_up = (lambda: os.close(fd)) if fd is not None else None
        end = threading.Thread(target=kill_group, args=(shell.proc.pid, shell.proc, hang_up), daemon=True)
        end.start()
        log.info("terminal %s closed", shell.id)
        return end

    def stop_all(self) -> None:
        self.stopped = True
        with self.changed:
            shells = list(self.shells.values())
            self.changed.notify_all()
        self._wake()
        for end in [self._stop(shell) for shell in shells]:
            if end:
                end.join(timeout=8)


def _name(group: int) -> str | None:
    try:
        out = subprocess.run(["ps", "-o", "comm=", "-p", str(group)], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out).name.lstrip("-")[:40] or None


def of(core) -> Terminals:
    found = getattr(core, "terminals", None)
    if found is None:
        found = core.terminals = Terminals(core)
    return found


@route("GET", r"/api/terminals", "web", here=True)
def _list(call):
    return of(call.core).listed(call.p, call.args.get("page"))


@route("POST", r"/api/terminals", "web", here=True)
def _open(call):
    """A new terminal, or with `saved` the terminals of a saved command: one line after another in one, or one for each side by side."""
    a, terminals = call.args, of(call.core)
    more = {"room": a.get("room"), "project": a.get("project"), "cols": a.get("cols"), "rows": a.get("rows")}
    if a.get("saved") is None:
        return {"terminals": [terminals.open(call.p, a.get("page"), tab=a.get("tab"), **more)]}
    where, _ = terminals._where(call.p, more["room"], more["project"])
    saved = terminal_commands.find(call.core, a.get("saved"), where["project"])
    if saved["how"] != "split":
        return {"terminals": [terminals.open(call.p, a.get("page"), run=" && ".join(saved["lines"]), **more)]}
    first = terminals.open(call.p, a.get("page"), run=saved["lines"][0], **more)
    return {"terminals": [first, *(terminals.open(call.p, a.get("page"), tab=first["tab"], run=line, **more) for line in saved["lines"][1:])]}


@route("POST", r"/api/terminals/([^/]+)/keys", "web", here=True)
def _keys(call, ident):
    return of(call.core).keys(call.p, ident, call.args.get("page"), call.args.get("data"))


@route("POST", r"/api/terminals/([^/]+)/size", "web", here=True)
def _resize(call, ident):
    return of(call.core).size(call.p, ident, call.args.get("page"), call.args.get("cols"), call.args.get("rows"))


@route("POST", r"/api/terminals/([^/]+)/close", "web", here=True)
def _close(call, ident):
    return of(call.core).close(call.p, ident, call.args.get("page"))


def stream(handler, p, query: dict) -> None:
    """GET /api/terminals/out, from server/http.py: it writes as output comes."""
    of(handler.server.core).stream(handler, p, query)
