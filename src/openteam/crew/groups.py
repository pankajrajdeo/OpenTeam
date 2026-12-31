"""Groups: who is in them, how they work together, and where the person is asked. (teams.py is Microsoft Teams.)

A group carries no rights: what its working member may change is decided where the group is started. A room keeps a copy
of the group it was made with. How far a run has come is in `runs.flow`, saved in the transaction that queues the next
turns, so a run goes on after a restart in any phase. No model decides who comes next; `step` does.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid

from ..agents import tools as toolbox
from ..engine import prompts
from ..projects import folders as projects
from ..system.callers import OWNER, check_int, check_text, refuse, shown_name
from ..system.config import CHATS, load
from ..system.redact import redact
from ..system.routes import route
from . import findings
from .memory import key
from .skills import Skills

PARTS = ("plans", "works", "checks")
WAYS = ("parallel", "deliberation", "review", "relay", "share")    # share: a lead and one task list, see tasks.py
ONE_AFTER_ANOTHER = ("review", "relay")
NAMED = {"plans": "planner", "works": "builder", "checks": "reviewer"}   # what a member without a name is called
MEMBER_FIELDS = ("name", "harness", "model", "effort", "role", "account", "skills", "tools", "web", "sub")
WRITES = ("work", "repair", "open", "settle")                            # the phases in which the working member may change files
WAIT_S = 4 * 3600             # then a question about the plan or a limit ends the run; it never counts as a yes
CHANGES_CHARS = 40_000        # of the changed files in the prompt of a checker
OPTIONS = {"plan": ["Go", "Stop"], "limit": ["Go on", "Stop and report"], "result": ["Keep", "Send back"], "back": None}


def word(text: str) -> str:
    """An answer as it is compared with an option: nothing but the word itself counts."""
    return text.strip().rstrip(".!").strip().lower()


def _files(names: list[str]) -> str:
    return f"{len(names)} {'file' if len(names) == 1 else 'files'}: {', '.join(names[:6])}{' and more' if len(names) > 6 else ''}"


def as_text(found: dict) -> str:
    """Changed files for a prompt: every file by name, and the lines as far as they fit."""
    out, used = [], 0
    for f in found["files"]:
        size = f" (+{f['added'] or 0} -{f['removed'] or 0}{', new' if f['new'] else ', removed' if f['gone'] else ''})"
        room = CHANGES_CHARS - used
        patch = f["patch"][:max(0, room)]
        used += len(patch)
        cut = "" if len(patch) == len(f["patch"]) and patch else "\n[The rest is not shown here: open the file.]"
        out.append(f"### {f['name']}{size}\n{patch}{cut}")
    missing = [n for n in found.get("names", ()) if n not in {f["name"] for f in found["files"]}]
    out += [f"### {n}\n[Changed; open the file.]" for n in missing]
    return "\n\n".join(out) or "No file was changed."


class Groups:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- the list -------------------------------------------------------------------------------

    def all(self) -> list[dict]:
        return [{"name": r["name"], "about": r["about"], **json.loads(r["spec"]), "version": r["version"]}
                for r in self.db.all("SELECT * FROM saved_teams ORDER BY created")]

    def find(self, name) -> dict | None:
        return next((t for t in self.all() if t["name"].lower() == str(name or "").lower()), None)

    def names(self) -> list[str]:
        return [r["name"] for r in self.db.all("SELECT name FROM saved_teams ORDER BY created")]

    def listed(self) -> list[dict]:
        """For the page and the lead: each member with what it works with now, and what keeps the group from starting."""
        out, agents = [], self.core._agents()
        for team in self.all():
            members, problem = [], None
            for m in team["members"]:
                known = self.core._member(m["member"]) if m.get("member") else m
                if not known:
                    problem = problem or f"{m['member']} is no longer a member. Choose someone else."
                    members.append({**m, "name": m["member"], "harness": None})
                    continue
                state = agents.get(known["harness"]) or {"ok": False, "reason": "not known here"}
                if not state["ok"]:
                    problem = problem or f"{known['name']} cannot work now: {known['harness']} is {state['reason'] or 'not ready'}."
                members.append({**{k: known.get(k) for k in MEMBER_FIELDS}, **m})
            out.append({**team, "members": members, "problem": problem})
        return out

    def save(self, p, *, name=None, about=None, members=None, way="parallel", rounds=2, ask_me=None, limits=None, was=None, organization=None) -> dict:
        """`organization`: the one it is tied to, "" for none; left out, it stays as it was."""
        self.core._allow(p, "owner", "web")
        name = check_text(name, "name")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]{0,23}", name):
            raise refuse("bad_name", "A name has up to 24 letters, digits, - and _, and begins with a letter.", field="name")
        about = redact(check_text(about, "about")).split("\n")[0][:200] if about else None
        if way not in WAYS:
            raise refuse("invalid", f"There is no way of working {way!r}.", allowed=WAYS)
        old = self.find(was) if was else None
        if was and not old:
            raise refuse("not_found", f"There is no group {was!r}.", 404)
        members = self._members(members, name, old, way)
        parts = [m["part"] for m in members]
        ask_me = self._object(ask_me, "ask_me", ("plan", "result"))
        if not all(isinstance(v, bool) for v in ask_me.values()):
            raise refuse("invalid", "`ask_me` has two switches, plan and result: each true or false.")
        most, limits = load()["limits"], self._object(limits, "limits", ("turns", "minutes"))
        limits = {k: check_int(v, k, 1, int(most[k])) for k, v in limits.items() if v is not None}
        least = self._least(way, parts, bool(ask_me.get("plan")))
        if limits.get("turns", most["turns"]) < least:
            raise refuse("limit_turns", f"This group needs at least {least} turns, and its limit is {limits.get('turns', int(most['turns']))}.", field="turns")
        spec = {"way": way, "rounds": check_int(rounds, "rounds", 1, 3) if way == "review" else None, "members": members,
                "ask_me": {"plan": bool(ask_me.get("plan")), "result": bool(ask_me.get("result")) and way != "share"},
                "limits": {} if way == "share" else limits,
                "organization": (old or {}).get("organization") if organization is None else self.core.organizations.tie(organization)}
        with self.db.tx():
            self.core.crew.name_free(name, team=old and old["name"])
            if old and old["name"].lower() != name.lower():
                self.core.memory.renamed(key("group", old["name"]), key("group", name))
            values = {"name": name, "about": about, "spec": json.dumps(spec), "version": uuid.uuid4().hex}
            if old:
                self.db.run(f"UPDATE saved_teams SET {', '.join(f'{k}=?' for k in values)} WHERE name=?", *values.values(), old["name"])
            else:
                self.db.insert("saved_teams", **values, created=time.time())
        return next(t for t in self.listed() if t["name"] == name)

    def remove(self, p, name: str) -> dict:
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            if not self.db.run("DELETE FROM saved_teams WHERE name=?", name).rowcount:
                raise refuse("not_found", f"There is no group {name!r}.", 404)
            self.core.memory.drop(key("group", name))
        return {"removed": name}

    def renamed(self, old: str, new: str) -> None:
        """A named member has a new name. The caller holds the transaction."""
        for team in self.db.all("SELECT name, spec FROM saved_teams"):
            spec = json.loads(team["spec"])
            for m in spec["members"]:
                if (m.get("member") or "").lower() == old.lower():
                    m["member"] = new
            self.db.run("UPDATE saved_teams SET spec=? WHERE name=?", json.dumps(spec), team["name"])

    @staticmethod
    def _object(value, name: str, keys: tuple) -> dict:
        if value is not None and (not isinstance(value, dict) or set(value) - set(keys)):
            raise refuse("invalid", f"`{name}` may only hold {' and '.join(keys)}.")
        return value or {}

    def _members(self, raw, team: str, old: dict | None, way: str) -> list[dict]:
        """Check who is in a group. A named member stays a reference, so that a later change of it counts here too."""
        if not isinstance(raw, list) or not raw or not all(isinstance(m, dict) for m in raw):
            raise refuse("invalid", "A group needs at least one member.")
        named = {m["name"].lower() for m in self.core.members()}
        others = {t.lower() for t in self.names() if not old or t != old["name"]} | {team.lower()}
        taken, seats, out = named | others | {str(m.get("name") or "").lower() for m in raw}, [], []
        for m in raw:
            extra, part = set(m) - {*MEMBER_FIELDS, "member", "part"}, m.get("part")
            if extra or part not in PARTS:
                raise refuse("invalid", f"Unknown field: {', '.join(sorted(extra))}." if extra else "Each member needs a part.", allowed=PARTS)
            if m.get("member"):
                known = self.core._member(m["member"])
                if not known:
                    raise refuse("not_found", f"There is no member {m['member']!r}.", 404)
                out.append({"member": known["name"], "part": part})
                seats.append({k: known[k] for k in MEMBER_FIELDS})
                continue
            seat = {k: m.get(k) or None for k in MEMBER_FIELDS}
            if seat["harness"] not in self.core.adapters.available():
                raise refuse("invalid", f"No coding agent {seat['harness']!r}.", allowed=list(self.core.adapters.available()))
            if not seat["name"]:
                seat["name"] = self._called(NAMED[part] if len({x.get("part") for x in raw}) > 1 else seat["model"] or seat["harness"], taken)
            elif str(seat["name"]).lower() in named | others:
                raise refuse("bad_name", f"The name {seat['name']!r} belongs to a member or a group already.")
            seat["skills"] = Skills.check(seat["skills"]) if seat["skills"] else []
            seat["tools"] = toolbox.check(seat["tools"]) if seat["tools"] else []
            out.append({**seat, "part": part})
            seats.append(seat)
        self._fits(way, [m["part"] for m in out])
        checked = self.core._roster(OWNER, [{**s, "write": m["part"] == "works" and way != "share"} for s, m in zip(seats, out)], load()["limits"], saved=True)
        return [m if m.get("member") else {**m, "role": s["role"], "sub": s["sub"], "web": s["web"]} for m, s in zip(out, checked)]

    @staticmethod
    def _called(base: str, taken: set[str]) -> str:
        base = re.sub(r"[^A-Za-z0-9_\-]+", "-", str(base)).strip("-_")[:24] or "member"
        name, number = base, 1
        while name.lower() in taken:
            number += 1
            name = f"{base}-{number}"
        taken.add(name.lower())
        return name

    @staticmethod
    def _fits(way: str, parts: list[str]) -> None:
        def no(message):
            return refuse("bad_team", message)
        if way == "share":
            if parts.count("plans") > 1 or "works" not in parts:
                raise no("Here one member may lead, and at least one other does the work.")
            return
        if parts.count("works") > 1:
            raise no("Only one member can do the work, because only one may change files. Let the others check it.")
        if way == "review" and (parts.count("works") != 1 or "checks" not in parts or "plans" in parts):
            raise no("Here one member builds and at least one other reviews. Choose exactly one who builds, and nobody who plans.")
        if way == "relay" and (len(parts) < 2 or not {"plans", "works"} & set(parts)):
            raise no("One after another needs at least two members, and one of them plans or works.")
        if way in ("parallel", "deliberation") and "plans" in parts:
            raise no("A member who plans fits only in a group that works one after another.")
        if way == "deliberation" and len(parts) < 2:
            raise no("To check each other, a group needs at least two members.")

    @staticmethod
    def _least(way: str, parts: list[str], plan: bool) -> int:
        return 1 if way == "share" else len(parts) * (2 if way == "deliberation" else 1) + (plan and "plans" not in parts)

    # ---- starting one ---------------------------------------------------------------------------

    def unsaved(self, names: list[str], way: str) -> dict:
        """The members named in one message as a group that is not saved. The order of the names says who does what."""
        first, last = {"relay": (["plans", "works"] if len(names) > 2 else ["works"], "checks"), "review": (["works"], "checks"),
                       "deliberation": ([], "checks")}.get(way) or (None, None)
        if last is None or len(names) < 2:
            raise refuse("invalid", "A way of working together needs at least two members and is one of these.", allowed=("relay", "review", "deliberation"))
        parts = first + [last] * (len(names) - len(first))
        members = self._members([{"member": n, "part": part} if self.core._member(n) else {"harness": n, "name": n, "part": part}
                                 for n, part in zip(names, parts)], "", None, way)
        called = [shown_name(m.get("member") or m["name"]) for m in members]
        spec = {"way": way, "rounds": 2 if way == "review" else None, "members": members, "ask_me": {"plan": False, "result": False}, "limits": {}}
        # The same members in the same way go on in their room, as a saved group does.
        return {"name": f"{', '.join(called[:-1])} and {called[-1]}", **spec, "version": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:32]}

    def ready(self, name, write: bool, project: str | None) -> tuple[list[dict], dict]:
        """The seats for a room, and what it keeps of the group (a saved one by its name, or an unsaved one). With `write` the working member may change files."""
        team = name if isinstance(name, dict) else self.find(name)
        if not team:
            raise refuse("not_found", f"There is no group {name!r}.", 404, allowed=self.names())
        self.core.organizations.may_start(team, project)
        seats, there = [], toolbox.known()
        for m in team["members"]:
            known = self.core._member(m["member"]) if m.get("member") else m
            if not known:
                raise refuse("member_gone", f"{m['member']} is in the group {team['name']} but is no longer a member.", 409,
                             next="Change the group under Team > Groups.")
            works = write and m["part"] == "works"
            seats.append({**{k: known.get(k) for k in MEMBER_FIELDS}, "write": works,
                          "web": bool(known.get("web")) and self.core.adapters.reads_web(known["harness"], works),
                          "tools": [t for t in known.get("tools") or [] if t in there]})      # one may have been deleted since
        flow = {"team": team["name"], "version": team["version"], "parts": {s["name"]: m["part"] for s, m in zip(seats, team["members"])},
                **{k: team[k] for k in ("way", "rounds", "ask_me", "limits")}}
        return seats, flow

    @staticmethod
    def worker(seats: list[dict], flow: dict) -> dict | None:
        return next((s for s in seats if flow["parts"].get(s["name"]) == "works"), None)

    def run_in_thread(self, p, name, *, text: str, origin_ref: str, project=None, request_id=None, files=None, access=None, place=None,
                      lead=None, now=False, web=None) -> dict:
        """The person named a group. It starts at once in its own way; a group of several gets a lead, which only sums up."""
        core = self.core
        lead_room, rooms = core._thread(p.scope, origin_ref)
        around = ([lead_room] if lead_room else []) + rooms
        project = project or next((r["project"] for r in around if r["project"]), None)
        team = name if isinstance(name, dict) else self.find(name)
        if team["way"] == "share":
            return self.share(p, name, text=text, project=project, lead_room=lead_room, lead=lead, origin_ref=origin_ref, request_id=request_id,
                              files=files, access=access, place=place, around=around, web=web)
        mine = next((r for r in rooms if r["team"] and json.loads(r["team"])["version"] == team["version"] and r["project"] == project), None)
        if core._seen(p, request_id):
            return core._once(p, request_id, dict)
        if mine and core._active(mine["id"]):
            return core.say(p, mine["id"], text=text, request_id=request_id, files=files, access=access, now=now)
        several = len(team["members"]) > 1
        if mine:
            under = (lambda: self._parent(p, lead_room, text, core.files.check(files), team["name"])) if several and lead_room else None
            done = core.say(p, mine["id"], text=text, request_id=request_id, files=files, access=access, under=under)
            return {**done, "room": lead_room["id"], "team_room": mine["id"]} if under else done
        rows = core.files.check(files)
        access = core._access(p, access, project) or next((r["access"] for r in around if r["access"]), None)
        policy = core._policy(p.scope, project, access or core._usual_access(p.scope, project), bool(p.device))
        seats, flow = self.ready(name, bool(policy["write"] and project), project)
        worker, notices = self.worker(seats, flow), []
        held = worker and worker["write"] and core._held_back(p.scope, policy, worker)
        if held:
            worker["write"] = False
            notices = [f"{worker['name']} is read-only in this run: {held}"]
        # The person put the team together, so what a lead may choose by itself is no limit for it.
        seats = core._roster(OWNER, seats, load()["limits"])
        where = core.work.workplace(p, project, around, place, text)
        before = projects.tree(where["cwd"]) if project else {}
        origin, thread, talk = core.conversations.place(p.scope, origin_ref)
        head = None if lead_room or not several else core.crew.lead_seat(lead, project)
        if head and policy["write"] and not core._held_back(p.scope, policy, head) and project:
            head = {**head, "write": True}          # for what the person asks afterwards
        write = any(s["write"] for s in seats)
        rules = {"door": p.scope, "write": write, **({"ask": True} if write and policy.get("ask") else {})}
        shared = dict(access=access, branch=where["branch"], base=where["base"], web=core.conversations.opens(p.scope, web))
        said, title = text + core.conversations.earlier(around), re.sub(rf"@{re.escape(flow['team'])}(?![\w-])[:,]?\s*", "", text, count=1, flags=re.I) or text

        def action():
            top = lead_room
            if several and not top:
                room = core._new_room(title, where["cwd"], project, origin, thread, policy, [head], lead=True, talk=talk, **shared)
                top = self.db.one("SELECT * FROM rooms WHERE id=?", room)
            if not several:
                room = core._new_room(title, where["cwd"], project, origin, thread, rules, seats, talk=talk, team=flow, **shared)
            if talk and talk.startswith("room:"):
                self.db.run("UPDATE rooms SET talk=? WHERE id=? AND talk IS NULL", talk, talk.removeprefix("room:"))
            if not several:
                return {"room": room, "seats": [s["name"] for s in seats],
                        "run": core._begin(room, p.sender, said, [s["name"] for s in seats], flow["way"], rules, before, notices=notices, files=rows, flow=flow)}
            child = core._new_room(f"{shown_name(flow['team'])}: {title}", where["cwd"], project, origin, None, rules, seats, parent_room=top["id"], team=flow, **shared)
            parent = self._parent(p, top, text, rows, flow["team"], policy)
            run = core._begin(child, "lead", said, [s["name"] for s in seats], flow["way"], rules, before, parent_run=parent, notices=notices,
                              files=self._again(rows), flow=flow)
            return {"room": top["id"], "run": parent, "seats": [s["name"] for s in seats], "team_room": child, "team_run": run}
        return core._once(p, request_id, action)

    def crew(self, name: str, project: str | None) -> tuple[dict | None, dict]:
        """Who leads a group that shares one task list, and the seats that the list may name."""
        seats, flow = self.ready(name, False, project)
        lead = next((s for s in seats if flow["parts"][s["name"]] == "plans"), None)
        return lead, {"team": flow["team"], "plan_first": flow["ask_me"]["plan"],
                      "members": [{**s, "reads": flow["parts"][s["name"]] == "checks"} for s in seats if s is not lead]}

    def share(self, p, name: str, *, text: str, project, lead_room=None, lead=None, **more) -> dict:
        """A lead splits the work, and the members of this group do it from one list. A conversation that has a lead keeps it."""
        head, crew = self.crew(name, project)
        if lead_room:
            self.db.update("rooms", lead_room["id"], crew=json.dumps(crew))
            return self.core.say(p, lead_room["id"], text=text, request_id=more["request_id"], files=more["files"], access=more["access"])
        return self.core.start_task(p, text=text, project=project, lead=head or lead, crew=crew, **more)

    def _again(self, rows):
        return [self.db.one("SELECT * FROM files WHERE id=?", f["id"]) for f in rows or ()]

    def _parent(self, p, top: dict, text: str, files, team: str, policy: dict | None = None) -> int:
        """The run of the lead that waits for the group: the one that is active, or a new one in which the lead says nothing yet."""
        core = self.core
        active = core._active(top["id"])
        if active:
            core._restrict(active, p.scope, bool(p.device))
            core._message(top["id"], active["id"], p.sender, "ask", text, [team], files=core.files.attach(self._again(files), top["id"]) if files else None)
            return active["id"]
        policy = policy or core._policy(p.scope, core._project(top), top["access"] or core._usual_access(p.scope, core._project(top)), bool(p.device))
        return core._begin(top["id"], p.sender, text, ["lead"], "parallel", policy, {}, files=self._again(files), waits=True)

    # ---- the run: begin, step by step, end. Called by core.py inside its transactions --------------------------------

    def begin(self, run: dict) -> None:
        flow, names = run["flow"], run["seats"]
        plans, works, checks = ([n for n in names if flow["parts"].get(n) == part] for part in PARTS)
        if flow["way"] == "review":
            todo = [["work", works], ["check", checks]]
        elif flow["way"] == "relay":
            todo = [[phase, [n]] for phase, who in (("plan", plans), ("work", works), ("check", checks)) for n in who]
        else:
            todo = [["open", names]] + ([["settle", names]] if flow["way"] == "deliberation" else [])
        if flow["ask_me"]["plan"] and not plans:
            todo.insert(0, ["plan", (works or names)[:1]])
        turns = min(flow["limits"].get("turns") or 10**6, int(load()["limits"]["turns"]))
        least = self._least(flow["way"], list(flow["parts"].values()), flow["ask_me"]["plan"])
        if turns < least:
            raise refuse("limit_turns", f"The group {flow['team']} needs at least {least} turns, and the limit is {turns}.", 429)
        flow.update(todo=todo, now=None, repairs=0, open=[], unchecked=False, wishes=[], turns=turns, minutes=self.minutes(flow), ask=None)
        self._start(run, *flow["todo"].pop(0))

    @staticmethod
    def minutes(flow: dict) -> float:
        return min(flow["limits"].get("minutes") or 10**6, flow.get("lasts") or load()["limits"]["minutes"])

    @staticmethod
    def grace() -> float:
        """The limit of a group is looked at between turns, so its last turn may end; the deadline of the run lies behind that."""
        return load()["limits"]["turn_minutes"] * 60

    def deadline(self, flow: dict) -> float:
        return time.time() + self.minutes(flow) * 60 + self.grace()

    def _save(self, run: dict, **values) -> None:
        self.db.update("runs", run["id"], flow=json.dumps(run["flow"]), **values)

    def _start(self, run: dict, phase: str, seats: list[str]) -> None:
        flow, last = run["flow"], None
        turns = self.db.all("SELECT seat, seqs, told FROM turns WHERE run=?", run["id"])
        if turns:
            run["round"] += 1
            last = self.db.value("SELECT max(seq) FROM messages WHERE run=?", run["id"])
        flow["now"] = [phase, seats]
        flow.setdefault("rounds_of", {})[phase] = run["round"]
        self._save(run, round=run["round"], rounds=run["round"])
        for seat in seats:
            given = {s for t in turns if t["seat"] == seat for s in json.loads(t["seqs"]) + json.loads(t["told"] or "[]")}
            wishes = [m["seq"] for s in flow["wishes"] if s not in given for m in self.core._messages("seq=?", s)
                      if not set(m["recipients"]) & set(flow["parts"]) or seat in m["recipients"]]
            self.core._queue(run, seat, "round", wishes, input_to=last)

    def step(self, run: dict, turns: list[dict], now_tree: dict | None) -> None:
        """All turns of a phase have ended, or the person has answered: what comes next."""
        flow = run["flow"]
        if flow.get("end"):
            return self._stop(run, now_tree)
        if flow["now"]:
            (phase, seats), flow["now"] = flow["now"], None
            last = {s: self._last(turns, run["round"], s) for s in seats}
            bad = [s for s in seats if last[s]["state"] != "done"]
            if bad and phase in ("plan", "work", "repair"):       # nothing can come after it
                turn = last[bad[0]]
                state = turn["state"] if turn["state"] in ("lost", "timeout") else "failed"
                self._save(run)
                return self.core.runs.finish(run, state, f"{bad[0]}: {turn['error']}", now_tree)
            if phase == "plan" and flow["ask_me"]["plan"] and not any(t[0] == "plan" for t in flow["todo"]):
                return self._ask(run, "plan", f"{shown_name(seats[0])} has written the plan. “Go” starts the work and “Stop” ends it. Anything else you "
                                 "write changes the plan, and you see it again.", who=seats[0])
            if phase == "check":
                self._judge(run, seats, last, bad)
            if phase == "open" and bad:
                left = [s for s in seats if s not in bad]
                flow["todo"] = [[ph, left] for ph, _ in flow["todo"] if len(left) > 1]
        if flow.get("back"):
            flow["back"] = False
            return self._ask(run, "back", "What should be different? Your words go to the group.")
        if flow["todo"]:
            why = self._limit(run, len(turns), len(flow["todo"][0][1]))
            if why:
                return self._ask(run, "limit", f"{why} Next would be: {self._next_words(flow['todo'])}. Shall it go on, or stop and report what there is?")
            self._start(run, *flow["todo"].pop(0))
            return None
        return self._close(run, turns, now_tree)

    @staticmethod
    def _last(turns: list[dict], number: int, seat: str) -> dict:
        mine = [t for t in turns if t["round"] == number and t["seat"] == seat]
        return next((t for t in mine if t["state"] == "lost"), mine[-1] if mine else {"state": "failed", "error": "no turn was left for it"})

    def _judge(self, run: dict, seats: list[str], last: dict, bad: list[str]) -> None:
        """Findings are what the checkers marked as such. One that marked nothing counts as having some."""
        flow = run["flow"]
        able = [s for s in seats if s not in bad]
        found = [s for s in able if json.loads(last[s]["submitted"] or "{}").get("findings") != "none" and findings.stands(self.core, last[s])]
        flow["unchecked"] = not able if flow["way"] == "review" else flow["unchecked"] or bool(bad)
        if flow["way"] != "review":
            flow["open"] += found
        elif found and flow["repairs"] < flow["rounds"]:
            flow["repairs"] += 1
            flow["todo"] = [["repair", self._part(flow, "works")], ["check", able]]
        else:
            flow["open"] = found
        if not flow.get("review") and self._part(flow, "works"):
            self.core.reviews.judged(run, able, last, found)

    @staticmethod
    def _part(flow: dict, part: str) -> list[str]:
        return [n for n, p in flow["parts"].items() if p == part]

    @staticmethod
    def _next_words(todo: list) -> str:
        phase, seats = todo[0]
        return f"{prompts.PHASES[phase]} by {' and '.join(map(shown_name, seats))}"

    def late(self, run: dict) -> bool:
        return run["deadline"] - self.grace() < time.time()

    def _limit(self, run: dict, used: int, more: int) -> str | None:
        flow = run["flow"]
        if used + more > flow["turns"]:
            return f"The group has used {used} of its {flow['turns']} turns."
        return f"The {flow['minutes']:g} minutes of this group are used up." if self.late(run) else None

    def _left(self, flow: dict) -> str | None:
        parts = [flow.get("cut")]
        if flow["open"]:
            tried = f" after {flow['repairs']} {'repair' if flow['repairs'] == 1 else 'repairs'}" if flow["repairs"] else ""
            who = " and ".join(map(shown_name, dict.fromkeys(flow["open"])))
            parts.append(f"Not everything is settled{tried}: {who} still {'reports' if len(set(flow['open'])) == 1 else 'report'} problems.")
        if flow["unchecked"]:
            parts.append("The check was not completed.")
        return " ".join(filter(None, parts)) or None

    def _close(self, run: dict, turns: list[dict], now_tree: dict | None) -> None:
        """Nothing is left to do: ask about the changed files, or end the run."""
        flow, left = run["flow"], self._left(run["flow"])
        if flow.get("review"):                                    # reviews.ended says how it went
            self._save(run)
            return self.core.runs.end(run, now_tree)
        room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        if flow["ask_me"]["result"] and not flow.get("kept") and any(t["tree"] for t in turns):
            now_tree = now_tree or projects.tree(room["cwd"])     # missing only after a restart
            known = self.core.states.did(room["cwd"], run=run["id"])
            names = projects.changed(room["cwd"], json.loads(run["tree_before"] or "{}"), now_tree) if known is None else known
            names = [n for n in names if n not in self.core.states.not_its_own(room["cwd"], run)]
            if names or not (now_tree or known is not None):
                words = f"The group changed {_files(names)}." if names else "The group worked in the files. What changed cannot be shown, because no copy of this folder is kept."
                self._save(run, tree_after=json.dumps(now_tree))
                copy = projects.is_copy(room["cwd"]) and bool(names)
                more = " “Discard” puts the files of the separate copy back." if copy else ""
                return self._ask(run, "result", " ".join(filter(None, [words, left])) + " Keep it as it is, or send it back and say what should be different?" + more,
                                 options=OPTIONS["result"] + (["Discard"] if copy else []))
        if flow.get("kept"):
            now_tree = json.loads(run["tree_after"] or "{}")
        self._save(run)
        said = " ".join(filter(None, [findings.tally(self.core, run["id"]), left]))
        if said:
            self.core._message(run["room"], run["id"], "openteam", "notice", said)
        return self.core.runs.end(run, now_tree, left)

    def _stop(self, run: dict, now_tree: dict | None = None) -> None:
        """The person ended it, or never answered. A lead that has said nothing yet is not woken for that."""
        core = self.core
        core._message(run["room"], run["id"], "openteam", "notice", run["flow"]["end"])
        self._save(run)
        parent = core._run(run["parent_run"]) if run["parent_run"] else None
        silent = bool(parent) and not self.db.one("SELECT 1 FROM turns WHERE run=?", parent["id"])
        core.runs.finish(run, "cancelled", None, now_tree, wake=not silent)
        if silent and not self.db.one("SELECT 1 FROM runs WHERE parent_run=? AND state IN ('queued','running','needs_input')", parent["id"]):
            core.runs.finish(core._run(parent["id"]), "cancelled", None, None)

    # ---- what the person is asked -----------------------------------------------------------------

    def _ask(self, run: dict, about: str, text: str, options=None, who=None) -> None:
        self._save(run)
        seq = self.core._ask(run, "openteam", text, options=options or OPTIONS[about])
        run["flow"]["ask"] = {"seq": seq, "about": about, "who": who, "options": [word(o) for o in options or OPTIONS[about] or ()], "at": time.time()}
        self._save(run)

    def pause(self, run: dict) -> None:
        """A question is open, so the clock stands still."""
        if run["flow"] and run["state"] != "needs_input":
            run["flow"]["paused"] = time.time()
            self._save(run)

    def resume(self, run: dict) -> float:
        flow = run["flow"]
        paused, fresh = flow.pop("paused", None), flow.pop("fresh", False)
        self._save(run)
        return self.deadline(flow) if fresh else run["deadline"] + (time.time() - paused if paused else 0)

    def asked(self, run: dict, seq: int) -> bool:
        return bool(run["flow"] and run["flow"].get("ask") and run["flow"]["ask"]["seq"] == seq)

    def answered(self, run: dict, text: str, seq: int) -> None:
        """Only the option itself is a yes. Every other text is what the person wants changed."""
        flow = run["flow"]
        ask, flow["ask"] = flow["ask"], None
        said = word(text) if word(text) in ask["options"] else None
        if said is None or ask["about"] == "back":
            flow["wishes"].append(seq)
            if ask["about"] == "plan":
                flow["todo"].insert(0, ["plan", [ask["who"]]])
            elif ask["about"] != "limit":              # at a limit it is noted, and the question stands
                checks = self._part(flow, "checks") if flow["way"] in ONE_AFTER_ANOTHER else []
                again = [["check", checks]] if flow["way"] == "review" else [["check", [n]] for n in checks]
                flow.update(todo=[["repair", self._part(flow, "works")], *again], repairs=0, open=[], unchecked=False, cut=None)
        elif said == "stop":
            flow["end"] = "Stopped at the plan, as you chose. Nothing was changed."
        elif said == "go on":
            used = self.db.value("SELECT count(*) FROM turns WHERE run=?", run["id"])
            flow["turns"] = used + min(flow["limits"].get("turns") or 10**6, int(load()["limits"]["turns"]))
            flow["turns"] = max(flow["turns"], used + len(flow["todo"][0][1]))
            flow["fresh"] = True
        elif said == "stop and report":
            flow["cut"] = f"Stopped at its limit, as you chose. Not done: {self._next_words(flow['todo'])}."
            flow["todo"] = []
        elif said == "keep":
            flow["kept"] = True
        elif said == "send back":
            flow["back"] = True
        elif said == "discard":
            flow["end"] = "The changes were discarded, as you chose. The files of the separate copy are as they were before."
        self._save(run)

    def discard(self, p, room_id: str, text: str) -> None:
        """Before the answer "Discard" is saved: put the files back. It may take a while, so it is done outside the transaction;
        done twice, it changes nothing the second time."""
        run = self.core._active(room_id) if word(text) == "discard" and p.scope != "lead" else None
        question = next(iter(self.core._open_questions(run["id"])), None) if run else None
        if question and question.get("ref_run"):       # the lead's room holds a copy of it
            run, question = self.core._run(question["ref_run"]), {"seq": question["reply_to"]}
        if question and self.asked(run, question["seq"]) and "discard" in run["flow"]["ask"]["options"]:
            room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
            if p.scope in CHATS and p.scope not in self.core._setting("decide_from", []) and not self.core._may_write(p.scope, self.core._project(room)):
                raise refuse("not_allowed", "Discarding changes files, which is not allowed from here.", 403, next="Decide it on the OpenTeam page.")
            self.core.states.take_back(room, run)

    def expire(self) -> None:
        """Silence is never a yes. A question about a result stays, because the files are there."""
        for row in self.db.all("SELECT id FROM runs WHERE state='needs_input' AND flow IS NOT NULL"):
            run = self.core._run(row["id"])
            ask = run["flow"].get("ask")
            if ask and ask["about"] in ("plan", "limit") and ask["at"] < time.time() - WAIT_S:
                with self.db.tx():
                    run = self.core._run(row["id"])
                    if not self.asked(run, ask["seq"]):
                        continue
                    self.core._message(run["room"], run["id"], "openteam", "notice", "Nobody answered within four hours.", reply_to=ask["seq"])
                    run["flow"].update(ask=None, end="The group stopped, because this was not answered within four hours. To go on, write to "
                                                     f"{'' if ' ' in run['flow']['team'] else '@'}{run['flow']['team']} here again. The members still know what they did.")
                    self._stop(run)

    # ---- a message of the person while the team works -------------------------------------------------

    def joins(self, run: dict, seats: list[str], named: bool) -> list[str]:
        """Who gets it now. The others get it with their next turn, which must not begin before its time."""
        live = {t["seat"] for t in self.db.all("SELECT seat FROM turns WHERE run=? AND state IN ('queued','running')", run["id"])}
        return [s for s in seats if s in live] or (seats if named else [])

    def note(self, run: dict, seq: int) -> None:
        run["flow"]["wishes"].append(seq)
        self._save(run)

    # ---- a turn -----------------------------------------------------------------------------------

    @staticmethod
    def phase(run: dict, seat: str) -> str | None:
        """What this seat does now, if it is its time."""
        now = (run.get("flow") or {}).get("now")
        return now[0] if now and seat in now[1] else None

    def may_write(self, run: dict, seat: str) -> bool:
        return not run["flow"] or self.phase(run, seat) in WRITES

    def told(self, run: dict, seat: str, cwd: str) -> dict | None:
        """What the prompt of a turn says about the way the group works. Reads git, so it is called outside the transaction."""
        if not run["flow"]:
            return None
        flow, phase, works = run["flow"], self.phase(run, seat), self._part(run["flow"], "works")
        if flow.get("review"):
            return {"phase": phase, "way": flow["way"], "works": [], "findings": findings.told(self.core, run, seat, phase), **self.core.reviews.told(run)}
        proposes = bool(works) and not (run["policy"]["write"] and self.db.value("SELECT write FROM seats WHERE room=? AND name=?", run["room"], works[0]))
        return {"phase": phase, "way": flow["way"], "planned": flow["ask_me"]["plan"], "repairs": flow["repairs"], "alone": len(run["seats"]) < 2,
                "works": works, "again": bool(flow["wishes"]), "findings": findings.told(self.core, run, seat, phase),
                "proposes": proposes, "changes": self._changes(run, cwd) if phase == "check" and works and not proposes else None}

    def _changes(self, run: dict, cwd: str) -> str:
        """The changed files as text: every file by name, and the lines as far as they fit."""
        now = projects.tree(cwd)
        if self.core.states.did(cwd, run=run["id"]) is None and (not now or not json.loads(run["tree_before"] or "{}")):
            return "Not known, because no state from before the work is kept. Open the files that the answer names."
        return as_text(self.core.states.of_run(cwd, run, now))

    def checking(self, turn: dict) -> bool:
        return self.phase(self.core._run(turn["run"]), turn["seat"]) == "check"

    # ---- what the page shows -----------------------------------------------------------------------

    def runs(self, name: str, most: int = 5) -> list[dict]:
        rows = self.db.all("SELECT u.id run, u.ask, u.state, u.error, u.started, u.ended, u.parent_run, r.id room, r.project, r.access FROM runs u "
                           "JOIN rooms r ON r.id=u.room WHERE lower(json_extract(u.flow,'$.team'))=lower(?) ORDER BY u.id DESC LIMIT ?", name, most)
        for row in rows:
            asked = self.db.value("SELECT ask FROM runs WHERE id=?", row.pop("parent_run")) if row["parent_run"] else None
            row["ask"] = (asked or row["ask"]).split("\n\n## Earlier in this conversation\n")[0][:2_000]
        return rows

    @staticmethod
    def shown(flow: dict | None) -> dict | None:
        return flow and {"team": flow["team"], "way": flow["way"], "phase": (flow["now"] or [None])[0], "repairs": flow["repairs"], "rounds": flow["rounds"]}


@route("GET", "/api/groups", "owner", "web")
def _list(call):
    return [{**team, "runs": call.core.groups.runs(team["name"])} for team in call.core.groups.listed()]


@route("POST", "/api/groups", "owner", "web", here=True)
def _save(call):
    fields = ("name", "about", "members", "way", "rounds", "ask_me", "limits", "was", "organization")
    return call.core.groups.save(call.p, **{k: call.args[k] for k in fields if k in call.args})


@route("POST", "/api/groups/([^/]+)/delete", "owner", "web", here=True)
def _delete(call, name):
    return call.core.groups.remove(call.p, name)
