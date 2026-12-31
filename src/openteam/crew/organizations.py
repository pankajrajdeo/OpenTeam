"""Organizations: projects that work toward one goal, and what the team remembers for all of them. And what a group remembers about
working together, wherever it works.

A project belongs to one organization or to none (`organization` in its entry of projects.json or config.toml); a group may be tied to
one (`organization` in its spec). Which organization a conversation is in is read from its project, here and nowhere else, and each
organization and each group keeps its memory under a key of its own (`memory.key`). So nothing of one organization reaches a project
of another: what a member is given, what `recall` finds and what a group may start are all decided by `of_project`, in code, before
any text is read.
"""
from __future__ import annotations

import json
import re
import time

from ..system import config
from ..system.callers import check_text, refuse
from ..system.redact import redact
from ..system.routes import route
from .memory import key

NAME = re.compile(r"[^\W_][\w .&'-]{0,59}")
GOAL = 400               # characters of a goal


class Organizations:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- what there is

    def find(self, name) -> dict | None:
        return self.db.one("SELECT * FROM organizations WHERE name=? COLLATE NOCASE", str(name or "").strip()) if name else None

    def _known(self, name) -> dict:
        found = self.find(name)
        if not found:
            raise refuse("not_found", f"There is no organization {name!r}.", 404, allowed=[o["name"] for o in self._rows()])
        return found

    def _rows(self) -> list[dict]:
        return self.db.all("SELECT * FROM organizations ORDER BY name COLLATE NOCASE")

    def of_project(self, project: str | None) -> dict | None:
        """The organization of a project, or None. The only place where this is decided."""
        if not project:
            return None
        entry = config.projects_file().get(project)          # what config.toml says wins, as for the rest of an entry
        mine = entry.get("organization") if isinstance(entry, dict) else None
        return self.find(config.in_config(project).get("organization", mine))

    def projects(self, org: dict) -> list[str]:
        return [n for n in config.load()["projects"] if (self.of_project(n) or {}).get("id") == org["id"]]

    def groups(self, org: dict) -> list[str]:
        return [g["name"] for g in self.core.groups.all() if str(g.get("organization") or "").lower() == org["name"].lower()]

    def listed(self) -> list[dict]:
        waits = {r["project"]: r["n"] for r in self.db.all("SELECT project, count(*) AS n FROM memory_proposals GROUP BY project")}
        return [{"name": o["name"], "goal": o["goal"], "projects": self.projects(o), "groups": self.groups(o), "waits": waits.get(key("organization", o["id"]), 0),
                 "lines": len([x for x in self.core.memory.read(key("organization", o["id"])).splitlines() if x.strip()]), "updated": o["updated"]}
                for o in self._rows()]

    # ---- making and changing

    def save(self, p, *, name=None, goal=None, projects=None, was=None) -> dict:
        """Make an organization, or change its name, goal or projects. A project that was in another one moves."""
        self.core._allow(p, "owner", "web")
        name = " ".join(check_text(name, "name").split())
        if not NAME.fullmatch(name):
            raise refuse("bad_name", "A name has up to 60 letters, digits, spaces, - and &, and begins with a letter or digit.", field="name")
        goal = redact(" ".join(str(goal or "").split()))
        if len(goal) > GOAL:
            raise refuse("too_long", f"A goal may have {GOAL} characters; this has {len(goal)}.", field="goal")
        old = self._known(was) if was else None
        same = self.find(name)
        if same and (not old or same["id"] != old["id"]):
            raise refuse("bad_name", f"There is an organization {same['name']!r} already.", field="name")
        known = config.load()["projects"]
        if projects is not None and (not isinstance(projects, list) or any(n not in known for n in projects)):
            raise refuse("unknown_project", "`projects` lists projects of the team by name.", allowed=list(known))
        now = time.time()
        with self.db.tx():
            if old:
                self.db.update("organizations", old["id"], name=name, goal=goal, updated=now)
                if old["name"] != name:
                    self._renamed(old["name"], name)
            else:
                self.db.insert("organizations", name=name, goal=goal, created=now, updated=now)
            if projects is not None:
                org = self.find(name)
                for project in known:
                    mine = (self.of_project(project) or {}).get("id") == org["id"]
                    if (project in projects) != mine:
                        self._link(project, name if project in projects else None)
        return next(o for o in self.listed() if o["name"] == name)

    def delete(self, p, name) -> dict:
        """Its projects and groups belong to none afterwards, and what was remembered for it goes."""
        self.core._allow(p, "owner", "web")
        org = self._known(name)
        with self.db.tx():
            self._renamed(org["name"], None)
            self.core.memory.drop(key("organization", org["id"]))
            self.db.run("DELETE FROM organizations WHERE id=?", org["id"])
        return {"removed": org["name"]}

    def link(self, p, project, name) -> dict:
        """Put one project into an organization, or into none."""
        self.core._allow(p, "owner", "web")
        project = self.core.memory.of(check_text(project, "project"))
        org = self._known(name) if name else None
        with self.db.tx():
            self._link(project, org and org["name"])
        return {"project": project, "organization": org and org["name"]}

    def _link(self, project: str, name: str | None) -> None:
        if "organization" in config.in_config(project):
            raise refuse("in_config", f"config.toml says which organization {project} belongs to. Change it there.", 409)
        known = config.projects_file()
        entry = {k: v for k, v in known.get(project, {}).items() if k != "organization"}
        known[project] = {**entry, **({"organization": name} if name else {})}
        if not known[project]:
            del known[project]
        config.write_private(config.home() / "projects.json", json.dumps(known, indent=1))

    def _renamed(self, old: str, new: str | None) -> None:
        """Projects and groups follow a new name; with None they belong to none."""
        for project, entry in config.projects_file().items():
            if str(entry.get("organization") or "").lower() == old.lower():
                self._link(project, new)
        for team in self.core.groups.all():
            if str(team.get("organization") or "").lower() == old.lower():
                spec = json.loads(self.db.value("SELECT spec FROM saved_teams WHERE name=?", team["name"]))
                self.db.run("UPDATE saved_teams SET spec=? WHERE name=?", json.dumps({**spec, "organization": new}), team["name"])

    # ---- groups

    def tie(self, name) -> str | None:
        """For `Groups.save`: the organization a group is tied to, as it is called, or None."""
        return self._known(name)["name"] if name else None

    def may_start(self, team: dict, project: str | None) -> None:
        """A group tied to an organization is not started outside it: its memory would go with it."""
        tied = team.get("organization")
        if tied and str((self.of_project(project) or {}).get("name") or "").lower() != tied.lower():
            raise refuse("other_organization", f"The group {team['name']} belongs to {tied} and is not started in a project of another organization "
                         "or of none.", 403, next="Choose another group, or change the group under Team > Groups.")

    def group_of(self, room: dict) -> dict | None:
        """The saved group whose conversation this is, if its memory may be given here. A conversation started with members named in one
        message has no group: there is no name to keep its memory under."""
        parent = room.get("parent_room") and self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"])
        for one in (room, parent):
            spec = one and json.loads(one.get("team") or one.get("crew") or "null")
            team = spec and self.core.groups.find(spec.get("team"))
            if team:
                tied = str(team.get("organization") or "").lower()
                here = str((self.of_project(self.core._project(room)) or {}).get("name") or "").lower()
                return team if not tied or tied == here else None
        return None

    # ---- names of the places of memory

    def place(self, memory_key: str | None) -> dict:
        """{level, name} of a key of memory, as the page and a member read it."""
        if not memory_key:
            return {"level": "everywhere", "name": None}
        level, _, rest = memory_key.partition(":")
        if level == "organization" and rest.isdigit():
            row = self.db.one("SELECT name FROM organizations WHERE id=?", int(rest))
            return {"level": level, "name": row and row["name"]}
        if level == "group":
            return {"level": level, "name": (self.core.groups.find(rest) or {}).get("name") or rest}
        return {"level": "project", "name": memory_key}

    def key_of(self, organization=None, group=None) -> str:
        """The key of memory that the page names."""
        if organization:
            return key("organization", self._known(organization)["id"])
        found = self.core.groups.find(group)
        if not found:
            raise refuse("not_found", f"There is no group {group!r}.", 404)
        return key("group", found["name"])

    def around(self, project: str | None, room: dict | None = None) -> list[str]:
        """The keys of memory that a member in this project may be given, besides the project's own."""
        org = self.of_project(project)
        team = room and self.group_of(room)
        return [*([key("organization", org["id"])] if org else []), *([key("group", team["name"])] if team else [])]


@route("GET", "/api/organizations", "owner", "web")
def _list(call):
    return {"organizations": call.core.organizations.listed()}


@route("POST", "/api/organizations", "owner", "web", here=True)
def _save(call):
    return call.core.organizations.save(call.p, **{k: call.args[k] for k in ("name", "goal", "projects", "was") if k in call.args})


@route("POST", "/api/organizations/([^/]+)/delete", "owner", "web", here=True)
def _delete(call, name):
    return call.core.organizations.delete(call.p, name)


@route("POST", "/api/organizations/link", "owner", "web", here=True)
def _link(call):
    return call.core.organizations.link(call.p, call.args.get("project"), call.args.get("organization") or None)
