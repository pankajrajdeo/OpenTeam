"""The one door to every operation, and the only owner of policy and of the transaction rule.

A front door calls a method with a Principal. Slow work (git, model lists) happens before the
transaction; everything a method changes is then one transaction, so a crash leaves no half state.
Only the core and the objects it makes write to the database.

What the core does is in one object for each subject (`core.work`, `core.turns`, ...), which gets the core. This file
holds what all of them need: who may see and do what, answering a request once, and writing rows.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path

from ..agents import adapters as clis
from ..agents.accounts import Accounts
from ..agents.programs import Programs
from ..crew.giving import Giving
from ..crew.groups import Groups
from ..crew.members import Crew
from ..crew.memory import Memory
from ..crew.organizations import Organizations
from ..crew.peers import Peers
from ..crew.pictures import Pictures
from ..crew.proposals import Proposals
from ..crew.recall import Recall
from ..crew.review import Reviews
from ..crew.routines import Routines
from ..crew.skills import Skills
from ..crew.tasks import Tasks
from ..crew.terminal import Terminal
from ..projects import folders as projects
from ..projects.checks import ProjectChecks
from ..projects.editing import Editing
from ..projects.files import Files
from ..projects.folders import BLOCKED_NEXT, _same, blocked
from ..projects.github_in import GitHubIn
from ..projects.links import Links
from ..projects.pulls import Pulls
from ..projects.pullwatch import PullWatch
from ..projects.search import Search
from ..projects.states import States
from ..system import config
from ..system.callers import Principal, Refused
from ..system.config import CHATS, LOOSER
from ..system.redact import redact
from .allowances import Allowances
from .approvals import Approvals
from .backs import Backs
from .backup import Backups
from .branches import Branches
from .conversations import Conversations
from .db import ACTIVE, DB
from .earlier import Earlier
from .lasting import Lasting
from .posts import TOLD, Posts
from .questions import Questions
from .reading import Reading
from .runs import Runs
from .seat_tools import SeatTools
from .sessions import Sessions
from .shelf import Shelf
from .steps import Steps
from .toolasks import ToolAsks
from .turns import Turns
from .upkeep import Upkeep
from .waiting import Waiting
from .work import Work
from .yours import Yours

SYSTEM = ("/etc", "/usr", "/bin", "/sbin", "/System", "/Library", "/dev", "/proc", "/sys")     # never a project
ACCESS = ("read", "ask", "edits", "auto", "write")      # what the person allows in a conversation; "write" needs a grant made on the machine
# What the front doors and many modules call, by the name it has on the core. The rest is asked of its object.
DOORS = {
    "sessions": "ensure_token_files principal login_code session",
    "crew": "_agents members _member save_member remove_member set_crew set_decide_from _roster",
    "work": "start_team start_task say _new_room cancel",
    "conversations": "_thread family thread conversation say_in_thread rename _web set_web set_access forget delete_room prune",
    "questions": "_open_questions _ask",
    "runs": "_begin _queue advance slept expire",
    "turns": "claim writing prepare started session_named tell_live limits_seen turn_tree finish_turn interrupted recover",
    "seat_tools": "message_teammate may_message_now ask_user submit_result unasked record_refusal",
    "toolasks": "ask_for_tool",
    "reading": "rooms room status result transcript _final models state wait events",
    "posts": "share_room _deliver _speak deliveries settle",
}


def _highest(*doors: str) -> str:
    return max(doors, key=("owner", "web", *CHATS).index)


class Core:
    def __init__(self, db: DB, adapters=None):
        self.db = db
        self.adapters = adapters or clis
        self.signals: dict[int, threading.Event] = {}   # running turn -> its cancel event, set by the scheduler
        self.holding: dict[int, str] = {}               # running turn -> the folder in which it may change files
        self.closing = False                            # ends every wait at shutdown
        self.files, self.steps, self.approvals = Files(self), Steps(self), Approvals(self)
        self.skills, self.giving, self.memory, self.recall = Skills(self), Giving(self), Memory(self), Recall(self)
        self.accounts = Accounts(self)
        self.programs = Programs(self)
        self.routines, self.search, self.states = Routines(self), Search(self), States(self)
        self.groups, self.tasks, self.peers = Groups(self), Tasks(self), Peers(self)
        self.organizations = Organizations(self)
        self.reviews = Reviews(self)
        self.allowances = Allowances(self)
        self.proposals, self.terminal = Proposals(self), Terminal(self)
        self.checks, self.pulls, self.pull_watch = ProjectChecks(self), Pulls(self), PullWatch(self)
        self.links, self.shelf, self.editing = Links(self), Shelf(self), Editing(self)
        self.pictures = Pictures(self)
        self.sessions, self.crew, self.conversations = Sessions(self), Crew(self), Conversations(self)
        self.work, self.questions, self.runs, self.lasting = Work(self), Questions(self), Runs(self), Lasting(self)
        self.turns, self.seat_tools = Turns(self), SeatTools(self)
        self.reading, self.posts, self.backs = Reading(self), Posts(self), Backs(self)
        self.branches, self.yours = Branches(self), Yours(self)
        self.waiting, self.toolasks, self.github_in = Waiting(self), ToolAsks(self), GitHubIn(self)
        self.backups, self.upkeep = Backups(self), Upkeep(self)
        self.earlier = Earlier(self)
        self.live: dict[int, dict] = {}                 # running turn -> the answer as far as it is written: {"n", "text"}
        for part, names in DOORS.items():
            for name in names.split():
                setattr(self, name, getattr(getattr(self, part), name))
        self.pictures.begin()

    # ---- what a caller may see and do ------------------------------------------------------------------

    def _allow(self, p: Principal, *scopes: str) -> None:
        if p.scope not in scopes:
            raise Refused("not_allowed", f"A {p.scope} token cannot do this.", 403)

    def _turn(self, p: Principal) -> dict:
        turn = self.db.one("SELECT * FROM main.turns WHERE id=?", p.turn)
        if not turn or turn["state"] != "running":
            raise Refused("turn_over", "This turn has ended, so its tools no longer work.", 409)
        return turn

    def _run(self, run_id: int) -> dict:
        run = self.db.one("SELECT * FROM main.runs WHERE id=?", run_id)         # also one that was set aside: approvals, routines and others name it
        return {**run, "seats": json.loads(run["seats"]), "policy": json.loads(run["policy"]), "flow": json.loads(run["flow"] or "null")}

    def _latest(self, room: str) -> dict | None:
        run_id = self.db.value("SELECT max(id) FROM runs WHERE room=?", room)
        return self._run(run_id) if run_id else None

    def _active(self, room: str) -> dict | None:
        run = self._latest(room)
        return run if run and run["state"] in ACTIVE else None

    def _door(self, p: Principal) -> str:
        """The front door this work came in by. A lead acts for the door of its own run."""
        return self._run(self._turn(p)["run"])["policy"]["door"] if p.scope == "lead" else p.scope

    def _visible(self, p: Principal, room: dict) -> bool:
        if p.scope == "seat":
            return room["id"] == p.room
        door = self._door(p)
        if door in CHATS:
            own = p.scope == "lead" and p.room in (room["id"], room["parent_room"])
            if own or self._chat(room) == door:
                return True
            above = room["parent_room"] and self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"])
            return bool(above) and above["shared"] == TOLD and self._chat(above) == door      # told what waits: also what a team of it asks
        return True

    @staticmethod
    def _home(room: dict) -> str | None:
        """The chat app that holds the thread of a room, also when it is not shown there now."""
        return room["shared_door"] or (room["origin"] if room["origin"] in CHATS else None)

    def _chat(self, room: dict) -> str | None:
        """The chat app a room is shown in. No other one may see it."""
        return self._home(room) if room["shared"] or room["origin"] in CHATS else None

    def read_by_others(self, room: dict) -> bool:
        """Do people besides the owner read what is answered here? So it is in a channel."""
        top = self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else room
        mine = config.PRIVATE.get(self._chat(top or room))
        return bool(mine and top["origin_ref"] and not top["origin_ref"].startswith(mine))

    def _room(self, p: Principal, room_id) -> dict:
        room = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        aside = None if room else self.db.one("SELECT * FROM main.rooms WHERE id=?", room_id)
        if aside and self._visible(p, aside):
            raise Refused("set_aside", "The person went back to a point before this work began, so it does not count any more.", 404)
        if not room or not self._visible(p, room):  # the same words, so that nothing is revealed
            raise Refused("not_found", f"No room {room_id!r}.", 404, next="`list_teams` shows the rooms.")
        return room

    def _seats(self, room: str) -> list[dict]:
        return self.db.all("SELECT * FROM seats WHERE room=? ORDER BY position", room)

    # ---- what may be changed, and from where -----------------------------------------------------------

    def grant(self, project: str, door: str, write: bool = True, hours: float = 8) -> dict:
        if project not in config.load()["projects"]:
            raise Refused("unknown_project", f"No project {project!r} in the config.", 404, config.load()["projects"])
        if door not in ("web", *CHATS):
            raise Refused("invalid", f"No door {door!r}.", allowed=("web", *CHATS))
        expires = time.time() + hours * 3600
        with self.db.tx():
            self.db.run("INSERT OR REPLACE INTO grants VALUES (?,?,?,?)", project, door, int(write), expires)
        return {"project": project, "door": door, "write": write, "expires": expires}

    def revoke(self, project: str, door: str) -> int:
        with self.db.tx():
            return self.db.run("DELETE FROM grants WHERE project=? AND door=?", project, door).rowcount

    def grants(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM grants WHERE expires>? ORDER BY project, door", time.time())
        return [{**row, "write": bool(row["write"])} for row in rows]

    def _may_write(self, door: str, project: str | None) -> bool:
        return door == "owner" or bool(self.db.one(
            "SELECT 1 FROM grants WHERE project=? AND door=? AND write=1 AND expires>?", project, door, time.time()))

    def _policy(self, door: str, project: str | None, access: str | None = None, phone: bool = False) -> dict:
        """The rules of a run. `access` is the person's choice; without one, a door may do what a grant allows. What a phone
        asks for never changes files without a yes for each change."""
        if door in CHATS and access == "ask" and door not in self._setting("decide_from", []):
            access = None                 # nobody could say yes there
        if access in ("ask", *LOOSER):
            return {"door": door, "write": True, "ask": True, **({"mode": access} if access in LOOSER and door == "web" and not phone else {})}
        write = access != "read" and self._may_write(door, project)
        return {"door": door, "write": write, **({"ask": True} if write and phone else {})}

    def _usual_access(self, door: str, project: str | None) -> str | None:
        """In a chat app from which the person may decide, changes are possible and each one is asked for."""
        return "ask" if door in CHATS and project and not self._may_write(door, project) and door in self._setting("decide_from", []) else None

    @staticmethod
    def _under(policy: dict, above: dict) -> dict:
        """The rules of work that a lead gives, or goes on with: never more than the run of the lead has."""
        write = bool(policy["write"] and above["write"])
        door = _highest(policy["door"], above["door"])
        return {**{k: v for k, v in policy.items() if k not in ("ask", "mode")}, "door": door, "write": write,
                **({"ask": True} if write and (policy.get("ask") or above.get("ask")) else {}),
                **({"mode": policy["mode"]} if write and policy.get("mode") and policy["mode"] == above.get("mode") and door == "web" else {})}

    @staticmethod
    def _asking(write: bool, policy: dict) -> dict:
        """What of the asking in the rules of a run goes to the work that it starts: that every change needs a yes, and the mode of it."""
        return {**({"ask": True} if write and policy.get("ask") else {}), **({"mode": policy["mode"]} if write and policy.get("ask") and policy.get("mode") else {})}

    def _restrict(self, run: dict, door: str, phone: bool = False) -> None:
        """Bring the rest of a run under the rules of everyone who had a say in it, as they are now: each door, a phone, and the
        run of the lead that it works for."""
        old = run["policy"]
        room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        project = self._project(room)
        above = self._run(run["parent_run"])["policy"] if run["parent_run"] else old
        doors = (door, old["door"], above["door"])
        highest = _highest(*doors)
        seats = self._seats(room["id"])
        asked = bool(old.get("ask") or above.get("ask"))
        silent = (asked or phone) and highest in CHATS and highest not in self._setting("decide_from", [])     # nobody could say yes there
        without = None if asked else next((d for d in doors if not self._may_write(d, project)), None)
        loose = None if asked else self._loose(highest, seats)
        mute = next((s["name"] for s in seats if (asked or phone) and s["write"] and not self._can_ask(s["harness"])), None)
        new = {**{k: v for k, v in old.items() if k not in ("ask", "mode")}, "door": highest,
               "write": bool(old["write"] and above["write"] and not (silent or without or loose or mute))}
        if new["write"] and (asked or phone):
            new["ask"] = True
        if new.get("ask") and old.get("mode") and old["mode"] == above.get("mode", old["mode"]) and highest == "web" and not phone:
            new["mode"] = old["mode"]       # a phone or a chat app that took part brings it back to asking for everything
        if above.get("web") is False:       # a routine that does not read the web: nobody it hands work to does
            new["web"] = False
        if new == old:
            return
        if old["write"] and any(s["write"] for s in seats):
            why = (f"There is no write grant for {without} here (any more)" if without else self._confined_only(loose, highest).message[:-1] if loose else
                   f"Every change here needs a yes, and {highest} cannot give it" if silent else
                   f"Every change here needs a yes, and {mute} cannot ask for it" if mute else "The conversation that asked for this may not change files any more")
            if not new["write"]:
                self._message(room["id"], run["id"], "openteam", "notice", f"{why}: the rest of this run is read-only.")
            elif phone and not asked:
                self._message(room["id"], run["id"], "openteam", "notice", "A phone took part in this run, so from now on every change needs your yes.")
            elif new["write"] and old.get("mode") and not new.get("mode"):
                self._message(room["id"], run["id"], "openteam", "notice", "Another door took part in this run, so from now on every change and every command needs your yes.")
        if old["door"] not in CHATS and highest in CHATS and any(s["web"] for s in seats):
            self._message(room["id"], run["id"], "openteam", "notice",
                          f"The rest of this run cannot read the web, because {highest} took part in it.")
        run["policy"] = new
        self.db.update("runs", run["id"], policy=json.dumps(run["policy"]))

    def _access(self, p: Principal, access, project: str | None, now: str | None = None) -> str | None:
        """Check what the person chose on the page. `now` is what the conversation has already."""
        if access is None:
            return None
        if access not in ACCESS:
            raise Refused("invalid", f"No access {access!r}.", allowed=ACCESS)
        if p.device and access not in ("read", "ask", now):
            raise Refused("only_here", "Allowing changes to files is done on the computer that OpenTeam runs on.", 403)
        if access in LOOSER and (p.device or p.scope != "web"):       # on the page of this computer, typed by the person: no phone, chat app, agent or script
            raise Refused("only_here", "Asking less is chosen on the page of the computer that OpenTeam runs on.", 403)
        if access == "write" and not self._may_write(p.scope, project):
            raise self._no_grant(p.scope, project)
        return access

    def _can_ask(self, harness: str) -> bool:
        return self.adapters.asks(harness)

    def _no_grant(self, door: str, project: str | None) -> Refused:
        return Refused("no_write_grant", f"Changing files from {door} is not allowed for "
                       f"{'project ' + project if project else 'a folder that is not a configured project'}.", 403,
                       next=f"On the machine itself: openteam grant --project {project or 'NAME'} --write "
                            f"--door {door} --expires 8h")

    def _asks_beyond(self, door: str, harness: str) -> bool:
        """No sandbox keeps this one in the folder, but it can ask. So where changes are allowed it edits the files of the project by
        itself, and asks before each command and everything else."""
        return (door != "owner" and not self.adapters.writes_confined(harness) and self._can_ask(harness)
                and (door not in CHATS or door in self._setting("decide_from", [])))

    def _loose(self, door: str, seats) -> str | None:
        """The writing seat that `door` may not have. With all rights of the user it could run `openteam grant` itself."""
        return next((s["name"] for s in seats if s["write"] and door != "owner"
                     and not self.adapters.writes_confined(s["harness"]) and not self._asks_beyond(door, s["harness"])), None)

    def _held_back(self, door: str, policy: dict, seat: dict) -> str | None:
        """Why this seat may not change files, although the conversation allows changes."""
        if self.adapters.outside(seat["harness"]):
            return "it is on another computer and changes nothing here."
        if policy.get("ask"):
            return None if self._can_ask(seat["harness"]) else "it cannot ask you before it changes something."
        return self._confined_only(seat["name"], door).message if self._loose(door, [{**seat, "write": True}]) else None

    def _confined_only(self, name: str, door: str) -> Refused:
        confined = [h for h in self.adapters.available() if self.adapters.writes_confined(h)]
        return Refused("writer_not_confined", f"{name} may not change files for {door}: nothing would keep it in the project "
                       "folder.", 403, next="Give `write` to a seat that works in a sandbox"
                       f"{' (' + ', '.join(confined) + ')' if confined else ''}, or start the work on the computer.")

    # ---- where work may be done ------------------------------------------------------------------------

    def _folder(self, p: Principal, cwd, project) -> tuple[str, str | None]:
        projects = config.load()["projects"]
        if project:
            if project not in projects:
                raise Refused("unknown_project", f"No project {project!r}.", 404, projects,
                              "Projects are named in config.toml on the machine.")
            cwd = projects[project]
        elif p.scope != "owner":
            raise Refused("project_required", "Name a configured project; a path is not accepted here.", 403
                          if cwd else 400, projects)
        elif not cwd:
            raise Refused("cwd_required", "No working folder was given.", next="Pass an absolute `cwd`.")
        path = Path(str(cwd)).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise Refused("bad_folder", f"{cwd} is not an existing absolute folder.")
        path, user = path.resolve(), Path.home().resolve()
        if any(path.is_relative_to(Path(system).resolve()) for system in SYSTEM):
            raise Refused("bad_folder", f"{path} belongs to the system.", next="Choose the project's own folder.")
        if any(_same(path.joinpath(*user.parts[i:]), user) for i in range(1, len(user.parts) + 1)):
            raise Refused("bad_folder", f"{path} is too wide: it is, or contains, the home folder.",
                          next="Choose the project's own folder.")
        below = next((i for i, parent in enumerate(path.parents) if _same(parent, user)), -1) + 1
        if below and any(x.startswith(".") for x in path.parts[-below:]):
            raise Refused("bad_folder", "Hidden folders in the home folder are not allowed.")
        self._readable(str(path))
        for name, folder in projects.items():
            if not project and Path(str(folder)).expanduser().resolve() == path:
                project = name
        return str(path), project

    @staticmethod
    def _readable(folder: str) -> None:
        reason = blocked(folder)
        if reason:
            raise Refused("folder_blocked", reason, 503, next=BLOCKED_NEXT)

    def _project(self, room: dict) -> str | None:
        """The configured project a room works in, by its folder: names in the config may change."""
        if projects.is_copy(room["cwd"]):
            return room["project"] if room["project"] in config.load()["projects"] else None
        for name, folder in config.load()["projects"].items():
            if str(Path(str(folder)).expanduser().resolve()) == room["cwd"]:
                return name
        return None

    # ---- answering a request once ----------------------------------------------------------------------

    def _seen(self, p: Principal, request_id) -> bool:
        """Was this request answered already? Then nothing that lies outside the database may be done for it again."""
        return bool(request_id and self.db.one("SELECT 1 FROM requests WHERE source=? AND external_id=?",
                                               f"turn:{p.turn}" if p.turn else p.scope, str(request_id)))

    def _once(self, p: Principal, request_id, action, starts: bool = True) -> dict:
        """Run `action` in one transaction, or return what the same request returned before."""
        source = f"turn:{p.turn}" if p.turn else p.scope
        with self.db.tx():
            if p.scope == "lead" and starts:  # its calls carry no request id, and its turn may run again after a crash
                request_id = request_id or secrets.token_hex(8)
                before = self.db.all("SELECT result FROM requests WHERE source=? AND at<?", source, self._turn(p)["started"])
                if before:
                    return {"already_started": [json.loads(row["result"]) for row in before],
                            "next": "An earlier attempt at this turn did this already, so nothing was started now. "
                                    "End your turn; you are woken with the result."}
            if request_id:
                seen = self.db.one("SELECT result FROM requests WHERE source=? AND external_id=?", source, str(request_id))
                if seen:
                    return json.loads(seen["result"])
            result = action()
            if request_id:
                self.db.insert("requests", source=source, external_id=str(request_id), result=json.dumps(result),
                               at=time.time())
            return result

    # ---- writing rows ----------------------------------------------------------------------------------

    def _setting(self, name: str, default=None):
        found = self.db.value("SELECT value FROM settings WHERE name=?", name)
        return default if found is None else json.loads(found)

    def _set(self, name: str, value) -> None:
        self.db.run("INSERT OR REPLACE INTO settings VALUES (?,?)", name, json.dumps(value))

    def _event(self, kind: str, room: str, run: int | None, data: dict) -> None:
        self.db.insert("events", room=room, run=run, type=kind, data=json.dumps(data), at=time.time())

    def _message(self, room: str, run: int | None, sender: str, kind: str, text: str, to=(), *, turn=None,
                 reply_to=None, ref_run=None, summary=None, files=None, options=None) -> int:
        seq = self.db.insert("messages", room=room, run=run, turn=turn, sender=sender, recipients=json.dumps(list(to)),
                             kind=kind, reply_to=reply_to, ref_run=ref_run, text=redact(text),
                             summary=redact(summary) if summary else None, at=time.time(), files=json.dumps(files) if files else None,
                             options=json.dumps(options) if options else None)
        self.db.update("rooms", room, updated=time.time())
        row = self._messages("seq=?", seq)[0]
        self._event("notice" if kind in ("notice", "refused") else "message", room, run, row)
        return seq

    def _messages(self, where: str, *args, limit: int = -1) -> list[dict]:
        rows = self.db.all(f"SELECT * FROM messages WHERE {where} ORDER BY seq LIMIT ?", *args, limit)
        for row in rows:
            row["recipients"] = json.loads(row["recipients"])
            for key in ("files", "options"):
                row[key] = json.loads(row[key]) if row[key] else None
            for key in ("summary", "ref_run", "files", "options", "aside", "copied"):
                if row[key] is None:
                    del row[key]
        return rows

    def _turn_state(self, turn_id: int, state: str, **values) -> None:
        if state not in ("queued", "running"):
            values["ended"] = time.time()
            self.db.run("DELETE FROM tokens WHERE turn=? AND scope!='desk'", turn_id)       # there it is the number of a question
        if state != "running":
            self.live.pop(turn_id, None)
            self.approvals.void(turn_id)
            self.steps.close(turn_id, "stopped" if state in ("cancelled", "timeout", "lost", "interrupted") else "done")
        self.db.update("turns", turn_id, state=state, **values)
        turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
        self._event("turn", turn["room"], turn["run"], {
            "turn": turn_id, "seat": turn["seat"], "state": state, "attempt": turn["attempt"], "model": turn["model"],
            "usage": json.loads(turn["usage"] or "{}"), "error": turn["error"]})

    def _run_state(self, run: dict, state: str, extra: dict | None = None, **values) -> None:
        if run["state"] == state and not extra and not values:
            return
        run["state"] = state
        self.db.update("runs", run["id"], state=state, **values)
        self._event("run", run["room"], run["id"], {"run": run["id"], "state": state, **(extra or {})})


def open_core(path: Path | None = None) -> Core:
    return Core(DB(path or config.home() / "openteam.db"))
