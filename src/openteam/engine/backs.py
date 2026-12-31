"""Going back to a point of a conversation: which member goes back and how, which files, what is set aside, and the way back.

A point lies after an answer or before a message of the person; it is the number S of the last message that still counts. A member goes back
when it had a turn that ended after S: a turn is the only way in which a member hears anything. Its old session is never changed, so
"Undo" gives it that session again. What is set aside keeps its rows, with the number of the `backs` row in `aside`; db.py leaves them out.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from contextlib import ExitStack
from pathlib import Path

from ..crew.joining import commit
from ..crew.tasks import SETTLED
from ..projects import folders, records, states
from ..system.callers import Refused, shown_name
from ..system.routes import route
from .db import LIVE

log = logging.getLogger("openteam")

KINDS = ("both", "talk", "files")
WAIT_S = 10             # for processes to end after "Stop"
ASIDE = ("messages", "turns", "runs", "tasks", "rooms")
BELOW = re.compile(r"\n\n## (?:Earlier in this conversation|What GitHub says)\n.*", re.S)
KNOWS_NOT = "The person went back to this point. What you or others did later does not count, and you do not know it."
PUT_BACK = "The files were put back too."
NOT_BACK = "The files were not put back: they hold later work. Read them before you rely on memory."
SAYS = {"keep": "did nothing since then, stays as it is", "copy": "goes back, and remembers everything up to here",
        "fresh": "starts fresh and reads the conversation up to here", "new": "had not worked yet", "told": "keeps its memory, and is told"}


def refuse(code: str, message: str, status: int = 409, **more) -> Refused:
    return Refused(code, message, status, **more)


def clock(at: float) -> str:
    there, now = time.localtime(at), time.localtime()
    return time.strftime("%H:%M", there) if there[:3] == now[:3] else f"{there.tm_mday} {time.strftime('%B, %H:%M', there)}"


def marks(items) -> str:
    return ",".join("?" * len(items))


class Backs:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- the point, and what lies after it -------------------------------------------------------------

    def _point(self, p, room_id: str, seq=None, before=None, step=None) -> dict:
        self.core._allow(p, "web")
        room = self.core._room(p, room_id)
        if step is not None:
            return self._step(room, step)
        if (seq is None) == (before is None) or not str(seq or before).isdigit():
            raise refuse("invalid", "Name an answer with `seq`, or a message of yours with `before`.", 400)
        found = self.core._messages("seq=? AND room=?", int(seq or before), room_id)
        said = found[0] if found else None
        if not said or (seq is not None and said["kind"] != "answer") or (before is not None and (said["sender"], said["kind"]) != ("human", "ask")):
            raise refuse("not_found", "There is no such place to go back to.", 404)
        whose = shown_name(said["sender"], "the lead")
        words = f"before the person's message of {clock(said['at'])}" if before is not None else f"after {whose}'s answer of {clock(said['at'])}"
        return {"room": room, "seq": said["seq"] - (before is not None), "at": said["at"], "words": words, "said": said}

    def _step(self, room: dict, ident) -> dict:
        """After a step inside a turn. Only the files go back to there: no program can forget the same part of an answer, so the member is told instead."""
        step = self.db.one("SELECT s.* FROM steps s JOIN turns t ON t.id=s.turn WHERE s.id=? AND s.room=? AND s.saved IS NOT NULL", str(ident), room["id"])
        if not step:
            raise refuse("not_found", "The files as this step left them are not kept.", 404)
        edit = self.db.value("SELECT max(id) FROM edits WHERE turn=? AND at<=?", step["turn"], step["started"])
        return {"room": room, "seq": self.db.value("SELECT max(seq) FROM main.messages WHERE at<=? AND copied IS NULL", step["ended"]), "at": step["ended"], "step": step, "edit": edit,
                "words": f"after the step “{step['title'][:80]}” of {clock(step['ended'])}", "said": {"sender": step["seat"], "at": step["ended"]}}

    def _later(self, point: dict, whole: bool = False) -> dict:
        """What lies after the point: its rooms, those that `stay` and those that began later (`gone`), the turns and the runs.
        With `whole`, also what was set aside earlier: the files may still hold it."""
        s, here = point["seq"], "main." if whole else ""
        ours = self.core.family(point["room"]["id"])
        if whole:
            ours += [r["id"] for r in self.db.all(f"SELECT id FROM main.rooms WHERE aside IN (SELECT id FROM backs WHERE room IN ({marks(ours)}))", *ours)]
        rooms = [self.db.one("SELECT * FROM main.rooms WHERE id=?", i) for i in ours]
        first = {r["id"]: self.db.value("SELECT min(seq) FROM main.messages WHERE room=?", r["id"]) or s + 1 for r in rooms}
        gone = [r for r in rooms if r["id"] != point["room"]["id"] and not r["lead"] and (r["aside"] or first[r["id"]] > s)]
        runs = self.db.all(f"SELECT * FROM {here}runs WHERE base_seq>? AND room IN ({marks(ours)}) ORDER BY id", s, *ours)
        begun, turns = {r["id"] for r in runs}, []
        for t in self.db.all("SELECT t.*, (SELECT max(seq) FROM main.messages WHERE turn=t.id AND kind='answer') AS answer, (SELECT max(seq) FROM main.messages WHERE turn=t.id) AS last "
                             f"FROM {here}turns t WHERE t.room IN ({marks(ours)}) ORDER BY t.id", *ours):
            said = t["answer"] or t["last"]
            if t["run"] in begun or t["state"] in ("queued", "running") or (said > s if said else (t["ended"] or t["started"] or 0) > point["at"]):
                turns.append(t)
        return {"rooms": rooms, "ids": ours, "stay": [r for r in rooms if r not in gone], "gone": gone, "turns": turns, "runs": runs}

    # ---- the rule --------------------------------------------------------------------------------------

    @staticmethod
    def _without_folder(key: str | None):
        parts = json.loads(key or "null")
        return parts and [*parts[:4], *parts[5:]]

    def moves(self, later: dict) -> list[dict]:
        """What each member does, one by one: keep, copy, fresh or new, and why."""
        return [{"room": room["id"], "seat": seat["name"], "harness": seat["harness"], "model": seat["model"], **self._move(room, seat, later["turns"])}
                for room in later["stay"] for seat in self.core._seats(room["id"])]

    def _move(self, room: dict, seat: dict, turns: list[dict], branch: bool = False) -> dict:
        """With `branch` also one that did nothing since goes on in a copy: two conversations never share a session."""
        core, after = self.core, {t["id"] for t in turns if (t["room"], t["seat"]) == (room["id"], seat["name"])}
        if not after and not branch:
            return {"move": "keep"}
        kept = [t for t in self.db.all("SELECT * FROM turns WHERE room=? AND seat=? AND started IS NOT NULL ORDER BY id", room["id"], seat["name"]) if t["id"] not in after]
        last, born = next((t for t in reversed(kept) if t["state"] == "done"), None), json.loads(seat["born"] or "null")
        if not last and not born:
            return {"move": "new"}
        adapter = core.adapters.about(seat["harness"])
        if not last:               # it had said nothing yet in this branch: as it was when the branch began
            last = {"session_id": born["session"], "session_key": born["key"], **{k: born[k] for k in ("mark", "started", "ended")}, "usage": json.dumps({"cumulative": born["usage"]})}
        key = core.turns._session_key(room, seat, core.accounts.resolve(seat["harness"], seat["account"]))
        was = self._without_folder(last["session_key"] or (seat["session_key"] if last["session_id"] == seat["session_id"] else None))
        now = self._without_folder(key)
        if adapter.forks == "none":
            why = f"{adapter.label} has no way to go back"
        elif not last["session_id"] or (adapter.marks and not last["mark"]) or not was:
            why = "that answer is from before OpenTeam could go back"
        elif was != now:
            why = "it now uses another login" if was[2:4] != now[2:4] else "its sub-agents were switched on or off since"
        else:
            done = [t for t in kept if t["state"] == "done"]
            return {"move": "copy", "read": max([born["read"] if born else 0, *(t["input_to_seq"] for t in done if t["kind"] == "round")]),
                    "had": [*(born["had"] if born else ()), *(s for t in done for s in json.loads(t["seqs"]) + json.loads(t["told"] or "[]"))], "copy": {
                "session": last["session_id"], "mark": last["mark"], "started": last["started"], "ended": last["ended"], "key": key,
                "usage": json.loads(last["usage"] or "{}").get("cumulative")}}
        return {"move": "fresh", "why": why}

    def copy_of(self, turn: dict, seat: dict, key: str) -> dict | None:
        """Called by `prepare`: the copy with which a member goes on, if it still can. The caller holds the transaction."""
        copy = json.loads(seat["copy_of"]) if seat["copy_of"] and not seat["session_id"] else None
        if copy and self._without_folder(copy["key"]) != self._without_folder(key):
            self.core.turns._lose_session(turn, "it now uses another login or sub-agents")
            return None
        return copy

    # ---- files -----------------------------------------------------------------------------------------

    def _changes(self, point: dict, who: str | None = None) -> dict:
        """The changes after the point, by folder; who made them; and why they cannot be taken out, if so. What the person changed by hand is
        not among them: it stays, as what they change in another program does."""
        later = self._later(point, whole=True)
        after = {t["id"]: t for t in later["turns"]}
        kept = {states.top_of(r["cwd"]): r for r in reversed(later["stay"]) if Path(r["cwd"]).is_dir()}
        kept.pop("", None)
        rows = [e for e in self.db.all(f"SELECT * FROM edits WHERE room IN ({marks(later['ids'])}) ORDER BY id", *later["ids"])
                if e["seat"] != states.HAND and (e["turn"] in after if e["turn"] else e["at"] > point["at"])]
        out: dict = {"folders": {}, "who": [], "why": None, "git": bool(kept)}
        for e in rows:
            if "step" in point and e["turn"] == point["step"]["turn"]:
                if e["id"] < point["edit"]:     # before it was cut off and went on
                    continue
                if e["id"] == point["edit"]:
                    e = {**e, "before": point["step"]["saved"]}
            if e["folder"] not in kept:         # the copy of a task that began later stays as it is
                continue
            if e["seat"] and e["seat"] not in out["who"]:
                out["who"].append(e["seat"])
            if who and e["seat"] != who:
                continue
            if e["before"] and e["ended"] is None:                # still at work: what it did so far, for whoever looks
                e = {**e, "after": states.state(e["folder"], like=e["before"])[0]}
            if not (e["before"] and e["after"] and states.reached(e)):
                whose = f"{shown_name(e['seat'])}'s work" if e["seat"] else "what was done"
                out["why"] = out["why"] or f"Files cannot go back past {whose} of {clock(e['at'])}: {records.as_of_now(e['why']) or (states.BEGUN if not states.reached(e) else 'its state could not be read')}."
            out["folders"].setdefault(e["folder"], {"room": kept[e["folder"]], "rows": []})["rows"].append(e)
        saved = {e["turn"] for e in rows}
        for top in kept if not out["why"] else ():
            begun = records.since(top) if records.of(top) else 0
            refs = [] if begun else folders.git(top, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/openteam/").stdout.split()
            old = {int(r) for r in refs if r.isdigit()}         # runs of earlier versions, which kept only the state before a run
            lost = next((t for t in after.values() if t["tree"] and t["id"] not in saved and (t["run"] in old or (t["started"] or begun) < begun or (t["ended"] or 0) < time.time() - states.DAYS * 86400)), None)
            if lost:
                out["why"] = f"Files cannot go back past {shown_name(lost['seat'])}'s work of {clock(lost['started'])}: no state was kept from before it."
        return out

    # ---- what the panel shows --------------------------------------------------------------------------

    def preview(self, p, room_id: str, seq=None, before=None, what=None, who=None, step=None) -> dict:
        """What going back would do. Nothing is changed. `seen` stands for the state that this was drawn from."""
        return self._plan(self._point(p, room_id, seq, before, step), "files" if step else what, who)

    def _plan(self, point: dict, what=None, who=None) -> dict:
        if what not in (None, *KINDS):
            raise refuse("invalid", f"No way {what!r} to go back.", 400, allowed=KINDS)
        later, changes = self._later(point), self._changes(point, who if what == "files" else None)
        files, stays, seen = [], [], []
        for top, folder in changes["folders"].items() if not changes["why"] else ():
            now, why = states.state(top)
            if not now:
                changes["why"] = f"Files cannot go back now: {why}."
                break
            out_of = [(e["after"], e["before"]) for e in reversed(folder["rows"])]
            (target, unfit), apart = states.fit(top, now, out_of), states.not_kept(top, out_of)
            folder["now"], where = now, folder["room"]["name"]
            files += [{"name": n, "how": how, "in": where} for n, how in states.names(top, now, target)]
            stays += [{"name": n, "in": where, **({"why": apart[n]} if n in apart else {})} for n in unfit]
            seen += [top, now]
        changed = bool(changes["folders"])
        what = what or ("both" if files or stays else "talk")
        moves = self.moves(later)
        ids = later["ids"]
        seen += [what, who, [t["id"] for t in later["turns"]], self.db.value(f"SELECT max(seq) FROM messages WHERE room IN ({marks(ids)})", *ids)]
        count = 0 if what == "files" else self.db.value(f"SELECT count(*) FROM messages WHERE room IN ({marks(ids)}) AND seq>? AND kind!='notice'", *ids, point["seq"])
        return {"room": point["room"]["id"], "seq": point["seq"], "words": point["words"], "what": what, "changed": changed, "git": changes["git"],
                "why": changes["why"] or self._elsewhere(changes["folders"], later), "who": changes["who"],
                "files": files if what != "talk" else [], "stays": stays if what != "talk" else [],
                "members": self._members(moves, later, what), "count": count, "work": self._busy(later), "rest": self._rest(point, later),
                "seen": hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:24], "point": point, "later": later, "moves": moves, "folders": changes["folders"]}

    def _members(self, moves: list[dict], later: dict, what: str) -> list[dict]:
        rooms, out = {r["id"]: r for r in later["stay"]}, []
        for m in moves:
            move, room = m["move"] if what != "files" else "told", rooms[m["room"]]
            out.append({"name": m["seat"], "room": m["room"], "in": None if room["lead"] or len(rooms) == 1 else room["name"], "harness": m["harness"],
                        "cli": self.core.accounts.called(m["harness"], None), "model": m["model"], "move": move, "words": SAYS[move], **({"why": m["why"]} if move == "fresh" else {})})
        return out

    def _busy(self, later: dict) -> list[str]:
        """Who is at work in this conversation. A question that waits for the person is no work."""
        ids = later["ids"]
        names = [shown_name(t["seat"]) for t in self.db.all(f"SELECT seat FROM turns WHERE state IN {LIVE} AND room IN ({marks(ids)})", *ids)]
        waits = self.db.one(f"SELECT 1 FROM runs WHERE state IN {LIVE} AND room IN ({marks(ids)})", *ids) or self.db.one(
            f"SELECT 1 FROM tasks WHERE state IN ('doing','joining') AND room IN ({marks(ids)})", *ids)
        return list(dict.fromkeys(names)) or (["The team"] if waits else [])

    def _elsewhere(self, tops, later: dict) -> str | None:
        """Another conversation that is changing one of these folders now."""
        for ident, folder in list(self.core.holding.items()):
            if ident > 0 and any(states.overlap(top, folder) for top in tops):
                t = self.db.one("SELECT t.seat, t.room, r.name FROM turns t JOIN rooms r ON r.id=t.room WHERE t.id=?", ident)
                if t and t["room"] not in later["ids"]:
                    return f"Files cannot go back now: {shown_name(t['seat'])} is changing this folder in “{t['name']}”."
        return None

    def _rest(self, point: dict, later: dict) -> dict:
        """What stays, whatever goes back."""
        ids, after = later["ids"], [t["id"] for t in later["turns"]]
        commands = [s["title"] for s in self.db.all(f"SELECT title FROM steps WHERE kind='command' AND state IN ('done','failed') AND id>? AND turn IN ({marks(after)}) ORDER BY id", point["step"]["id"] if "step" in point else 0, *after)]
        return {"sent": self.db.value(f"SELECT count(*) FROM deliveries WHERE state='sent' AND at>? AND room IN ({marks(ids)})", point["at"], *ids),
                "commands": len(commands), "some": list(dict.fromkeys(commands))[:20],
                "brought": bool(self.db.one(f"SELECT 1 FROM messages WHERE sender='openteam' AND seq>? AND room IN ({marks(ids)}) AND text LIKE 'The result was brought into %'", point["seq"], *ids)),
                "branches": [r["branch"] for r in later["gone"] if r["branch"] and folders.is_copy(r["cwd"])]}

    # ---- going back ------------------------------------------------------------------------------------

    def go(self, p, room_id: str, *, seq=None, before=None, step=None, what=None, who=None, stop=False, seen=None, say=None, request_id=None) -> dict:
        """Go back. Nothing begins to work by it, except that the changed message `say` is sent afterwards."""
        core = self.core
        core._allow(p, "web")
        if core._seen(p, request_id):
            return core._once(p, request_id, dict)
        point, what = self._point(p, room_id, seq, before, step), "files" if step else what
        if "copied" in point["said"]:
            raise refuse("before_branch", "This was said before the branch began. Go back in the conversation that it came from, or begin another branch here.", 400)
        if what not in KINDS:
            raise refuse("invalid", "Say what goes back.", 400, allowed=KINDS)
        if say is not None and (what == "files" or before is None or not isinstance(say, dict) or not str(say.get("text") or "").strip()):
            raise refuse("invalid", "A changed message needs a text, and takes the place of one of yours.", 400)
        if say:
            core.runs.room_left()               # before anything is changed
        if self._busy(self._later(point)):
            if not stop:
                raise refuse("busy", "The team is still at work here. Nothing was changed.", next="Stop the work and go back.")
            self._stop(p, point)
        plan = self._plan(point, what, who)
        tops = plan["folders"] if what != "talk" else {}
        if what != "talk" and plan["why"]:
            raise refuse("files_stay", f"{plan['why']} Nothing was changed.")
        if seen is not None and seen != plan["seen"] and not stop:
            raise refuse("changed_meanwhile", "Something changed since this was shown. Nothing was changed by this click.", next="Look again.")
        kept = {"words": plan["words"], "count": plan["count"], "who": who, "folders": [], "stays": [f["name"] for f in plan["stays"]], "apart": {f["name"]: f["why"] for f in plan["stays"] if "why" in f},
                "files": list(dict.fromkeys(f["name"] for f in plan["files"])),
                "point": {"sender": point["said"]["sender"], "at": point["at"], **({"step": point["step"]["title"]} if step else {})}}
        lead = next((r["id"] for r in plan["later"]["stay"] if r["lead"]), room_id)
        with ExitStack() as holds:
            for top in tops:
                holds.enter_context(core.states.held(top))
            ident = self.db.insert("backs", room=lead, kind=what, after_seq=point["seq"], data=json.dumps(kept), state="doing", at=time.time())
            try:
                for top, folder in tops.items():
                    self._lay(ident, kept, top, folder["room"], [(e["after"], e["before"]) for e in reversed(folder["rows"])], f"Went back to {clock(point['at'])}", folder["now"])
                trees = {r["id"]: folders.tree(r["cwd"]) for r in plan["later"]["stay"]} if tops else {}
                with self.db.tx():
                    if self._busy(self._later(point)):
                        raise refuse("busy", "The team began to work again. Nothing was changed.", next="Try again.")
                    self._mark(ident, kept, plan, trees)
                    out = core._once(p, request_id, lambda: {"back": ident, "seq": kept["seqs"][0], "words": plan["words"], "files": len(kept["files"]), "stays": kept["stays"], "count": kept["count"]})
            except BaseException:
                self._put_back(ident)
                raise
        return {**out, **self._say(p, room_id, point["said"], say, request_id)} if say else out

    def _stop(self, p, point: dict) -> None:
        core, ids = self.core, self._later(point)["ids"]
        turns = [t["id"] for t in self.db.all(f"SELECT id FROM turns WHERE state='running' AND room IN ({marks(ids)})", *ids)]
        joins = [-t["id"] for t in self.db.all(f"SELECT id FROM tasks WHERE room IN ({marks(ids)})", *ids)]
        end, busy = time.monotonic() + WAIT_S, True
        while busy or any(t in core.signals for t in turns) or any(j in core.holding for j in joins):
            for room in ids if busy else ():        # again when the end of one woke the lead
                run = core._active(room)
                if run and run["state"] != "needs_input":
                    core.cancel(p, room)
            with self.db.tx():         # one whose lead had ended already
                self.db.run(f"UPDATE tasks SET state='stopped', ended=?, told=1 WHERE state IN ('doing','joining') AND room IN ({marks(ids)})", time.time(), *ids)
            busy = bool(self._busy(self._later(point)))
            if time.monotonic() > end:
                raise refuse("still_ending", "The work was stopped, but not all of it has ended yet. Nothing else was changed.", next="Try again in a moment.")
            time.sleep(0.05)

    def _lay(self, ident: int, kept: dict, top: str, room: dict, changes: list, words: str, expected: str | None = None) -> list[str]:
        """Take changes out of one folder. The state to reach is written down first, for the case that OpenTeam ends in between."""
        edit = self.core.states.begin(room, back=ident)
        row = self.db.one("SELECT * FROM edits WHERE id=?", edit)
        if not row["before"] or (expected and states.tree_of(top, row["before"]) != expected):
            self.core.states.drop([row])
            if not row["before"]:
                raise refuse("files_stay", f"Files cannot go back now: {row['why']}. Nothing was changed.")
            raise refuse("changed_meanwhile", "The files changed since this was shown. Nothing was changed by this click.", next="Look again.")
        target, unfit = states.fit(top, row["before"], changes)
        kept["folders"].append({"top": top, "room": room["id"], "edit": edit, "before": row["before"], "target": target})
        self.db.update("backs", ident, data=json.dumps(kept))
        states.git(top, "update-ref", states.ref(edit, "t"), target)            # nobody tidies it away
        states.lay(top, row["before"], target)
        if folders.is_copy(room["cwd"]):
            commit(room["cwd"], words)
        self.core.states.end(edit)
        return unfit

    def _mark(self, ident: int, kept: dict, plan: dict, trees: dict) -> None:
        """Set aside what was said, and note for each member how it goes on. The caller holds the transaction."""
        core, what, point, later = self.core, plan["what"], plan["point"], plan["later"]
        stay, here = [r["id"] for r in later["stay"]], point["room"]["id"]
        kept.update(seats=[], tasks=[], checks=[], findings=[], runs=[], checked=[], seqs=[])
        if what == "files":
            hear = [r["id"] for r in later["stay"] if states.top_of(r["cwd"]) in plan["folders"]]
        else:
            for run in filter(None, map(core._active, stay)):        # it waited for an answer of the person
                core.work._cancel(run, None, [], wake=False)
            later = self._later(point)
            hear = [t["room"] for t in later["turns"] if t["room"] in stay]
            self._set_aside(ident, point["seq"], later)
            for m in plan["moves"]:
                if m["move"] != "keep":
                    self._send_back(m, what, kept)
            self._tasks(ident, point["at"], what, stay, kept)
            self._forget_verdicts(later["turns"], stay, kept)
            kept["checks"] = [c["id"] for c in self.db.all(f"SELECT id FROM checks WHERE state='open' AND (about IS NULL AND created>? AND room IN ({marks(later['ids'])}) OR room IN ({marks(later['gone'])}))",
                                                            point["at"], *later["ids"], *(r["id"] for r in later["gone"]))]
            for check in kept["checks"]:
                self.db.update("checks", check, state="cancelled")
        self.known(trees, kept)
        said = self._told(what, kept, plan)
        kept["seqs"] = [core._message(room, None, "openteam", "notice", said) for room in dict.fromkeys([here, *hear])]
        self.db.update("backs", ident, state="done", seq=kept["seqs"][0], data=json.dumps(kept), at=time.time())
        core._event("back", here, None, {"room": here, "back": ident, "state": "done"})
        self._tell_chat(later, f"On the computer, the conversation went back to {clock(point['at'])}. What was said here since then no longer counts.") if what != "files" else None

    def known(self, trees: dict, kept: dict) -> None:
        """The files of these rooms changed by the person's own act, or the next work would be told that they changed by themselves."""
        for room, tree in trees.items():
            run = self.core._latest(room)
            if run and tree and run["tree_after"]:
                kept["runs"].append({"id": run["id"], "tree_after": run["tree_after"]})
                self.db.update("runs", run["id"], tree_after=json.dumps(tree))

    def _tell_chat(self, later: dict, text: str) -> None:
        top = next((r for r in later["stay"] if r["lead"]), later["stay"][0])
        if self.core._chat(top):
            self.core._deliver(top["id"], None, "notice", text)

    @staticmethod
    def _told(what: str, kept: dict, plan: dict) -> str:
        """The row in the conversation. It is also how every member hears of it."""
        names = ", ".join(kept["files"][:20]) + (f" and {len(kept['files']) - 20} more" if len(kept["files"]) > 20 else "")
        if what == "files":
            whose = f" of {shown_name(kept['who'])}" if kept["who"] else ""
            return f"The person took back the changes{whose} since {plan['words'].split(' ', 1)[1]}: {names or 'none'}. Read the files again."
        files = f" The files were put back too: {names}." if names else f" {NOT_BACK}" if what == "talk" and plan["changed"] else ""
        return f"The person went back to {plan['words']}. What was said and done after that does not count any more.{files}"

    def _set_aside(self, ident: int, s: int, later: dict) -> None:
        ids, runs = later["ids"], [r["id"] for r in later["runs"]]
        self.db.run(f"UPDATE messages SET aside=? WHERE aside IS NULL AND room IN ({marks(ids)}) AND (seq>? OR run IN ({marks(runs)}))", ident, *ids, s, *runs)
        gone = [r["id"] for r in later["gone"]]
        self.db.run(f"UPDATE deliveries SET state='failed', error='The person went back.' WHERE state='pending' AND room IN ({marks(gone)})", *gone)
        for table, rows in (("turns", [t["id"] for t in later["turns"]]), ("runs", runs), ("rooms", gone)):
            self.db.run(f"UPDATE {table} SET aside=? WHERE aside IS NULL AND id IN ({marks(rows)})", ident, *rows)

    def _send_back(self, m: dict, what: str, kept: dict) -> None:
        seat = self.db.one("SELECT * FROM seats WHERE room=? AND name=?", m["room"], m["seat"])
        kept["seats"].append({k: seat[k] for k in ("room", "name", "session_id", "session_key", "last_seq_seen", "copy_of")})
        copy = json.dumps({**m["copy"], "note": f"{KNOWS_NOT} {PUT_BACK if what == 'both' else NOT_BACK}"}) if m["move"] == "copy" else None
        self.db.run("UPDATE seats SET session_id=NULL, session_key=NULL, last_seq_seen=?, copy_of=? WHERE room=? AND name=?", m.get("read", 0), copy, m["room"], m["seat"])

    def _tasks(self, ident: int, at: float, what: str, stay: list[str], kept: dict) -> None:
        for t in self.db.all(f"SELECT * FROM tasks WHERE room IN ({marks(stay)}) ORDER BY id", *stay):
            planned = t["created"] <= at and not (t["run"] and not self.db.one("SELECT 1 FROM runs WHERE id=?", t["run"]))
            if planned and (t["ended"] or 0) <= at and (t["started"] or 0) <= at:
                continue
            kept["tasks"].append(t)
            if not planned:
                now = {"aside": ident}
            elif t["kind"] == "person":
                now = {"state": "open", "result": None, "ended": None, "started": time.time(), "reminded": None}
            elif what == "both" and t["state"] in SETTLED:
                now = {"state": "stopped", "result": None, "error": "Its work was taken back."}
            else:                      # it stays done, because its work is in the files; what it said is set aside
                now = {"result": None}
            if planned and t["child_room"] and not self.db.one("SELECT 1 FROM rooms WHERE id=?", t["child_room"]):
                now.update(child_room=None, child_run=None)
            self.db.update("tasks", t["id"], told=1, **now)
        for room in stay if what == "both" else ():
            kept["checked"].append([room, self.db.value("SELECT checked FROM rooms WHERE id=?", room)])
            self.db.update("rooms", room, checked=None)
        for room in {t["room"] for t in kept["tasks"]}:
            self.core.tasks._changed(room)

    def _forget_verdicts(self, turns: list[dict], stay: list[str], kept: dict) -> None:
        """A finding from before the point is open again when only a later check called it repaired."""
        for t in turns:
            handed = json.loads(t["submitted"] or "null") or {}
            named, none = [s["id"] for s in handed.get("settled") or []], handed.get("findings") == "none"
            for f in self.db.all(f"SELECT * FROM findings WHERE state IN ('repaired','still') AND room IN ({marks(stay)}) AND (id IN ({marks(named)}) OR (? AND run=? AND seat=?))",
                                 *stay, *named, none, t["run"], t["seat"]):
                kept["findings"].append({k: f[k] for k in ("id", "state", "note", "by")})
                self.db.update("findings", f["id"], state="open", note=None, by=None)

    def _say(self, p, room_id: str, old: dict, say: dict, request_id) -> dict:
        """Send the changed message to those who got the old one, with its files and with what OpenTeam had put below it. When it is refused,
        the text is still in its field."""
        below, files = BELOW.search(old["text"]), [f["id"] for f in old.get("files") or [] if f["source"] == "person"]
        try:
            everyone = {s["name"] for s in self.core._seats(room_id)}
            to = [r for r in old["recipients"] if r in everyone]
            run = self.db.one("SELECT mode, flow FROM main.runs WHERE base_seq=?", old["seq"])           # worked on in the same way again
            return {"said": self.core.say(p, room_id, text=say["text"].rstrip() + (below[0] if below else ""), files=say.get("files", files), to=to or None,
                                          mode=run["mode"] if run and not run["flow"] else None, request_id=f"{request_id}-say" if request_id else None)}
        except Refused as error:
            return {"refused": error.message, "next": error.next}

    # ---- the way back ----------------------------------------------------------------------------------

    def _put_back(self, ident: int) -> None:
        """Going back did not come to its end: the files become what they were, and the conversation was not touched."""
        row = self.db.one("SELECT * FROM backs WHERE id=?", ident)
        if not row or row["state"] != "doing":
            return
        for f in reversed(json.loads(row["data"])["folders"]):
            if Path(f["top"]).is_dir():
                now, why = states.save(f["top"], states.ref(f["edit"], "b"), "Before the files are put back")
                if not now:
                    log.error("the files in the conversation %s could not be put back: %s", f["room"], why)
                    continue
                states.lay(f["top"], now, states.fit(f["top"], now, [(f["target"], f["before"])])[0])
                room = self.db.one("SELECT * FROM main.rooms WHERE id=?", f["room"])
                if folders.is_copy(room["cwd"]):
                    commit(room["cwd"], "The files are put back")
        self.db.update("backs", ident, state="failed")
        self.core.states.drop(self.db.all("SELECT * FROM edits WHERE back=?", ident))

    def recover(self) -> None:
        """OpenTeam ended while going back: the old state stays."""
        for row in self.db.all("SELECT * FROM backs WHERE state='doing'"):
            self._put_back(row["id"])
            with self.db.tx():
                self.core._message(row["room"], None, "openteam", "notice", "OpenTeam stopped while you went back, so nothing was changed. The files are as they were.", ["human"])

    def _open(self, row: dict) -> bool:
        """Can this be undone? Until somebody writes or works again."""
        ids = self.core.family(row["room"])
        return row["state"] == "done" and not (
            self.db.one(f"SELECT 1 FROM messages WHERE seq>? AND sender!='openteam' AND room IN ({marks(ids)})", row["seq"], *ids)
            or self.db.one(f"SELECT 1 FROM runs WHERE started>? AND room IN ({marks(ids)})", row["at"], *ids)
            or self.db.one(f"SELECT 1 FROM backs WHERE id>? AND state='done' AND room IN ({marks(ids)})", row["id"], *ids))

    def undo(self, p, ident: int) -> dict:
        core = self.core
        core._allow(p, "web")
        row = self.db.one("SELECT * FROM backs WHERE id=?", ident)
        if not row or row["state"] not in ("done", "undone"):
            raise refuse("not_found", "There is nothing to undo here.", 404)
        core._room(p, row["room"])
        if row["state"] == "undone":
            return {"undone": ident, "stays": []}
        if not self._open(row):
            raise refuse("too_late", "Somebody has written or worked here since, so this cannot be undone any more. Nothing was changed.")
        data, stays, mine = json.loads(row["data"]), [], {"folders": []}
        with ExitStack() as holds:
            for f in data["folders"]:
                holds.enter_context(core.states.held(f["top"]))
            again = self.db.insert("backs", room=row["room"], kind="undo", after_seq=row["after_seq"], data=json.dumps(mine), state="doing", at=time.time())
            try:
                for f in reversed(data["folders"]):
                    stays += self._lay(again, mine, f["top"], self.db.one("SELECT * FROM rooms WHERE id=?", f["room"]), [(f["target"], f["before"])], "Undid going back")
                with self.db.tx():
                    if not self._open(self.db.one("SELECT * FROM backs WHERE id=?", ident)):
                        raise refuse("too_late", "Somebody has written here meanwhile. Nothing was changed.")
                    self._restore(ident, data)
                    self.db.update("backs", again, state="undone")
                    core._event("back", row["room"], None, {"room": row["room"], "back": ident, "state": "undone"})
                    if row["kind"] in ("talk", "both"):
                        self._tell_chat({"stay": [self.db.one("SELECT * FROM rooms WHERE id=?", row["room"])]}, "Going back was undone. What was said here counts again.")
            except BaseException:
                self._put_back(again)
                raise
        return {"undone": ident, "stays": stays}

    def _restore(self, ident: int, data: dict) -> None:
        for table in ASIDE:
            self.db.run(f"UPDATE {table} SET aside=NULL WHERE aside=?", ident)
        for seat in data["seats"]:
            self.db.run("UPDATE seats SET session_id=?, session_key=?, last_seq_seen=?, copy_of=? WHERE room=? AND name=?",
                        *(seat[k] for k in ("session_id", "session_key", "last_seq_seen", "copy_of", "room", "name")))
        for table, rows in (("tasks", data["tasks"]), ("findings", data["findings"]), ("runs", data["runs"]), ("checks", [{"id": c, "state": "open"} for c in data["checks"]]),
                            ("rooms", [{"id": room, "checked": checked} for room, checked in data["checked"]])):
            for one in rows:
                self.db.update(table, one["id"], **{k: v for k, v in one.items() if k != "id"})
        for room, start, seq in data.get("branch", ()):
            self.db.update("rooms", room, start=start, branch_seq=seq)
        for room in {t["room"] for t in data["tasks"]}:
            self.core.tasks._changed(room)
        # The row is shown as undone. No member was told of it, so none needs to hear of it now.
        self.db.run(f"UPDATE messages SET aside=? WHERE seq IN ({marks(data['seqs'])})", ident, *data["seqs"])
        self.db.update("backs", ident, state="undone")

    # ---- what others are shown -------------------------------------------------------------------------

    def of_room(self, room_id: str) -> list[dict]:
        """The rows of the page for one room: each time the person went back, and whether that can be undone."""
        out = []
        for row in self.db.all("SELECT b.* FROM backs b JOIN main.messages m ON m.seq=b.seq WHERE m.room=? AND b.state IN ('done','undone') ORDER BY b.id", room_id):
            data = json.loads(row["data"])
            out.append({**{k: row[k] for k in ("id", "seq", "kind", "state", "at")}, "after": row["after_seq"], **{k: data[k] for k in ("seqs", "words", "point", "count", "files", "stays", "who")}, "with": data.get("with"), "apart": data.get("apart", {}), "can_undo": self._open(row)})
        return out

    def told(self, room_id: str) -> dict:
        """For a coding agent that asks for a result: why something is gone."""
        ids = self.core.family(room_id)
        row = self.db.one(f"SELECT * FROM backs WHERE state='done' AND kind IN ('talk','both') AND room IN ({marks(ids)}) ORDER BY id DESC LIMIT 1", *ids)
        data = json.loads(row["data"]) if row else {}
        return {"went_back": {"to": data["words"], "at": row["at"], "messages": data["count"]}} if row else {}

    def aside(self, p, ident: int) -> list[dict]:
        """The messages that were set aside, for the person."""
        self.core._allow(p, "owner", "web")
        row = self.db.one("SELECT * FROM backs WHERE id=?", ident)
        if not row or row["state"] != "done":
            raise refuse("not_found", "Nothing is set aside here.", 404)
        self.core._room(p, row["room"])
        return [{**{k: m[k] for k in ("seq", "room", "sender", "kind", "text", "at", "who")}, "files": json.loads(m["files"] or "[]")}
                for m in self.db.all("SELECT * FROM main.messages WHERE aside=? AND kind!='notice' ORDER BY seq", ident)]


PLAIN = ("room", "seq", "words", "what", "changed", "git", "why", "who", "files", "stays", "members", "count", "work", "rest", "seen")


@route("GET", r"/api/rooms/([^/]+)/back", "web", here=True)
def _preview(call, room):
    found = call.core.backs.preview(call.p, room, **{k: call.args[k] or None for k in ("seq", "before", "step", "what", "who") if k in call.args})
    return {k: found[k] for k in PLAIN}


@route("POST", r"/api/rooms/([^/]+)/back", "web", here=True)
def _go(call, room):
    return call.core.backs.go(call.p, room, **{k: call.args[k] for k in ("seq", "before", "step", "what", "who", "stop", "seen", "say", "request_id") if k in call.args})


@route("POST", r"/api/backs/(\d+)/undo", "web", here=True)
def _undo(call, ident):
    return call.core.backs.undo(call.p, int(ident))


@route("GET", r"/api/backs/(\d+)/messages", "owner", "web")
def _aside(call, ident):
    return call.core.backs.aside(call.p, int(ident))
