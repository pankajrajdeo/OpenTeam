"""What was said and done before, for whoever may know it: members look it up with `recall`, and everyone sees where a project stands.

Nobody writes this record; it is the conversations themselves. It reaches an agent only as a quoted record, never as an instruction. Who may
see what is decided in `Recall._sees` and nowhere else.
"""
from __future__ import annotations

import re
import time

from ..engine import prompts
from ..projects import search
from ..system import config
from ..system.routes import route

MOST = 8             # hits
AROUND = 400         # characters of each
FULL = 12_000        # of one entry read in full
LATELY = 5           # finished runs that a member with a fresh session is told
LINE = 160


def _day(at: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(at))


def _short(text: str, most: int = LINE) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def cut(text: str, wanted: list[str], most: int = AROUND) -> str:
    """The part of a text around the first word that was looked for."""
    flat = search.fold(text)
    at = min((i for i in (flat.find(search.fold(w)) for w in wanted) if i >= 0), default=0)
    start = max(0, at - most // 3)
    return ("… " if start else "") + text[start:start + most].strip() + (" …" if start + most < len(text) else "")


class Recall:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def _asker(self, p, project=None, folder=None) -> tuple[str, str | None, set]:
        """(door, project, the rooms of its own conversation)."""
        if p.scope not in ("seat", "lead"):
            return p.scope, self.core.memory.of(project, folder), set()
        turn = self.core._turn(p)
        room = self.db.one("SELECT * FROM rooms WHERE id=?", turn["room"])
        return self.core._run(turn["run"])["policy"]["door"], self.core._project(room), set(self.core.family(room["id"]))

    def _sees(self, p, door: str, project: str | None, own: set, room: dict) -> bool:
        """A member sees its own conversation and those about the same project; in a chat app only what is shown in that app."""
        if door in config.CHATS and self.core._chat(room) != door and room["id"] not in own:
            return False
        if p.scope in ("seat", "lead"):
            return room["id"] in own or (project is not None and self.core._project(room) == project)
        return project is None or self.core._project(room) == project

    def recall(self, p, *, query=None, room=None, seq=None, project=None, folder=None) -> dict:
        from ..engine.core import UNTRUSTED, Refused, _int
        self.core._allow(p, "owner", "web", "lead", "seat")
        door, project, own = self._asker(p, project, folder if query and not room else None)
        if room or seq:
            found = self.db.one("SELECT * FROM rooms WHERE id=?", room)
            entry = found and self._sees(p, door, project, own, found) and next(
                (m for m in self.core._messages("room=? AND seq=?", room, _int(seq, "seq", 1, 2**60)) if self._ended(m, p)), None)
            if not entry:
                raise Refused("not_found", "There is no such entry that you can read.", 404)
            text = entry["text"]
            return {"room": room, "seq": seq, "by": entry["sender"], "at": _day(entry["at"]),
                    "text": text[:FULL] + (f"\n[cut after {FULL} of {len(text)} characters]" if len(text) > FULL else ""), "warning": UNTRUSTED}
        wanted = [w for w in search.words(str(query or "")[:300]) if len(w) > 1]
        if not wanted:
            raise Refused("invalid", "Give a few words to look for in `query`.")
        rooms, seen, hits = {}, set(), []
        for row in self.core.search.ranked(wanted):
            if row["room"] not in rooms:
                about = self.db.one("SELECT * FROM rooms WHERE id=?", row["room"])
                rooms[row["room"]] = about if about and self._sees(p, door, project, own, about) else None
            about = rooms[row["room"]]
            if not about or row["text"] in seen or not self._ended(row, p):
                continue
            seen.add(row["text"])
            hits.append({"room": row["room"], "seq": row["seq"], "conversation": about["name"], "at": _day(row["at"]),
                         "by": "the person" if row["sender"] == "human" else row["sender"], "text": cut(row["text"], wanted)})
            if len(hits) == MOST:
                break
        lines = []
        if p.scope in ("owner", "web"):         # a member has these in its prompt
            for name in [project] if project else [None, *config.load()["projects"]]:
                lines += [{"project": name, "line": line} for line in self.core.memory.read(name).splitlines()
                          if any(search.fold(w) in search.fold(line) for w in wanted)]
        return {"found": hits, **({"remembered": lines[:20]} if lines else {}), "warning": UNTRUSTED,
                "next": "Read one in full with its `room` and `seq`." if hits else "Nothing fits. Try other words, or go on without it."}

    def _ended(self, message: dict, p) -> bool:
        """Answers of a run that goes on are not shown: members of a team answer independently."""
        from ..engine.core import ACTIVE
        if p.scope in ("owner", "web") or message["sender"] == "human":
            return True
        return self.db.value("SELECT state FROM runs WHERE id=?", message["run"]) not in ACTIVE

    def lately(self, run: dict, room: dict) -> str:
        """For a member that begins without a session: what was finished in this project, one line each."""
        project = self.core._project(room)
        if not project:
            return ""
        door, own = run["policy"]["door"], set(self.core.family(room["id"]))
        lines = []
        for row in self.db.all("SELECT r.*, o.name AS title FROM runs r JOIN rooms o ON o.id=r.room WHERE o.project=? AND r.state='done' AND "
                               "r.parent_run IS NULL ORDER BY r.id DESC LIMIT 40", project):
            other = self.db.one("SELECT * FROM rooms WHERE id=?", row["room"])
            if row["room"] in own or self.core._project(other) != project or (door in config.CHATS and self.core._chat(other) != door):
                continue
            who = ", ".join(s["name"] if s["name"] != "lead" else "the lead" for s in self.core._seats(row["room"]))
            lines.append(f"- {_day(row['ended'] or row['started'])}, {who}: \"{_short(row['ask'], 140)}\" (room {row['room']})")
            if len(lines) == LATELY:
                break
        return prompts.frame("Finished in this project lately", "\n".join(lines) + "\nMore, and what came of them: `recall`.") if lines else ""

    def overview(self, p, project=None, folder=None) -> dict:
        """Where a project stands: who is at work, what waits for the person, what was finished."""
        from ..engine.core import ACTIVE, Refused
        self.core._allow(p, "owner", "web", "lead", *config.CHATS)
        door, project, own = self._asker(p, None if p.scope == "lead" else project, folder)
        if not project:
            raise Refused("project_required", "Name a project.", allowed=config.load()["projects"])
        rooms = [r for r in self.db.all("SELECT * FROM rooms WHERE project=? OR id IN (SELECT id FROM rooms WHERE project IS NULL) ORDER BY updated DESC LIMIT 400", project)
                 if self._sees(p, door, project, own, r) and self.core._project(r) == project]
        by_id, work, lately = {r["id"]: r for r in rooms}, [], []
        of_a_list = {r["child_room"] for r in self.db.all("SELECT child_room FROM tasks WHERE child_room IS NOT NULL AND room IS NOT NULL")}
        for room in rooms:
            if room["id"] in of_a_list and room["parent_room"] in by_id:
                continue                                        # a task of a conversation that is in the list itself
            run = self.core._latest(room["id"])
            if not run or (room["parent_room"] in by_id and run["state"] not in ACTIVE):
                continue
            line = {"room": room["id"], "name": room["name"], "members": [s["name"] for s in self.core._seats(room["id"])], "state": run["state"],
                    "ask": _short(run["ask"], 300)}
            if run["state"] in ACTIVE:
                asks = [{"by": q["sender"], "question": q["text"]} for q in self.core._open_questions(run["id"])]
                waits = self.db.value("SELECT count(*) FROM approvals WHERE room=? AND state='pending'", room["id"])
                shared = self.core.tasks.count(room["id"])
                work.append({**line, "since": run["started"], **({"tasks": shared} if shared else {}), **({"questions": asks} if asks else {}), **({"approvals": waits} if waits else {})})
            elif len(lately) < 10:
                lately.append({**line, "at": run["ended"] or run["started"], "result": _short(search.plain(self.core._short(room, run)), 400)})
        private = p.scope in ("owner", "web")
        return {"project": project, "at_work": work, "finished_lately": lately, "remembered": self.core.memory.read(project),
                **({"proposals": sum(w["project"] == project for w in self.core.memory.proposals())} if private else {})}


@route("GET", "/api/recall", "owner", "web")
def _recall(call):
    return call.core.recall.recall(call.p, query=call.args.get("q"), project=call.args.get("project") or None)


@route("GET", "/api/overview", "owner", "web", *config.CHATS)
def _overview(call):
    return call.core.recall.overview(call.p, call.args.get("project") or None)


@route("POST", r"/api/rooms/([\w-]+)/share", "web", here=True)
def _share(call, room):
    """Go on with a conversation in the person's chat app as well."""
    return call.core.share_room(call.p, room, call.args.get("on") is True)
