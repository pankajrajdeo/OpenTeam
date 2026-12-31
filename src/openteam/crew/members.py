"""The named members, which coding agents may be used, who leads, and the check of the seats that somebody asks for."""
from __future__ import annotations

import json
import re
import time

from ..agents import tools as toolbox
from ..system import config
from ..system.callers import NAMES, NOT_A_SEAT, OWNER, Principal, Refused, check_text
from ..system.config import CHATS
from ..system.redact import redact
from .skills import Skills

SEAT_FIELDS = ("name", "harness", "model", "effort", "role", "account", "write", "web", "skills", "tools", "sub")


class Crew:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def _agents(self) -> dict[str, dict]:
        """The coding agents, without those that the person switched off."""
        off = self.core._setting("off", [])
        return {name: {**state, "ok": False, "off": True, "reason": "switched off on the Team page"} if name in off else state
                for name, state in self.core.adapters.available().items()}

    def members(self) -> list[dict]:
        rows = self.db.all("SELECT name, harness, model, effort, role, account, web, skills, tools, sub FROM members ORDER BY created")
        return [{**r, "web": bool(r["web"]), "skills": json.loads(r["skills"] or "[]"), "tools": json.loads(r["tools"] or "[]"), "sub": json.loads(r["sub"] or "null")}
                for r in rows]

    def _member(self, name) -> dict | None:
        return next((m for m in self.members() if m["name"].lower() == str(name or "").lower()), None)

    def name_free(self, name: str, member=None, team=None) -> None:
        """Members, groups and coding agents are all called with @, so no two share a name. `member` or `team` is the one that has it now."""
        if name.lower() in set(self.core.adapters.available()) | NAMES or not self.is_free(name, member, team):
            raise Refused("bad_name", f"The name {name!r} is taken or reserved. Choose another one.", field="name")

    def is_free(self, name: str, member=None, team=None) -> bool:
        """Is no other member and no other group called so?"""
        return name.lower() not in {m["name"].lower() for m in self.members() if m["name"] != member} | {t.lower() for t in self.core.groups.names() if t != team}

    def agent_gone(self, name: str) -> None:
        """The person took an agent away, see agents/added.py."""
        with self.db.tx():
            self.core._set("off", [n for n in self.core._setting("off", []) if n != name])
            if self.core._setting("lead") == name:
                self.core._set("lead", None)

    def save_member(self, p: Principal, *, name=None, harness=None, model=None, effort=None, role=None, account=None, skills=None, tools=None,
                    sub=None, web=False, was=None) -> dict:
        """Add a named member, or change the one that `was` names."""
        self.core._allow(p, "owner", "web")
        seat = {"name": check_text(name, "name"), "harness": harness, "model": model, "effort": effort, "role": role, "account": account, "sub": sub}
        skills, tools = Skills.check(skills) if skills else [], toolbox.check(tools) if tools else []
        with self.db.tx():
            old = self._member(was) if was else None
            if was and not old:
                raise Refused("not_found", f"There is no member {was!r}.", 404)
            self.name_free(seat["name"], member=old and old["name"])
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]{0,23}", seat["name"]):
                raise Refused("bad_name", "A name has up to 24 letters, digits, - and _, and begins with a letter.", field="name")
            if harness not in self.core.adapters.available():
                raise Refused("invalid", f"No coding agent {harness!r}.", allowed=list(self.core.adapters.available()), field="harness")
            [seat] = self._roster(p, [seat], config.load()["limits"], saved=True)
            values = {**{k: seat[k] for k in SEAT_FIELDS[:6]}, "skills": json.dumps(skills), "tools": json.dumps(tools), "web": int(bool(web)),
                      "sub": json.dumps(seat["sub"]) if seat["sub"] else None}
            if old:
                self.db.run(f"UPDATE members SET {', '.join(f'{k}=?' for k in values)} WHERE name=?", *values.values(), old["name"])
                self.core.groups.renamed(old["name"], values["name"])
                self.core.tasks.renamed(old["name"], values["name"])
                self.core.pictures.moved(old["name"], values["name"])
                if self.core._setting("lead") == old["name"]:
                    self.core._set("lead", values["name"])
            else:
                self.db.insert("members", **values, created=time.time())
                self.core.pictures.suggest(values["name"])
        return self._member(values["name"])

    def remove_member(self, p: Principal, name: str) -> dict:
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            member = self._member(name)
            if not member:
                raise Refused("not_found", f"There is no member {name!r}.", 404)
            self.db.run("DELETE FROM members WHERE name=?", member["name"])
            self.core.tasks.renamed(member["name"], None)
            self.core.pictures.moved(member["name"], None)
            if self.core._setting("lead") == member["name"]:
                self.core._set("lead", None)
        return {"removed": member["name"]}

    def set_crew(self, p: Principal, *, lead=False, off=None) -> dict:
        """Who leads (a member or a coding agent; None: the choice in the config), and which agents are not used."""
        self.core._allow(p, "owner", "web")
        known = self.core.adapters.available()
        if off is not None and (not isinstance(off, list) or set(map(str, off)) - set(known)):
            raise Refused("invalid", "`off` must be a list of coding agents.", allowed=list(known))
        if lead and str(lead) not in known and not self._member(lead):
            raise Refused("invalid", f"There is no member {lead!r}.", allowed=[*known, *(m["name"] for m in self.members())])
        if lead and self.core.adapters.outside((self._member(lead) or {"harness": lead})["harness"]):
            raise Refused("invalid", f"{lead} is on another computer and has none of the tools that a lead needs. Choose another one.")
        with self.db.tx():
            if off is not None:
                self.core._set("off", sorted(set(off)))
            if lead is not False:
                self.core._set("lead", (self._member(lead) or {"name": lead})["name"] if lead else None)
        return {"lead": self.core._setting("lead"), "off": self.core._setting("off", [])}

    def set_decide_from(self, p: Principal, door: str, on: bool) -> list[str]:
        """From which chat apps the person may answer what waits for a yes. Off unless switched on here."""
        self.core._allow(p, "owner", "web")
        if door not in CHATS or not isinstance(on, bool):
            raise Refused("invalid", "Name a chat app and say on or off.", allowed=CHATS)
        with self.db.tx():
            chosen = sorted((set(self.core._setting("decide_from", [])) - {door}) | ({door} if on else set()))
            self.core._set("decide_from", chosen)
        return chosen

    def lead_seat(self, chosen=None, project=None) -> dict:
        lead, agents = config.load()["lead"], self._agents()
        if chosen and isinstance(chosen, (dict, str)):               # for this conversation only: a member by its name, or a program and its model
            raw = {k: chosen.get(k) for k in ("harness", "model", "effort", "account", "sub")} if isinstance(chosen, dict) else {"harness": chosen}
            [seat] = self._roster(OWNER, [raw], config.load()["limits"])
            if self.core.adapters.outside(seat["harness"]):
                raise Refused("invalid", "An agent on another computer has none of the tools that a lead needs. Choose another one.")
            return {**seat, "name": "lead"}
        chosen = self.core.tasks.crew(project)["lead"] or self.core._setting("lead")
        member = self._member(chosen)
        if member:
            return {**member, "name": "lead"}
        first = next((name for name, state in agents.items() if state["ok"] and not self.core.adapters.outside(name)), next(iter(agents)))
        if chosen and chosen != lead["harness"]:   # the model in the config belongs to another agent
            return {"name": "lead", "harness": chosen}
        return {"name": "lead", "harness": lead["harness"] or first, **{k: lead[k] for k in ("model", "effort", "account")}}

    def usual_leads(self) -> dict:
        """Who leads when nobody is chosen: in each project, and under "" without one. For the page, which shows it before anything is sent."""
        out = {}
        for project in ("", *config.load()["projects"]):
            seat = self.lead_seat(None, project or None)
            name = self.core.tasks.crew(project or None)["lead"] or self.core._setting("lead")
            out[project] = {**{k: seat.get(k) for k in ("harness", "model", "effort")}, "member": name if self._member(name) else None}
        return out

    def _roster(self, p: Principal, seats, limits: dict, saved: bool = False) -> list[dict]:
        if not isinstance(seats, list) or not seats or not all(isinstance(s, dict) for s in seats):
            raise Refused("invalid", "`seats` must be a list with at least one seat, each with a `harness`.",
                          next='For example seats: [{"harness": "claude"}, {"harness": "codex"}]')
        if len(seats) > limits["seats"]:
            raise Refused("limit_seats", f"{len(seats)} seats; the limit is {limits['seats']}.", 429)
        out, lead, door = [], config.load()["lead"], self.core._door(p)
        for raw in seats:
            extra = set(raw) - set(SEAT_FIELDS)
            if extra:
                raise Refused("invalid", f"Unknown seat field: {', '.join(sorted(extra))}.", allowed=SEAT_FIELDS)
            seat, agents = {key: raw.get(key) or None for key in SEAT_FIELDS}, self._agents()
            member = None if saved or seat["harness"] in agents else self._member(seat["harness"] or seat["name"])
            if member:  # named, so the rest is known; what was given in this call goes first
                seat = {**seat, **{k: seat[k] or v for k, v in member.items()}, "harness": member["harness"]}
            harness = seat["harness"]
            state = agents.get(harness)
            if not state or not (saved or state["ok"]):
                raise Refused("harness_unavailable", f"{harness!r}: {state['reason'] if state else 'no such coding agent or member'}.",
                              allowed=[*(k for k, v in agents.items() if v["ok"]), *(m["name"] for m in self.members())])
            if p.scope == "lead" and lead["models"] and seat["model"] not in lead["models"]:
                raise Refused("model_not_allowed", f"The lead may not use {seat['model'] or 'a default model'}.", 403,
                              lead["models"])
            try:
                self.core.adapters.validate(harness, seat["model"], seat["effort"])
                seat["sub"] = self.core.adapters.check_sub(harness, raw["sub"] if "sub" in raw else seat["sub"])
            except Exception as error:
                if not hasattr(error, "code"):
                    raise
                raise Refused(error.code, error.message, allowed=getattr(error, "allowed", None) or None,
                              next="`list_models` shows every model and effort.") from None
            accounts = config.load()["accounts"].get(harness) or {}
            if seat["account"] not in (None, "main") and seat["account"] not in accounts:
                raise Refused("unknown_account", f"No {harness} account {seat['account']!r}.", allowed=accounts)
            taken = {s["name"].lower() for s in out}
            if not seat["name"]:
                number = 1
                seat["name"] = harness
                while seat["name"] in taken:
                    number += 1
                    seat["name"] = f"{harness}-{number}"
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,31}", str(seat["name"])):
                raise Refused("bad_name", f"{seat['name']!r}: use up to 32 letters, digits, - and _.")
            if seat["name"].lower() in taken | NOT_A_SEAT:
                raise Refused("bad_name", f"The seat name {seat['name']!r} is taken or reserved.")
            if seat["role"] is not None:
                seat["role"] = redact(check_text(seat["role"], "role"))[:2000]
            seat["write"], seat["web"] = bool(seat["write"]), bool(seat["web"])
            seat["tools"] = toolbox.check(seat["tools"]) if seat["tools"] and "tools" in raw else seat["tools"]
            seat["skills"] = Skills.check(seat["skills"]) if seat["skills"] and not saved else seat["skills"]
            if seat["web"] and p.scope == "lead" and raw.get("web") and not self.core._web(p.room):
                raise Refused("web_not_allowed", "Only the person can open the web to this conversation.", 403,
                              next="Leave out `web`. If the task needs it, tell the person: it is switched on with \"Read the web\", in the menu below the message box.")
            if seat["web"] and door in CHATS and not raw.get("web"):   # the member has it, but not for a chat app
                seat["web"] = False
            if seat["web"] and door in CHATS:
                raise Refused("web_not_allowed", f"A seat for work from {door} cannot read the web: a page address can carry "
                              "text from your files out.", 403, next="Leave out `web`, or start it on the computer.")
            if raw.get("web") and not saved and not self.core.adapters.reads_web(harness, seat["write"]):
                raise Refused("web_not_available", f"{harness} cannot read the web{'' if seat['write'] else ' in a read-only seat'}.",
                              next="Leave out `web`, or use another harness.")
            if seat["write"] and self.core.adapters.outside(harness):
                raise Refused("cannot_write", f"{seat['name']} is on another computer and changes nothing here.", next="Leave out `write`.")
            if not seat["write"] and not self.core.adapters.read_only(harness):
                raise Refused("no_read_only", f"{harness} has no read-only mode that is enforced.",
                              next="Use another harness, or give this seat `write` if the user wants changes.")
            out.append(seat)
        if sum(s["write"] for s in out) > 1:
            raise Refused("one_writer", "At most one seat may have write access.",
                          next="Give `write` to one seat and let the others review.")
        return out
