"""Starting work and going on with it: a room of members, a task with a lead, a message to a room; and stopping it."""
from __future__ import annotations

import json
import secrets
import time
from pathlib import Path

from ..crew.members import SEAT_FIELDS
from ..projects import folders as projects
from ..projects.folders import _names, tree, tree_changes
from ..system import config
from ..system.callers import OWNER, Principal, Refused, check_text
from ..system.config import CHATS
from ..system.redact import redact
from . import interrupt
from .db import ACTIVE, LIVE, TEAM_RUNS
from .runs import MODES, ROUNDS


def _title(text: str, most: int = 80) -> str:
    """The first words of a request as a name, cut between two words."""
    return text if len(text) <= most else (text[:most - 1].rpartition(" ")[0].rstrip(" ,;:.-") or text[:most - 1]) + "…"


class Work:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def start_team(self, p: Principal, *, task=None, seats=None, like=None, name=None, mode=None,
                   cwd=None, project=None, share=False, dry_run=False, request_id=None, team=None, write=None) -> dict:
        """`team` names a group, with its own seats and way of working; `write` says whether its working member may change files."""
        self.core._allow(p, "owner", "lead")
        limits, flow, notices = config.load()["limits"], None, []
        task = check_text(task, "task")
        if team and (seats or like or mode):
            raise Refused("invalid", "A group has its own seats and way of working: leave out `seats`, `like` and `mode`.")
        if write is not None and not team:
            raise Refused("invalid", "`write` belongs to `team`; otherwise give it to a seat.")
        if team and (self.core.groups.find(team) or {}).get("way") == "share":
            return self._start_sharing(p, team, task, cwd, project, request_id)
        if like:
            if seats:
                raise Refused("invalid", "Give either `like` or `seats`, not both.")
            model_room = self.core._room(p, like)
            seats = [{**{k: s[k] for k in SEAT_FIELDS}, **{k: json.loads(s[k] or "null") for k in ("skills", "tools", "sub")}} for s in self.core._seats(like)]
            if model_room["lead"]:
                raise Refused("invalid", "`like` needs a team room; this is a lead conversation.")
            if not cwd and not project:
                project = model_room["project"]
                cwd = None if project else model_room["cwd"]
        folder, project = self.core._folder(p, cwd, project)
        here = self.db.one("SELECT * FROM rooms WHERE id=?", p.room) if p.scope == "lead" else None
        copied = here and here["project"] == project and projects.is_copy(here["cwd"])
        if copied:                        # the conversation works in a separate copy of the project, so its teams do too
            folder = here["cwd"]
        if team:
            rules = self.core._run(self.core._turn(p)["run"])["policy"] if p.scope == "lead" else {"door": p.scope, "write": bool(write)}
            if write and not rules["write"]:
                raise Refused("read_only", "In this conversation no team member may change files.", 403, next="Leave out `write`: the members then propose the change.")
            seats, flow = self.core.groups.ready(team, rules["write"] if write is None else write, project)
            worker = self.core.groups.worker(seats, flow)
            held = write is None and worker and worker["write"] and self.core._held_back(rules["door"], rules, worker)
            if held:
                worker["write"] = False
                notices = [f"{worker['name']} is read-only in this run: {held}"]
            roster, mode = self.core._roster(OWNER, seats, limits), flow["way"]
        else:
            roster, mode = self.core._roster(p, seats, limits), mode or "parallel"
            self._mode(mode, len(roster), limits)
        if share:
            self.core._allow(p, "owner")
        if p.scope == "owner":            # the web is on unless a seat says no
            for seat, said in zip(roster, seats):
                if team or said.get("web") is None:
                    seat["web"] = self.core.adapters.reads_web(seat["harness"], seat["write"])
        door = self.core._door(p)
        write = any(s["write"] for s in roster)
        asks = p.scope == "lead" and bool(self.core._run(self.core._turn(p)["run"])["policy"].get("ask"))
        if write and here and here["access"] == "read":
            raise Refused("read_only", "This conversation is read only, so no team member may change files.", 403)
        if write and asks:
            mute = next((s["name"] for s in roster if s["write"] and not self.core._can_ask(s["harness"])), None)
            if mute:
                raise Refused("cannot_ask", f"{mute} cannot ask the person before it changes something, and in this conversation every change "
                              "needs the person's yes.", 403, next="Give `write` to one of: " +
                              ", ".join(h for h in self.core._agents() if self.core._can_ask(h)) + ".")
        elif write and not self.core._may_write(door, project):
            raise self.core._no_grant(door, project)
        elif self.core._loose(door, roster):
            raise self.core._confined_only(self.core._loose(door, roster), door)
        if dry_run:
            return {"dry_run": True, "seats": roster, "mode": mode, "cwd": folder, "project": project,
                    "turns_planned": len(roster) * ROUNDS.get(mode, 1), "limits": limits,
                    "next": "Call start_team again without dry_run."}
        before = tree(folder)

        def action():
            parent, origin = None, {"mcp": "mcp"}.get(p.via, "cli")
            if p.scope == "lead":
                parent = self.core._run(self.core._turn(p)["run"])
                origin = self.db.value("SELECT origin FROM rooms WHERE id=?", p.room)
                self._team_budget(parent)
            policy = {"door": door, "write": write, **(self.core._asking(write, parent["policy"] if parent else {"ask": asks}))}
            room = self._new_room(name or task, folder, project, origin, None, policy, roster, parent_room=p.room,
                                  access=here and here["access"], branch=here["branch"] if copied else None, base=here["base"] if copied else None, team=flow)
            shared_in = self.core.posts.share(self.db.one("SELECT * FROM rooms WHERE id=?", room)) if share else None
            run = self.core._begin(room, p.sender, task, [s["name"] for s in roster], mode, policy, before,
                                   parent_run=parent["id"] if parent else None, notices=notices, flow=flow)
            return {"room": room, "run": run, "state": "queued", "seats": [s["name"] for s in roster], "cwd": folder,
                    **({"shared_in": shared_in} if shared_in else {}),
                    "next": "End your turn now; you are woken with the result." if parent else
                            f"Collect with team_result(room=\"{room}\"). Continue later with continue_team."}
        return self.core._once(p, request_id, action)

    def _mode(self, mode, seats: int, limits: dict) -> None:
        if mode not in MODES:
            raise Refused("invalid", f"No mode {mode!r}.", allowed=MODES)
        if mode == "deliberation" and seats < 2:
            raise Refused("invalid", "Deliberation needs at least two seats.", next="Use mode parallel.")
        if seats * ROUNDS[mode] > limits["turns"]:
            raise Refused("limit_turns", f"{seats} seats in mode {mode} exceed {limits['turns']} turns.", 429)

    def _team_budget(self, parent: dict) -> None:
        most = config.load()["lead"]["max_teams"]
        if self.db.value(f"SELECT count(*) FROM runs {TEAM_RUNS}", parent["id"]) >= most:
            raise Refused("limit_teams", f"One request may use {most} runs of rooms, and they are used up.", 429,
                          next="Answer with what you have.")

    def _start_sharing(self, p: Principal, team: str, task: str, cwd, project, request_id) -> dict:
        """A group with one task list. A lead takes its members into its own list; a coding agent starts it with a lead of its own."""
        if p.scope == "lead":
            _, crew = self.core.groups.crew(team, self.core._project(self.db.one("SELECT * FROM rooms WHERE id=?", p.room)))
            self.db.update("rooms", p.room, crew=json.dumps(crew))
            return {"team": team, "members": [s["name"] for s in crew["members"]], "next": "This group works from one task list. Split the work now with plan_tasks and name these members in `for`."}
        project = self.core._folder(p, cwd, project)[1]
        if not project:
            raise Refused("project_required", "A group that shares a task list works in a project.", allowed=list(config.load()["projects"]))
        return self.core.groups.share(p, team, text=task, project=project, request_id=request_id)

    def start_task(self, p: Principal, *, text=None, project=None, origin_ref=None, request_id=None, files=None, access=None, place=None,
                   lead=None, around=(), web=None, tidy=None, crew=None) -> dict:
        """A task without a coding agent: a room with one lead. `tidy` names the project whose memory it may propose to rewrite;
        `crew` are the seats among which the lead may share the work, else those of the project."""
        self.core._allow(p, "owner", "web", *CHATS)
        text, files = check_text(text, "text"), self.core.files.check(files)
        if self.core._seen(p, request_id):
            return self.core._once(p, request_id, dict)
        door = p.scope
        access = self.core._access(p, access, project)
        where = self.workplace(p, project, list(around), place, text)
        before = tree(where["cwd"]) if project else {}
        policy = {**self.core._policy(door, project, access or self.core._usual_access(door, project), bool(p.device)), **({"tidy": tidy} if tidy else {})}
        seat = self.core.crew.lead_seat(lead, project)
        if policy["write"] and not self.core._held_back(door, policy, seat):
            seat = {**seat, "write": True}         # a small change needs no team
        origin, thread, talk = self.core.conversations.place(door, origin_ref)

        def action():
            room = self._new_room(text, where["cwd"], project, origin, thread, policy, [seat], lead=True, talk=talk, access=access,
                                  branch=where["branch"], base=where["base"], web=not tidy and self.core.conversations.opens(door, web))
            if crew:
                self.db.update("rooms", room, crew=json.dumps(crew))
            return {"room": room, "run": self.core._begin(room, p.sender, text, ["lead"], "parallel", policy, before, files=files)}
        return self.core._once(p, request_id, action)

    def say(self, p: Principal, room_id: str, *, text=None, to=None, mode=None, share=False,
            request_id=None, files=None, access=None, now=False, under=None) -> dict:
        """Continue a room: answer its open question, add to its active run, or begin a new run. A group goes on in its
        own way, unless only some of it are asked or a mode is named. `under` makes the run that a new one belongs to."""
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        room = self.core._room(p, room_id)
        text, files = check_text(text, "text"), self.core.files.check(files)
        limits = config.load()["limits"]
        everyone = [s["name"] for s in self.core._seats(room_id)]
        if isinstance(to, str):
            to = [to]
        if to is not None and (not isinstance(to, list) or not to or set(map(str, to)) - set(everyone)):
            raise Refused("unknown_seat", f"`to` names a seat that is not in this room: {to}.", allowed=everyone)
        if p.scope == "lead" and room["lead"]:
            raise Refused("not_allowed", "A lead can only continue the rooms of members.", 403)
        if share:
            self.core._allow(p, "owner")
        seats = [s for s in everyone if not to or s in to]
        flow = json.loads(room["team"]) if room["team"] and mode is None and len(seats) == len(everyone) else None
        if not flow:
            self._mode(mode or "parallel", len(seats), limits)
        door, project = self.core._door(p), self.core._project(room)
        if door in CHATS and not project and room["cwd"] != self._own_folder():
            raise Refused("project_required", "This conversation works in a folder that is not a configured project, so it cannot "
                          f"be continued from {config.app_name(door)}.", 403, next="On the machine, add the folder under [projects] in config.toml.")
        if projects.is_copy(room["cwd"]) and not Path(room["cwd"]).is_dir():
            raise Refused("copy_gone", f"The separate copy of this conversation was removed. Its work is on the branch {room['branch']}.", 409,
                          next="Start a new conversation from that branch.")
        self.core._readable(room["cwd"])
        if not self.core._seen(p, request_id):
            self.core.groups.discard(p, room_id, text)
        now_tree = tree(room["cwd"])
        stop: list[int] = []
        if access is not None:
            if p.scope not in CHATS:
                self.core.set_access(p, room_id, access)
            elif access in ("read", "ask"):      # the choice of a channel: it never gives more than a grant or a yes does
                self.db.update("rooms", room_id, access=access)
            room = self.core._room(p, room_id)

        def action():
            if share:
                self.core.posts.share(room)
            active = self.core._active(room_id)
            parent = self.core._run(self.core._turn(p)["run"]) if p.scope == "lead" else None
            if active:
                if parent and active["parent_run"] != parent["id"]:
                    raise Refused("busy", "Someone else's run is active in this room.", 409, next="Try again later.")
                if parent and self.core._open_questions(active["id"]):
                    raise Refused("waiting_for_person", "This room asked the person something, and only the person may answer.",
                                  409, next="End your turn. You are woken when the room is done.")
                if not parent:
                    self.core.lasting.heard(active)
                answered = self.core.questions.answer(active, p.sender, text, door, to, files, bool(p.device))
                if not answered:
                    self.core._restrict(active, door, bool(p.device))
                    seq = self.core._message(room_id, active["id"], p.sender, "ask", text, seats, files=self.core.files.attach(files, room_id) if files else None)
                    if active["flow"]:
                        self.core.groups.note(active, seq)
                    who = self.core.groups.joins(active, seats, bool(to)) if active["flow"] else seats
                    if not interrupt.tell(self.core, active, who, seq, stop, now=bool(now) and p.scope != "lead"):
                        raise Refused("limit_turns", f"This run has used its {limits['turns']} turns.", 429,
                                      next="Wait for it to finish, then say it again.")
                out = {"room": room_id, "run": active["id"], "state": self.core._run(active["id"])["state"], "added_to_active_run": True}
                if answered:
                    out.update(answered=answered, still_open=[q["sender"] for q in self.core._open_questions(active["id"])])
                if mode not in (None, "parallel"):
                    out["next"] = "The active run keeps its own mode; yours was not used."
                return out
            if parent:
                self._team_budget(parent)
            notices = self._change_notice(room, now_tree)
            chosen = room["access"] if door not in CHATS or room["access"] == "read" or (
                room["access"] == "ask" and door in self.core._setting("decide_from", [])) else None
            policy = self.core._policy(door, project, chosen or self.core._usual_access(door, project), bool(p.device))
            if parent:
                policy = self.core._under(policy, parent["policy"])
            asked = [s for s in self.core._seats(room_id) if s["name"] in seats]
            writer = next((s for s in asked if s["write"]), None)
            mute = writer and policy.get("ask") and not self.core._can_ask(writer["harness"])
            writer = writer and writer["name"]
            if mute:
                policy = {"door": door, "write": False}
                notices.append(f"{writer} is read-only in this run: it cannot ask you before it changes something.")
            elif writer and parent and not parent["policy"]["write"]:
                notices.append(f"{writer} is read-only in this run: the conversation that asks may not change files.")
            elif writer and not policy["write"]:
                if room["access"] != "read" or door in CHATS:
                    notices.append(f"{writer} is read-only in this run: {self.core._no_grant(door, project).message}")
            elif not policy.get("ask") and self.core._loose(door, asked):
                policy["write"] = False
                notices.append(f"{writer} is read-only in this run: {self.core._confined_only(writer, door).message}")
            if door in CHATS and any(s["web"] for s in asked):
                notices.append(f"No seat can read the web in this run, because it was asked for from {door}.")
            above = parent["id"] if parent else under() if under else None
            run = self.core._begin(room_id, "lead" if under else p.sender, text, seats, flow["way"] if flow else mode or "parallel", policy, now_tree,
                                   above, notices, self.core.groups._again(files) if files else files, flow=flow)
            return {"room": room_id, "run": run, "state": "queued", "seats": seats, "notices": notices}
        result = self.core._once(p, request_id, action)
        self.halt(stop)
        return result

    def _change_notice(self, room: dict, now: dict) -> list[str]:
        last = self.core._latest(room["id"])
        if not last:
            return []
        changed = tree_changes(room["cwd"], json.loads(last["tree_after"] or last["tree_before"] or "{}"), now)
        mine = self.core.states.by_hand(room["cwd"], last["started"]) if changed else ()          # of these each member is told, see Turns.prepare
        changed = [name for name in changed if name not in mine]
        return [f"The files changed since this room's last run: {_names(changed)}. Read them again before you rely "
                f"on what you remember."] if changed else []

    def wake(self, check: dict) -> int | None:
        """Go on with a conversation because a member asked for that earlier, or because of news on its pull request. Never with more rights than it had then, or has now.
        None: nothing was started, because the conversation is at work or the check is gone."""
        room = self.db.one("SELECT * FROM rooms WHERE id=?", check["room"])
        if projects.is_copy(room["cwd"]) and not Path(room["cwd"]).is_dir():
            raise Refused("copy_gone", "The separate copy of this conversation was removed.", 409)
        self.core._readable(room["cwd"])
        now_tree = tree(room["cwd"])
        about = json.loads(check["about"]) if check["about"] else None
        ask_text = self.core.pull_watch.wording(about) if about else f"It is time to check on something, as you asked. Your note to yourself:\n\n{check['note']}"
        with self.db.tx():
            if (self.db.value("SELECT state FROM checks WHERE id=?", check["id"]) != "open"
                    or any(self.core._active(one) for one in self.core.family(room["id"]))):
                return None
            door, project = check["door"], self.core._project(room)
            seat = next(s for s in self.core._seats(room["id"]) if s["name"] == check["seat"])
            policy = {"door": door, "write": False}
            if check["write"] and room["access"] != "read":
                ask = check["ask"] or room["access"] == "ask"
                if not ask or door not in CHATS or door in self.core._setting("decide_from", []):
                    policy = self.core._policy(door, project, "ask" if ask else room["access"])
                if not policy.get("ask") and self.core._loose(door, [seat]):
                    policy["write"] = False
            if (self.core._latest(room["id"]) or {}).get("policy", {}).get("web") is False:
                policy["web"] = False
            run = self.core._begin(room["id"], "openteam", ask_text, [seat["name"]], "parallel", {**policy, "auto": True}, now_tree,
                                   notices=self._change_notice(room, now_tree))
            self.db.update("checks", check["id"], state="done")
            if about:
                self.core.pull_watch.told(about)
        return run

    def _new_room(self, name: str, cwd: str, project, origin: str, origin_ref, policy: dict, seats: list[dict],
                  parent_room=None, lead=False, talk=None, access=None, branch=None, base=None, web=False, team=None) -> str:
        room, now = "r-" + secrets.token_hex(4), time.time()
        title = _title(redact(str(name)).strip().split("\n")[0]) or room
        self.db.insert("rooms", id=room, name=title, cwd=cwd, project=project, parent_room=parent_room, lead=int(lead),
                       origin=origin, origin_ref=origin_ref, talk=talk, policy=json.dumps(policy), access=access, branch=branch, base=base,
                       web=int(bool(web)), team=json.dumps(team) if team else None, created=now, updated=now)
        for position, seat in enumerate(seats):
            self.db.insert("seats", room=room, position=position, **{k: seat.get(k) for k in SEAT_FIELDS[:6]},
                           write=int(bool(seat.get("write"))), web=int(bool(seat.get("web"))),
                           **{k: json.dumps(seat[k]) if seat.get(k) else None for k in ("skills", "tools", "sub")})
        self.core._event("room", room, None, {"room": room, "name": title, "state": "created"})
        return room

    def workplace(self, p: Principal, project: str | None, around: list[dict], place, title: str) -> dict:
        """Where a new room works: where its conversation works already, else the project's folder or a separate copy of it."""
        there = next((r for r in around if project and r["project"] == project and projects.is_copy(r["cwd"])), None)
        if there and Path(there["cwd"]).is_dir():
            return {k: there[k] for k in ("cwd", "branch", "base")}
        folder = self.core._folder(p, None, project)[0] if project else self._own_folder()
        if place is not None and project:        # {} is a copy of the branch that is checked out
            if not isinstance(place, dict) or p.scope in CHATS:
                raise Refused("invalid", "`place` must name the branch for a separate copy.")
            if place.get("start"):               # a pull request, already fetched; see links.py
                cwd, branch, base = projects.make_copy(folder, place["base"], title, place["start"], place["branch_name"])
            else:
                cwd, branch, base = projects.make_copy(folder, place.get("branch"), title)
            return {"cwd": cwd, "branch": branch, "base": base}
        return {"cwd": folder, "branch": None, "base": None}

    def _own_folder(self) -> str:
        """An empty folder for work without a project: its members can talk, but read no project."""
        space = config.home() / "lead"
        space.mkdir(parents=True, exist_ok=True, mode=0o700)
        return str(space.resolve())

    def cancel(self, p: Principal, room_id: str, request_id=None, run=None, seat=None) -> dict:
        """Stop the active run; with `run`, only that one, so that a late click cannot stop the next. With `seat` only that member
        stops, and the run goes on where it can without them."""
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        room = self.core._room(p, room_id)
        if run is not None and (self.core._active(room_id) or {}).get("id") != run:
            raise Refused("not_active", "That work has ended already, so there was nothing to stop.", 409)
        now_tree = tree(room["cwd"])
        stop: list[int] = []

        def action():
            run = self.core._active(room_id)
            if not run:
                raise Refused("idle", "Nothing is running in this conversation.", 409)
            if p.scope == "lead" and run["parent_run"] != self.core._turn(p)["run"]:
                raise Refused("not_allowed", "A lead can only cancel what it started.", 403)
            if seat and self._stop_one(run, seat, now_tree, stop):
                return {"room": room_id, "run": run["id"], "seat": seat, "state": self.core._run(run["id"])["state"]}
            self._cancel(run, now_tree, stop, wake=p.scope != "lead")
            return {"room": room_id, "run": run["id"], "state": "cancelled"}
        result = self.core._once(p, request_id, action, starts=False)
        for turn in stop:
            if turn in self.core.signals:
                self.core.signals[turn].set()
        return result

    def _cancel(self, run: dict, now_tree: dict | None, stop: list[int], wake: bool) -> None:
        for child in self.db.all(f"SELECT id FROM runs WHERE parent_run=? AND state IN {ACTIVE}", run["id"]):
            self._cancel(self.core._run(child["id"]), None, stop, wake=False)
        for turn in self.db.all(f"SELECT id FROM turns WHERE run=? AND state IN {LIVE}", run["id"]):
            stop.append(turn["id"])
            self.core._turn_state(turn["id"], "cancelled")
        self.core.runs.finish(run, "cancelled", None, now_tree, wake)

    def _stop_one(self, run: dict, seat: str, now_tree: dict, stop: list[int]) -> bool:
        """False when nothing is left without this member: then the run ends."""
        turns = self.db.all(f"SELECT * FROM turns WHERE run=? AND seat=? AND state IN {LIVE}", run["id"], seat)
        if not turns:
            raise Refused("not_active", f"{seat} is not at work now, so there was nothing to stop.", 409)
        if len(run["seats"]) < 2 or self.core.groups.phase(run, seat) in ("plan", "work", "repair"):
            return False
        for turn in turns:
            stop.append(turn["id"])
            self.core.turns.fail(turn, "cancelled", "you stopped it", now_tree)
        self.core.advance(run["id"], now_tree)
        return True

    def halt(self, turns: list[int]) -> None:
        for turn in turns:
            if turn in self.core.signals:
                self.core.signals[turn].set()
