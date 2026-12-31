"""Shared work: the crew of a project, its lead, and one list of tasks for agents and people.

The lead splits a goal with `plan_tasks`. From then on code decides, not a model: `tick` starts each task as soon as the ones
before it are done, in a room of its own for the member that has it. Where the crew may change files of a git repository,
every member works in its own separate copy, so several work at the same time; finished work is joined into the copy of the
conversation, one task after the other. Work that touches the same lines goes back to its member. The lead is woken when a
task failed or when nothing is under way any more. The project's own folder changes only when the person brings the result in.

A task of its own (without a conversation) stands in the list of its project until somebody starts it or ticks it off.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path

from ..projects import folders as projects
from ..projects.folders import tree
from ..projects.links import REVIEW, strange
from ..system import config
from ..system.callers import OWNER, Principal, Refused, _text
from . import used
from .routines import ROOM_AGAIN, _time as clock
from ..system.redact import redact
from ..system.routes import route

log = logging.getLogger("openteam")

MOST = 12               # tasks in one plan
TOTAL = 40              # tasks in one conversation
STOOD = {"passed": "passed", "failed": "failed", "timeout": "took too long"}       # a check
TAIL_LINES = 60
REMIND_S = 24 * 3600
REPAIRS = 2             # how often work that does not fit goes back to its member
WAITS = 3               # how often work goes on by itself after a limit, without a word of the person
AGAIN_S = 30 * 60       # until then, when nobody says when a limit ends
TRIES = 3               # how often a lead may have the same task done again; then a person has to look at it
SETTLED = ("done", "failed", "stopped", "dropped")
WORDS = {"planned": "waits for the person's yes", "open": "not begun", "doing": "at work", "joining": "being joined", "done": "done",
         "failed": "failed", "stopped": "stopped", "dropped": "left out"}
PERSON = ("person", "me", "you", "user", "human", "the person")
RESULT_CHARS = 20_000   # what a task came to, as it is kept
BUILT_ON_CHARS = 6_000  # of it, for each task that builds on it
DONE_WHEN = (10, 600)   # characters


def refuse(code: str, message: str, status: int = 400, **more):
    return Refused(code, message, status, **more)


class Tasks:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.lock = threading.Lock()
        self.asks: dict[int, str] = {}          # a task whose repair could not begin yet: what is asked of its member
        self.later: dict = {}                   # a task (or a room) that is looked at again only after this time

    # ---- who belongs to a project ----------------------------------------------------------------------------

    def crew(self, project: str | None) -> dict:
        """The lead, the members and the people of a project. Without members, everyone may be given a task."""
        kept = (self.core._setting("project_crew", {}) or {}).get(project or "") or {}
        return {"lead": kept.get("lead"), "members": kept.get("members") or [], "people": kept.get("people") or [], "plan_first": bool(kept.get("plan_first"))}

    def save_crew(self, p, project: str, *, lead=None, members=None, people=None, plan_first=False) -> dict:
        core = self.core
        core._allow(p, "owner", "web")
        if project not in config.load()["projects"]:
            raise refuse("unknown_project", f"No project {project!r}.", 404)
        agents, named = core.adapters.available(), {m["name"].lower(): m["name"] for m in core.members()}

        def known(name):
            name = str(name)
            if name.lower() not in named and name not in agents:
                raise refuse("not_found", f"There is no member {name!r}.", 404, allowed=[*named.values(), *agents])
            return named.get(name.lower(), name)
        if members is not None and not isinstance(members, list) or people is not None and not isinstance(people, list):
            raise refuse("invalid", "`members` and `people` must be lists.")
        everyone, taken = [], set(named) | set(agents) | set(PERSON) | {"lead", "crew", "openteam"}
        for one in people or []:
            one = one if isinstance(one, dict) else {"name": one}
            name, about = " ".join(str(one.get("name") or "").split()), " ".join(str(one.get("about") or "").split())[:120]
            if not re.fullmatch(r"[^\W\d_][\w .'\-]{0,39}", name) or name.lower() in taken:
                raise refuse("bad_name", f"{name or 'An empty name'}: a person's name begins with a letter, has up to 40 characters, and no member has it.")
            taken.add(name.lower())
            everyone.append({"name": name, "about": redact(about) or None})
        made = {"lead": known(lead) if lead else None, "members": list(dict.fromkeys(known(m) for m in members or [])), "people": everyone[:20],
                "plan_first": bool(plan_first)}
        with self.db.tx():
            core._set("project_crew", {**(core._setting("project_crew", {}) or {}), project: made})
        return self.crew(project)

    def renamed(self, old: str, new: str | None) -> None:
        """A member has a new name, or is gone. The caller holds the transaction."""
        crews = self.core._setting("project_crew", {}) or {}
        for crew in crews.values():
            crew["members"] = [n for n in (new if m == old else m for m in crew["members"]) if n]
            crew["lead"] = new if crew["lead"] == old else crew["lead"]
        self.core._set("project_crew", crews)

    def moved(self, old: str, new: str | None) -> None:
        """A project has a new name, or was taken off the list."""
        with self.db.tx():
            crews = self.core._setting("project_crew", {}) or {}
            kept = crews.pop(old, None)
            if kept and new:
                crews[new] = kept
            self.core._set("project_crew", crews)
            if new:
                self.db.run("UPDATE tasks SET project=? WHERE project=?", new, old)

    def hands(self, room: dict) -> dict[str, dict]:
        """Who can be given a task in this conversation, by name in small letters: the seat of each."""
        core, own = self.core, json.loads(room.get("crew") or "null")
        ready = [n for n, s in core._agents().items() if s["ok"]]
        if own:
            seats = own["members"]
        else:
            chosen = self.crew(room["project"])["members"]
            seats = [core._member(n) or ({"name": n, "harness": n} if n in ready else None) for n in chosen] if chosen else \
                [*core.members(), *({"name": n, "harness": n} for n in ready)]
        return {s["name"].lower(): s for s in seats if s and s["harness"] in ready}

    # ---- the list --------------------------------------------------------------------------------------------

    def of(self, room: str) -> list[dict]:
        return self.db.all("SELECT * FROM tasks WHERE room=? ORDER BY number", room)

    def _of_child(self, room: str) -> dict | None:
        """The task that the room of a member had last."""
        return self.db.one("SELECT * FROM tasks WHERE child_room=? ORDER BY id DESC LIMIT 1", room)

    @staticmethod
    def _open_before(task: dict, tasks: list[dict]) -> list[int]:
        """The tasks that must be done before this one may begin."""
        done = {t["number"] for t in tasks if t["state"] in ("done", "dropped")}
        return [n for n in json.loads(task["after"]) if n not in done]

    def _ready(self, tasks: list[dict]) -> list[dict]:
        return [t for t in tasks if t["state"] == "open" and t["kind"] == "member" and not self._waits(t) and not self._open_before(t, tasks)]

    @staticmethod
    def _waits(task: dict) -> bool:
        """Does it wait for a limit of a subscription?"""
        return task["state"] == "open" and (task["not_before"] or 0) > time.time()

    def _word(self, task: dict, tasks: list[dict]) -> str:
        """How far a task is, in words for the lead and the person."""
        before = self._open_before(task, tasks) if task["state"] == "open" else []
        if task["taken"] and task["state"] == "open":
            return "the person does it, in the terminal"
        if before:
            return f"waits for {', '.join(map(str, before))}"
        if self._waits(task):
            return f"waits for the limit until {clock(task['not_before'])}"
        if task["state"] == "done" and task["kind"] == "member" and json.loads(task["files"] or "[]") and not task["checked"]:
            return "done, not checked"
        return f"waits for {self._for(task)}" if task["kind"] == "person" and task["state"] == "open" else WORDS[task["state"]]

    def shown(self, task: dict, tasks: list[dict]) -> dict:
        seat = self.db.value("SELECT name FROM seats WHERE room=? ORDER BY position LIMIT 1", task["child_room"]) if task["child_room"] else None
        before = self._open_before(task, tasks) if task["state"] == "open" else []
        return {**{k: task[k] for k in ("id", "project", "room", "number", "title", "text", "done_when", "kind", "who", "state", "result", "error", "child_room", "child_run",
                                        "created", "started", "ended", "progress", "progress_at")},
                "word": self._word(task, tasks), "by": seat, "from": task["by_who"], "after": json.loads(task["after"]), "waits_for": before, "files": json.loads(task["files"] or "[]"),
                "yours": task["kind"] == "person" and task["state"] == "open" and not before and not task["taken"], "terminal": bool(task["taken"]) and task["state"] == "open", "write": bool(task["write"]), "checked": bool(task["checked"])}

    def list(self, p, project=None, room=None) -> dict:
        """The tasks of a conversation, or everything open in a project and what was settled there in the last two weeks."""
        core = self.core
        core._allow(p, "owner", "web", *config.CHATS)
        if room:
            family = core.family(room)
            core._room(p, room)
            top = self.db.one(f"SELECT room FROM tasks WHERE room IN ({','.join('?' * len(family))}) LIMIT 1", *family)
            tasks = self.of(top["room"]) if top else []
            return {"tasks": self._with_used([self.shown(t, tasks) for t in tasks]), "used": used.of_rooms(self.db, core.family(top["room"])) if top else None, "doubt": bool(top) and self._doubt(top["room"], tasks)}
        core._allow(p, "owner", "web")
        rows = self.db.all("SELECT t.*, r.name talk FROM tasks t LEFT JOIN rooms r ON r.id=t.room WHERE t.project=? AND (t.state NOT IN "
                           "('done','dropped','failed','stopped') OR t.ended>?) ORDER BY t.room IS NOT NULL, t.room, t.number, t.id", project, time.time() - 14 * 86400)
        by_room: dict = {}
        for row in rows:
            by_room.setdefault(row["room"], []).append(row)
        whole = {room: self.of(room) if room else [] for room in by_room}
        return {"crew": self.crew(project), "tasks": self._with_used([{**self.shown(t, whole[t["room"]]), "talk": t["talk"]} for t in rows])}

    def _with_used(self, tasks: list[dict]) -> list[dict]:
        found = used.of_tasks(self.db, [t["id"] for t in tasks])
        return [{**t, "used": found.get(t["id"])} for t in tasks]

    def count(self, room: str) -> dict | None:
        tasks = self.of(room)
        if not tasks:
            return None
        counted = [t for t in tasks if t["state"] != "dropped"]
        waits = [t["not_before"] for t in counted if self._waits(t)]
        said = max((t["progress_at"] or 0 for t in counted if t["state"] == "doing"), default=0)
        taken = sum(bool(t["taken"]) and t["state"] == "open" for t in tasks)
        return {**({"until": min(waits)} if waits else {}), **({"terminal": taken} if taken else {}), **({"said": said} if said else {}), **({"joins": True} if any(t["state"] == "joining" for t in counted) else {}),
                "all": len(counted), "done": sum(t["state"] == "done" for t in counted),
                "yours": sum(t["kind"] == "person" and t["state"] == "open" and not t["taken"] and not self._open_before(t, tasks) for t in tasks)}

    def words(self, room: str) -> str:
        """The list as text, for a prompt."""
        tasks, out = self.of(room), []
        for t in tasks:
            out.append(f"{t['number']}. [{self._word(t, tasks)}] {t['title']} ({self._for(t)})")
        return "\n".join(out)

    @staticmethod
    def _for(task: dict) -> str:
        return task["who"] or ("the person" if task["kind"] == "person" else "the crew")

    def _runs(self, ident: int, run: int, **values) -> None:
        """This run is the work on a task from now on. The earlier ones stay its own, for what it used."""
        self.db.update("tasks", ident, child_run=run, **values)
        self.db.update("runs", run, task=ident)

    def _changed(self, room: str | None) -> None:
        self.core._event("task", room or "", None, {"room": room, **(room and self.count(room) or {})})      # no room: a task that stays on the list of its project

    # ---- what the lead does ------------------------------------------------------------------------------------

    def plan(self, p, *, tasks=None, goes_out=None, request_id=None) -> dict:
        """The lead splits the work. The tasks begin when its turn has ended."""
        core = self.core
        core._allow(p, "lead")
        run = core._run(core._turn(p)["run"])
        room = self.db.one("SELECT * FROM rooms WHERE id=?", p.room)
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= MOST or not all(isinstance(t, dict) for t in tasks):
            raise refuse("invalid", f"`tasks` must be a list of 1 to {MOST} tasks.")
        out = [" ".join(redact(str(one)).split())[:200] for one in goes_out or [] if str(one).strip()][:MOST]
        leaves = "\n\nThis leaves the computer, as the lead says:\n" + "\n".join(f"- {one}" for one in out) if out else ""

        def action():
            for old in self.of(room["id"]):                 # the person asked for another plan
                if old["state"] == "planned":
                    self.db.run("DELETE FROM tasks WHERE id=?", old["id"])
            there = self.of(room["id"])
            if len(there) + len(tasks) > TOTAL:
                raise refuse("limit_tasks", f"One conversation may have {TOTAL} tasks.", 429, next="Make fewer and larger tasks.")
            last = max((t["number"] for t in there), default=0)
            rows = [self._checked(raw, last + i, room, run["policy"], proof=True) for i, raw in enumerate(tasks, 1)]
            own = json.loads(room["crew"] or "null") or self.crew(room["project"])
            first = own.get("plan_first") and any(r["kind"] == "member" for r in rows)
            for row in rows:
                self.db.insert("tasks", **row, project=room["project"], room=room["id"], run=run["id"], state="planned" if first else "open", told=1,
                               by_who="lead", created=time.time())
            listed = "\n".join(f"{r['number']}. {r['title']} ({self._for(r)})" + (f", after {', '.join(map(str, json.loads(r['after'])))}" if r["after"] != "[]" else "") for r in rows)
            if first:
                silent = "\n\n" + ("The lead did not say whether anything leaves this computer." if goes_out is None else "Nothing leaves this computer, as the lead says.")
                seq = core._ask(run, "openteam", f"The lead has split the work:\n\n{listed}{leaves or silent}\n\nShall the crew begin? Anything else you write changes the plan.", options=["Begin", "Stop"])
                self.db.run("UPDATE tasks SET asked=? WHERE room=? AND state='planned'", seq, room["id"])
            else:
                core._message(room["id"], run["id"], "openteam", "notice", f"The work is split into {len(rows)} {'task' if len(rows) == 1 else 'tasks'}:\n{listed}{leaves}")
                if core._chat(room):
                    core._deliver(room["id"], run["id"], "plan", f"The work is split:\n{listed}{leaves}" + self._yours_in_chat(rows))
            self._changed(room["id"])
            return {"planned": [{"number": r["number"], "title": r["title"], "for": self._for(r)} for r in rows],
                    "next": "End your turn now with one short sentence, without submit_result. The tasks begin then, and you are woken when they are settled or one failed."}
        return core._once(p, request_id, action)

    def _yours_in_chat(self, rows: list[dict]) -> str:
        mine = [r for r in rows if r["kind"] == "person" and r["after"] == "[]"]
        return f"\n\nFor a person: {', '.join(str(r['number']) for r in mine)}. When it is done, write `done {mine[0]['number']}: what came out`." if mine else ""

    def _checked(self, raw: dict, number: int, room: dict, policy: dict, proof: bool = False) -> dict:
        """One task as it is kept. With `proof` a member's task must say how anybody can see that it is finished."""
        fields = ("title", "text", "done_when", "for", "after", "write")
        extra = set(raw) - set(fields)
        if extra:
            raise refuse("invalid", f"Unknown field of a task: {', '.join(sorted(extra))}.", allowed=fields)
        title = redact(_text(raw.get("title"), "title")).split("\n")[0][:120]
        after = raw.get("after") or []
        if not isinstance(after, list) or not all(isinstance(n, int) and 0 < n < number for n in after):
            raise refuse("invalid", f"`after` of task {number} may name only tasks that stand before it.", next=f"The first task of this call has the number {number}." if not after else None)
        kind, who, seat = self._for_whom(raw.get("for"), room)
        done_when = redact(str(raw.get("done_when") or "").strip())
        if (proof and kind == "member" or done_when) and not DONE_WHEN[0] <= len(done_when) <= DONE_WHEN[1]:
            raise refuse("invalid", f"Task {number} has no `done_when`." if not done_when else f"`done_when` of task {number} needs {DONE_WHEN[0]} to {DONE_WHEN[1]} characters.",
                         next="Say how anybody can see that it is finished: a command and what it must print, or what to open and what must be there.")
        write = raw.get("write")
        reads = bool(seat and seat.get("reads"))            # a member of a saved team that only checks
        if raw.get("write") and reads:
            raise refuse("read_only_member", f"{who} only checks in this team.", 403, next="Give it `write: false`, or give the task to another member.")
        write = bool(kind == "member" and room["project"] and policy["write"] and write is not False and not reads)
        if raw.get("write") and kind == "member" and not write:
            raise refuse("read_only", "In this conversation nobody may change files.", 403, next="Give tasks that look and report, or tell the person that changes must be allowed first.")
        if write:
            held = self.core._held_back(policy["door"], policy, seat)
            if held:
                raise refuse("read_only_member", f"{who} cannot change files here: {held}", 403, next="Give it `write: false`, or give the task to another member.")
        return {"number": number, "title": title, "text": redact(str(raw.get("text") or "").strip())[:20_000] or None, "done_when": done_when or None, "kind": kind, "who": who,
                "seat": json.dumps(seat) if seat else None, "after": json.dumps(sorted(set(after))), "write": int(write)}

    def _for_whom(self, name, room: dict) -> tuple[str, str | None, dict | None]:
        name = str(name or "").strip()
        hands, people = self.hands(room), {x["name"].lower(): x["name"] for x in self.crew(room["project"])["people"]}
        if name.lower() in PERSON:
            return "person", None, None
        if name.lower() in people:
            return "person", people[name.lower()], None
        seat = hands.get(name.lower())
        if not seat:
            raise refuse("not_found", f"{name or 'Nobody'} cannot be given a task here.", 404, allowed=[*(s["name"] for s in hands.values()), "person", *people.values()])
        return "member", seat["name"], seat

    def change(self, p, *, number=None, do=None, text=None, result=None, request_id=None, **more) -> dict:
        """The lead settles what is stuck: again (also for somebody else, or with more words), leave it out, or done."""
        self.core._allow(p, "lead")
        task = next((t for t in self.of(p.room) if t["number"] == number), None)
        if not task:
            raise refuse("not_found", f"There is no task {number!r}.", 404, allowed=[t["number"] for t in self.of(p.room)])
        if do == "done" and task["kind"] != "person":
            raise refuse("invalid", "A member's task is done when the member has done it.", next="Use again or leave_out.")
        return self.core._once(p, request_id, lambda: self._do(p, task, {"again": "again", "leave_out": "drop", "done": "done"}.get(do, do), text=text, result=result, who=more.get("for")))

    def asked(self, run: dict, seq: int) -> bool:
        return bool(self.db.one("SELECT 1 FROM tasks WHERE room=? AND state='planned' AND asked=?", run["room"], seq))

    def answered(self, run: dict, text: str, seq: int) -> None:
        """Only "Begin" begins. Other words go to the lead, which plans again."""
        word = text.strip().rstrip(".!").strip().lower()
        if word == "begin":
            self.db.run("UPDATE tasks SET state='open', started=? WHERE room=? AND state='planned'", time.time(), run["room"])
        else:
            self.db.run("DELETE FROM tasks WHERE room=? AND state='planned'", run["room"])
            if word != "stop":
                self.core._queue(run, "lead", "inbox", [seq])
        self._changed(run["room"])

    # ---- what the person does ----------------------------------------------------------------------------------

    def add(self, p, *, project=None, room=None, title=None, text=None, after=None, write=None, request_id=None, **more) -> dict:
        """One task: into the list of a project, or into the work of a conversation."""
        core = self.core
        core._allow(p, "owner", "web")
        name = more.get("for")
        if room:
            top = next((self.db.one("SELECT * FROM rooms WHERE id=?", r) for r in core.family(room) if self.db.value("SELECT lead FROM rooms WHERE id=?", r)), None)
            if not top:
                raise refuse("no_lead", "This conversation goes straight to a member, so it has no task list.", next="Write to the crew, or put the task on the project's list.")
            room = top
            number = max((t["number"] for t in self.of(room["id"])), default=0) + 1
            active = core._active(room["id"])
            policy = active["policy"] if active else self._policy(p, room)
            project = room["project"]
        else:
            if project not in config.load()["projects"]:
                raise refuse("unknown_project", f"No project {project!r}.", 404)
            number, policy = 1, {"door": p.scope, "write": False}

        def action():
            if room:
                if active:
                    core._restrict(active, p.scope, bool(p.device))
                row = self._checked({k: v for k, v in {"title": title, "text": text, "for": name, "after": after, "write": write}.items() if v is not None}, number, room,
                                    active["policy"] if active else policy)
            else:
                crew = {"id": None, "crew": None, "project": project}
                kind, who, _ = ("crew", None, None) if not name or str(name).lower() in ("crew", "lead") else self._for_whom(name, crew)
                row = {"number": number, "title": redact(_text(title, "title")).split("\n")[0][:120], "text": redact(str(text or "").strip())[:20_000] or None, "kind": kind,
                       "who": who, "seat": None, "after": "[]", "write": 0}
            ident = self.db.insert("tasks", **row, project=project, room=room and room["id"], run=active["id"] if room and active else None, state="open", told=1,
                                   by_who="human", created=time.time())
            if room and not active and row["kind"] == "member":
                self._go_on(room, p, f"The person added task {number}: {row['title']}.")
            self._changed(room and room["id"])
            return self.shown(self.db.one("SELECT * FROM tasks WHERE id=?", ident), self.of(room["id"]) if room else [])
        return core._once(p, request_id, action)

    def act(self, p, ident: int, do: str, **more) -> dict:
        """The person's buttons: start, done, open, again, drop, stop, change, give_back."""
        core = self.core
        core._allow(p, "owner", "web")
        task = self.db.one("SELECT * FROM tasks WHERE id=?", ident)
        if not task:
            raise refuse("not_found", "There is no such task.", 404)
        if do == "stop":
            if task["state"] != "doing" or not task["child_room"]:
                raise refuse("not_active", "Nobody is at work on this now.", 409)
            core.cancel(p, task["child_room"])
            return {"stopped": ident}
        if do == "start":
            if task["room"] or task["kind"] == "person" or task["state"] == "doing":
                raise refuse("invalid", "This task begins by itself." if task["room"] else "This one is for a person." if task["kind"] == "person" else "It is at work already.")
            said = task["title"] + (f"\n\n{task['text']}" if task["text"] else "")
            made = core.say_in_thread(p, origin_ref=f"web:task-{ident}-{task['tries']}", text=said, to=[task["who"]] if task["who"] else None, project=task["project"],
                                      request_id=f"task-{ident}-{task['tries']}")
            with self.db.tx():
                self._runs(ident, made["run"], state="doing", child_room=made["room"], started=time.time(), ended=None, error=None, tries=task["tries"] + 1)
            return made
        with self.db.tx():
            return self._do(p, self.db.one("SELECT * FROM tasks WHERE id=?", ident), do, **more)

    def _do(self, p, task: dict, do: str, text=None, result=None, who=None, title=None) -> dict:
        now, room = time.time(), self.db.one("SELECT * FROM rooms WHERE id=?", task["room"]) if task["room"] else None
        if task["state"] in ("doing", "joining") and do != "change":
            raise refuse("busy", f"Task {task['number']} is at work.", 409, next="Stop it first.")
        if task["taken"] and do != "give_back" and (p.scope == "lead" or do not in ("done", "drop")):
            raise refuse("busy", f"The person does task {task['number']} in the terminal.", 409, next="Wait until it is finished or given back.")
        if do == "give_back" and p.scope != "lead":
            return self.core.terminal.give_back(p, task)
        active = self.core._active(room["id"]) if room and p.scope != "lead" and do != "drop" else None
        if active:                                   # what this person writes reaches the crew
            self.core._restrict(active, p.scope, bool(p.device))
        if do == "done":
            if task["kind"] == "member":
                raise refuse("invalid", "A member's task is done when the member has done it.")
            values = {"state": "done", "result": redact(str(result or text or "").strip())[:20_000] or None, "ended": now, "error": None, "told": 0 if room else 1}
        elif do == "drop":
            values = {"state": "dropped", "ended": now, "told": 0 if room and p.scope != "lead" else 1}
        elif do in ("again", "open", "change"):
            values = {}
            if who:
                kind, name, seat = self._for_whom(who, room or {"crew": None, "project": task["project"]})
                values = {"kind": kind, "who": name, "seat": json.dumps(seat) if seat and room else None, "not_before": None}
                if name != task["who"] and do == "again" and task["child_room"]:
                    values["child_room"] = values["child_run"] = None
            if do == "change":
                if task["state"] not in ("open", "planned"):
                    raise refuse("busy", "It has begun already.", 409)
                values |= {k: v for k, v in {"title": title and redact(str(title)).split("\n")[0][:120], "text": redact(str(text)) if text is not None else None}.items() if v}
            else:
                if p.scope == "lead" and task["tries"] >= TRIES:
                    raise refuse("limit_tries", f"Task {task['number']} was done again {TRIES} times and did not come through.", 429,
                                 next="Cut it differently with `plan_tasks` and leave this one out, or tell the person what stands in the way.")
                vain = p.scope == "lead" and task["child_room"] and self.core.lasting.in_vain(task["child_room"])
                if vain:
                    raise refuse("limit_tries", f"Task {task['number']} does not get further: {vain}.", 429,
                                 next="Cut it differently with `plan_tasks` and leave this one out, or tell the person what stands in the way.")
                tries = task["tries"] + 1 if p.scope == "lead" or not room else 0       # a person looked at it, so the count begins anew
                values |= {"state": "open", "ended": None, "error": None, "result": None, "told": 1, "tries": tries, "repairs": 0, "not_before": None, "checked": None, "started": now, "reminded": None, "progress": None,
                           "waits": task["waits"] if p.scope == "lead" else 0}
                if text:
                    values["text"] = "\n\n".join(filter(None, [task["text"], redact(str(text))]))[:20_000]
        else:
            raise refuse("invalid", f"{do!r} is not possible.", allowed=("start", "done", "open", "again", "drop", "stop", "change", "give_back"))
        if values:
            self.db.update("tasks", task["id"], **values, taken=None, taken_from=None)
        self.later.pop(task["id"], None)
        self.asks.pop(task["id"], None)
        if room and p.scope != "lead" and do in ("done", "again", "open", "drop") and not self.core._active(room["id"]) and self._worth(room["id"], do):
            self._go_on(room, p, {"done": f"Task {task['number']} is done", "drop": f"Task {task['number']} is left out"}.get(do, f"Task {task['number']} is to be done again") + f": {task['title']}.")
        self._changed(task["room"])
        return self.shown(self.db.one("SELECT * FROM tasks WHERE id=?", task["id"]), self.of(task["room"]) if room else [])

    def _worth(self, room: str, do: str) -> bool:
        """Is there a reason to wake the crew? Not when the person only tidies a list in which nothing else is open."""
        return do != "drop" or bool(self._ready(self.of(room)))

    def in_chat(self, p, ref: str, number: int, result: str) -> dict:
        """`done 3: …` in a chat thread."""
        core = self.core
        core._allow(p, *config.CHATS)
        lead, _ = core._thread(p.scope, ref)
        task = next((t for t in self.of(lead["id"]) if t["number"] == number), None) if lead else None
        if not task:
            raise refuse("not_found", f"This conversation has no task {number}.", 404)
        if task["kind"] != "person":
            raise refuse("invalid", f"Task {number} is {self._for(task)}'s.")
        with self.db.tx():
            return self._do(p, task, "done", result=result)

    def _policy(self, p, room: dict) -> dict:
        core, project = self.core, self.core._project(room)
        return core._policy(p.scope, project, room["access"] or core._usual_access(p.scope, project), bool(p.device))

    def _go_on(self, room: dict, p, why: str) -> None:
        """The conversation had ended. A new run of the lead waits for the tasks, as the first one did."""
        self.core._begin(room["id"], "openteam", f"Go on with the shared work. {why}", ["lead"], "parallel", self._policy(p, room), {}, waits=True)

    # ---- the work: called by the core ------------------------------------------------------------------------------

    def holds(self, run: dict) -> bool:
        """The run of a lead does not end while its tasks are under way, or while it has not heard how they ended."""
        tasks = self.of(run["room"])
        return bool(tasks) and (any(t["state"] in ("doing", "joining", "planned") or self._waits(t) or (not t["told"] and t["state"] in SETTLED) for t in tasks) or bool(self._ready(tasks)))

    def ended(self, run: dict, state: str) -> bool:
        """A run ended. Was it the work on a task? Then the lead is not woken by it: `tick` says when."""
        task = self.db.one("SELECT * FROM tasks WHERE child_run=?", run["id"])
        if not task:
            if state == "cancelled":            # the person stopped the lead, and with it what had not begun
                cwd = self.db.value("SELECT cwd FROM rooms WHERE id=?", run["room"])
                if cwd in self.core.checks.stops and self.db.one("SELECT 1 FROM tasks WHERE room=? AND state='joining'", run["room"]):
                    self.core.checks.stops[cwd].set()
                self.db.run("UPDATE tasks SET state='stopped', ended=?, told=1 WHERE room=? AND kind='member' AND state IN ('open','planned','joining')", time.time(), run["room"])
                self._changed(run["room"])
            last = self._of_child(run["room"])
            if last and last["room"] and state == "done" and last["state"] in ("done", "failed", "stopped"):   # the person went on with the member: that work counts too
                self._runs(last["id"], run["id"])
                task = self.db.one("SELECT * FROM tasks WHERE id=?", last["id"])
            else:
                self._lead_ended(run, state)
                return False
        seat = self.core.accounts.stopped_by_limit(run["id"]) if task["room"] and task["waits"] < WAITS else None
        if seat:
            self._pause(task, seat, waits=task["waits"] + 1)
            return True
        room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        answers = [m for _, m in self.core._final(run).values() if m]
        result = "\n\n".join(m["text"] for m in answers)
        apart = bool(task["room"]) and projects.is_copy(room["cwd"]) and room["cwd"] != self.db.value("SELECT cwd FROM rooms WHERE id=?", task["room"])
        now = {"done": "joining" if apart else "done", "cancelled": "stopped"}.get(state, "failed")
        self.db.update("tasks", task["id"], state=now, result=result[:RESULT_CHARS] or None, ended=time.time(), told=0 if task["room"] else 1,
                       error=None if state == "done" else self.db.value("SELECT error FROM runs WHERE id=?", run["id"]))
        self._changed(task["room"])
        return bool(task["room"])

    def _pause(self, task: dict, seat: dict, **more) -> None:
        """A limit is used up: the task waits until it has room again. That is no failure, so the lead is not woken."""
        core, known = self.core, self.core.accounts.full_until(seat["harness"], seat["account"])
        at, run = known or time.time() + AGAIN_S, core._active(task["room"])
        told = any(t["id"] != task["id"] and t["seat"] and self._waits(t) and self._login(json.loads(t["seat"])) == self._login(seat) for t in self.of(task["room"]))
        self.db.update("tasks", task["id"], state="open", not_before=at, told=1, ended=None, error=None, **more)
        if run:
            until = run["until"] and run["until"] + (0 if told else at - time.time())      # a pause does not count
            self.db.update("runs", run["id"], until=until, deadline=max(run["deadline"], until or 0, at + config.load()["limits"]["minutes"] * 60))
            if not told:
                self._say_paused(run, seat, known, at)
        self._changed(task["room"])

    def _say_paused(self, run: dict, seat: dict, known: float | None, at: float) -> None:
        name = self.core.accounts.called(seat["harness"], seat["account"])
        text = f"Paused: the limit of {name} is used up until {clock(at)}. The work goes on by itself then." if known else \
            f"Paused: the limit of {name} is used up, and it does not say until when. The work is tried again at {clock(at)}."
        self.core._message(run["room"], run["id"], "openteam", "notice", text)
        self.core._deliver(run["room"], run["id"], "notice", text)

    def _lead_ended(self, run: dict, state: str) -> None:
        """The run of a lead is over. If a limit ended it in the middle of the shared work, it goes on when there is room again.
        Else the person gets what the list says, beside what the lead says."""
        core, tasks = self.core, self.of(run["room"])
        settled = any((t["ended"] or 0) >= run["started"] for t in tasks)
        seat = core.accounts.stopped_by_limit(run["id"])
        if seat and (settled or any(t["kind"] == "member" and t["state"] not in SETTLED for t in tasks)) and self._goes_on(run, seat):
            return
        if settled and state != "cancelled":
            facts = self._facts(run["room"], tasks)
            core._message(run["room"], run["id"], "openteam", "notice", facts, ["human"])
            core._deliver(run["room"], run["id"], "notice", facts)

    def _facts(self, room: str, tasks: list[dict]) -> str:
        """How the shared work ended, from the list alone: what a lead's reply may leave out."""
        out = [f"{sum(t['state'] == 'done' for t in tasks)} of {len(tasks)} tasks done."]
        for title, some in (("Failed", lambda t: t["state"] == "failed"), ("Stopped", lambda t: t["state"] == "stopped"), ("Left out", lambda t: t["state"] == "dropped"),
                            ("Waits for a person", lambda t: t["kind"] == "person" and t["state"] == "open"), ("Not begun", lambda t: t["kind"] == "member" and t["state"] == "open")):
            if named := [f"{t['number']} ({t['title']})" for t in tasks if some(t)]:
                out.append(f"{title}: {', '.join(named)}.")
        made = [t for t in tasks if t["kind"] == "member" and t["write"] and t["state"] == "done"]
        if any(json.loads(t["files"] or "[]") for t in made):
            project = self.core._project(self.db.one("SELECT * FROM rooms WHERE id=?", room))
            out.append(self._checks_say(room) or ("The checks of the project did not run on the joined work." if project and config.project(project)["checks"] else
                                                  "This project has no checks, so nothing was run on the joined work."))
        alone = [t["number"] for t in made if not any(t["number"] in json.loads(u["after"]) and u["state"] == "done" and u["who"] != t["who"] for u in tasks)]
        if alone:
            out.append(f"Not looked at by anyone but its author: {', '.join(map(str, alone))}.")
        return " ".join(out)

    def _doubt(self, room: str, tasks: list[dict]) -> bool:
        """Should the person look twice before they bring the result in?"""
        kept = json.loads(self.db.value("SELECT checked FROM rooms WHERE id=?", room) or "null")
        return any(t["state"] == "failed" for t in tasks) or any(c["state"] == "failed" for c in (kept or {}).get("checks", []))

    def _goes_on(self, run: dict, seat: dict) -> bool:
        """Set the lead's next look for the time at which the limit ends. Not more than WAITS times without the person."""
        core = self.core
        waited = self.db.value("SELECT count(*) FROM checks WHERE room=? AND note=? AND created>coalesce((SELECT max(at) FROM messages WHERE room=? AND sender='human'),0)",
                               run["room"], ROOM_AGAIN, run["room"])
        if waited >= WAITS:
            return False
        known = core.accounts.full_until(seat["harness"], seat["account"])
        at, policy = known or time.time() + AGAIN_S, run["policy"]
        self.db.insert("checks", room=run["room"], seat="lead", note=ROOM_AGAIN, at=at, door=policy["door"], write=int(policy["write"]), ask=int(bool(policy.get("ask"))),
                       state="open", created=time.time())
        self._say_paused(run, seat, known, at)
        return True

    def forget(self, room: str) -> None:
        self.db.run("DELETE FROM tasks WHERE room=?", room)
        self.db.run("UPDATE tasks SET child_room=NULL, child_run=NULL WHERE child_room=?", room)

    # ---- the work: a thread of its own ------------------------------------------------------------------------------

    def tick(self) -> None:
        """Start what can start, join what is finished, and wake the lead. Git may take a while, so none of it is in a transaction."""
        with self.lock:
            for row in self.db.all("SELECT room FROM tasks WHERE room IS NOT NULL GROUP BY room HAVING sum(state IN ('open','joining') OR told=0) "
                                   "ORDER BY sum(state='doing'), room"):
                if self.later.get(row["room"], 0) > time.time():
                    continue
                try:
                    self._look(row["room"])
                except Exception:
                    log.exception("the tasks of %s could not go on; they are tried again", row["room"])
                    self.later[row["room"]] = time.time() + 10

    def _look(self, room_id: str) -> None:
        core, room = self.core, self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        if not room:
            return
        for task in self.of(room_id):
            if task["state"] == "joining":
                self._join(room, task)
        self._remind(room)
        run = core._active(room_id)
        if not run:
            return
        busy = bool(self.db.one("SELECT 1 FROM turns WHERE run=? AND state IN ('queued','running')", run["id"]))
        tasks = self.of(room_id)
        ready = [t for t in self._ready(tasks) if self.later.get(t["id"], 0) < time.time()]
        if ready and any(t["write"] for t in ready) and not projects.is_copy(room["cwd"]):
            if busy:
                return                       # the lead moves to the copy, so its turn must have ended
            room = self._apart(room, run)
        if ready:
            core.lasting.shares(run)
        for task in ready:
            self._begin(room, run, task)
        tasks = self.of(room_id)
        news = [t for t in tasks if not t["told"] and t["state"] in SETTLED]
        moving = any(t["state"] in ("doing", "joining") or self._waits(t) for t in tasks) or bool(self._ready(tasks))
        if news and not busy and (not moving or any(t["state"] in ("failed", "stopped") for t in news)):
            self._wake(run, news)

    def _remind(self, room: dict) -> None:
        """What waits for a person says so once more, a day after it could begin."""
        core, tasks = self.core, self.of(room["id"])
        for t in tasks:
            if t["kind"] != "person" or t["state"] != "open" or t["taken"] or t["reminded"] or self._open_before(t, tasks):
                continue
            since = max(t["started"] or t["created"], *(u["ended"] or 0 for u in tasks if u["number"] in json.loads(t["after"])), 0)
            if time.time() - since < REMIND_S:
                continue
            run, chat = core._latest(room["id"]), core._chat(room)
            text = f"Task {t['number']} still waits for {t['who'] or 'you'}: {t['title']}. Write "
            text += (f"`done {t['number']}: what came out`" if chat else "here what came out") + ", or tell the lead to go on without it."
            with self.db.tx():
                self.db.update("tasks", t["id"], reminded=time.time())
                core._message(room["id"], run and run["id"], "openteam", "notice", text, ["human"])
                if chat:
                    core._deliver(room["id"], run and run["id"], "notice", text)
                else:
                    core._event("room", room["id"], None, {"room": room["id"], "state": "task", "waits": True})      # a phone hears of it

    def _apart(self, room: dict, run: dict) -> dict:
        """The conversation moves to a separate copy of the project, in which the work of all comes together."""
        core, state = self.core, projects.branches(room["cwd"])
        if not state["git"] or projects.git(room["cwd"], "rev-parse", "--verify", "-q", "HEAD").returncode:
            return room                      # no repository: the members change the folder itself, one after the other
        folder, branch, base = projects.make_copy(room["cwd"], None, room["name"])
        left = f" {state['changed']} changed {'file' if state['changed'] == 1 else 'files'} in the project's folder {'is' if state['changed'] == 1 else 'are'} not committed and not part of it." if state["changed"] else ""
        with self.db.tx():
            self.db.update("rooms", room["id"], cwd=folder, branch=branch, base=base)
            self.db.update("runs", run["id"], tree_before=json.dumps(tree(folder)))
            core._message(room["id"], run["id"], "openteam", "notice", f"The crew works in a separate copy, on the branch {branch}. The project's own folder stays as it is until you bring the result in.{left}")
        return self.db.one("SELECT * FROM rooms WHERE id=?", room["id"])

    def _place(self, room: dict, task: dict, apart: bool) -> tuple[dict | None, dict] | None:
        """The room in which a member goes on, if it has one that is free, and where it works. None: not now."""
        last = [t for t in self.of(room["id"]) if t["child_room"] and t["who"] == task["who"]]
        for own in dict.fromkeys(t["child_room"] for t in reversed(last)):
            there = self.db.one("SELECT * FROM rooms WHERE id=?", own)
            latest = self._of_child(own)
            if not there or self.core._active(own) or not Path(there["cwd"]).is_dir() or (latest["id"] != task["id"] and latest["state"] != "done"):
                continue                     # half-done work of another task must not come along
            if apart and there["cwd"] == room["cwd"]:
                continue
            return there, {k: there[k] for k in ("cwd", "branch", "base")}
        if not apart:
            return None, {k: room[k] for k in ("cwd", "branch", "base")}
        folder, branch, base = projects.make_copy(room["cwd"], None, task["title"], name=f"{REVIEW}task" if strange(room) else None)   # a stranger's code stays one
        return None, {"cwd": folder, "branch": branch, "base": base}

    def _begin(self, room: dict, run: dict, task: dict) -> None:
        core, policy = self.core, run["policy"]
        write = bool(task["write"] and policy["write"])
        apart = write and projects.is_copy(room["cwd"])
        seat = json.loads(task["seat"])
        if self.db.one("SELECT 1 FROM tasks WHERE room=? AND who=? AND state='doing'", room["id"], task["who"]) and core._member(task["who"]):
            return                           # a named member does one thing at a time; a coding agent may be there several times
        if core.peers.answering(t["child_room"] for t in self.of(room["id"]) if t["who"] == task["who"]):
            return                           # its session answers a question of another member just now
        login = self._login(seat)
        busy = self.db.all("SELECT seat FROM tasks WHERE state='doing' AND room IS NOT NULL AND seat IS NOT NULL")
        if sum(self._login(json.loads(t["seat"])) == login for t in busy) >= config.load()["limits"]["tasks_at_once"]:
            return                           # the limit that counts is that of the subscription, whichever conversations use it
        if core.accounts.full_until(seat["harness"], seat.get("account"), whole=True):
            with self.db.tx():
                if self.db.value("SELECT state FROM tasks WHERE id=?", task["id"]) == "open":
                    self._pause(task, {"harness": seat["harness"], "account": seat.get("account")})
            return                           # nothing is started into a limit that is known to be full
        if apart:
            if core.writing(room["cwd"]):
                return
            commit(room["cwd"], "Work of the lead")
        try:
            own, where = self._place(room, task, apart)
            if own and apart:
                update(where["cwd"], room["branch"])
            roster = None if own else core._roster(OWNER, [{**{k: seat.get(k) for k in ("harness", "model", "effort", "role", "account", "skills", "tools", "sub")},
                                                            "name": self._called(room, seat["name"]), "write": write, "web": bool(seat.get("web"))}], config.load()["limits"])
            rules = {"door": policy["door"], "write": write, **({"ask": True} if write and policy.get("ask") else {})}
            before = tree(where["cwd"]) if room["project"] else {}
            with self.db.tx():
                if self.db.value("SELECT state FROM tasks WHERE id=? AND taken IS NULL", task["id"]) != "open" or core._run(run["id"])["state"] not in ("queued", "running", "needs_input"):
                    return
                if own:
                    child = own["id"]
                    self.db.run("UPDATE seats SET write=? WHERE room=?", int(write), child)
                    self.db.update("rooms", child, name=f"{task['number']}. {task['title']}"[:80])
                else:
                    child = core._new_room(f"{task['number']}. {task['title']}", where["cwd"], room["project"], room["origin"], None, rules, roster, parent_room=room["id"],
                                           access=room["access"], branch=where["branch"], base=where["base"], web=room["web"])
                names = [s["name"] for s in core._seats(child)]
                begun = core._begin(child, "lead", self._told(room, task), names, "parallel", rules, before, parent_run=run["id"])
                self._runs(task["id"], begun, state="doing", child_room=child, started=time.time(), ended=None, not_before=None)
                self._changed(room["id"])
        except Refused as error:
            if error.code == "limit_hour":
                self.later[task["id"]] = time.time() + 20
                return
            with self.db.tx():
                self.db.update("tasks", task["id"], state="failed", error=error.message, ended=time.time(), told=0)
                self._changed(room["id"])

    def _login(self, seat: dict) -> tuple[str, str | None]:
        return seat["harness"], self.core.accounts.resolve(seat["harness"], seat.get("account"))

    def _called(self, room: dict, name: str) -> str:
        taken = {r["name"].lower() for r in self.db.all("SELECT s.name FROM seats s JOIN rooms r ON r.id=s.room WHERE r.parent_room=?", room["id"])}
        called, number = name, 1
        while called.lower() in taken:
            number += 1
            called = f"{name}-{number}"
        return called

    def _told(self, room: dict, task: dict) -> str:
        """What a member is asked: its task, what it builds on, and what the others do."""
        tasks = self.of(room["id"])
        goal = self.db.value("SELECT ask FROM runs WHERE room=? ORDER BY id LIMIT 1", room["id"]) or ""
        before = [t for t in tasks if t["number"] in json.loads(task["after"]) and t["state"] == "done" and t["result"]]
        parts = [f"Your task is number {task['number']}: {task['title']}", task["text"]]
        if task["waits"] and task["child_run"]:
            parts.append("You were at work on this when the limit of your subscription was used up. Look first at what is there already, and go on from it.")
        if task["done_when"]:
            parts.append(f"## Done when\n{task['done_when']}\n\nHand in the proof: the command you ran and its last lines, or the file and lines to look at. If you cannot "
                         "reach this, say exactly what is missing and stop. Do not replace it with something easier.")
        if before:
            parts.append("## What you build on\n" + "\n\n".join(self._handed_on(t) for t in before))
        parts.append(f"## The whole job, for orientation\n{goal[:3_000]}")
        parts.append(f"## The tasks of the crew\n{self.words(room['id'])}\n\nDo only yours. The others work at the same time" +
                     (", each in a separate copy. Finished work is joined with yours afterwards, so stay with the files that your task needs, and leave the committing to OpenTeam." if task["write"] else ".") +
                     " If something in your task depends on what another one does or did, agree on it with `message_teammate`. If your task has several steps, say after each with `progress` how far you are; it disturbs nobody. Hand in what you did, how you checked it, and what is still open or should become a task of its own.")
        return "\n\n".join(filter(None, parts))

    def _handed_on(self, task: dict) -> str:
        """What a finished task gives to one that builds on it."""
        result, files = task["result"], json.loads(task["files"] or "[]")
        cut = f"\n[cut after {BUILT_ON_CHARS} of {len(result)} characters; ask the lead if you need the rest]" if len(result) > BUILT_ON_CHARS else ""
        return (f"Task {task['number']}, {task['title']} ({self._for(task)}):\n{result[:BUILT_ON_CHARS]}{cut}" +
                (f"\nChanged, and joined into the files you have: {', '.join(files[:60])}{' and more' if len(files) > 60 else ''}." if files else ""))

    def _join(self, room: dict, task: dict) -> None:
        """Bring the finished work of a member into the copy of the conversation. Doing it twice changes nothing."""
        core = self.core
        child = self.db.one("SELECT * FROM rooms WHERE id=?", task["child_room"])
        there, own = Path(room["cwd"]).is_dir(), bool(child) and Path(child["cwd"]).is_dir()
        if not there or not own:
            return self._settle(task, "failed", "The separate copy was removed before its work was joined.")
        if core.writing(room["cwd"]) or core.writing(child["cwd"]) or core.peers.answering([child["id"]]):
            return None
        core.holding[-task["id"]] = room["cwd"]          # nobody begins to change it meanwhile
        checks, run = core.checks.by_itself(room), core._active(room["id"])
        if not checks:
            return self._joining(room, child, task)
        if run:                                          # the time of the checks is not the time of the lead
            self.db.update("runs", run["id"], deadline=core.lasting.deadline(run) + (2 * len(checks) + 1) * core.checks.limit)
        threading.Thread(target=self._joining, args=(room, child, task), name="join", daemon=True).start()     # other conversations do not wait for them
        return None

    def _joining(self, room: dict, child: dict, task: dict) -> None:
        core, edit = self.core, None
        try:
            edit = core.states.begin(room, task=task["id"], seat=task["who"])
            self._merge(room, child, task)
        except Exception as error:
            if isinstance(error, Refused) and error.code == "limit_time":      # it would be sent back, and there is no time for that
                return self._settle(task, "failed", f"{error.message} Its work is not joined yet.")
            if not isinstance(error, Refused):
                log.exception("task %s could not be joined; it is tried again", task["id"])
            self.later[room["id"]] = time.time() + 10
        finally:
            core.states.end(edit)
            core.holding.pop(-task["id"], None)
            with self.db.changed:
                self.db.commits += 1
                self.db.changed.notify_all()

    def _merge(self, room: dict, child: dict, task: dict) -> None:
        core, cwd = self.core, room["cwd"]
        if task["id"] in self.asks:
            return self._repair(task, child, self.asks[task["id"]])
        if task["onto"] and head(cwd, "HEAD^1") == task["onto"]:
            undo(cwd, task["onto"])                      # OpenTeam ended while this was being joined
        names = marked(child["cwd"])
        if not names:
            commit(cwd, "Work of the lead")
            saved = commit(child["cwd"], f"{task['title']} ({task['who']})")
            if saved:
                return self._settle(task, "failed", f"git could not save the work: {saved}")
            before = head(cwd)
            brings = projects.git(cwd, "merge-base", "--is-ancestor", child["branch"], "HEAD").returncode
            known = self._checked_before(room, before) if brings and core.checks.by_itself(room) else []
            if not self._joins(task):
                return None
            self.db.update("tasks", task["id"], onto=before)
            done = projects.git(cwd, "merge", "--no-ff", "-m", f"Task {task['number']}: {task['title']} ({task['who']})", child["branch"], timeout=120)
            if not done.returncode:
                changed = projects.git(cwd, "diff", "--name-only", "-z", before, "HEAD").stdout.split("\0")
                found = core.checks.run_here(room) if known else []
                if not self._joins(task):
                    return None if core.closing else undo(cwd, before)
                was = {c["command"]: c["state"] for c in known}
                red = [c for c in found if c["state"] == "failed" and was.get(c["command"]) == "passed"]
                if not red:
                    if found:
                        self._keep(room, found, head(cwd))
                    elif brings:                         # what was found earlier says nothing about these files
                        self.db.update("rooms", room["id"], checked=None)
                    told = [c["state"] for c in found if was.get(c["command"]) != "failed"]        # what failed before says nothing about this work
                    return self._settle(task, "done", None, [n for n in changed if n], checked=1 if told and set(told) == {"passed"} else None)
                undo(cwd, before)
                called = ", ".join(c["name"] for c in red)
                if task["repairs"] >= REPAIRS:
                    return self._settle(task, "failed", f"Joined with the others, {'this check fails' if len(red) == 1 else 'these checks fail'}: {called}.")
                update(child["cwd"], room["branch"])
                self.asks[task["id"]] = self._red(task, red, called)
                return self._repair(task, child, self.asks[task["id"]])
            names = projects.git(cwd, "diff", "--name-only", "--diff-filter=U", "-z").stdout.strip("\0").split("\0")
            projects.git(cwd, "merge", "--abort")
            if names == [""]:
                return self._settle(task, "failed", f"git could not join the work: {(done.stderr or done.stdout).strip()[-300:]}")
            projects.git(child["cwd"], "merge", "--no-ff", "-m", "Bring in the work of the others", room["branch"], timeout=120)
        if task["repairs"] >= REPAIRS:
            return self._settle(task, "failed", f"It changes the same lines as the work of others, and that was not settled: {', '.join(names[:6])}.")
        return self._repair(task, child, (
            f"Your work on task {task['number']} is done, but others changed the same lines meanwhile. Their work is now in your copy, and git marked where the two meet "
            f"(<<<<<<<, =======, >>>>>>>) in: {', '.join(names[:20])}. Settle each place so that both intentions hold, remove the marks, and check the result. "
            "Do not undo what the others did. Then hand in what you settled and how."))

    def _joins(self, task: dict) -> bool:
        """Is the task still to be joined? The person may have stopped it, or OpenTeam ends."""
        return not self.core.closing and self.db.value("SELECT state FROM tasks WHERE id=?", task["id"]) == "joining"

    def _checked_before(self, room: dict, at: str) -> list[dict]:
        """How the checks stand without the work that is to be joined now. What failed then is nobody's fault here."""
        kept = json.loads(self.db.value("SELECT checked FROM rooms WHERE id=?", room["id"]) or "null")
        had = {c["command"]: c for c in kept["checks"] if c["state"] != "stopped"} if kept and kept["at"] == at else {}
        checks = self.core.checks.by_itself(room)
        new = self.core.checks.run_here(room, [c["name"] for c in checks if c["command"] not in had])
        if not new:
            return [had[c["command"]] for c in checks if c["command"] in had]
        found = [*(had[c["command"]] for c in checks if c["command"] in had), *new]
        self._keep(room, found, at)
        bad = [c["name"] for c in found if c["state"] == "failed"]
        if bad and not kept:
            with self.db.tx():
                self.core._message(room["id"], (self.core._latest(room["id"]) or {}).get("id"), "openteam", "notice", f"{'This check failed' if len(bad) == 1 else 'These checks failed'} "
                                   f"already before the work of the members came in: {', '.join(bad)}. Nobody's work is sent back for {'it' if len(bad) == 1 else 'them'}.")
        return found

    def _keep(self, room: dict, found: list[dict], at: str) -> None:
        self.db.update("rooms", room["id"], checked=json.dumps({"at": at, "checks": [{k: c[k] for k in ("name", "command", "state")} for c in found]}))

    @staticmethod
    def _red(task: dict, red: list[dict], called: str) -> str:
        from ..engine.prompts import frame
        wrote = "\n\n".join(f"{c['name']} (`{c['command']}`)\n" + ("\n".join(c["output"].splitlines()[-TAIL_LINES:])[-6_000:] or "It wrote nothing.") for c in red)
        return (f"Your work on task {task['number']} was joined with that of the others, and then {'this check' if len(red) == 1 else 'these checks'} failed: {called}. The join was taken back. "
                f"The work of the others is in your copy now.\n\n{frame('The last lines of the output', wrote)}\n\nFind out whether your change or the meeting of the two is the cause, repair it, "
                "and run the check yourself. Hand in what you changed, and the command you ran with its last lines.")

    def _checks_say(self, room: str) -> str:
        """How the checks stood after the last join, in one sentence."""
        kept = json.loads(self.db.value("SELECT checked FROM rooms WHERE id=?", room) or "null")
        return "Checks after the last join: " + ", ".join(f"{c['name']} {STOOD.get(c['state'], 'could not be run')}" for c in kept["checks"]) + "." if kept else ""

    def _repair(self, task: dict, child: dict, ask: str) -> None:
        core, run = self.core, self.core._latest(task["room"])
        rules = core._latest(child["id"])["policy"]
        rules = core._under(rules, self._policy(Principal(rules["door"]), child))      # as far as it is allowed now
        before = tree(child["cwd"])
        with self.db.tx():
            if not self._joins(task):
                self.asks.pop(task["id"], None)
                return
            if core.peers.answering([child["id"]]):           # the task stays to be joined, so this is tried again
                return
            begun = core._begin(child["id"], "lead", ask, [s["name"] for s in core._seats(child["id"])], "parallel", rules, before, parent_run=run["id"])
            self._runs(task["id"], begun, state="doing", repairs=task["repairs"] + 1, onto=None)
            self.asks.pop(task["id"], None)
            self._changed(task["room"])

    def _settle(self, task: dict, state: str, error: str | None, files=(), checked=None) -> None:
        with self.db.tx():
            if not self._joins(task):
                return
            self.db.update("tasks", task["id"], state=state, error=error, onto=None, checked=checked, files=json.dumps(sorted({*json.loads(task["files"] or "[]"), *files})), ended=time.time(), told=0)
            self._changed(task["room"])

    def _wake(self, run: dict, news: list[dict]) -> None:
        core = self.core
        with self.db.tx():
            run = core._run(run["id"])
            if run["state"] not in ("queued", "running", "needs_input"):
                return
            seqs, joined = [], next((t for t in reversed(news) if t["checked"] or json.loads(t["files"] or "[]")), None)
            for t in news:
                files = json.loads(t["files"] or "[]")
                changed = f" Changed and joined: {', '.join(files[:12])}{' and more' if len(files) > 12 else ''}." if files else ""
                said = f" They say: {t['result']}" if t["kind"] == "person" and t["result"] else ""
                seqs.append(core._message(run["room"], run["id"], "openteam", "notice", f"Task {t['number']}, {t['title']} ({self._for(t)}): {self._word(t, [])}." +
                                          (f" {t['error'].rstrip('.')}." if t["error"] else "") + changed + said + (f" {self._checks_say(run['room'])}" if t is joined else ""), ["lead"], ref_run=t["child_run"]))
                self.db.update("tasks", t["id"], told=1)
            self.db.update("runs", run["id"], deadline=core.lasting.deadline(run))
            if not core._queue(run, "lead", "inbox", seqs):
                core.advance(run["id"])


# ---- git -------------------------------------------------------------------------------------------------------------------

def head(folder: str, at: str = "HEAD") -> str:
    return projects.git(folder, "rev-parse", "--verify", "-q", at).stdout.strip()


def undo(folder: str, to: str) -> None:
    """Take a join back. Only in a separate copy, in which everything was saved just before."""
    if projects.is_copy(folder):
        projects.git(folder, "reset", "-q", "--hard", to, timeout=120)


def commit(folder: str, message: str) -> str | None:
    """Save everything in a separate copy on its branch. Returns what went wrong."""
    added = projects.add(folder)
    if added.returncode:
        return added.stderr.strip()[-300:]
    if not projects.git(folder, "diff", "--cached", "--quiet").returncode and projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
        return None
    who = [] if projects.git(folder, "config", "user.email").stdout.strip() else ["-c", "user.name=OpenTeam", "-c", "user.email=openteam@localhost"]
    done = projects.git(folder, *who, "commit", "-q", "-m", message[:500], timeout=120)
    return (done.stderr or done.stdout).strip()[-300:] if done.returncode else None


def marked(folder: str) -> list[str]:
    """Files of an unfinished merge in which the marks of git still stand."""
    if projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
        return []
    top = projects.git(folder, "rev-parse", "--show-toplevel").stdout.strip()
    names = projects.git(folder, "diff", "--name-only", "-z", "HEAD").stdout.split("\0")
    out = []
    for name in filter(None, names):
        try:
            data = (Path(top) / name).read_bytes()
        except OSError:
            continue
        if re.search(rb"^<{7} .*^>{7} ", data, re.S | re.M):
            out.append(name)
    return out


def update(folder: str, branch: str) -> None:
    """Before a member's next task: the work of the others comes into its copy. What does not fit is settled when its work is joined."""
    if marked(folder):                       # a half-settled merge would be saved with its marks, and later be taken for finished work
        projects.git(folder, "merge", "--abort")
    commit(folder, "Work in between")
    if projects.git(folder, "merge", "--no-edit", branch, timeout=120).returncode:
        projects.git(folder, "merge", "--abort")


# ---- bringing the result into the project -----------------------------------------------------------------------------------

def bring(core, p, room_id: str) -> dict:
    """Join what the crew made in a separate copy into the project's own folder. Only the person does this."""
    core._allow(p, "web")
    room = core._room(p, room_id)
    project = config.load()["projects"].get(room["project"] or "")
    if not projects.is_copy(room["cwd"]) or not project:
        raise refuse("invalid", "This conversation works in the project's own folder already.")
    if any(core._active(one) for one in core.family(room_id)):
        raise refuse("busy", "The crew is still at work here.", 409, next="Wait for it to finish, or stop it.")
    folder = str(Path(str(project)).expanduser().resolve())
    if core.writing(folder):
        raise refuse("busy", "Another conversation changes files in the project's folder now.", 409, next="Try again when it is done.")
    here = projects.branches(folder)
    if here["current"] != room["base"]:
        raise refuse("other_branch", f"The project's folder is on {here['current'] or 'no branch'}, but this work began from {room['base']}.", 409,
                     next=f"Switch the folder to {room['base']} first, or join {room['branch']} yourself.")
    core.holding[0] = folder
    try:
        saved = commit(room["cwd"], room["name"])
        if saved:
            raise refuse("not_saved", saved, 409)
        before = head(folder)
        who = [] if projects.git(folder, "config", "user.email").stdout.strip() else ["-c", "user.name=OpenTeam", "-c", "user.email=openteam@localhost"]
        done = projects.git(folder, *who, "merge", "--no-ff", "-m", room["name"], room["branch"], timeout=120)
        if done.returncode:
            both = [n for n in projects.git(folder, "diff", "--name-only", "--diff-filter=U", "-z").stdout.split("\0") if n]
            if both or not projects.git(folder, "rev-parse", "--verify", "-q", "MERGE_HEAD").returncode:
                projects.git(folder, "merge", "--abort")
                raise refuse("conflict", f"The project has moved on meanwhile, and both sides changed: {', '.join(both[:8])}. Nothing was brought in.", 409,
                             next="Let the crew settle it in its copy, then bring it in.")
            raise refuse("not_joined", f"git did not join it, and nothing was changed: {(done.stderr or done.stdout).strip()[-400:]}", 409,
                         next="Commit or put aside your own changes to these files first.")
        names = [n for n in projects.git(folder, "diff", "--name-only", "-z", before, "HEAD").stdout.split("\0") if n]
    finally:
        core.holding.pop(0, None)
    with core.db.tx():
        core._message(room_id, None, "openteam", "notice", f"The person brought the result into {room['project']} ({here['current']}): {len(names)} {'file' if len(names) == 1 else 'files'}." if names else
                      "Everything was in the project already.")
    return {"files": names, "branch": here["current"]}


def settle(core, p, room_id: str) -> dict:
    """The project moved on: its present state comes into the copy, and the crew settles what does not fit."""
    core._allow(p, "web")
    room = core._room(p, room_id)
    if not projects.is_copy(room["cwd"]) or any(core._active(one) for one in core.family(room_id)):
        raise refuse("busy", "This is possible only in a separate copy, when nobody is at work in it.", 409)
    commit(room["cwd"], room["name"])
    edit = core.states.begin(room)
    done = projects.git(room["cwd"], "merge", "--no-edit", room["base"], timeout=120)
    core.states.end(edit)
    names = marked(room["cwd"])
    if not done.returncode or not names:
        return {"settled": True}
    return core.say(p, room_id, text=f"The project has moved on meanwhile. Its present state is now in this copy, and git marked where it meets our work (<<<<<<<, =======, >>>>>>>) in: "
                    f"{', '.join(names[:20])}. Settle each place so that both hold, remove the marks, and check the result.")


# ---- routes ----------------------------------------------------------------------------------------------------------------

@route("GET", "/api/todo", "owner", "web", *config.CHATS)
def _list(call):
    return call.core.tasks.list(call.p, call.args.get("project"), call.args.get("room"))


@route("POST", "/api/todo", "owner", "web")
def _add(call):
    return call.core.tasks.add(call.p, **{k: call.args[k] for k in ("project", "room", "title", "text", "for", "after", "write", "request_id") if k in call.args})


@route("POST", r"/api/todo/(\d+)", "owner", "web")
def _act(call, ident):
    return call.core.tasks.act(call.p, int(ident), str(call.args.get("do")), **{k: call.args[k] for k in ("text", "result", "who", "title") if k in call.args})


@route("POST", "/api/todo/done", *config.CHATS)
def _done(call):
    number = call.args.get("number")
    return call.core.tasks.in_chat(call.p, str(call.args.get("origin_ref")), number if isinstance(number, int) else 0, str(call.args.get("result") or ""))


@route("POST", "/api/projects/([^/]+)/crew", "owner", "web", here=True)
def _crew(call, name):
    return call.core.tasks.save_crew(call.p, name, **{k: call.args[k] for k in ("lead", "members", "people", "plan_first") if k in call.args})


@route("POST", "/api/rooms/([^/]+)/bring", "web")
def _bring(call, ident):
    return settle(call.core, call.p, ident) if call.args.get("settle") else bring(call.core, call.p, ident)
