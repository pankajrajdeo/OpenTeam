"""A conversation: one lead, and the teams that take part in it.

A chat app knows it by its thread (`origin_ref`). The page knows it by `talk`, which it chose itself when the
conversation began there; else by the thread; else as `room:ID`, around a room that has neither.
"""
from __future__ import annotations

import json
import time

from ..projects import folders as projects
from ..projects.folders import tree
from ..system import config
from ..system.callers import Principal, Refused, called, check_text
from ..system.config import CHATS, LOOSER
from ..system.redact import redact
from . import interrupt, prompts, waiting
from .posts import SPOKEN_CHARS, gist


class Conversations:
    def __init__(self, core):
        self.core, self.db = core, core.db

    @staticmethod
    def ref(room: dict) -> str:
        return room["talk"] or room["origin_ref"] or f"room:{room['id']}"

    def _thread(self, door: str, ref: str) -> tuple[dict | None, list[dict]]:
        """The lead's room and the team rooms of a conversation, the latest first. A chat app finds only its own."""
        ref = str(ref)
        if door in CHATS:
            own = [r for r in self.db.all("SELECT * FROM rooms WHERE origin_ref=? ORDER BY updated DESC", ref) if self.core._home(r) == door]
        else:
            own = self.db.all("SELECT * FROM rooms WHERE talk=? OR (talk IS NULL AND (origin_ref=? OR id=?)) ORDER BY updated DESC",
                              ref, ref, ref.removeprefix("room:"))
        lead = next((r for r in own if r["lead"]), None)
        children = self.db.all("SELECT * FROM rooms WHERE parent_room=?", lead["id"]) if lead else []
        if door in CHATS:
            children = [c for c in children if c["origin"] == door and c["origin_ref"] in (None, ref)]
        teams = {r["id"]: r for r in [r for r in own if not r["lead"]] + children}
        checks = self.db.all(f"SELECT DISTINCT room FROM reviews WHERE auto<2 AND room IN ({','.join('?' * len(teams))})", *teams) if teams else []
        last = {r["room"] for r in checks}           # a room in which somebody only checked comes after those that do the work
        return lead, sorted(teams.values(), key=lambda r: (r["id"] in last, -r["updated"]))

    def family(self, room_id: str) -> list[str]:
        """Every room of the conversation that a room belongs to."""
        room = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        if not room:
            return [room_id]
        top = self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else room
        lead, teams = self._thread("web", self.ref(top or room))
        return list(dict.fromkeys([room_id, *([lead["id"]] if lead else []), *(t["id"] for t in teams)]))

    def thread(self, p: Principal, origin_ref: str) -> dict:
        self.core._allow(p, "owner", "web", *CHATS)
        lead, teams = self._thread(p.scope, origin_ref)
        rooms = [self.core.reading.summary(r) for r in ([lead] if lead else []) + teams]
        ready = [n for n, s in self.core._agents().items() if s["ok"]]
        return {"rooms": rooms, "waiting": any(r["state"] == "needs_input" for r in rooms),
                "members": list(dict.fromkeys([m["name"] for m in self.core.members()] + self.core.groups.names() + ready + [s["name"] for r in teams for s in self.core._seats(r["id"])]))}

    def conversation(self, p: Principal, room_id: str) -> dict:
        """Everything of the conversation that a room belongs to: its rooms in full, the lead's first."""
        self.core._allow(p, "owner", "web")
        ours = self.family(room_id)
        unsent = self.core.pull_watch.unsent(self.db.all(f"SELECT * FROM pulls WHERE room IN ({','.join('?' * len(ours))})", *ours))
        with self.db.changed:
            room = self.core._room(p, room_id)
            parent = self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else None
            ref = self.ref(parent or room)
            lead, teams = self._thread("web", ref)
            found = [lead] if lead else []
            return {"ref": ref, "rooms": [self.core.room(p, r["id"]) for r in found + teams],
                    "checks": self.core.routines.checks([r["id"] for r in found + teams]), "pulls": self.core.pull_watch.of([r["id"] for r in found + teams], unsent), **self.core.branches.of([r["id"] for r in found + teams])}

    def say_in_thread(self, p: Principal, *, origin_ref=None, room=None, **more) -> dict:
        """A message of the person. Something new was wanted, so what waited elsewhere in this conversation for a limit does not go on by itself.
        `room`: the open conversation it was written in. When that was deleted meanwhile, nothing new begins in its place."""
        if room and not self.db.one("SELECT 1 FROM rooms WHERE id=?", str(room)):
            raise Refused("not_found", "This conversation is not here any more. It may have been deleted.", 404)
        done = self.said(p, origin_ref=origin_ref, **more)
        with self.db.tx():
            self.core.lasting.give_up([r for r in self.family(done["room"]) if r != done["room"]], "You wrote something new, so this does not go on by itself.")
        return done

    def said(self, p: Principal, *, origin_ref=None, text=None, to=None, project=None, request_id=None, files=None, access=None,
                      place=None, lead=None, now=False, web=None, way=None, earlier=None) -> dict:
        """`team` (inside: `crew`) is the lead. Other names go straight to these members: to the thread's latest room that has them all,
        or else to a new room of just them. With a `way` they work together as a group would. Without names it goes to whoever asked something, else to the lead, else to
        the room this thread is about, else to a new lead. `web`: a new conversation may read the web unless the person says no."""
        self.core._allow(p, "owner", "web", *CHATS)
        text, origin_ref, chosen = check_text(text, "text"), check_text(origin_ref, "origin_ref"), lead
        to = [called(n) for n in to] if isinstance(to, list) else to
        lead, teams = self._thread(p.scope, origin_ref)
        if origin_ref.startswith(("web:", "room:")) if p.scope in CHATS else not (lead or teams or origin_ref.startswith("web:")):
            raise Refused("not_found", "No such conversation.", 404)
        if earlier and not (lead or teams):       # work that starts from a reply: what was said before goes along, quoted
            text += waiting.quoted(earlier)
        if not to or to == ["crew"]:
            around = ([lead] if lead else []) + teams
            asking = lead if to else next((r for r in around if (self.core._latest(r["id"]) or {}).get("state") == "needs_input"),
                                          around[0] if around else None)
            if asking:
                return self.core.say(p, asking["id"], text=text, request_id=request_id, files=files, access=access, now=now)
            project = project or next((t["project"] for t in teams), None)
            return self.core.start_task(p, text=text + self.earlier(teams), project=project, origin_ref=origin_ref, request_id=request_id,
                                        files=files, access=access, place=place, lead=chosen, around=teams, web=web)
        wanted = {str(name).lower() for name in to}
        named = [t for t in self.core.groups.names() if t.lower() in wanted]
        if named:
            if len(wanted) > 1:
                raise Refused("one_team", f"{named[0]} is a group. Name one group alone, without other members or groups.")
            return self.core.groups.run_in_thread(p, named[0], text=text, origin_ref=origin_ref, project=project, request_id=request_id, files=files,
                                                 access=access, place=place, lead=chosen, now=now, web=web)
        if way and way != "parallel":
            team = self.core.groups.unsaved(list(dict.fromkeys(str(name) for name in to)), way)
            return self.core.groups.run_in_thread(p, team, text=text, origin_ref=origin_ref, project=project, request_id=request_id, files=files,
                                                 access=access, place=place, lead=chosen, now=now, web=web)
        for team in teams:
            found = [s["name"] for s in self.core._seats(team["id"]) if s["name"].lower() in wanted]
            if len(found) == len(wanted) and project in (None, team["project"]):
                return self.core.say(p, team["id"], text=text, to=found, request_id=request_id, files=files, access=access, now=now)
        around = ([lead] if lead else []) + teams
        project = project or next((r["project"] for r in around if r["project"]), None)
        return self._start_direct(p, sorted(wanted), text, self.earlier(around), project, origin_ref, request_id, files, access, place, around, web)

    def _start_direct(self, p: Principal, names: list[str], text: str, earlier: str, project, origin_ref: str, request_id, files, access,
                      place, around: list[dict], web=None) -> dict:
        files = self.core.files.check(files)
        if self.core._seen(p, request_id):
            return self.core._once(p, request_id, dict)
        access = self.core._access(p, access, project) or next((r["access"] for r in around if r["access"]), None)
        policy = self.core._policy(p.scope, project, access or self.core._usual_access(p.scope, project), bool(p.device))
        write = len(names) == 1 and policy["write"] and bool(project)  # one member alone may have what is allowed here
        harness = (self.core._member(names[0]) or {"harness": names[0]})["harness"]
        notices = []
        held = write and self.core._held_back(p.scope, policy, {"name": names[0], "harness": harness})
        if held:
            write, notices = False, [f"{names[0]} is read-only in this run: {held}"]
        roster = self.core._roster(p, [{"harness": name, "write": write} for name in names], config.load()["limits"])
        policy = {"door": p.scope, "write": write, **({"ask": True} if write and policy.get("ask") else {})}
        where = self.core.work.workplace(p, project, around, place, text)
        folder = where["cwd"]
        before = tree(folder) if project else {}
        origin, thread, talk = self.place(p.scope, origin_ref)

        def action():
            room = self.core._new_room(text, folder, project, origin, thread, policy, roster, talk=talk, access=access, branch=where["branch"], base=where["base"],
                                       web=self.opens(p.scope, web))
            if talk and talk.startswith("room:"):
                self.db.run("UPDATE rooms SET talk=? WHERE id=? AND talk IS NULL", talk, talk.removeprefix("room:"))
            seats = [s["name"] for s in roster]
            return {"room": room, "seats": seats,
                    "run": self.core._begin(room, p.sender, text + earlier, seats, "parallel", policy, before, notices=notices, files=files)}
        return self.core._once(p, request_id, action)

    def place(self, door: str, ref: str | None) -> tuple[str, str | None, str | None]:
        """Where a new room of a conversation belongs: its origin, its thread in a chat app, its reference on the page."""
        if ref and door not in CHATS:
            lead, teams = self._thread(door, ref)
            chat = next((r for r in [lead, *teams] if r and r["origin_ref"] == ref), None)
            if chat:   # a conversation of a chat app goes on there, whoever asks
                return self.core._home(chat), ref, None
        origin = "cli" if door == "owner" else door
        return (origin, str(ref) if ref else None, None) if door in CHATS else (origin, None, str(ref) if ref else None)

    def earlier(self, rooms: list[dict]) -> str:
        """What was said in a thread before a new member joins it."""
        said = self.core._messages(f"room IN ({','.join('?' * len(rooms))}) AND kind IN ('ask','answer') AND sender!='coordinator'",
                                   *[r["id"] for r in rooms])[-12:] if rooms else []
        gone = {s for r in rooms for s in interrupt.withdrawn(self.core, r["id"])}
        lines = "\n\n".join(f"{m['sender']}: {m['text'] if len(m['text']) <= SPOKEN_CHARS else gist(m)}" for m in said if m["seq"] not in gone)
        return "\n\n" + prompts.frame("Earlier in this conversation", lines) if said else ""

    def rename(self, p: Principal, room_id: str, name=None) -> dict:
        self.core._allow(p, "owner", "web")
        name = redact(check_text(name, "name")).split("\n")[0][:80]
        with self.db.tx():
            self.core._room(p, room_id)
            self.db.update("rooms", room_id, name=name)
            self.core._event("room", room_id, None, {"room": room_id, "name": name, "state": "renamed"})
        return {"room": room_id, "name": name}

    @staticmethod
    def opens(door: str, web=None) -> bool:
        """Does a new conversation read the web? What the person begins here does, unless switched off; what comes from a chat app never does,
        since strangers write there and an address can carry text of the files out."""
        return web is not False and door not in CHATS

    def _web(self, room_id: str) -> bool:
        """Did the person open the web to the conversation of this room?"""
        family = self.family(room_id)
        return bool(self.db.one(f"SELECT 1 FROM rooms WHERE web=1 AND id IN ({','.join('?' * len(family))})", *family))

    def set_web(self, p: Principal, room_id: str, on) -> dict:
        """Whether the team may read the web in this conversation, from its next turn on."""
        self.core._allow(p, "owner", "web")
        if not isinstance(on, bool):
            raise Refused("invalid", "Say true or false.")
        with self.db.tx():
            for one in self.family(room_id):
                self.core._room(p, one)
                self.db.update("rooms", one, web=int(on))
        return {"web": on}

    def set_model(self, p: Principal, room_id: str, seat, model, effort) -> dict:
        """The model and effort of one seat from its next turn on, in this room only. It keeps what it knows."""
        self.core._allow(p, "owner", "web")
        room = self.core._room(p, room_id)
        found = next((s for s in self.core._seats(room["id"]) if s["name"] == seat), None)
        if not found:
            raise Refused("unknown_seat", f"Nobody here is called {seat!r}.", 404)
        model, effort = model or None, effort or None
        self.core.adapters.validate(found["harness"], model, effort)
        self.db.run("UPDATE seats SET model=?, effort=? WHERE room=? AND name=?", model, effort, room["id"], seat)
        self.core._event("room", room["id"], None, {"room": room["id"], "name": room["name"], "state": "model"})
        return {"model": model, "effort": effort}

    def set_access(self, p: Principal, room_id: str, access) -> dict:
        """What the team may do from now on in the conversation of this room. Work that is under way loses rights at once and gains none."""
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            for one in self.family(room_id):
                room = self.core._room(p, one)
                project = self.core._project(room)
                self.core._access(p, access, project, room["access"])
                self.db.update("rooms", one, access=access)
                seats = self.core._seats(one)
                worker = self.core.groups.worker(seats, json.loads(room["team"])) if room["team"] else seats[0] if len(seats) == 1 else None
                if access != "read" and worker and not worker["write"] and project and (
                        self.core._can_ask(worker["harness"]) or self.core.adapters.writes_confined(worker["harness"])):
                    self.db.run("UPDATE seats SET write=1 WHERE room=? AND name=?", one, worker["name"])
                active = self.core._active(one)
                now = active and active["policy"]
                if now and now["write"] and (access == "read" or (access in ("ask", *LOOSER) and not now.get("ask"))):
                    self.db.update("runs", active["id"], policy=json.dumps({"door": now["door"], "write": access != "read", **({"ask": True} if access != "read" else {})}))
                elif now and now["write"] and now.get("mode") and now["mode"] != access:       # asking less ends at once, and is not exchanged for another way of it
                    self.db.update("runs", active["id"], policy=json.dumps({k: v for k, v in now.items() if k != "mode"}))
        return {"access": access}

    def forget(self, p: Principal, room_id: str) -> dict:
        """Delete a whole conversation for good."""
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            gone = [r["room"]["id"] for r in self.conversation(p, room_id)["rooms"]]
            for one in gone:
                if self.db.one("SELECT 1 FROM rooms WHERE id=?", one):  # a lead takes its teams along
                    self.delete_room(one)
            self.core._event("room", "", None, {"room": "", "state": "deleted"})      # it goes from every open page
        return {"deleted": gone}

    def delete_room(self, room_id: str) -> None:
        with self.db.tx():
            if not self.db.one("SELECT id FROM rooms WHERE id=?", room_id):
                raise Refused("not_found", f"No conversation {room_id!r}.", 404)
            ids = [room_id] + [r["id"] for r in self.db.all("SELECT id FROM main.rooms WHERE parent_room=? OR aside IN (SELECT id FROM backs WHERE room=?)",
                                                            room_id, room_id) if r["id"] != room_id]
            if any(self.core._active(i) for i in ids):
                raise Refused("busy", "A run is active in this conversation.", 409, next="Cancel it first.")
            self.core.states.forget(ids, [(r["cwd"], r["id"]) for r in self.db.all(
                f"SELECT o.cwd, r.id FROM main.runs r JOIN main.rooms o ON o.id=r.room WHERE o.id IN ({','.join('?' * len(ids))})", *ids)])
            self.core.branches.leave(ids)
            for one in ids:
                self.core.files.drop(one)
                self.core.tasks.forget(one)
                self.core.reviews.forget(one)
                self.db.run("DELETE FROM pull_events WHERE pull IN (SELECT id FROM pulls WHERE room=?)", one)
                for table in ("events", "deliveries", "messages", "turns", "runs", "seats", "tokens", "steps", "approvals", "allowances", "checks", "check_runs", "pulls", "seen", "findings", "orders", "backs", "proposals"):
                    self.db.run(f"DELETE FROM {table} WHERE room=?", one)
                folder = self.db.value("SELECT cwd FROM main.rooms WHERE id=?", one)
                self.db.run("DELETE FROM rooms WHERE id=?", one)
                if not self.db.one("SELECT 1 FROM main.rooms WHERE cwd=?", folder):
                    projects.forget_copy(folder)

    def prune(self, days: float) -> int:
        old = time.time() - days * 86400
        gone = 0
        for row in self.db.all("SELECT id FROM rooms WHERE updated<? AND parent_room IS NULL AND pinned IS NULL", old):
            family = "SELECT id FROM rooms WHERE id=? OR parent_room=?"
            if self.db.value(f"SELECT max(updated) FROM rooms WHERE id IN ({family})", row["id"], row["id"]) < old:
                try:
                    self.delete_room(row["id"])
                    gone += 1
                except Refused:
                    pass
        with self.db.tx():
            self.db.run("DELETE FROM requests WHERE at<?", old)
        return gone
