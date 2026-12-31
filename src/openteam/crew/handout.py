"""Handing out shared work: what can start is started, each task in a room of its own, and the lead is woken when there is news.

`Handout` is the part of `Tasks` (tasks.py) that does this, in a thread of its own.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from ..projects import folders as projects
from ..projects.folders import tree
from ..projects.links import REVIEW, strange
from ..system import config
from ..system.callers import OWNER, Refused
from .joining import commit, update

log = logging.getLogger("openteam")

REMIND_S = 24 * 3600
BUILT_ON_CHARS = 6_000  # of a task's result, what each task that builds on it gets
SETTLED = ("done", "failed", "stopped", "dropped")


class Handout:
    def tick(self) -> None:
        """Start what can start, join what is finished, and wake the lead. Git may take a while, so none of it is in a transaction."""
        with self.lock:
            for row in self.db.all("SELECT room FROM tasks WHERE room IS NOT NULL GROUP BY room HAVING sum(state IN ('open','joining') OR told=0) "
                                   "ORDER BY sum(state='doing'), room"):
                if self.later.get(row["room"], 0) > time.time():
                    continue
                try:
                    self._look(row["room"])
                except Exception:
                    log.exception("the tasks of %s could not go on; they are tried again", row["room"])
                    self.later[row["room"]] = time.time() + 10

    def _look(self, room_id: str) -> None:
        core, room = self.core, self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        if not room:
            return
        for task in self.of(room_id):
            if task["state"] == "joining":
                self._join(room, task)
        self._remind(room)
        run = core._active(room_id)
        if not run:
            return
        busy = bool(self.db.one("SELECT 1 FROM turns WHERE run=? AND state IN ('queued','running')", run["id"]))
        tasks = self.of(room_id)
        ready = [t for t in self._ready(tasks) if self.later.get(t["id"], 0) < time.time()]
        if ready and any(t["write"] for t in ready) and not projects.is_copy(room["cwd"]):
            if busy:
                return                       # the lead moves to the copy, so its turn must have ended
            room = self._apart(room, run)
        if ready:
            core.lasting.shares(run)
        for task in ready:
            self._begin(room, run, task)
        tasks = self.of(room_id)
        news = [t for t in tasks if not t["told"] and t["state"] in SETTLED]
        moving = any(t["state"] in ("doing", "joining") or self._waits(t) for t in tasks) or bool(self._ready(tasks))
        if news and not busy and (not moving or any(t["state"] in ("failed", "stopped") for t in news)):
            told = "" if moving or any(t["state"] in ("failed", "stopped") for t in news) else core.reviews.of_work(room, run)
            if told is not None:             # else a second agent checks the whole just now
                self._wake(run, news, told)

    def _remind(self, room: dict) -> None:
        """What waits for a person says so once more, a day after it could begin."""
        core, tasks = self.core, self.of(room["id"])
        for t in tasks:
            if t["kind"] != "person" or t["state"] != "open" or t["taken"] or t["reminded"] or self._open_before(t, tasks):
                continue
            since = max(t["started"] or t["created"], *(u["ended"] or 0 for u in tasks if u["number"] in json.loads(t["after"])), 0)
            if time.time() - since < REMIND_S:
                continue
            run, chat = core._latest(room["id"]), core._chat(room)
            text = f"Task {t['number']} still waits for {t['who'] or 'you'}: {t['title']}. Write "
            text += (f"`done {t['number']}: what came out`" if chat else "here what came out") + ", or tell the lead to go on without it."
            with self.db.tx():
                self.db.update("tasks", t["id"], reminded=time.time())
                core._message(room["id"], run and run["id"], "openteam", "notice", text, ["human"])
                if chat:
                    core._deliver(room["id"], run and run["id"], "notice", text)
                else:
                    core._event("room", room["id"], None, {"room": room["id"], "state": "task", "waits": True})      # a phone hears of it

    def _apart(self, room: dict, run: dict) -> dict:
        """The conversation moves to a separate copy of the project, in which the work of all comes together."""
        core, state = self.core, projects.branches(room["cwd"])
        if not state["git"] or projects.git(room["cwd"], "rev-parse", "--verify", "-q", "HEAD").returncode:
            return room                      # no repository: the members change the folder itself, one after the other
        folder, branch, base = projects.make_copy(room["cwd"], None, room["name"])
        left = f" {state['changed']} changed {'file' if state['changed'] == 1 else 'files'} in the project's folder {'is' if state['changed'] == 1 else 'are'} not committed and not part of it." if state["changed"] else ""
        with self.db.tx():
            self.db.update("rooms", room["id"], cwd=folder, branch=branch, base=base)
            self.db.update("runs", run["id"], tree_before=json.dumps(tree(folder)))
            core._message(room["id"], run["id"], "openteam", "notice", f"The team works in a separate copy, on the branch {branch}. The project's own folder stays as it is until you bring the result in.{left}")
        return self.db.one("SELECT * FROM rooms WHERE id=?", room["id"])

    def _place(self, room: dict, task: dict, apart: bool) -> tuple[dict | None, dict] | None:
        """The room in which a member goes on, if it has one that is free, and where it works. None: not now."""
        last = [t for t in self.of(room["id"]) if t["child_room"] and t["who"] == task["who"]]
        for own in dict.fromkeys(t["child_room"] for t in reversed(last)):
            there = self.db.one("SELECT * FROM rooms WHERE id=?", own)
            latest = self._of_child(own)
            if not there or self.core._active(own) or not Path(there["cwd"]).is_dir() or (latest["id"] != task["id"] and latest["state"] != "done"):
                continue                     # half-done work of another task must not come along
            if apart and there["cwd"] == room["cwd"]:
                continue
            return there, {k: there[k] for k in ("cwd", "branch", "base")}
        if not apart:
            return None, {k: room[k] for k in ("cwd", "branch", "base")}
        folder, branch, base = projects.make_copy(room["cwd"], None, task["title"], name=f"{REVIEW}task" if strange(room) else None)   # a stranger's code stays one
        return None, {"cwd": folder, "branch": branch, "base": base}

    def _begin(self, room: dict, run: dict, task: dict) -> None:
        core, policy = self.core, run["policy"]
        write = bool(task["write"] and policy["write"])
        apart = write and projects.is_copy(room["cwd"])
        seat = json.loads(task["seat"])
        if self.db.one("SELECT 1 FROM tasks WHERE room=? AND who=? AND state='doing'", room["id"], task["who"]) and core._member(task["who"]):
            return                           # a named member does one thing at a time; a coding agent may be there several times
        if core.peers.answering(t["child_room"] for t in self.of(room["id"]) if t["who"] == task["who"]):
            return                           # its session answers a question of another member just now
        login = self._login(seat)
        busy = self.db.all("SELECT seat FROM tasks WHERE state='doing' AND room IS NOT NULL AND seat IS NOT NULL")
        if sum(self._login(json.loads(t["seat"])) == login for t in busy) >= config.load()["limits"]["tasks_at_once"]:
            return                           # the limit that counts is that of the subscription, whichever conversations use it
        if core.accounts.full_until(seat["harness"], seat.get("account"), whole=True):
            with self.db.tx():
                if self.db.value("SELECT state FROM tasks WHERE id=?", task["id"]) == "open":
                    self._pause(task, {"harness": seat["harness"], "account": seat.get("account")})
            return                           # nothing is started into a limit that is known to be full
        if apart:
            if core.writing(room["cwd"]):
                return
            commit(room["cwd"], "Work of the lead")
        try:
            own, where = self._place(room, task, apart)
            if own and apart:
                update(where["cwd"], room["branch"])
            roster = None if own else core._roster(OWNER, [{**{k: seat.get(k) for k in ("harness", "model", "effort", "role", "account", "skills", "tools", "sub")},
                                                            "name": self._called(room, seat["name"]), "write": write, "web": bool(seat.get("web"))}], config.load()["limits"])
            rules = {"door": policy["door"], "write": write, **({"ask": True} if write and policy.get("ask") else {})}
            before = tree(where["cwd"]) if room["project"] else {}
            with self.db.tx():
                if self.db.value("SELECT state FROM tasks WHERE id=? AND taken IS NULL", task["id"]) != "open" or core._run(run["id"])["state"] not in ("queued", "running", "needs_input"):
                    return
                if own:
                    child = own["id"]
                    self.db.run("UPDATE seats SET write=? WHERE room=?", int(write), child)
                    self.db.update("rooms", child, name=f"{task['number']}. {task['title']}"[:80])
                else:
                    child = core._new_room(f"{task['number']}. {task['title']}", where["cwd"], room["project"], room["origin"], None, rules, roster, parent_room=room["id"],
                                           access=room["access"], branch=where["branch"], base=where["base"], web=room["web"])
                names = [s["name"] for s in core._seats(child)]
                begun = core._begin(child, "lead", self._told(room, task), names, "parallel", rules, before, parent_run=run["id"])
                self._runs(task["id"], begun, state="doing", child_room=child, started=time.time(), ended=None, not_before=None)
                self._changed(room["id"])
        except Refused as error:
            if error.code == "limit_hour":
                self.later[task["id"]] = time.time() + 20
                return
            with self.db.tx():
                self.db.update("tasks", task["id"], state="failed", error=error.message, ended=time.time(), told=0)
                self._changed(room["id"])

    def _login(self, seat: dict) -> tuple[str, str | None]:
        return seat["harness"], self.core.accounts.resolve(seat["harness"], seat.get("account"))

    def _called(self, room: dict, name: str) -> str:
        taken = {r["name"].lower() for r in self.db.all("SELECT s.name FROM seats s JOIN rooms r ON r.id=s.room WHERE r.parent_room=?", room["id"])}
        called, number = name, 1
        while called.lower() in taken:
            number += 1
            called = f"{name}-{number}"
        return called

    def _told(self, room: dict, task: dict) -> str:
        """What a member is asked: its task, what it builds on, and what the others do."""
        tasks = self.of(room["id"])
        goal = self.db.value("SELECT ask FROM runs WHERE room=? ORDER BY id LIMIT 1", room["id"]) or ""
        before = [t for t in tasks if t["number"] in json.loads(task["after"]) and t["state"] == "done" and t["result"]]
        parts = [f"Your task is number {task['number']}: {task['title']}", task["text"]]
        if task["waits"] and task["child_run"]:
            parts.append("You were at work on this when the limit of your subscription was used up. Look first at what is there already, and go on from it.")
        if task["done_when"]:
            parts.append(f"## Done when\n{task['done_when']}\n\nHand in the proof: the command you ran and its last lines, or the file and lines to look at. If you cannot "
                         "reach this, say exactly what is missing and stop. Do not replace it with something easier.")
        if before:
            parts.append("## What you build on\n" + "\n\n".join(self._handed_on(t) for t in before))
        parts.append(f"## The whole job, for orientation\n{goal[:3_000]}")
        parts.append(f"## The tasks of the team\n{self.words(room['id'])}\n\nDo only yours. The others work at the same time" +
                     (", each in a separate copy. Finished work is joined with yours afterwards, so stay with the files that your task needs, and leave the committing to OpenTeam." if task["write"] else ".") +
                     " If something in your task depends on what another one does or did, agree on it with `message_teammate`. If your task has several steps, say after each with `progress` how far you are; it disturbs nobody. Hand in what you did, how you checked it, and what is still open or should become a task of its own.")
        return "\n\n".join(filter(None, parts))

    def _handed_on(self, task: dict) -> str:
        """What a finished task gives to one that builds on it."""
        result, files = task["result"], json.loads(task["files"] or "[]")
        cut = f"\n[cut after {BUILT_ON_CHARS} of {len(result)} characters; ask the lead if you need the rest]" if len(result) > BUILT_ON_CHARS else ""
        return (f"Task {task['number']}, {task['title']} ({self._for(task)}):\n{result[:BUILT_ON_CHARS]}{cut}" +
                (f"\nChanged, and joined into the files you have: {', '.join(files[:60])}{' and more' if len(files) > 60 else ''}." if files else ""))

    def _wake(self, run: dict, news: list[dict], checked: str = "") -> None:
        core = self.core
        checked, by = core.reviews.lead_hears(run["room"], checked) if checked else ("", None)
        with self.db.tx():
            run = core._run(run["id"])
            if run["state"] not in ("queued", "running", "needs_input"):
                return
            seqs, joined = [], next((t for t in reversed(news) if t["checked"] or json.loads(t["files"] or "[]")), None)
            for t in news:
                files = json.loads(t["files"] or "[]")
                changed = f" Changed and joined: {', '.join(files[:12])}{' and more' if len(files) > 12 else ''}." if files else ""
                said = f" They say: {t['result']}" if t["kind"] == "person" and t["result"] else ""
                seqs.append(core._message(run["room"], run["id"], "openteam", "notice", f"Task {t['number']}, {t['title']} ({self._for(t)}): {self._word(t, [])}." +
                                          (f" {t['error'].rstrip('.')}." if t["error"] else "") + changed + said + (f" {self._checks_say(run['room'])}" if t is joined else ""), ["lead"], ref_run=t["child_run"]))
                self.db.update("tasks", t["id"], told=1)
            if checked:
                seqs.append(core._message(run["room"], run["id"], "openteam", "notice", checked, ["lead"], ref_run=by))
            self.db.update("runs", run["id"], deadline=core.lasting.deadline(run))
            if not core._queue(run, "lead", "inbox", seqs):
                core.advance(run["id"])
