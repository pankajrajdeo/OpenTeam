"""Work that stands still, and work that goes round in circles.

Shared work in which nobody works, nothing waits for the person, and nothing is timed for later: after ten minutes of that the lead is
woken once. If no work was done since and it stands still again, the person is asked once.

A turn that does the same step again and again, or whose steps keep failing, or that has made very many calls or takes very much memory,
is stopped and the person is asked "Go on" or "Stop" (`Watch`). It goes on in the same session, like a turn that a used-up limit stopped.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections import deque

from ..engine import pause
from ..engine.db import ACTIVE
from ..system import config
from ..system.callers import shown_name
from ..system.processes import free_memory, tree_memory

log = logging.getLogger("openteam")

STILL_S = 10 * 60
QUESTION = "This work stands still: nobody works on it and nothing waits for you. Go on, or stop it?"
OPTIONS = ["Go on", "Stop it"]
ASK = ["Go on", "Stop"]          # about a turn: the words that `lasting.answered` knows
CALLS = ("command", "read", "edit", "search", "web", "tool", "image")       # the steps that are calls; planning, thinking and saying are not
SAME, OF, FAILING = 3, 10, 5          # the same call with the same result so many times among the last so many; so many failed calls in a row
CHECK_EVERY = 10                      # the calls of a conversation are counted after each so many of a turn
MEMORY_CAP = 8 << 30                  # bytes that a turn with everything it started may take, and at most half of the computer's
IDENTITY = ("command", "path", "query", "url", "input", "diff")
# How a turn is told, when it goes on, why it was stopped.
NOTES = {"stuck": "you seemed to be going in circles", "calls": "you had made very many calls", "memory": "you and what you started took very much memory"}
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


# ---- a turn that goes round in circles ---------------------------------------------------------------------------

def _digest(text: str) -> str:
    """The same words with the numbers left out: the time that a test took is no news."""
    return hashlib.sha1(re.sub(r"\d+", "#", text).encode("utf-8", "replace")).hexdigest()


class Watch:
    """Watches the finished calls of every turn. It never judges a turn that is not over: it asks the runner to stop it (the same
    signal as "Stop"), and the scheduler then asks the person. State lives in memory, as the turn does."""

    def __init__(self, core):
        self.core, self.db = core, core.db
        self.recent: dict[int, deque] = {}        # turn -> (key, what the call was and how it ended, whether it failed) of the last calls
        self.failing: dict[int, int] = {}         # turn -> how many calls failed in a row
        self.counted: dict[int, int] = {}         # turn -> its calls so far
        self.stopped: dict[int, tuple[str, str]] = {}      # turn -> why it is being stopped: (kind, what to say)

    def forget(self, turn_id: int) -> None:
        for known in (self.recent, self.failing, self.counted):
            known.pop(turn_id, None)

    def take(self, turn_id: int) -> tuple[str, str] | None:
        """Why this turn was stopped, once, when its process has ended."""
        return self.stopped.pop(turn_id, None)

    def stop(self, turn_id: int, kind: str, text: str) -> None:
        signal = self.core.signals.get(turn_id)
        if signal and turn_id not in self.stopped:
            self.stopped[turn_id] = (kind, text)
            signal.set()

    def step(self, turn: dict, row: dict) -> None:
        """A step was saved. Only a call that has just ended counts, once, and not what a helper does: it is the turn that goes round."""
        turn_id = turn["id"]
        if row["parent"] or row["kind"] not in CALLS or row["state"] not in ("done", "failed") or row["title"].startswith("room: ") or turn_id in self.stopped:
            return
        recent = self.recent.setdefault(turn_id, deque(maxlen=OF))
        if any(key == row["key"] for key, *_ in recent):
            return                                                       # the same call, with one more detail
        detail = json.loads(row["detail"])
        what = (row["kind"], row["title"], *(str(detail.get(k) or "") for k in IDENTITY), row["state"], detail.get("exit"), _digest(str(detail.get("output") or "")))
        recent.append((row["key"], what, row["state"] == "failed"))
        self.failing[turn_id] = self.failing.get(turn_id, 0) + 1 if row["state"] == "failed" else 0
        same = sum(w == what for _, w, _ in recent)
        if same >= SAME:
            return self.stop(turn_id, "stuck", f"seems to go round in circles: it did the same thing {same} times with the same result: `{row['title'].strip()[:150]}`.")
        if self.failing[turn_id] >= FAILING:
            return self.stop(turn_id, "stuck", f"seems to go round in circles: its last {FAILING} steps all failed.")
        self.counted[turn_id] = n = self.counted.get(turn_id, 0) + 1
        if n % CHECK_EVERY == 0 and (calls := self.calls(turn)) >= config.load()["limits"]["tool_calls"]:
            self.stop(turn_id, "calls", f"has made {calls} calls since you last wrote here.")

    def calls(self, turn: dict) -> int:
        """The calls in the work of this turn, with all that works for it, since the person last said something in it."""
        top = self.db.one("SELECT * FROM runs WHERE id=?", turn["run"])
        while top["parent_run"]:
            top = self.db.one("SELECT * FROM runs WHERE id=?", top["parent_run"])
        runs = self.core.runs.below(top["id"])
        marks = ",".join("?" * len(runs))
        rooms = [r["room"] for r in self.db.all(f"SELECT DISTINCT room FROM runs WHERE id IN ({marks})", *runs)]
        since = max(top["started"], self.db.value(f"SELECT max(at) FROM messages WHERE sender='human' AND run IN ({marks})", *runs) or 0)
        return self.db.value(f"SELECT count(*) FROM steps WHERE room IN ({','.join('?' * len(rooms))}) AND run IN ({marks}) AND started>? AND kind IN ({','.join('?' * len(CALLS))})",
                             *rooms, *runs, since, *CALLS)

    def memory(self, turns: dict[int, int]) -> None:
        """turn -> process of the turns at work: any that, with all it started, takes more than the cap is stopped and the person asked."""
        sizes = tree_memory(list(turns.values()))
        total = (free_memory() or (0, MEMORY_CAP * 2))[1]
        for turn_id, pid in turns.items():
            if sizes.get(pid, 0) > min(MEMORY_CAP, total // 2):
                self.stop(turn_id, "memory", f"takes {sizes[pid] / 2**30:.1f} GB of memory, with what it started.")


def stopped(core, turn_id: int, why: tuple[str, str], now_tree: dict | None) -> None:
    """The process of a turn has ended because `Watch` stopped it. The turn is asked about, as one that was cut off in the middle of a
    change: "Go on" goes on in the same session."""
    kind, text = why
    with core.db.tx():
        turn = core.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
        if turn["state"] != "running":
            return
        core.db.run("DELETE FROM tokens WHERE turn=?", turn_id)
        core.db.update("turns", turn_id, pid=None)
        if turn["submitted"]:
            core.turns._commit(turn, json.loads(turn["submitted"]))       # it had handed in its answer: nothing was wrong
        else:
            room = core.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
            name = shown_name(turn["seat"], "The lead")
            if turn["tree"]:        # it may have changed files: the person decides with that in sight, as after any cut-off
                core.lasting._ask(turn, room, f"{kind}: {text}", f"{name} {text}", core.lasting._unsure(turn), now_tree)
            else:
                core._turn_state(turn_id, "lost", error=f"{kind}: {text}")
                core._ask(core._run(turn["run"]), "openteam", f"{name} {text} Shall {'the lead' if turn['seat'] == 'lead' else name} go on?", turn=turn_id, options=ASK)
        core.advance(turn["run"], now_tree)
