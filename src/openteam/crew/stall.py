"""Shared work that stands still: nobody works, nothing waits for the person, and nothing is timed for later.

After ten minutes of that the lead is woken once. If no work was done since and it stands still again, the person is asked once.
"""
from __future__ import annotations

import json
import logging
import time

from ..engine import pause
from ..engine.db import ACTIVE
from ..system import config

log = logging.getLogger("openteam")

STILL_S = 10 * 60
QUESTION = "This work stopped. Go on, or stop it?"
OPTIONS = ["Go on", "Stop it"]
WAKE = ("This work stands still: nobody is at work and nothing is set for later. Lead, look at the list of tasks and get it going again: "
        "change the plan or do what is missing, and ask for what only a person can answer.")      # the person reads it too


def look(core) -> None:
    for row in core.db.all("SELECT DISTINCT room FROM tasks WHERE room IS NOT NULL AND (state IN ('open','doing','joining','planned') OR told=0)"):
        try:
            _look(core, row["room"])
        except Exception:
            log.exception("could not see whether the work of %s stands still", row["room"])


def _still_since(core, run: dict) -> float | None:
    """Since when this run stands still; None while somebody works, somebody is waited for, or a time is set."""
    db, tasks = core.db, core.tasks.of(run["room"])
    rooms = [run["room"], *(t["child_room"] for t in tasks if t["child_room"])]
    marks, active = ",".join("?" * len(rooms)), ",".join("?" * len(ACTIVE))
    if (db.one(f"SELECT 1 FROM turns t JOIN runs r ON r.id=t.run WHERE t.room IN ({marks}) AND (t.state='running' OR t.state='queued' AND r.state IN ({active}))", *rooms, *ACTIVE)
            or db.one(f"SELECT 1 FROM runs WHERE room IN ({marks}) AND state='needs_input'", *rooms)
            or db.one(f"SELECT 1 FROM approvals WHERE room IN ({marks}) AND state='pending'", *rooms)
            or core.routines.checks(rooms)
            or any(t["id"] < 0 or -t["id"] in core.holding for t in tasks)                    # finished work is being joined
            or core.peers.answering(rooms[1:])
            or any(t["kind"] == "person" and t["state"] == "open" and (t["taken"] or not core.tasks._open_before(t, tasks)) for t in tasks)
            or any((t["not_before"] or 0) > time.time() for t in tasks if t["state"] == "open")):
        return None
    busy = db.all("SELECT seat FROM tasks WHERE state='doing' AND room IS NOT NULL AND seat IS NOT NULL")
    logins = [core.tasks._login(json.loads(t["seat"])) for t in busy]
    if any(logins.count(core.tasks._login(json.loads(t["seat"]))) >= config.load()["limits"]["tasks_at_once"] for t in core.tasks._ready(tasks)):
        return None                                                                          # it waits for a free place
    last = db.value(f"SELECT max(ended) FROM turns WHERE room IN ({marks})", *rooms)
    return max(run["started"], last or 0, *(t[k] or 0 for t in tasks for k in ("created", "started", "ended")))


def _look(core, room: str) -> None:
    run = core._active(room)
    if not run or run["flow"] or run["state"] == "needs_input":
        return
    since = _still_since(core, run)
    if since is None or time.time() - since < STILL_S:
        return
    tasks = core.tasks.of(room)
    # What members did. The words of a lead that was woken do not count.
    done = [sum(t["state"] == "done" for t in tasks), core.db.value("SELECT count(*) FROM runs WHERE task IN (SELECT id FROM tasks WHERE room=?)", room)]
    with core.db.tx():
        run = core._run(run["id"])
        if run["state"] not in ("queued", "running"):
            return
        found = core._setting(f"stall:{run['id']}") or {}
        if found.get("done") != done:
            waits = pause.held(core, [s for s in core._seats(room) if s["name"] == "lead"] or core._seats(room)[:1])
            if waits:
                if not found.get("held"):
                    core._message(room, run["id"], "openteam", "notice", f"This work stands still. The lead is woken later. {waits[1]}", ["human"])
                    core._set(f"stall:{run['id']}", {"held": True})
                return
            seq = core._message(room, run["id"], "openteam", "notice", WAKE, ["lead"])
            core._set(f"stall:{run['id']}", {"done": done})
            core.db.update("runs", run["id"], deadline=core.lasting.deadline(run))
            core._queue(run, "lead", "inbox", [seq])
        elif not found.get("asked"):
            core._set(f"stall:{run['id']}", {**found, "asked": core._ask(run, "openteam", QUESTION, options=OPTIONS)})


def asked(core, run: dict, seq: int) -> bool:
    return (core._setting(f"stall:{run['id']}") or {}).get("asked") == seq


def answered(core, run: dict, text: str, seq: int) -> None:
    """"Stop it" ends the work. Any other word goes to the lead. The caller holds the transaction."""
    if text.strip().rstrip(".!").strip().lower() in ("stop it", "stop"):
        stop: list[int] = []
        core.work._cancel(core._run(run["id"]), None, stop, wake=False)
        core.work.halt(stop)
        return
    run = core._run(run["id"])
    core._run_state(run, "running", deadline=core.lasting.deadline(run))
    core._queue(run, "lead", "inbox", [seq])
    core.advance(run["id"])
