"""Messages between members who work on different tasks of the shared work, and a question to one who has finished.

A message to a member at work reaches it after the step it is on. One who has finished is not woken by it, unless it asks
something: then one short turn of that member, in its own session and without the right to change anything, answers it. The run of
the one who asked stays open until then, and the answer comes in a last turn of it.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..engine import interrupt
from ..engine.db import ACTIVE
from ..system.callers import Refused
from ..system.redact import redact

NOTES = 3               # messages a member may send in one turn to those who work on other tasks
ANSWER_S = 10 * 60      # how long an answer may take
FINISHED = ("done", "joining")
ASKS = "?？؟"


def _name(name: str) -> str:
    return name[:1].upper() + name[1:]


class Peers:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def of(self, room_id: str) -> dict[str, str]:
        """Who else is in the shared work: their name and their room. The lead is one of them."""
        parent = self.db.value("SELECT room FROM tasks WHERE child_room=? AND room IS NOT NULL LIMIT 1", room_id)
        if not parent:
            return {}
        rows = self.db.all("SELECT DISTINCT s.name, s.room FROM seats s JOIN tasks t ON t.child_room=s.room WHERE t.room=? AND s.room!=?", parent, room_id)
        return {**{r["name"]: r["room"] for r in rows}, "lead": parent}

    def tell(self, p, turn: dict, to: str, text: str) -> dict:
        """A message to somebody who works on another task."""
        core, target = self.core, self.of(p.room)[to]
        if core._run(turn["run"])["policy"].get("answers"):
            raise Refused("limit_depth", "A turn that answers a teammate cannot message others.", 429, next="Answer with what you know and say what is missing.")
        with self.db.tx():
            sent = core._messages("turn=? AND kind='note'", turn["id"])
            if any(m["text"] == redact(text) for m in sent):
                return {"sent": False, "next": "This was sent already."}
            if len(sent) >= NOTES:
                raise Refused("limit_messages", f"{NOTES} messages in one turn are the limit.", 429, next="Finish your task with what you know, and say what is unsettled.")
            note = core._message(p.room, turn["run"], p.seat, "note", text, [to], turn=turn["id"])
            core._speak(self.db.one("SELECT * FROM rooms WHERE id=?", p.room), core._run(turn["run"]), p.seat, text, to)
            active = core._active(target)
            active = None if active and active["policy"].get("answers") else active       # one answer after another, each to the one who asked
            begun, why = (None, None) if active else self._asks(p, turn, to, target, text, note)
            if begun:
                return {"sent": True, "next": f"{_name(to)} has finished, and answers this in a short turn. Do not wait: hand in what you have now. The answer comes in a "
                                              "later turn of yours, in which you hand in your final answer."}
            seq = core._message(target, active["id"] if active else None, p.seat, "note", text, [to])
            if active:
                interrupt.tell(core, active, [to], seq, [], now=False)
                return {"sent": True, "next": f"Do not wait. {_name(to)} reads it after the step they are on, and an answer comes in a later turn of yours."}
        return {"sent": True, "next": f"{_name(to)} is not at work now and reads it when they work again, not before" + (f": {why}. Decide with what you know, and say what is unsettled."
                                                                                                                       if why else ".")}

    # ---- a question to one who has finished

    def _asks(self, p, turn: dict, to: str, target: str, text: str, note: int) -> tuple[int | None, str | None]:
        """Begin the turn that answers: its run, or why there is none."""
        core, task = self.core, self.core.tasks._of_child(target)
        if to == "lead" or not any(mark in text for mark in ASKS) or not task or task["state"] not in FINISHED:
            return None, None
        if self.db.one("SELECT 1 FROM main.runs WHERE room=? AND json_extract(policy,'$.answers.seat')=? AND json_extract(policy,'$.answers.task')=?", target, p.seat, task["id"]):
            return None, "you asked them about this task once already"
        room, seat = self.db.one("SELECT * FROM rooms WHERE id=?", target), core._seats(target)[0]
        if not Path(room["cwd"]).is_dir():
            return None, "their separate copy is gone"
        if core.accounts.full_until(seat["harness"], seat["account"], whole=True):
            return None, "the limit of their subscription is used up"
        run = core._run(turn["run"])
        policy = {"door": run["policy"]["door"], "write": False, "answers": {"seat": p.seat, "note": note, "task": task["id"]}}
        try:
            begun = core._begin(target, "openteam", f"{_name(p.seat)} asks you something about the work that you finished.", [to], "parallel", policy, {}, parent_run=run["id"], waits=True)
        except Refused as error:
            return None, error.message[:1].lower() + error.message[1:].rstrip(".")
        self.db.update("runs", begun, until=None, deadline=time.time() + ANSWER_S)
        asked = core._message(target, begun, p.seat, "note", text, [to])
        core._queue(core._run(begun), to, "handoff", [asked], depth=1)
        return begun, None

    def answering(self, rooms) -> bool:
        """Does a member answer such a question in one of these rooms now?"""
        return any(run["policy"].get("answers") for run in map(self.core._active, filter(None, rooms)) if run)

    def step(self, run: dict, now_tree: dict | None) -> None:
        """The turn is over, and with it the run. The caller holds the transaction."""
        last = self.db.one("SELECT * FROM turns WHERE run=? AND state!='interrupted' ORDER BY id DESC LIMIT 1", run["id"])
        state = last["state"] if last else "cancelled"
        self.core.runs.finish(run, state, None if state == "done" else last and last["error"], now_tree)

    def answered(self, run: dict, state: str, wake: bool) -> None:
        """What came of it goes to the one who asked, whose run waited for it."""
        core, about, parent = self.core, run["policy"]["answers"], self.core._run(run["parent_run"])
        said = core._messages("run=? AND kind='answer' AND sender!='human'", run["id"])
        text = said[-1]["text"] if said else "They did not answer" + (", because the person stopped it." if state == "cancelled" else ".")
        if not wake or parent["state"] not in ACTIVE:           # the one who asked was stopped with it
            return
        core._message(parent["room"], parent["id"], run["seats"][0], "note", text, [about["seat"]], reply_to=about["note"])
        core.advance(parent["id"])
