"""Routines and skills that a member proposes. As with the memory, nothing of it counts before the person has said yes on the page: a
proposed routine does not run, and a proposed skill is in no folder where a member would find it.

A proposed routine never gets more rights than the conversation it comes from: its project, reading only when the conversation only reads,
and a separate copy when it works in one. That is looked at when it is proposed, and again when the person says yes."""
from __future__ import annotations

import json
import time

from ..projects import folders as projects
from ..system.callers import Principal, called, check_text, refuse, shown_name
from ..system.redact import redact
from ..system.routes import route
from . import routines, skill_sources, skills

OPEN = 5              # that may wait from one conversation
ROUTINE_TEXT = 4_000
SKILL_TEXT = 40_000   # the person has to read it


class Proposals:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- the tools

    def routine(self, p, *, name=None, text=None, when=None, to=None, access=None, same=False) -> dict:
        turn, run, room = self._from(p)
        name, said = " ".join(check_text(name, "name").split())[:60], check_text(text, "text").strip()
        if len(said) > ROUTINE_TEXT:
            raise refuse("too_long", f"The task of a routine may have {ROUTINE_TEXT:,} characters.", field="text")
        targets = self.core.routines.targets()
        to = turn["seat"] if to is None and turn["seat"] != "lead" else None if called(to) in (None, "", "crew") else str(to)
        if to and to.lower() not in {t.lower() for t in targets}:
            if to != turn["seat"]:
                raise refuse("invalid", f"There is no member {to!r}.", allowed=targets, field="to")
            to = None           # a member of this conversation only: the team does it
        if access not in (None, "read", "ask"):
            raise refuse("invalid", "A routine may only read, or ask before each change.", allowed=("read", "ask"))
        project = self.core._project(room)
        schedule = routines.check_schedule(when, self.core.routines.clock())
        if self.db.one("SELECT 1 FROM routines WHERE name=? COLLATE NOCASE", name):
            raise refuse("bad_name", f"There is a routine named {name!r} already. Choose another name.", field="name")
        return self._wait("routine", turn, run, project, {"name": name, "text": said, "to": to, "when": schedule, "same": same is True,
                                                          "access": "ask" if access == "ask" and project and run["policy"]["write"] else "read"})

    def skill(self, p, *, name=None, about=None, text=None) -> dict:
        turn, run, room = self._from(p)
        said = check_text(text, "text")
        if len(said) > SKILL_TEXT:
            raise refuse("too_long", f"A proposed skill may have {SKILL_TEXT:,} characters. Leave out what the member finds elsewhere.", field="text")
        try:
            shown = self._shown(redact(said), name, about)
        except skill_sources.Trouble as error:
            raise refuse("invalid", str(error)) from None
        if shown["problem"] or shown["there"] == "OpenTeam":
            raise refuse("bad_name", shown["problem"] or f"There is a skill {shown['name']} in OpenTeam already. Choose another name.", field="name")
        return self._wait("skill", turn, run, self.core._project(room), {"name": shown["name"], "about": shown["description"], "text": shown["text"]},
                          redact(said) != said)

    def _from(self, p) -> tuple[dict, dict, dict]:
        self.core._allow(p, "seat", "lead")
        turn = self.core._turn(p)
        return turn, self.core._run(turn["run"]), self.db.one("SELECT * FROM rooms WHERE id=?", turn["room"])

    @staticmethod
    def _shown(text: str, name=None, about=None) -> dict:
        found = skill_sources.written(text, name, about)
        return skills._preview("", found.skills[""], found.source, skills.find())

    def _wait(self, kind: str, turn: dict, run: dict, project, data: dict, cleaned: bool = False) -> dict:
        clean = {k: redact(v) if isinstance(v, str) else v for k, v in data.items()}
        used = {r["kind"] for r in self.db.all("SELECT DISTINCT s.kind FROM steps s JOIN turns t ON t.id=s.turn WHERE t.run=?", run["id"])}
        clean.update(read_web="web" in used, used_tools="tool" in used, door=run["policy"]["door"])
        with self.db.tx():
            family = self.core.family(turn["room"])
            waiting = self.db.all(f"SELECT kind, data FROM proposals WHERE room IN ({','.join('?' * len(family))})", *family)
            if any(w["kind"] == kind and json.loads(w["data"])["name"].lower() == clean["name"].lower() for w in waiting):
                return {"proposed": False, "next": "That is proposed already and waits for the person."}
            if len(waiting) >= OPEN:
                raise refuse("limit", f"{OPEN} proposals of this conversation wait for the person already.", 429)
            self.db.insert("proposals", kind=kind, data=json.dumps(clean), project=project, by=turn["seat"], room=turn["room"], at=time.time(),
                           cleaned=int(cleaned or any(clean[k] != data[k] for k in data)),
                           seq=self.db.value("SELECT max(seq) FROM messages WHERE room=? AND sender='human'", turn["room"]))
            self.core._message(turn["room"], turn["run"], "openteam", "notice", f"{shown_name(turn['seat'], 'The team')} proposes the {kind} “{clean['name']}”. "
                               f"It waits for your yes under {'Routines' if kind == 'routine' else 'Tools > Skills'}.", ["human"], turn=turn["id"])
            self.core._event("room", turn["room"], None, {"room": turn["room"], "state": "proposal"})
        return {"proposed": True, **({"access": clean["access"]} if kind == "routine" else {}),
                "next": "The person decides whether it is kept, and nothing of it counts before. Go on with your work."}

    # ---- the page

    def count(self) -> dict:
        found = {r["kind"]: r["n"] for r in self.db.all("SELECT kind, count(*) n FROM proposals GROUP BY kind")}
        return {"routine": found.get("routine", 0), "skill": found.get("skill", 0)}

    def list(self) -> list[dict]:
        return [self._seen(row) for row in self.db.all("SELECT * FROM proposals ORDER BY id")]

    def _seen(self, row: dict) -> dict:
        """A proposal as it would be kept now."""
        data = json.loads(row["data"])
        door = data.pop("door")
        out = {"id": row["id"], "kind": row["kind"], **data, "project": row["project"], "by": row["by"], "room": row["room"], "at": row["at"],
               "cleaned": bool(row["cleaned"])}
        if row["kind"] == "routine":
            room = self.db.one("SELECT * FROM main.rooms WHERE id=?", row["room"])
            now = room and self.core._policy(door, row["project"], room["access"] or self.core._usual_access(door, row["project"]))
            out.update(access="ask" if data["access"] == "ask" and now and now["write"] else "read",
                       place="copy" if row["project"] and room and projects.is_copy(room["cwd"]) else "folder",
                       web=self.core._web(row["room"]))
        else:
            there = skills.find().get(data["name"])
            out["there"] = there and there["from"]
        return out

    def settle(self, p, ident: int, keep: bool) -> dict:
        """The person's answer. Not for a phone, as no routine and no skill is made there."""
        self.core._allow(p, "web")
        with self.db.tx():
            row = self.db.one("SELECT * FROM proposals WHERE id=?", ident)
            if not row:
                raise refuse("not_found", "This proposal is not here any more.", 404)
            one = self._seen(row)
            if keep and row["kind"] == "routine":
                self.core.routines.save(Principal("web"), **{k: one[k] for k in ("name", "text", "to", "project", "access", "place", "same", "when", "web")})
            elif keep:
                found = skill_sources.written(one["text"])
                skills.keep(found.skills[""], {**found.source, "by": row["by"]})
            self.db.run("DELETE FROM proposals WHERE id=?", ident)
        return {"kept": keep, "name": one["name"]}


@route("GET", "/api/proposals", "web")
def _list(call):
    return call.core.proposals.list()


@route("POST", r"/api/proposals/(\d+)", "web", here=True)       # not the owner's token: a coding agent works with it, and could say yes to itself
def _settle(call, ident):
    if not isinstance(call.args.get("keep"), bool):
        raise refuse("invalid", "Say true or false.")
    return call.core.proposals.settle(call.p, int(ident), call.args["keep"])
