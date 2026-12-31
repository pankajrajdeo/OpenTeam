"""What was said and done before, for whoever may know it: members look it up with `recall`, and everyone sees where a project stands.

Nobody writes this record; it is the conversations themselves. It reaches an agent only as a quoted record, never as an instruction. Who may
see what is decided in `Recall._sees` and nowhere else.
"""
from __future__ import annotations

import json
import re
import time

from ..engine import prompts
from ..engine.db import ACTIVE
from ..projects import search
from ..system import config
from ..system.callers import Refused, check_int, shown_name
from ..system.routes import route
from .memory import key

MOST = 8             # hits
AROUND = 400         # characters of each
FULL = 12_000        # of one entry read in full
LATELY = 5           # finished runs that a member with a fresh session is told
LINE = 160
LIST = re.compile(r"([-*+]|\d+[.)])\s+")


def _day(at: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(at))


def _short(text: str, most: int = LINE) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def _said(text: str, most: int = 240) -> str:
    """The first plain sentences of an answer: no headings, tables, code or marks of a list."""
    lines, code = [], False
    for line in str(text or "").splitlines():
        line = line.strip()
        if line.startswith("```"):
            code = not code
        elif not code and line and not line.startswith(("#", "|", "---")):
            point = LIST.match(line)
            if point and lines and not lines[-1].endswith((".", "!", "?")):
                break                                  # what led to a list says enough without it
            lines.append(line[point.end():] if point else line)
        elif lines:
            break
    return _short(re.sub(r"\*\*|`|\[([^\]]*)\]\([^)]*\)", r"\1", " ".join(lines)), most)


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

    def _memory(self, p, project: str | None, wanted: list[str]) -> list[dict]:
        """Lines and notes with one of the words. A member gets those of its project, of the project's organization and of its group,
        and what holds everywhere only where nobody else reads the answers. Never anything of another organization: which keys are read
        is decided here, before any text is compared."""
        orgs = self.core.organizations
        if p.scope in ("seat", "lead"):
            room = self.db.one("SELECT * FROM rooms WHERE id=?", self.core._turn(p)["room"])
            names = [*([None] if not self.core.read_by_others(room) else []), *([project, *orgs.around(project, room)] if project else [])]
        elif project:
            names = [project, *orgs.around(project)]
        else:
            names = [None, *config.load()["projects"], *(key("organization", o["id"]) for o in orgs._rows())]
        fits = lambda text: any(search.fold(w) in search.fold(text) for w in wanted)
        hits = []
        for name in names:
            place = orgs.place(name)
            where = {"project": name} if place["level"] in ("project", "everywhere") else {place["level"]: place["name"]}
            hits += [{**where, "line": line} for line in self.core.memory.read(name).splitlines() if fits(line)]
            for one in self.core.memory.notes(name):
                note = self.core.memory.note(name, one["name"])
                if fits(f"{note['title']} {note['about']} {note['text']}"):
                    hits.append({**where, "note": f"{place['name']}/{one['name']}" if place["level"] == "organization" else one["name"], "title": note["title"],
                                 "text": cut(note["text"], wanted), **({"replaced_by": note["replaced_by"]} if note["status"] == "deprecated" else {})})
        return hits[:20]

    def recall(self, p, *, query=None, room=None, seq=None, note=None, project=None, folder=None) -> dict:
        self.core._allow(p, "owner", "web", "lead", "seat")
        door, project, own = self._asker(p, project, folder if (query or note) and not room else None)
        if note:
            if not project:
                raise Refused("project_required", "Name the project of the note.", allowed=config.load()["projects"])
            org, _, name = str(note).rpartition("/")
            mine = self.core.organizations.of_project(project)
            if org and (not mine or mine["name"].lower() != org.lower()):          # another organization's note looks like one that is not there
                raise Refused("not_found", f"There is no note {note!r}.", 404)
            found = self.core.memory.note(key("organization", mine["id"]) if org else project, name)
            return {**found, "project": project, "name": note, "text": found["text"][:FULL], "warning": prompts.UNTRUSTED}
        if room or seq:
            found = self.db.one("SELECT * FROM rooms WHERE id=?", room)
            entry = found and self._sees(p, door, project, own, found) and next(
                (m for m in self.core._messages("room=? AND seq=?", room, check_int(seq, "seq", 1, 2**60)) if self._ended(m, p)), None)
            if not entry:
                raise Refused("not_found", "There is no such entry that you can read.", 404)
            text = entry["text"]
            return {"room": room, "seq": seq, "by": entry["sender"], "at": _day(entry["at"]),
                    "text": text[:FULL] + (f"\n[cut after {FULL} of {len(text)} characters]" if len(text) > FULL else ""), "warning": prompts.UNTRUSTED}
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
        kept = self._memory(p, project, wanted)
        return {**({"remembered": kept} if kept else {}), "found": hits, "warning": prompts.UNTRUSTED,
                "next": "Read one in full with its `room` and `seq`, or a note with its `note`." if hits or kept else
                        "Nothing fits. Try other words, or go on without it."}

    def _ended(self, message: dict, p) -> bool:
        """Answers of a run that goes on are not shown: members of a team answer independently."""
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
            if run["state"] in ACTIVE:
                work.append(self._stands(room, run))
            elif len(lately) < 10:
                lately.append({**self._line(room, run), "at": run["ended"] or run["started"], "result": self._result(run)})
        private, org = p.scope in ("owner", "web"), self.core.organizations.of_project(project)
        return {"project": project, **({"organization": {"name": org["name"], "goal": org["goal"]}} if org else {}), "at_work": work, "finished_lately": lately, "remembered": self.core.memory.read(project),
                **({"proposals": sum(w["project"] == project for w in self.core.memory.proposals())} if private else {})}

    def _line(self, room: dict, run: dict) -> dict:
        return {"room": room["id"], "name": room["name"], "members": [s["name"] for s in self.core._seats(room["id"])], "state": run["state"], "ask": _short(run["ask"], 300)}

    def _result(self, run: dict) -> str:
        """What came of it, in a sentence or two. With several members each one is named."""
        final = [(name, m) for name, (_, m) in self.core.reading._final(run).items() if m]
        said = [(name, _said(m["text"], 240 if len(final) == 1 else 120)) for name, m in final]
        return " ".join(f"{shown_name(name)}: {text}" if len(final) > 1 else text for name, text in said if text)

    def _stands(self, room: dict, run: dict) -> dict:
        """One conversation that is at work: who, since when, how far, and what waits for the person."""
        family = [r for r in self.core.family(room["id"]) if r == room["id"] or self.core._active(r)]
        marks = ",".join("?" * len(family))
        busy = [r["seat"] for r in self.db.all(f"SELECT DISTINCT seat FROM turns WHERE room IN ({marks}) AND state='running' ORDER BY id", *family)]
        asks = [{"by": q["sender"], "question": q["text"]} for q in self.core._open_questions(run["id"])]
        waits = self.db.value(f"SELECT count(*) FROM approvals WHERE room IN ({marks}) AND state='pending'", *family)
        shared = self.core.tasks.count(room["id"])
        far = [{"who": t["who"] or t["title"], "text": t["progress"]} for t in self.core.tasks.of(room["id"]) if t["state"] == "doing" and t["progress"]]
        place = not busy and any(map(self.core.turns.full, self.db.all(f"SELECT * FROM turns WHERE room IN ({marks}) AND state='queued'", *family)))
        paused = None if busy else self.core.reading.paused(family)
        return {**self._line(room, run), "run": run["id"], "busy": busy, **({"waits": "place"} if place else {}), **({"paused": paused} if paused else {}), "since": run["started"], **({"tasks": shared} if shared else {}), **({"progress": far} if far else {}), **({"questions": asks} if asks else {}),
                **({"approvals": waits} if waits else {})}

    def at_work(self, p) -> dict:
        """Everything that goes on, in all projects at once, and what waits for a person though nobody works on it."""
        self.core._allow(p, "owner", "web")
        marks, out = ",".join("?" * len(ACTIVE)), []
        new = [max(rooms, key=lambda r: r["updated"])["id"] for rooms in self.core.yours.unseen().values()]
        rooms = self.db.all(f"SELECT * FROM rooms WHERE id IN (SELECT room FROM runs WHERE state IN ({marks})) OR id IN (SELECT value FROM json_each(?)) OR archived IS NULL AND id IN "
                            "(SELECT room FROM tasks WHERE kind='person' AND state='open') ORDER BY updated DESC", *ACTIVE, json.dumps(new))
        listed = {r["id"] for r in rooms}
        for room in rooms:
            run = self.core._latest(room["id"])
            if not run or room["parent_room"] in listed:
                continue                                        # it works for a conversation that is in the list itself
            tasks = self.core.tasks.of(room["id"])
            people = [{"who": t["who"], "title": t["title"]} for t in tasks if self.core.tasks.shown(t, tasks)["yours"]]
            news = self.core.yours.news(room) if room["id"] in new and run["state"] not in ACTIVE and not people else None
            if run["state"] in ACTIVE or people or news:
                out.append({**self._stands(room, run), "project": self.core._project(room), "active": run["state"] in ACTIVE, "people": people, **({"news": news} if news else {})})
        items, works = self.core.yours.items(p)
        return {"at_work": out, "items": items, "waits": len(items), "works": works}


@route("GET", "/api/at-work", "owner", "web")
def _at_work(call):
    return call.core.recall.at_work(call.p)


@route("GET", "/api/overview", "owner", "web", *config.CHATS)
def _overview(call):
    return call.core.recall.overview(call.p, call.args.get("project") or None)


@route("POST", r"/api/rooms/([\w-]+)/share", "web", here=True)
def _share(call, room):
    """Go on with a conversation in the person's chat app as well."""
    return call.core.share_room(call.p, room, call.args.get("on") is True)
