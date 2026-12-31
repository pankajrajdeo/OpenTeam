"""Two ways from one point: a branch of a conversation, how the two compare, and keeping what came of the branch.

A branch is a conversation of its own. It holds the messages up to the point (`messages.copied` is the number of the original), its members go on
in copies of their sessions, and it works in a separate copy of the project with the files of the point. Nothing of the original changes, and
nothing that was handed out, sent or still under way there is taken along. `rooms.start` is the commit with which its files began.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from contextlib import ExitStack
from pathlib import Path

from ..projects import folders, states
from ..projects.links import REVIEW, strange
from ..system import config
from ..system.callers import shown_name
from ..system.routes import route
from .backs import clock, marks, refuse

DONE_THERE = ("This is a branch of the conversation that you know, begun at this point. What you or others did there later is not known here. What was handed out, "
              "begun or sent there stays there: do not hand out the same tasks, start the same room or send the same thing again, unless the person asks for it here.")
MOVED = "You now work in {new}. Where you remember {old}, use the same place under {new}, and never read or change {old}."
SAID = 1500              # characters of the last answer in a comparison
PATCH = 200_000


def joined(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))


class Branches:
    def __init__(self, core):
        self.core, self.db, self.backs = core, core.db, core.backs

    # ---- a new branch ----------------------------------------------------------------------------------

    def _source(self, p, room_id: str, seq, before) -> dict:
        """The point. One in the part that a branch took over lies in the conversation that it came from: only there is it known what everybody knew then."""
        point = self.backs._point(p, room_id, seq, before)
        for _ in range(20):
            if "copied" not in point["said"]:
                return point
            if point["said"]["copied"] < 0:      # brought in from an earlier session of a program (earlier.py)
                raise refuse("not_found", "This was brought in from an earlier session, so no branch can begin here.", 400, next="Begin it at a later answer.")
            old = self.db.one("SELECT * FROM messages WHERE seq=?", point["said"]["copied"])
            if not old or not self.db.one("SELECT 1 FROM rooms WHERE id=?", old["room"]):
                raise refuse("not_found", "The conversation that this came from is gone, or went back to before this. So no branch can begin here.", 404,
                             next="Begin it at a later answer.")
            point = self.backs._point(p, old["room"], **{"seq" if seq is not None else "before": old["seq"]})
        raise refuse("not_found", "There is no such place.", 404)

    def branch(self, p, room_id: str, *, seq=None, before=None, request_id=None) -> dict:
        core = self.core
        core._allow(p, "web")
        if core._seen(p, request_id):
            return core._once(p, request_id, dict)
        point = self._source(p, room_id, seq, before)
        later = self.backs._later(point)
        tasks = {t["child_room"] for t in self.db.all("SELECT child_room FROM main.tasks WHERE child_room IS NOT NULL")}
        rooms = [r for r in later["stay"] if r["id"] not in tasks or r["id"] == point["room"]["id"]]         # a task and its copy stay where it was given
        places, why = {}, None
        try:
            for room in rooms:
                if room["cwd"] not in places:
                    places[room["cwd"]], late = self._place(room, point, later)
                    why = why or late
            return core._once(p, request_id, lambda: self._make(point, later, rooms, places, why))
        except BaseException:
            for place in places.values():
                if place["start"]:
                    folders.forget_copy(place["cwd"])
            raise

    def _place(self, room: dict, point: dict, later: dict) -> tuple[dict, str | None]:
        """Where a branch of this room works: a separate copy with the files of the point, and why it has other files, if so."""
        here = {**{k: room[k] for k in ("cwd", "branch", "base")}, "start": None}
        if folders.is_copy(room["cwd"]) and not Path(room["cwd"]).is_dir():
            raise refuse("copy_gone", f"The separate copy of this conversation was removed, so no branch can begin from it. Its work is on the branch {room['branch']}.")
        top = folders.top_of(room["cwd"]) if room["cwd"] != self.core.work._own_folder() else ""
        if not top:
            return here, None
        after = [t["id"] for t in later["turns"]]
        first = self.db.one(f"SELECT * FROM edits WHERE folder=? AND (turn IN ({marks(after)}) OR at>?) AND NOT (seat IS '{states.HAND}' AND before IS NULL) ORDER BY id LIMIT 1", top, *after, point["at"])
        why = first["why"] if first and not first["before"] else None if first else self.backs._changes(point)["why"]
        start, not_now = states.start_of(top, first["before"] if first else None)
        if not start:
            return here, None
        words = (f"Its files are as committed, because {not_now}." if not_now else
                 f"Its files are as they are now, because the state of that time was not kept: {why.rstrip('.')}." if why else None)
        own = config.load()["projects"].get(room["project"])
        folder = str(Path(str(own)).expanduser().resolve()) if own and folders.is_copy(room["cwd"]) and Path(str(own)).expanduser().is_dir() else room["cwd"]        # not a copy named after a copy
        cwd, branch, base = folders.make_copy(folder, room["base"], self._plain(room["name"]), start, f"{REVIEW}{secrets.token_hex(3)}" if strange(room) else None, own=not strange(room))
        return {"cwd": cwd, "branch": branch, "base": base, "start": start}, words

    @staticmethod
    def _plain(name: str) -> str:
        return re.sub(r"^Branch(?: \d+)?: ", "", name)

    def _name(self, name: str) -> str:
        plain, number = self._plain(name), 1
        while True:
            new = f"Branch{f' {number}' if number > 1 else ''}: {plain}"[:80]
            if not self.db.one("SELECT 1 FROM main.rooms WHERE name=?", new):
                return new
            number += 1

    def _make(self, point: dict, later: dict, rooms: list[dict], places: dict, why: str | None) -> dict:
        """The rows of the new conversation. The caller holds the transaction."""
        core, now, s = self.core, time.time(), point["seq"]
        ids = {r["id"]: "r-" + secrets.token_hex(4) for r in rooms}
        talk, hours = "web:" + secrets.token_hex(8), self.db.value(f"SELECT max(hours) FROM rooms WHERE id IN ({marks(later['ids'])})", *later["ids"])
        for r in rooms:
            parent = ids.get(r["parent_room"])
            self.db.insert("rooms", **{**r, **places[r["cwd"]], "id": ids[r["id"]], "name": r["name"] if parent else self._name(r["name"]), "parent_room": parent, "talk": None if parent else talk,
                                       "origin": "web", "origin_ref": None, "shared": 0, "shared_door": None, "created": now, "updated": now, "hours": hours,
                                       **dict.fromkeys(("archived", "pinned", "checked", "pull_text", "aside")), "branch_of": r["id"], "branch_seq": s})
        new = self._messages(ids, s)
        moves = {(r["id"], seat["name"]): self._seat(r, seat, places[r["cwd"]], ids[r["id"]], new, later) for r in rooms for seat in core._seats(r["id"])}
        words = self._words(point, rooms, places, moves, why)
        for r in rooms:
            core._message(ids[r["id"]], None, "openteam", "notice", words)
            core._event("room", ids[r["id"]], None, {"room": ids[r["id"]], "state": "created"})
        core._event("room", point["room"]["id"], None, {"room": point["room"]["id"], "state": "branched"})
        top = next((r for r in rooms if r["lead"]), next(r for r in rooms if r["id"] == point["room"]["id"]))
        return {"room": ids[top["id"]], "name": self.db.value("SELECT name FROM rooms WHERE id=?", ids[top["id"]]), "words": words}

    def _messages(self, ids: dict, s: int) -> dict[int, int]:
        gone = {n for b in self.db.all(f"SELECT data FROM backs WHERE state='done' AND room IN ({marks(ids)})", *ids) for n in json.loads(b["data"]).get("seqs", ())}
        new: dict[int, int] = {}
        for m in self.db.all(f"SELECT * FROM messages WHERE room IN ({marks(ids)}) AND seq<=? ORDER BY seq", *ids, s):
            if m["seq"] not in gone:          # that the person went back there says nothing here
                old = m.pop("seq")
                new[old] = self.db.insert("messages", **{**m, "room": ids[m["room"]], "run": None, "turn": None, "ref_run": None, "reply_to": new.get(m["reply_to"]), "copied": old})
        return new

    def _seat(self, room: dict, seat: dict, place: dict, there: str, new: dict[int, int], later: dict) -> dict:
        """A member in the branch: with all it knew at the point, or fresh. What it had been given there is not given to it once more."""
        move, born, read = self.backs._move(room, seat, later["turns"], branch=True), None, 0
        if move["move"] == "copy":
            read = max((n for old, n in new.items() if old <= move["read"]), default=0)
            born = {**move["copy"], "read": read, "had": [new[n] for n in move["had"] if n in new]}
        moved = MOVED.format(new=place["cwd"], old=room["cwd"]) if place["cwd"] != room["cwd"] else ""
        self.db.insert("seats", **{**seat, "room": there, "session_id": None, "session_key": None, "last_seq_seen": read, "born": json.dumps(born) if born else None,
                                   "copy_of": json.dumps({**move["copy"], "note": f"{DONE_THERE} {moved}".strip()}) if born else None})
        return move

    def _words(self, point: dict, rooms: list[dict], places: dict, moves: dict, why: str | None) -> str:
        """The line at the beginning of a branch, for the person and for its members."""
        was = next((r for r in rooms if r["lead"]), point["room"])["name"]
        own = any(p["start"] for p in places.values())
        copy = list(dict.fromkeys(shown_name(seat) for (_, seat), m in moves.items() if m["move"] == "copy"))
        fresh = {shown_name(seat): m["why"] for (_, seat), m in moves.items() if m["move"] == "fresh"}
        return " ".join(filter(None, [
            f"This is a branch of “{was}”, begun {point['words']}.".replace("'s ", "’s "),
            "It has a copy of the project of its own, with the files as they were then." if own and not why else f"It has a copy of the project of its own. {why}" if own else
            "Both conversations change the same files, because only a git repository can have separate copies." if any(r["cwd"] != self.core.work._own_folder() for r in rooms) else None,
            f"{joined(copy)} {'remember' if len(copy) > 1 else 'remembers'} everything up to here." if copy else None,
            *(f"{name} starts fresh and reads it, because {reason}." for name, reason in fresh.items()),
            "What was handed out or sent there is not done again here."]))

    def leave(self, rooms: list[str]) -> None:
        """These rooms are deleted for good. The files that a branch still shows go on to it, and no state of a deleted branch is kept. The caller holds the transaction."""
        for m in self.db.all(f"SELECT m.room, m.files FROM main.messages m JOIN main.rooms r ON r.id=m.room WHERE r.branch_of IN ({marks(rooms)}) AND r.id NOT IN ({marks(rooms)}) "
                             "AND m.copied IS NOT NULL AND m.files IS NOT NULL", *rooms, *rooms):
            for one in json.loads(m["files"]):
                self.db.run(f"UPDATE files SET room=? WHERE id=? AND room IN ({marks(rooms)})", m["room"], one["id"], *rooms)
        for r in self.db.all(f"SELECT id, cwd FROM main.rooms WHERE start IS NOT NULL AND id IN ({marks(rooms)})", *rooms):
            if Path(r["cwd"]).is_dir():
                folders.git(r["cwd"], "update-ref", "-d", states.kept_ref(r["id"]))

    # ---- what the page shows ---------------------------------------------------------------------------

    def of(self, room_ids: list[str]) -> dict:
        """From which conversation this one is a branch, and which branches it has itself."""
        here = marks(room_ids)
        mine = self.db.one(f"SELECT r.*, o.name AS was FROM rooms r JOIN rooms o ON o.id=r.branch_of WHERE r.id IN ({here}) ORDER BY r.lead DESC, r.created LIMIT 1", *room_ids)
        out: dict = {"branch": None, "branches": []}
        if mine:
            told = self.db.all(f"SELECT min(seq) AS seq FROM messages WHERE room IN ({here}) AND copied IS NULL AND sender='openteam' AND room IN (SELECT id FROM rooms WHERE branch_of IS NOT NULL) "
                               "GROUP BY room ORDER BY 1", *room_ids)
            out["branch"] = {"of": mine["branch_of"], "name": mine["was"], "notices": [t["seq"] for t in told], "files": bool(mine["start"])}
        for r in self.db.all(f"SELECT * FROM rooms WHERE branch_of IN ({here}) AND parent_room IS NULL ORDER BY lead DESC, created", *room_ids):
            ours = self.core.family(r["id"])
            if not any(b["room"] in ours for b in out["branches"]):
                began = self.db.value(f"SELECT max(copied) FROM messages WHERE room IN ({marks(ours)})", *ours)
                out["branches"].append({"room": r["id"], "name": r["name"], "at": r["created"], "seq": began or r["branch_seq"], "files": bool(r["start"]), "archived": bool(r["archived"])})
        return out

    # ---- comparing the two -----------------------------------------------------------------------------

    def _pairs(self, p, room_id: str) -> tuple[list[dict], list[tuple[dict, dict]]]:
        """The rooms of the branch that `room_id` belongs to, and each of them that has one beside it in the original."""
        core = self.core
        core._allow(p, "web")
        core._room(p, room_id)
        ours = [self.db.one("SELECT * FROM rooms WHERE id=?", i) for i in core.family(room_id)]
        pairs = [(r, o) for r in ours if r["branch_of"] and (o := self.db.one("SELECT * FROM rooms WHERE id=?", r["branch_of"]))]
        if not pairs:
            raise refuse("not_found", "This conversation is not a branch, or the one that it came from is gone.", 404)
        return ours, pairs

    @staticmethod
    def _tops(mine: dict, old: dict) -> tuple[str, str]:
        """The folders of the original and of the branch, when both are there and can be compared."""
        both = mine["start"] and Path(old["cwd"]).is_dir() and Path(mine["cwd"]).is_dir()
        return (folders.top_of(old["cwd"]), folders.top_of(mine["cwd"])) if both else ("", "")

    def _look(self, p, room_id: str) -> dict:
        """The two beside each other: what each did since the point, and what keeping the branch would do."""
        ours, pairs = self._pairs(p, room_id)
        theirs = self.core.family(pairs[0][1]["id"])
        s = max(r["branch_seq"] for r, _ in pairs)
        at = self.db.value("SELECT at FROM main.messages WHERE seq<=? ORDER BY seq DESC LIMIT 1", s) or 0
        out = {"pairs": pairs, "ours": [r["id"] for r in ours], "theirs": theirs, "seq": s, "at": at, "folders": [], "files": [], "why": None, "unfit": []}
        for mine, old in pairs:
            top, copy = self._tops(mine, old)
            if top and top not in [f["top"] for f in out["folders"]]:
                self._weigh(out, mine, old, top, copy)
        if not out["folders"]:
            out["why"] = "Both conversations change the same files, so there is nothing to choose between." if not pairs[0][0]["start"] else "One of the two folders is gone, so their files cannot be compared."
        return out

    def _weigh(self, out: dict, mine: dict, old: dict, top: str, copy: str) -> None:
        changes = self.backs._changes({"room": old, "seq": mine["branch_seq"], "at": out["at"]})
        rows = changes["folders"].get(top, {}).get("rows", [])
        (now, no), (then, nor) = folders.state(top, states.SAVE_S), folders.state(copy, states.SAVE_S)
        out["why"] = out["why"] or changes["why"] or (None if now and then else f"The files cannot be compared: {no if not now else nor}.")
        folder = {"top": top, "copy": copy, "mine": mine, "old": old, "now": now, "then": then}
        out["folders"].append(folder)
        if not now or not then:
            return
        out_of = [(e["after"], e["before"]) for e in reversed(rows)] if not changes["why"] else []
        without = states.fit(top, now, out_of)[0] if out_of else now
        folder["changes"] = [*out_of, (mine["start"], then)]
        folder["target"], unfit = states.fit(top, now, folder["changes"])
        out["unfit"] += unfit
        there, here, apart = folders.counts(top, without, now), folders.counts(top, mine["start"], then), folders.counts(top, now, then)
        out["files"] += [{"name": n, "original": there.get(n), "branch": here.get(n), "same": n not in apart, "stuck": n in unfit} for n in sorted({*there, *here})]

    def _side(self, rooms: list[str], after: int) -> dict:
        """What became of the conversation on one side since the point."""
        top = self.db.one(f"SELECT * FROM rooms WHERE id IN ({marks(rooms)}) ORDER BY lead DESC, created LIMIT 1", *rooms)
        said = self.db.one(f"SELECT * FROM messages WHERE room IN ({marks(rooms)}) AND seq>? AND copied IS NULL AND kind='answer' AND sender!='human' ORDER BY seq DESC LIMIT 1", *rooms, after)
        who = self.db.all(f"SELECT DISTINCT sender FROM messages WHERE room IN ({marks(rooms)}) AND seq>? AND copied IS NULL AND kind='answer' AND sender!='human'", *rooms, after)
        return {"room": top["id"], "name": top["name"], "who": [w["sender"] for w in who], "work": self.backs._busy({"ids": rooms}),
                "last": said and {"sender": said["sender"], "at": said["at"], "text": said["text"][:SAID], "cut": len(said["text"]) > SAID, "seq": said["seq"]}}

    @staticmethod
    def _seen(look: dict) -> str:
        return hashlib.sha256(json.dumps([[f["now"], f["then"]] for f in look["folders"]]).encode()).hexdigest()[:24]

    def lines(self, p, room_id: str, file: str) -> dict:
        """How one file of the branch differs from the one of the original."""
        for top, copy in dict.fromkeys(self._tops(*pair) for pair in self._pairs(p, room_id)[1]):
            (now, _), (then, _) = (folders.state(top, states.SAVE_S), folders.state(copy, states.SAVE_S)) if top else ((None, None), (None, None))
            patch = folders.git(top, "diff", "--no-renames", now, then, "--", f":(literal){file}").stdout if now and then else ""
            if patch:
                return {"name": file, "patch": patch[:PATCH]}
        raise refuse("not_found", "This file is the same in both now, or cannot be read.", 404)

    def compare(self, p, room_id: str) -> dict:
        look = self._look(p, room_id)
        return {"at": look["at"], "original": self._side(look["theirs"], look["seq"]), "branch": self._side(look["ours"], 0), "files": look["files"], "stuck": look["unfit"], "why": look["why"],
                "seen": self._seen(look)}

    # ---- keeping the branch ----------------------------------------------------------------------------

    def keep(self, p, room_id: str, *, seen=None, request_id=None) -> dict:
        """The original gets the files of the branch in place of its own since the point: all of it, or nothing."""
        core, backs = self.core, self.backs
        core._allow(p, "web")
        if core._seen(p, request_id):
            return core._once(p, request_id, dict)
        look = self._look(p, room_id)
        self._idle(look)
        if look["why"]:
            raise refuse("files_stay", f"{look['why']} Nothing was changed.")
        if seen is not None and seen != self._seen(look):
            raise refuse("changed_meanwhile", "The files changed since this was shown. Nothing was changed by this click.", next="Look again.")
        if look["unfit"]:
            raise refuse("does_not_fit", f"Somebody changed the same place in the original by another way: {', '.join(look['unfit'][:8])}. Nothing was changed.",
                         next="Take that change back first, or have the team bring these files over.")
        if not any(f["branch"] for f in look["files"]):
            raise refuse("nothing", "The branch has changed no files, so there is nothing to take over.")
        mine, old = look["pairs"][0]
        lead = next((o for _, o in look["pairs"] if o["lead"]), old)
        branch = next((m for m, o in look["pairs"] if o["id"] == lead["id"]), mine)
        lost = [f["name"] for f in look["files"] if f["original"] and not f["same"]]
        kept = {"words": "", "count": 0, "who": None, "folders": [], "stays": [], "files": [f["name"] for f in look["files"] if not f["same"]], "point": {"sender": "human", "at": look["at"]},
                "with": {"room": branch["id"], "name": branch["name"]}, "branch": [], **{k: [] for k in ("seats", "tasks", "checks", "findings", "runs", "checked", "seqs")}}
        with ExitStack() as holds:
            for f in look["folders"]:
                holds.enter_context(core.states.held(f["top"]))
                holds.enter_context(core.states.held(f["copy"]))
            starts = {f["mine"]["cwd"]: self._save(f) for f in look["folders"]}
            ident = self.db.insert("backs", room=lead["id"], kind="keep", after_seq=look["seq"], data=json.dumps(kept), state="doing", at=time.time())
            try:
                for f in look["folders"]:
                    backs._lay(ident, kept, f["top"], f["old"], f["changes"], f"Kept “{branch['name']}”", f["now"])
                trees = {o["id"]: folders.tree(o["cwd"]) for _, o in look["pairs"]}
                with self.db.tx():
                    self._idle(look)
                    backs.known(trees, kept)
                    self._tell(kept, look, branch, lead, lost)
                    upto = self.db.value("SELECT max(seq) FROM main.messages")
                    for m, _ in look["pairs"]:
                        if m["cwd"] in starts:            # kept once more later, only what is new since now is put in
                            kept["branch"].append([m["id"], m["start"], m["branch_seq"]])
                            self.db.update("rooms", m["id"], start=starts[m["cwd"]], branch_seq=upto)
                    self.db.update("backs", ident, state="done", seq=kept["seqs"][0], data=json.dumps(kept), at=time.time())
                    core._event("back", lead["id"], None, {"room": lead["id"], "back": ident, "state": "done"})
                    return core._once(p, request_id, lambda: {"back": ident, "seq": kept["seqs"][0], "room": lead["id"], "name": lead["name"], "files": kept["files"]})
            except BaseException:
                backs._put_back(ident)
                raise

    def _idle(self, look: dict) -> None:
        for rooms in (look["theirs"], look["ours"]):
            if self.backs._busy({"ids": rooms}):
                name = self.db.value(f"SELECT name FROM rooms WHERE id IN ({marks(rooms)}) ORDER BY lead DESC, created LIMIT 1", *rooms)
                raise refuse("busy", f"The team is still at work in “{name}”. Nothing was changed.", next="Wait for it to finish, or stop it.")

    @staticmethod
    def _save(folder: dict) -> str:
        commit, why = states.save(folder["copy"], states.kept_ref(folder["mine"]["id"]), "Kept in the original")
        if not commit or states.tree_of(folder["copy"], commit) != folder["then"]:
            raise refuse("changed_meanwhile", f"The files of the branch could not be read: {why or 'they changed just now'}. Nothing was changed.", next="Try again.")
        return commit

    def _tell(self, kept: dict, look: dict, branch: dict, lead: dict, lost: list[str]) -> None:
        names = ", ".join(kept["files"][:20]) + (f" and {len(kept['files']) - 20} more" if len(kept["files"]) > 20 else "")
        there = (f"The person kept the branch “{branch['name']}”. Its changes are in the files here now: {names or 'they were the same'}." +
                 (f" What was done here to {', '.join(lost[:20])} since {clock(look['at'])} was taken back for it." if lost else "") + " Read the files again.")
        for _, old in look["pairs"]:
            kept["seqs"].append(self.core._message(old["id"], None, "openteam", "notice", there))
        kept["seqs"].append(self.core._message(branch["id"], None, "openteam", "notice", f"This branch was kept: its changes are in the files of “{lead['name']}” now."))
        self.db.update("rooms", branch["id"], updated=branch["updated"])         # nothing new was said there


@route("POST", r"/api/rooms/([^/]+)/branch", "web", here=True)
def _branch(call, room):
    return call.core.branches.branch(call.p, room, **{k: call.args[k] for k in ("seq", "before", "request_id") if k in call.args})


@route("GET", r"/api/rooms/([^/]+)/compare", "web", here=True)
def _compare(call, room):
    file = call.args.get("file")
    return call.core.branches.lines(call.p, room, str(file)) if file else call.core.branches.compare(call.p, room)


@route("POST", r"/api/rooms/([^/]+)/keep", "web", here=True)
def _keep(call, room):
    return call.core.branches.keep(call.p, room, **{k: call.args[k] for k in ("seen", "request_id") if k in call.args})
