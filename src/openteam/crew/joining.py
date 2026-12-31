"""Joining the work of shared tasks: from a member's separate copy into that of the conversation, and from there into the project.

`Joining` is the part of `Tasks` (tasks.py) that does this. Everything git does for shared work is here.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path

from ..projects import folders as projects
from ..projects.folders import tree
from ..system import config
from ..system.callers import Principal, Refused, refuse
from ..system.routes import route

log = logging.getLogger("openteam")

STOOD = {"passed": "passed", "failed": "failed", "timeout": "took too long"}       # a check
TAIL_LINES = 60
REPAIRS = 2             # how often work that does not fit goes back to its member


class Joining:
    def _join(self, room: dict, task: dict) -> None:
        """Bring the finished work of a member into the copy of the conversation. Doing it twice changes nothing."""
        core = self.core
        child = self.db.one("SELECT * FROM rooms WHERE id=?", task["child_room"])
        there, own = Path(room["cwd"]).is_dir(), bool(child) and Path(child["cwd"]).is_dir()
        if not there or not own:
            return self._settle(task, "failed", "The separate copy was removed before its work was joined.")
        if core.writing(room["cwd"]) or core.writing(child["cwd"]) or core.peers.answering([child["id"]]):
            return None
        core.holding[-task["id"]] = room["cwd"]          # nobody begins to change it meanwhile
        checks, run = core.checks.by_itself(room), core._active(room["id"])
        if not checks:
            return self._joining(room, child, task)
        if run:                                          # the time of the checks is not the time of the lead
            self.db.update("runs", run["id"], deadline=core.lasting.deadline(run) + (2 * len(checks) + 1) * core.checks.limit)
        threading.Thread(target=self._joining, args=(room, child, task), name="join", daemon=True).start()     # other conversations do not wait for them
        return None

    def _joining(self, room: dict, child: dict, task: dict) -> None:
        core, edit = self.core, None
        try:
            edit = core.states.begin(room, task=task["id"], seat=task["who"])
            self._merge(room, child, task)
        except Exception as error:
            if isinstance(error, Refused) and error.code == "limit_time":      # it would be sent back, and there is no time for that
                return self._settle(task, "failed", f"{error.message} Its work is not joined yet.")
            if not isinstance(error, Refused):
                log.exception("task %s could not be joined; it is tried again", task["id"])
            self.later[room["id"]] = time.time() + 10
        finally:
            core.states.end(edit)
            core.holding.pop(-task["id"], None)
            with self.db.changed:
                self.db.commits += 1
                self.db.changed.notify_all()

    def _merge(self, room: dict, child: dict, task: dict) -> None:
        core, cwd = self.core, room["cwd"]
        if task["id"] in self.asks:
            return self._repair(task, child, self.asks[task["id"]])
        if task["onto"] and head(cwd, "HEAD^1") == task["onto"]:
            undo(cwd, task["onto"])                      # OpenTeam ended while this was being joined
        names = marked(child["cwd"])
        if not names:
            commit(cwd, "Work of the lead")
            saved = commit(child["cwd"], f"{task['title']} ({task['who']})")
            if saved:
                return self._settle(task, "failed", f"git could not save the work: {saved}")
            before = head(cwd)
            brings = projects.git(cwd, "merge-base", "--is-ancestor", child["branch"], "HEAD").returncode
            known = self._checked_before(room, before) if brings and core.checks.by_itself(room) else []
            if not self._joins(task):
                return None
            self.db.update("tasks", task["id"], onto=before)
            done = projects.git(cwd, "merge", "--no-ff", "-m", f"Task {task['number']}: {task['title']} ({task['who']})", child["branch"], timeout=120)
            if not done.returncode:
                changed = projects.git(cwd, "diff", "--name-only", "-z", before, "HEAD").stdout.split("\0")
                found = core.checks.run_here(room) if known else []
                if not self._joins(task):
                    return None if core.closing else undo(cwd, before)
                was = {c["command"]: c["state"] for c in known}
                red = [c for c in found if c["state"] == "failed" and was.get(c["command"]) == "passed"]
                if not red:
                    if found:
                        self._keep(room, found, head(cwd))
                    elif brings:                         # what was found earlier says nothing about these files
                        self.db.update("rooms", room["id"], checked=None)
                    told = [c["state"] for c in found if was.get(c["command"]) != "failed"]        # what failed before says nothing about this work
                    return self._settle(task, "done", None, [n for n in changed if n], checked=1 if told and set(told) == {"passed"} else None)
                undo(cwd, before)
                called = ", ".join(c["name"] for c in red)
                if task["repairs"] >= REPAIRS:
                    return self._settle(task, "failed", f"Joined with the others, {'this check fails' if len(red) == 1 else 'these checks fail'}: {called}.")
                update(child["cwd"], room["branch"])
                self.asks[task["id"]] = self._red(task, red, called)
                return self._repair(task, child, self.asks[task["id"]])
            names = projects.git(cwd, "diff", "--name-only", "--diff-filter=U", "-z").stdout.strip("\0").split("\0")
            projects.git(cwd, "merge", "--abort")
            if names == [""]:
                return self._settle(task, "failed", f"git could not join the work: {(done.stderr or done.stdout).strip()[-300:]}")
            projects.git(child["cwd"], "merge", "--no-ff", "-m", "Bring in the work of the others", room["branch"], timeout=120)
        if task["repairs"] >= REPAIRS:
            return self._settle(task, "failed", f"It changes the same lines as the work of others, and that was not settled: {', '.join(names[:6])}.")
        return self._repair(task, child, (
            f"Your work on task {task['number']} is done, but others changed the same lines meanwhile. Their work is now in your copy, and git marked where the two meet "
            f"(<<<<<<<, =======, >>>>>>>) in: {', '.join(names[:20])}. Settle each place so that both intentions hold, remove the marks, and check the result. "
            "Do not undo what the others did. Then hand in what you settled and how."))

    def _joins(self, task: dict) -> bool:
        """Is the task still to be joined? The person may have stopped it, or OpenTeam ends."""
        return not self.core.closing and self.db.value("SELECT state FROM tasks WHERE id=?", task["id"]) == "joining"

    def _checked_before(self, room: dict, at: str) -> list[dict]:
        """How the checks stand without the work that is to be joined now. What failed then is nobody's fault here."""
        kept = json.loads(self.db.value("SELECT checked FROM rooms WHERE id=?", room["id"]) or "null")
        had = {c["command"]: c for c in kept["checks"] if c["state"] != "stopped"} if kept and kept["at"] == at else {}
        checks = self.core.checks.by_itself(room)
        new = self.core.checks.run_here(room, [c["name"] for c in checks if c["command"] not in had])
        if not new:
            return [had[c["command"]] for c in checks if c["command"] in had]
        found = [*(had[c["command"]] for c in checks if c["command"] in had), *new]
        self._keep(room, found, at)
        bad = [c["name"] for c in found if c["state"] == "failed"]
        if bad and not kept:
            with self.db.tx():
                self.core._message(room["id"], (self.core._latest(room["id"]) or {}).get("id"), "openteam", "notice", f"{'This check failed' if len(bad) == 1 else 'These checks failed'} "
                                   f"already before the work of the members came in: {', '.join(bad)}. Nobody's work is sent back for {'it' if len(bad) == 1 else 'them'}.")
        return found

    def _keep(self, room: dict, found: list[dict], at: str) -> None:
        self.db.update("rooms", room["id"], checked=json.dumps({"at": at, "checks": [{k: c[k] for k in ("name", "command", "state")} for c in found]}))

    @staticmethod
    def _red(task: dict, red: list[dict], called: str) -> str:
        from ..engine.prompts import frame
        wrote = "\n\n".join(f"{c['name']} (`{c['command']}`)\n" + ("\n".join(c["output"].splitlines()[-TAIL_LINES:])[-6_000:] or "It wrote nothing.") for c in red)
        return (f"Your work on task {task['number']} was joined with that of the others, and then {'this check' if len(red) == 1 else 'these checks'} failed: {called}. The join was taken back. "
                f"The work of the others is in your copy now.\n\n{frame('The last lines of the output', wrote)}\n\nFind out whether your change or the meeting of the two is the cause, repair it, "
                "and run the check yourself. Hand in what you changed, and the command you ran with its last lines.")

    def _checks_say(self, room: str) -> str:
        """How the checks stood after the last join, in one sentence."""
        kept = json.loads(self.db.value("SELECT checked FROM rooms WHERE id=?", room) or "null")
        return "Checks after the last join: " + ", ".join(f"{c['name']} {STOOD.get(c['state'], 'could not be run')}" for c in kept["checks"]) + "." if kept else ""

    def _repair(self, task: dict, child: dict, ask: str) -> None:
        core, run = self.core, self.core._latest(task["room"])
        rules = core._latest(child["id"])["policy"]
        rules = core._under(rules, self._policy(Principal(rules["door"]), child))      # as far as it is allowed now
        before = tree(child["cwd"])
        with self.db.tx():
            if not self._joins(task):
                self.asks.pop(task["id"], None)
                return
            if core.peers.answering([child["id"]]):           # the task stays to be joined, so this is tried again
                return
            begun = core._begin(child["id"], "lead", ask, [s["name"] for s in core._seats(child["id"])], "parallel", rules, before, parent_run=run["id"])
            self._runs(task["id"], begun, state="doing", repairs=task["repairs"] + 1, onto=None)
            self.asks.pop(task["id"], None)
            self._changed(task["room"])

    def _settle(self, task: dict, state: str, error: str | None, files=(), checked=None) -> None:
        with self.db.tx():
            if not self._joins(task):
                return
            self.db.update("tasks", task["id"], state=state, error=error, onto=None, checked=checked, files=json.dumps(sorted({*json.loads(task["files"] or "[]"), *files})), ended=time.time(), told=0)
            self._changed(task["room"])


# ---- git -------------------------------------------------------------------------------------------------------------------

def head(folder: str, at: str = "HEAD") -> str:
    return projects.git(folder, "rev-parse", "--verify", "-q", at).stdout.strip()


def undo(folder: str, to: str) -> None:
    """Take a join back. Only in a separate copy, in which everything was saved just before."""
    if projects.is_copy(folder):
        projects.git(folder, "reset", "-q", "--hard", to, timeout=120)


def commit(folder: str, message: str) -> str | None:
    """Save everything in a separate copy on its branch. Returns what went wrong."""
    added = projects.add(folder)
    if added.returncode:
        return added.stderr.strip()[-300:]
    if not projects.git(folder, "diff", "--cached", "--quiet").returncode and projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
        return None
    who = [] if projects.git(folder, "config", "user.email").stdout.strip() else ["-c", "user.name=OpenTeam", "-c", "user.email=openteam@localhost"]
    done = projects.git(folder, *who, "commit", "-q", "-m", message[:500], timeout=120)
    return (done.stderr or done.stdout).strip()[-300:] if done.returncode else None


def marked(folder: str) -> list[str]:
    """Files of an unfinished merge in which the marks of git still stand."""
    if projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
        return []
    top = projects.git(folder, "rev-parse", "--show-toplevel").stdout.strip()
    names = projects.git(folder, "diff", "--name-only", "-z", "HEAD").stdout.split("\0")
    out = []
    for name in filter(None, names):
        try:
            data = (Path(top) / name).read_bytes()
        except OSError:
            continue
        if re.search(rb"^<{7} .*^>{7} ", data, re.S | re.M):
            out.append(name)
    return out


def update(folder: str, branch: str) -> None:
    """Before a member's next task: the work of the others comes into its copy. What does not fit is settled when its work is joined."""
    if marked(folder):                       # a half-settled merge would be saved with its marks, and later be taken for finished work
        projects.git(folder, "merge", "--abort")
    commit(folder, "Work in between")
    if projects.git(folder, "merge", "--no-edit", branch, timeout=120).returncode:
        projects.git(folder, "merge", "--abort")


# ---- bringing the result into the project -----------------------------------------------------------------------------------

def bring(core, p, room_id: str) -> dict:
    """Join what the crew made in a separate copy into the project's own folder. Only the person does this."""
    core._allow(p, "web")
    room = core._room(p, room_id)
    project = config.load()["projects"].get(room["project"] or "")
    if not projects.is_copy(room["cwd"]) or not project:
        raise refuse("invalid", "This conversation works in the project's own folder already.")
    if any(core._active(one) for one in core.family(room_id)):
        raise refuse("busy", "The crew is still at work here.", 409, next="Wait for it to finish, or stop it.")
    folder = str(Path(str(project)).expanduser().resolve())
    if core.writing(folder):
        raise refuse("busy", "Another conversation changes files in the project's folder now.", 409, next="Try again when it is done.")
    here = projects.branches(folder)
    if here["current"] != room["base"]:
        raise refuse("other_branch", f"The project's folder is on {here['current'] or 'no branch'}, but this work began from {room['base']}.", 409,
                     next=f"Switch the folder to {room['base']} first, or join {room['branch']} yourself.")
    core.holding[0] = folder
    try:
        saved = commit(room["cwd"], room["name"])
        if saved:
            raise refuse("not_saved", saved, 409)
        before = head(folder)
        who = [] if projects.git(folder, "config", "user.email").stdout.strip() else ["-c", "user.name=OpenTeam", "-c", "user.email=openteam@localhost"]
        done = projects.git(folder, *who, "merge", "--no-ff", "-m", room["name"], room["branch"], timeout=120)
        if done.returncode:
            both = [n for n in projects.git(folder, "diff", "--name-only", "--diff-filter=U", "-z").stdout.split("\0") if n]
            if both or not projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
                projects.git(folder, "merge", "--abort")
                raise refuse("conflict", f"The project has moved on meanwhile, and both sides changed: {', '.join(both[:8])}. Nothing was brought in.", 409,
                             next="Let the crew settle it in its copy, then bring it in.")
            raise refuse("not_joined", f"git did not join it, and nothing was changed: {(done.stderr or done.stdout).strip()[-400:]}", 409,
                         next="Commit or put aside your own changes to these files first.")
        names = [n for n in projects.git(folder, "diff", "--name-only", "-z", before, "HEAD").stdout.split("\0") if n]
    finally:
        core.holding.pop(0, None)
    with core.db.tx():
        core._message(room_id, None, "openteam", "notice", f"The person brought the result into {room['project']} ({here['current']}): {len(names)} {'file' if len(names) == 1 else 'files'}." if names else
                      "Everything was in the project already.")
    return {"files": names, "branch": here["current"]}


def settle(core, p, room_id: str) -> dict:
    """The project moved on: its present state comes into the copy, and the crew settles what does not fit."""
    core._allow(p, "web")
    room = core._room(p, room_id)
    if not projects.is_copy(room["cwd"]) or any(core._active(one) for one in core.family(room_id)):
        raise refuse("busy", "This is possible only in a separate copy, when nobody is at work in it.", 409)
    commit(room["cwd"], room["name"])
    edit = core.states.begin(room)
    done = projects.git(room["cwd"], "merge", "--no-edit", room["base"], timeout=120)
    core.states.end(edit)
    names = marked(room["cwd"])
    if not done.returncode or not names:
        return {"settled": True}
    return core.say(p, room_id, text=f"The project has moved on meanwhile. Its present state is now in this copy, and git marked where it meets our work (<<<<<<<, =======, >>>>>>>) in: "
                    f"{', '.join(names[:20])}. Settle each place so that both hold, remove the marks, and check the result.")


# ---- routes --------------------------------------------------------------------------------------------------------------------

@route("POST", "/api/rooms/([^/]+)/bring", "web")
def _bring(call, ident):
    return settle(call.core, call.p, ident) if call.args.get("settle") else bring(call.core, call.p, ident)
