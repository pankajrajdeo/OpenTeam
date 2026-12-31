"""What waits for the person, listed and counted in one place, so that the page, the Dock, the menu bar and the phone say the same number.

It is the number of cards under "Waits for you": each action to allow, the oldest open question of a conversation, each task for a person,
tool asked for, used-up limit that somebody else could take over, failed work not looked at, and each thing to decide that has no
conversation. What only finished waits for nobody: it has a dot in the list, is named under "At work", and is not counted. What runs is
counted apart from it.
"""
from __future__ import annotations

import time

from ..crew import desk, goals
from ..projects import folders as projects
from ..system.callers import Refused
from ..system.routes import route
from . import waiting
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
        return self._conversations()[:2]

    def _conversations(self) -> tuple[dict, dict, dict]:
        """The same, and those whose work failed and was not looked at."""
        live = self._groups(self.db.all(f"SELECT * FROM rooms WHERE id IN (SELECT room FROM runs WHERE state IN ({','.join('?' * len(ACTIVE))}))", *ACTIVE))
        asks = self._groups([r for r in self.db.all("SELECT * FROM rooms WHERE id IN (SELECT room FROM runs WHERE state='needs_input' UNION SELECT room FROM approvals WHERE state='pending' "
                                                    "UNION SELECT room FROM tasks WHERE kind='person' AND state='open')")
                             if (self.core._active(r["id"]) or {}).get("state") == "needs_input" or self.db.one("SELECT 1 FROM approvals WHERE room=? AND state='pending'", r["id"])
                             or (self.core.tasks.count(r["id"]) or {}).get("yours")])
        news = self.unseen(FAILED)
        waits = {**{key: rooms for key, rooms in news.items() if key not in live}, **asks}
        return waits, {key: rooms for key, rooms in live.items() if key not in waits}, news

    def decisions(self) -> dict:
        """What the team or somebody else proposes and nobody has decided. It has no conversation."""
        core = self.core
        return {"proposals": core.memory.count(), "proposed": core.proposals.count(), "check_proposals": [w["project"] for w in core._setting("check_proposals", [])],
                "routines_stuck": core.routines.stuck(), "questions": self.db.value("SELECT count(*) FROM desk_questions WHERE state='waiting' AND channel!=''")}

    def items(self, p) -> tuple[list[dict], int]:
        """Everything that waits for the person, one entry for each thing that can be answered, the oldest first; and how many
        conversations go on without the person."""
        waits, works, failed = self._conversations()
        out = self._in_conversations(waits, works, failed) + self._to_decide(p)
        return sorted(out, key=lambda x: (x["at"] or 0, x["key"])), len(works)

    def _item(self, kind: str, ident, at, data: dict, room=None, project=None) -> dict:
        out = {"kind": kind, "key": f"{kind}:{ident}", "at": at, "data": data}
        if room:                                  # where it is said, and the conversation that one opens for it
            top = room["parent_room"] and self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) or room
            name = top["name"] or (latest["ask"][:80] if (latest := self.core._latest(top["id"])) else "")
            out.update(room=room["id"], talk=top["id"], name=name, project=self.core._project(room))
        else:
            out["project"] = project
        return out

    def _in_conversations(self, waits: dict, works: dict, failed: dict) -> list[dict]:
        core, out = self.core, []
        later = core._setting("limits_waited", [])
        for key, rooms in {**works, **waits}.items():
            family = {r["id"]: r for one in rooms for r in (self.db.one("SELECT * FROM rooms WHERE id=?", i) for i in core.family(one["id"])) if r}
            before = len(out)
            for room in family.values():
                run = core._active(room["id"])
                for a in core.approvals.pending(room["id"]):
                    place = {"copy": projects.is_copy(room["cwd"]), "branch": room["branch"], "project": core._project(room)}
                    out.append(self._item("approval", a["id"], a["at"], {**a, "place": place}, room))
                if run and run["state"] == "needs_input" and (asked := self._question(run)):
                    out.append(self._item("question", asked["seq"], asked["at"], asked, room))
                tasks = core.tasks.of(room["id"])
                for t in tasks:
                    shown = core.tasks.shown(t, tasks)
                    if shown["yours"]:
                        out.append(self._item("task", t["id"], t["created"], shown, room))
                for turn in self.db.all("SELECT * FROM turns WHERE room=? AND state='queued'", room["id"]):
                    paused = core.lasting.paused(turn, offer=True)
                    if paused and paused.get("instead") and [turn["id"], int(paused["until"])] not in later:
                        out.append(self._item("limit", turn["id"], turn["started"] or core._run(turn["run"])["started"],
                                              {**paused, "run": turn["run"], "seat": turn["seat"], "turn": turn["id"]}, room))
            if key in failed and key not in works and len(out) == before:
                room = max(rooms, key=lambda r: r["updated"])
                run = core._latest(room["id"])
                out.append(self._item("failed", room["id"], run["ended"], {"state": self.news(room), "error": run["error"], "ask": run["ask"][:300]}, room))
        return out + self._tools_asked()

    def _tools_asked(self) -> list[dict]:
        """A tool that a member asked for waits also when its work is over."""
        out = []
        for one in self.db.all("SELECT DISTINCT room FROM tool_asks WHERE state='open'"):
            room = self.db.one("SELECT * FROM rooms WHERE id=?", one["room"])
            if room and self._groups([room]):
                out += [self._item("tool", a["id"], a["at"], a, room) for a in self.core.toolasks.of_room(room["id"]) if a["state"] == "open" and not a["has"]]
        return out

    def _question(self, run: dict) -> dict | None:
        """The oldest open question of a run, with where its answer goes. A copy in the lead's room of a question that is open where
        it was asked is left to that room."""
        asked = [q for q in self.core._open_questions(run["id"])
                 if not (q.get("reply_to") and self.db.one("SELECT 1 FROM messages WHERE seq=? AND kind='question' AND seq NOT IN "
                                                           "(SELECT reply_to FROM messages WHERE reply_to IS NOT NULL)", q["reply_to"]))]
        if not asked:
            return None
        q, room = asked[0], self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        seats = [s["name"] for s in self.core._seats(room["id"])]
        return {**q, "many": len(asked), "cwd": room["cwd"], "to": [q["sender"]] if q["sender"] in seats else None}

    def _to_decide(self, p) -> list[dict]:
        """What has no conversation of its own to wait in."""
        core, out = self.core, []
        rooms = {r["id"]: r for r in self.db.all("SELECT * FROM rooms")}
        for m in core.memory.proposals():
            out.append(self._item("memory", m["id"], m["at"], m, rooms.get(m["room"]), m["project"]))
        for w in core.proposals.list():
            out.append(self._item(f"new_{w['kind']}", w["id"], w["at"], w, rooms.get(w["room"]), w["project"]))
        for w in core._setting("check_proposals", []):
            out.append(self._item("check", w["id"], w["at"], w, rooms.get(w["room"]), w["project"]))
        if core.routines.stuck():
            for r in core.routines.list(p)["routines"]:
                if r["paused"] == "failures" or r["paused"] in goals.WAITS:
                    out.append(self._item("routine", r["id"], (r["history"] or [{}])[0].get("at"), r, project=r["project"]))
        for q in self.db.all("SELECT * FROM desk_questions WHERE state='waiting' AND channel!=''"):
            out.append(self._item("desk", q["id"], q["updated"], desk.of(core).shown(q)))
        for w in self.db.all("SELECT * FROM waiting WHERE (state='waiting' OR (state='run' AND kind='github' AND replied IS NULL)) AND at>?",
                             core.waiting.clock() - waiting.KEEP_S):
            out.append(self._item("request", w["id"], w["at"], core.waiting.shown(w), project=w["project"]))
        return out

    def wait_for_limit(self, p, turn, until) -> dict:
        """The person would rather wait for a limit than let another program go on. Asked again when the time is another one."""
        self.core._allow(p, "web")
        try:
            turn, until = int(turn), int(until)
        except (TypeError, ValueError, OverflowError):
            raise Refused("invalid", "Name the turn that waits and until when (`turn`, `until`).", 400) from None
        row = self.db.one("SELECT * FROM turns WHERE id=?", turn)
        if not row or not self.core.lasting.waits_for_limit(row):
            raise Refused("invalid", "That work does not wait for a limit.", 400)
        with self.db.tx():
            kept = [x for x in self.core._setting("limits_waited", []) if self.db.one("SELECT 1 FROM turns WHERE id=? AND state='queued'", x[0])]
            self.core._set("limits_waited", [*kept, [turn, until]])
            self.core._event("room", "", None, {"room": "", "state": "waiting"})
        return {"turn": turn}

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


@route("POST", "/api/yours/wait", "web", here=True)
def _wait(call):
    return call.core.yours.wait_for_limit(call.p, call.args.get("turn"), call.args.get("until"))


@route("POST", "/api/stop-everything", "web")
def _stop_everything(call):
    return call.core.yours.stop_everything(call.p)
