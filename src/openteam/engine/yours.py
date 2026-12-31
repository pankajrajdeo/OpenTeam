"""What waits for the person, counted in one place, so that the list, the Dock, the menu bar and the phone say the same number.

It is the number of rows under "Waits for you": each conversation that waits for a yes, an answer or a task, or whose work failed and was
not looked at yet; and one row for each kind of thing to decide. What only finished waits for nobody: it has a dot in the list, is named
under "At work", and is not counted. What runs is counted apart from it.
"""
from __future__ import annotations

import time

from ..system.callers import Refused
from ..system.routes import route
from .db import ACTIVE

FAILED = ("failed", "timeout", "lost", "partial")
NEWS = (*FAILED, "done", "unread")      # `unread`: the person marked it


class Yours:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def news(self, room: dict) -> str | None:
        """How the last work in a room ended, when the person has not looked since. `answer`: work that did not begin on the page, or for the
        lead of a terminal; it is new, but nobody waits with it."""
        if room["looked"] == 0:
            return "unread"
        if room["parent_room"] and self.db.one("SELECT 1 FROM rooms WHERE id=?", room["parent_room"]):
            return None                              # the lead tells of it
        run = self.core._latest(room["id"])
        if not run or run["state"] in (*ACTIVE, "cancelled") or (run["ended"] or 0) <= (room["looked"] or 0):
            return None
        if self.core.reading._quiet(run, self.db.all("SELECT * FROM turns WHERE run=?", run["id"])):
            return None
        return run["state"] if run["policy"]["door"] == "web" and not run["parent_run"] else "answer"

    def _groups(self, rooms: list[dict]) -> dict[str, list[dict]]:
        """Rooms by the conversation they belong to, without what is archived."""
        out: dict[str, list[dict]] = {}
        for room in rooms:
            top = room["parent_room"] and self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) or room
            if not top["archived"]:
                out.setdefault(self.core.conversations.ref(top), []).append(room)
        return out

    def unseen(self, kinds=NEWS) -> dict[str, list[dict]]:
        """The conversations whose last work ended in one of these ways, and nobody looked since."""
        return self._groups([r for r in self.db.all("SELECT * FROM rooms r WHERE archived IS NULL AND (looked=0 OR EXISTS (SELECT 1 FROM runs x WHERE x.room=r.id AND x.ended>coalesce(r.looked,0)))")
                             if self.news(r) in kinds])

    def conversations(self) -> tuple[dict, dict]:
        """(those that wait for the person, those that go on without), each as its key and its rooms."""
        live = self._groups(self.db.all(f"SELECT * FROM rooms WHERE id IN (SELECT room FROM runs WHERE state IN ({','.join('?' * len(ACTIVE))}))", *ACTIVE))
        asks = self._groups([r for r in self.db.all("SELECT * FROM rooms WHERE id IN (SELECT room FROM runs WHERE state='needs_input' UNION SELECT room FROM approvals WHERE state='pending' "
                                                    "UNION SELECT room FROM tasks WHERE kind='person' AND state='open')")
                             if (self.core._active(r["id"]) or {}).get("state") == "needs_input" or self.db.one("SELECT 1 FROM approvals WHERE room=? AND state='pending'", r["id"])
                             or (self.core.tasks.count(r["id"]) or {}).get("yours")])
        news = self.unseen(FAILED)
        waits = {**{key: rooms for key, rooms in news.items() if key not in live}, **asks}
        return waits, {key: rooms for key, rooms in live.items() if key not in waits}

    def decisions(self) -> dict:
        """What the team or somebody else proposes and nobody has decided. It has no conversation."""
        core = self.core
        return {"proposals": core.memory.count(), "proposed": core.proposals.count(), "check_proposals": [w["project"] for w in core._setting("check_proposals", [])],
                "routines_stuck": core.routines.stuck(), "questions": self.db.value("SELECT count(*) FROM desk_questions WHERE state='waiting' AND channel!=''")}

    def counts(self) -> dict:
        waits, works = self.conversations()
        mine = self.decisions()
        kinds = [mine["proposals"], *mine["proposed"].values(), mine["check_proposals"], mine["routines_stuck"], mine["questions"], self.core.waiting.open()]
        return {"waits": len(waits) + sum(map(bool, kinds)), "works": len(works)}

    def looked(self, p, room_id: str, on: bool = True) -> dict:
        """The person has seen how the work here ended, or wants to see it as new again."""
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            self.core._room(p, room_id)
            ours = self.core.family(room_id)
            now = time.time() if on else 0
            self.db.run(f"UPDATE rooms SET looked=? WHERE id IN ({','.join('?' * len(ours if on else [room_id]))})", now, *(ours if on else [room_id]))
            self.core._event("room", room_id, None, {"room": room_id, "state": "looked"})
        return {"room": room_id, "looked": on}

    def stop_everything(self, p) -> dict:
        """End all work that goes on now, in every conversation. What is done stays; routines and later looks go on as planned."""
        self.core._allow(p, "web")
        stopped = 0
        for run in self.db.all(f"SELECT id, room FROM runs r WHERE state IN ({','.join('?' * len(ACTIVE))}) AND NOT EXISTS (SELECT 1 FROM runs a WHERE a.id=r.parent_run AND "
                               f"a.state IN ({','.join('?' * len(ACTIVE))})) ORDER BY id", *ACTIVE, *ACTIVE):
            try:
                self.core.cancel(p, run["room"], run=run["id"])
                stopped += 1
            except Refused:                          # it ended meanwhile
                continue
        return {"stopped": stopped}


@route("POST", r"/api/conversations/([^/]+)/looked", "owner", "web")
def _looked(call, room):
    return call.core.yours.looked(call.p, room, call.args.get("on") is not False)


@route("POST", "/api/stop-everything", "web")
def _stop_everything(call):
    return call.core.yours.stop_everything(call.p)
