"""How a project is set up and checked: commands that the person saved, and what came of running them.

A check runs code that an agent may just have written, with the person's own rights and outside every sandbox. So a click of the
person on this computer starts one. By themselves they run in one case only: after the team joined its work, in a project for
which the person switched that on (`after_join`, off at first). Members run the same commands inside their own sandbox.
"""
from __future__ import annotations

import contextlib
import json
import logging
import subprocess
import threading
import time
from pathlib import Path

from ..agents import adapters
from ..system import config
from ..system.callers import check_text
from ..system.processes import failure, kill_group, start_time
from ..system.redact import redact
from ..system.routes import route
from . import folders as projects
from . import records
from .folders import refuse
from .links import CLOSED, strange

log = logging.getLogger("openteam")

MOST = 6                 # checks of one project
LIMIT_S = 20 * 60        # one command
KEPT_LINES, KEPT_CHARS = 200, 20_000     # of its output, from the end
SETUP = "setup"
WAITING = 20             # proposals of members that may wait for the person


class ProjectChecks:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.stops: dict[str, threading.Event] = {}     # a folder where commands run now, and how to stop them
        self.limit = LIMIT_S

    # ---- what is saved

    def settings(self, name: str) -> dict:
        if name not in config.load()["projects"]:
            raise refuse("unknown_project", f"No project {name!r}.", 404)
        waiting = [w for w in self.core._setting("check_proposals", []) if w["project"] == name]
        return {**{k: v for k, v in config.project(name).items() if k != "folder"}, "most": MOST, "proposals": waiting}

    def save(self, name: str, setup, checks, after_join=None) -> dict:
        kept = self.settings(name)["after_join"] if after_join is None else after_join is True
        own = (config._toml().get("projects") or {}).get(name)
        if isinstance(own, dict) and {"setup", "checks", "after_join"} & set(own):
            raise refuse("in_config", "The setup and checks of this project are written in config.toml. Change them there.", 409)
        if not isinstance(checks, list) or len(checks) > MOST:
            raise refuse("invalid", f"A project has at most {MOST} checks.")
        found = []
        for one in checks:
            title, command = (str((one if isinstance(one, dict) else {}).get(k) or "").strip() for k in ("name", "command"))
            if not title or not command:
                raise refuse("invalid", "Each check needs a name and a command.")
            if title.lower() == SETUP or title.lower() in {f["name"].lower() for f in found}:
                raise refuse("bad_name", f"The name {title!r} is taken. Choose another one.")
            found.append({"name": title[:40], "command": _command(command)})
        setup = _command(str(setup or "").strip())
        known = config.projects_file()
        entry = {k: v for k, v in known.get(name, {}).items() if k == "folder"}
        known[name] = {**entry, **({"setup": setup} if setup else {}), **({"checks": found} if found else {}), **({"after_join": True} if found and kept else {})}
        if not known[name]:
            del known[name]
        config.write_private(config.home() / "projects.json", json.dumps(known, indent=1))
        self._drop(name, lambda w: w["command"] in (setup, *(f["command"] for f in found)))
        return self.settings(name)

    def _drop(self, project: str, gone) -> None:
        with self.db.tx():
            waiting = self.core._setting("check_proposals", [])
            self.core._set("check_proposals", [w for w in waiting if w["project"] != project or not gone(w)])

    def propose(self, p, *, name=None, command=None) -> dict:
        """The tool propose_check. It only makes a suggestion that the person sees; it runs and saves nothing."""
        self.core._allow(p, "seat", "lead")
        name, command = " ".join(check_text(name, "name").split())[:40], _command(redact(check_text(command, "command")))
        turn = self.core._turn(p)
        room = self.db.one("SELECT * FROM rooms WHERE id=?", turn["room"])
        project = self.core._project(room)
        if not project:
            raise refuse("no_project", "This conversation has no project, so there is nothing to check.")
        now = config.project(project)
        with self.db.tx():
            waiting = self.core._setting("check_proposals", [])
            if command in (now["setup"], *(c["command"] for c in now["checks"])) or any(
                    (w["project"], w["command"]) == (project, command) for w in waiting):
                return {"proposed": False, "next": "That is saved or proposed already."}
            if len(waiting) >= WAITING:
                raise refuse("limit", "Too many proposals wait for the person already.", 429)
            waiting.append({"id": int(time.time() * 1000), "project": project, "name": name, "command": command, "by": turn["seat"],
                            "room": room["id"], "at": time.time()})
            self.core._set("check_proposals", waiting)
            self.core._event("room", room["id"], None, {"room": room["id"], "state": "proposal"})
        return {"proposed": True, "next": "The person decides whether it is kept. Go on with your work."}

    def forget(self, project: str, ident: int) -> dict:
        self._drop(project, lambda w: w["id"] == ident)
        return self.settings(project)

    def told(self, project: str | None, write: bool) -> str:
        """What a member that changes files hears about them."""
        found = config.project(project) if project and write else None
        if not found or not (found["setup"] or found["checks"]):
            return ""
        lines = ["## Setup and checks of this project"]
        if found["setup"]:
            lines.append(f"If something is missing that the project needs, this command of the person sets it up: `{found['setup']}`")
        if found["checks"]:
            lines += ["After you changed files, run these before you hand in, and give the result of each as it was. One that you could not run "
                      "counts as not run: say so.", *(f"- {c['name']}: `{c['command']}`" for c in found["checks"])]
        return "\n".join(lines)

    # ---- what came of them

    def of_room(self, p, ident: str) -> dict:
        room = self.core._room(p, ident)
        name = self.core._project(room)
        there = Path(room["cwd"]).is_dir()
        found = config.project(name) if name else {"setup": "", "checks": []}
        latest = self._latest(ident, room["cwd"])
        running = room["cwd"] in self.stops
        now = projects.files_tree(room["cwd"]) if there and latest and not running else None

        def last(kind: str, title: str) -> dict | None:
            row = latest.get((kind, title))
            return row and {**{k: row[k] for k in ("id", "command", "state", "exit", "output", "started", "ended")},
                            "current": None if not now or not row["tree"] else now in (row["tree"], row["after"])}
        return {"project": name, "plain": bool(records.of(room["cwd"])), "copy": projects.is_copy(room["cwd"]), "running": running, "files": now, **({"closed": CLOSED} if strange(room) else {}),
                "setup": {"command": found["setup"], "last": last("setup", SETUP)} if found["setup"] else None,
                "checks": [{**c, "last": last("check", c["name"])} for c in found["checks"]]}

    def _latest(self, ident: str, cwd: str) -> dict:
        """The newest row of each command that ran in this conversation, in this folder."""
        family = [r for r in self.core.family(ident) if self.db.value("SELECT cwd FROM rooms WHERE id=?", r) == cwd]
        rows = self.db.all(f"SELECT * FROM check_runs WHERE room IN ({','.join('?' * len(family))}) ORDER BY id", *family)
        return {(r["kind"], r["name"]): r for r in rows}

    def run(self, p, ident: str, names=None, setup=False) -> dict:
        """Run saved commands, one after another. `names` picks checks; nobody can send a command."""
        self.core._allow(p, "web")
        room = self.core._room(p, ident)
        name = self.core._project(room)
        found = config.project(name) if name else {"setup": "", "checks": []}
        if not Path(room["cwd"]).is_dir():
            raise refuse("copy_gone", "The separate copy of this conversation was removed.", 409)
        if strange(room):
            raise refuse("not_yours", CLOSED, 409)
        self.core._readable(room["cwd"])
        if setup:
            jobs = [("setup", SETUP, found["setup"])] if found["setup"] else []
        else:
            jobs = [("check", c["name"], c["command"]) for c in found["checks"] if names is None or c["name"] in names]
        if not jobs:
            raise refuse("not_saved", "This project has no such command.", 404, next="Add it on the page of the project, under Set-up.")
        if self.core.writing(room["cwd"]):
            raise refuse("busy", "A member is changing files here now.", 409, next="Wait for it to finish, then run the checks.")
        with self.db.changed:
            if room["cwd"] in self.stops:
                raise refuse("busy", "Commands run in this folder already.", 409, next="Wait for them, or stop them.")
            stop = self.stops[room["cwd"]] = threading.Event()
        threading.Thread(target=self._run_all, args=(room, jobs, stop), name="checks", daemon=True).start()
        return {"started": [j[1] for j in jobs]}

    def by_itself(self, room: dict) -> list[dict]:
        """The checks that may run without a click after a join. None in a copy of a stranger's code, whatever is switched on."""
        name = self.core._project(room)
        found = config.project(name) if name else None
        return found["checks"] if found and found["after_join"] and not strange(room) else []

    def run_here(self, room: dict, names=None) -> list[dict]:
        """Run the checks that may run by themselves in the copy of a team, in the calling thread, and leave its files as they were.
        Before the first ones the setup runs. Returns {name, command, state, output} of each; only `failed` says something against the work."""
        cwd, checks = room["cwd"], [c for c in self.by_itself(room) if names is None or c["name"] in names]
        if not checks or not projects.is_copy(cwd):
            return []
        with self.db.changed:
            while cwd in self.stops and not self.core.closing:      # the person runs them just now
                self.db.changed.wait(1)
            if self.core.closing:
                return []
            stop = self.stops[cwd] = threading.Event()
        setup, before = config.project(self.core._project(room))["setup"], self._latest(room["id"], cwd).get(("setup", SETUP))
        if setup and (before or {}).get("state") not in ("passed", "failed", "timeout"):
            self._run_all(room, [("setup", SETUP, setup)], stop)
            projects.git(cwd, "reset", "-q", "--hard", timeout=120)
            with self.db.changed:
                self.stops[cwd] = stop
        there = _untracked(cwd)
        rows = {r["name"]: r for r in self._run_all(room, [("check", c["name"], c["command"]) for c in checks], stop)}
        projects.git(cwd, "reset", "-q", "--hard", timeout=120)
        for left in _untracked(cwd) - there:            # a report or the like: it is no work of the team
            with contextlib.suppress(OSError):
                left.unlink()
        return [{**c, "state": (rows.get(c["name"]) or {}).get("state", "stopped"), "output": (rows.get(c["name"]) or {}).get("output") or ""} for c in checks]

    def stop(self, p, ident: str) -> dict:
        self.core._allow(p, "web")
        stop = self.stops.get(self.core._room(p, ident)["cwd"])
        if stop:
            stop.set()
        return {"stopped": bool(stop)}

    def stop_all(self) -> None:
        for stop in list(self.stops.values()):
            stop.set()
        end = time.monotonic() + 6       # their processes are not ours to leave behind
        while self.stops and time.monotonic() < end:
            time.sleep(0.05)

    def _run_all(self, room: dict, jobs: list[tuple], stop: threading.Event) -> list[dict]:
        cwd, done, began = room["cwd"], [], time.time()
        try:
            tree = projects.files_tree(cwd)
            for kind, name, command in jobs:
                if stop.is_set():
                    break
                done.append(self._one(room, kind, name, command, tree, stop))
            # A command may leave files behind, such as a report. That is no change of the work, unless a member wrote meanwhile.
            wrote = self.db.one("SELECT 1 FROM main.turns t JOIN main.rooms r ON r.id=t.room WHERE r.cwd=? AND t.tree IS NOT NULL AND "
                                "coalesce(t.ended, ?)>=?", cwd, began, began)
            after = None if wrote else projects.files_tree(cwd)
            with self.db.tx():
                for row in done if after else ():
                    self.db.update("check_runs", row, after=after)
        except Exception:
            log.exception("the checks of %s failed inside OpenTeam", room["id"])
        finally:
            with self.db.changed:
                self.stops.pop(cwd, None)
                self.db.changed.notify_all()
            self._tell(room["id"])
        return [self.db.one("SELECT * FROM check_runs WHERE id=?", row) for row in done]

    def _one(self, room: dict, kind: str, name: str, command: str, tree: str | None, stop: threading.Event) -> int:
        run = (self.core._latest(room["id"]) or {}).get("id")
        row = self.db.insert("check_runs", room=room["id"], run=run, kind=kind, name=name, command=command, tree=tree, state="running",
                             started=time.time())
        self._tell(room["id"])
        out, state, code = bytearray(), "failed", None
        try:
            # The last word names us in the list of processes, so that a crash can be cleaned up; see kill_orphan.
            proc = subprocess.Popen(["/bin/sh", "-c", command, "openteam"], cwd=room["cwd"], env={**adapters.clean_env(), "OPENTEAM_CHILD": "openteam"},
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as error:
            out += failure(error).encode()
        else:
            self.db.update("check_runs", row, pid=proc.pid, pid_started=start_time(proc.pid))

            def read():
                try:
                    while data := proc.stdout.read1(65536):
                        out.extend(data)
                        del out[:-4 * KEPT_CHARS]
                except (OSError, ValueError):
                    pass
            reader = threading.Thread(target=read, daemon=True)
            reader.start()
            end = time.monotonic() + self.limit
            while proc.poll() is None and not stop.is_set() and time.monotonic() < end:
                time.sleep(0.05)
            code = proc.poll()
            state = "passed" if code == 0 else "failed" if code is not None else "stopped" if stop.is_set() else "timeout"
            kill_group(proc.pid, proc)      # also what it left running
            reader.join(timeout=2)
            if not reader.is_alive():
                proc.stdout.close()
        text = "\n".join(redact(out.decode("utf-8", "replace")).splitlines()[-KEPT_LINES:])[-KEPT_CHARS:]
        self.db.update("check_runs", row, state=state, exit=code, output=text, ended=time.time(), pid=None)
        self._tell(room["id"])
        return row

    def recover(self, kill_orphan) -> None:
        """After a crash of OpenTeam: end what still runs, and say that its result is not known."""
        for row in self.db.all("SELECT * FROM check_runs WHERE state='running'"):
            if row["pid"]:
                kill_orphan(row["pid"], row["pid_started"])
            self.db.update("check_runs", row["id"], state="lost", ended=time.time(), pid=None)

    def _tell(self, room: str) -> None:
        self.core._event("room", room, None, {"room": room, "state": "checks"})


def _untracked(folder: str) -> set[Path]:
    """Files that git neither holds nor ignores."""
    top = projects.git(folder, "rev-parse", "--show-toplevel").stdout.strip()
    return {Path(top) / name for name in projects.git(top, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0") if name} if top else set()


def _command(text: str) -> str:
    if len(text) > 1000 or "\0" in text:
        raise refuse("too_long", "A command may have 1000 characters.", next="Put a longer one into a script of the project.")
    return text


@route("GET", "/api/projects/([^/]+)/checks", "owner", "web")
def _settings(call, name):
    return call.core.checks.settings(name)


@route("POST", "/api/projects/([^/]+)/checks", "web", here=True)
def _save(call, name):
    if call.args.get("forget"):
        return call.core.checks.forget(name, int(call.args["forget"]))
    return call.core.checks.save(name, call.args.get("setup"), call.args.get("checks"), call.args.get("after_join"))


@route("GET", "/api/rooms/([^/]+)/checks", "owner", "web")
def _of_room(call, ident):
    return call.core.checks.of_room(call.p, ident)


@route("POST", "/api/rooms/([^/]+)/checks/run", "web", here=True)
def _run(call, ident):
    names = call.args.get("names")
    if names is not None and not isinstance(names, list):
        raise refuse("invalid", "`names` must be a list.")
    return call.core.checks.run(call.p, ident, names, call.args.get("setup") is True)


@route("POST", "/api/rooms/([^/]+)/checks/stop", "web", here=True)
def _stop(call, ident):
    return call.core.checks.stop(call.p, ident)
