"""The life of a run: it begins, each turn that ends leads to the next step, and it ends."""
from __future__ import annotations

import json
import time

from ..system import config
from ..system.callers import Refused
from ..system.config import CHATS
from ..system.redact import redact
from . import failures
from .db import ACTIVE, LIVE

MODES = ("parallel", "deliberation")
ROUNDS = {"parallel": 1, "deliberation": 2}
DEPTH = 1                 # a hand-off cannot be handed off again


class Runs:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def _begin(self, room: str, sender: str, ask: str, seats: list[str], mode: str,
               policy: dict, before: dict, parent_run=None, notices=(), files=(), flow=None, waits=False) -> int:
        """A new run in an existing room. The caller holds the transaction. With `flow` a group decides who comes when;
        with `waits` nobody works yet, because a room of members is started for this run in the same transaction."""
        limits, now = config.load()["limits"], time.time()
        self.room_left()
        if parent_run:
            policy = self.core._under(policy, self.core._run(parent_run)["policy"])
        policy = self.core.routines.marked(policy)      # refused when too many started by themselves today
        door = policy["door"]
        if door in CHATS and parent_run is None:
            most = config.load()[door]["runs_per_day"]
            if self.db.value("SELECT count(*) FROM main.runs WHERE started>? AND parent_run IS NULL AND "
                             "json_extract(policy,'$.door')=?", now - 86400, door) >= most:
                raise Refused("limit_day", f"{config.app_name(door)} may start {most} runs a day, and they are used up.", 429,
                              next=f"Continue on the machine, or raise {door}.runs_per_day in the config.")
        until = self.core.lasting.begins(room, door, self.core._run(parent_run) if parent_run else None)
        if flow and until:                      # instead of the minutes of the config; what the team was given itself stays
            flow = {**flow, "lasts": max(1, round((until - now) / 60))}
        run_id = self.db.insert("runs", room=room, parent_run=parent_run, ask=redact(ask), mode=mode,
                                rounds=ROUNDS.get(mode, 1), base_seq=0, seats=json.dumps(seats),
                                policy=json.dumps(policy), state="queued", started=now, flow=json.dumps(flow) if flow else None,
                                deadline=self.core.groups.deadline(flow) if flow else until or now + limits["minutes"] * 60, until=until, tree_before=json.dumps(before))
        for text in notices:
            self.core._message(room, run_id, "openteam", "notice", text)
        base = self.core._message(room, run_id, sender, "ask", ask, seats, files=self.core.files.attach(files, room) if files else None)
        self.db.update("runs", run_id, base_seq=base)
        run = self.core._run(run_id)
        self.core._event("run", room, run_id, {"run": run_id, "state": "queued"})
        if flow:
            self.core.groups.begin(run)
        elif waits:
            self.core._run_state(run, "running")
        else:
            for seat in seats:
                self._queue(run, seat, "round")
        if door in CHATS:
            self.core._deliver(room, run_id, "ack", self.core.turns.full({"room": room}) or "Working on it.")
        return run_id

    def below(self, run: int) -> list[int]:
        """A run with all that worked for it."""
        return [r["id"] for r in self.db.all("WITH RECURSIVE f(id) AS (VALUES(?) UNION SELECT r.id FROM main.runs r JOIN f ON r.parent_run=f.id) SELECT id FROM f", run)]

    def room_left(self) -> None:
        """Refused when this hour is used up. What was set aside counts too: it was used."""
        most = config.load()["limits"]["runs_per_hour"]
        if self.db.value("SELECT count(*) FROM main.runs WHERE started>?", time.time() - 3600) >= most:
            raise Refused("limit_hour", f"{most} runs were started within the last hour.", 429)

    def _queue(self, run: dict, seat: str, kind: str, seqs=(), depth: int = 0, parent: int | None = None,
               input_to: int | None = None) -> bool:
        """Queue one turn, or record a refusal when the run has used up its turns."""
        if kind == "inbox":
            waiting = self.db.one("SELECT id, seqs FROM turns WHERE run=? AND seat=? AND kind='inbox' AND state='queued'",
                                  run["id"], seat)
            if waiting:
                self.db.update("turns", waiting["id"], seqs=json.dumps(json.loads(waiting["seqs"]) + list(seqs)))
                return True
        most = run["flow"]["turns"] if run["flow"] else config.load()["limits"]["turns"]
        if self.db.value("SELECT count(*) FROM turns WHERE run=?", run["id"]) >= most:
            self.core._message(run["room"], run["id"], "openteam", "refused",
                               f"No further turn for {seat}: this run has used its {most} turns.")
            return False
        if input_to is None:  # what the current round was given
            input_to = self.db.value("SELECT max(input_to_seq) FROM turns WHERE run=? AND kind='round'", run["id"])
        turn = self.db.insert("turns", run=run["id"], room=run["room"], seat=seat, kind=kind, round=run["round"],
                              depth=depth, parent_turn=parent, seqs=json.dumps(list(seqs)), state="queued",
                              input_to_seq=input_to or run["base_seq"])
        self.core._turn_state(turn, "queued")
        return True

    def advance(self, run_id: int, now_tree: dict | None = None) -> None:
        """Called whenever a turn or a child run ended. Queues the next turns or finishes the run."""
        with self.db.tx():
            run = self.core._run(run_id)
            if (run["state"] not in ACTIVE
                    or self.db.value(f"SELECT count(*) FROM turns WHERE run=? AND state IN {LIVE}", run_id)
                    or self.core._open_questions(run_id)
                    or self.db.value(f"SELECT count(*) FROM runs WHERE parent_run=? AND state IN {ACTIVE}", run_id)):
                return
            if run["policy"].get("answers"):
                return self.core.peers.step(run, now_tree)
            if self.core.tasks.holds(run):        # the lead waits for the tasks it gave out
                return
            late = run["deadline"] < time.time()
            turns = self.db.all("SELECT * FROM turns WHERE run=? AND state!='interrupted' ORDER BY id", run_id)
            if run["flow"]:
                return self.core.groups.step(run, turns, now_tree)
            if run["mode"] == "deliberation" and self._next_round(run, turns, late):
                return
            if not late and self._follow_up(run, turns):
                return
            self.end(run, now_tree)

    def _next_round(self, run: dict, turns: list[dict], late: bool) -> bool:
        latest = [t for t in turns if t["kind"] == "round" and t["round"] == run["round"]]
        able = [t["seat"] for t in latest if t["state"] == "done"]
        if run["round"] >= run["rounds"] or len(able) < 2:
            return False
        limit = config.load()["limits"]["turns"]
        if late or len(turns) + len(able) > limit:
            self.core._message(run["room"], run["id"], "openteam", "refused", "The checking round was not started: " +
                               ("the time of this run is used up." if late else f"it would exceed {limit} turns."))
            return False
        run["round"] += 1
        self.db.update("runs", run["id"], round=run["round"])
        last = self.db.value("SELECT max(seq) FROM messages WHERE run=?", run["id"])
        for seat in able:
            self._queue(run, seat, "round", input_to=last)
        return True

    def _follow_up(self, run: dict, turns: list[dict]) -> bool:
        """Give a seat the replies to its messages when no later round did. A seat with a turn that did not end well
        gets none: that would be a retry in disguise."""
        broken = {t["seat"] for t in turns if t["state"] != "done" and (t["kind"] != "handoff" or t["tree"])}
        seen: dict[str, int] = {}
        given: set[int] = set()
        for turn in turns:
            if turn["kind"] == "round":
                seen[turn["seat"]] = turn["input_to_seq"]
            elif turn["kind"] == "followup":
                given.update(json.loads(turn["seqs"]))
        replies: dict[str, list[int]] = {}
        for note in self.core._messages("run=? AND kind='note'", run["id"]):
            for reply in self.core._messages("run=? AND reply_to=?", run["id"], note["seq"]):
                if note["sender"] not in broken and reply["seq"] > seen.get(note["sender"], 0) and reply["seq"] not in given:
                    replies.setdefault(note["sender"], []).append(reply["seq"])
        parents = {t["seat"]: t["id"] for t in turns}
        return any([self._queue(run, seat, "followup", seqs, DEPTH, parents.get(seat)) for seat, seqs in replies.items()])

    def end(self, run: dict, now_tree: dict | None, left: str | None = None) -> None:
        """All the work of a run is done: how it went. `left` is what a group could not settle."""
        final = {name: turn for name, (turn, _) in self.core._final(run).items()}
        bad = {name: t for name, t in final.items() if t["state"] != "done"}
        states = {t["state"] for t in bad.values()}
        if "lost" in states:
            state = "lost"
        elif len(bad) < len(final):
            state = "done"
        else:
            state = "timeout" if "timeout" in states else "cancelled" if states == {"cancelled"} else "failed"
        self.finish(run, state, "; ".join(filter(None, [left, *(f"{name}: {t['error']}" for name, t in bad.items())])) or None, now_tree)

    def finish(self, run: dict, state: str, error: str | None, now_tree: dict | None, wake: bool = True) -> None:
        room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        short = self.core.reading.short(room, run)
        self.core._run_state(run, state, {"summary": short[:1500], "error": error}, ended=time.time(), error=error,
                             tree_after=json.dumps(now_tree) if now_tree is not None else None)
        ended = "Stopped." if state == "cancelled" else None  # someone asked for that: not a failure
        # the members of a team have spoken for themselves, except where their words did not go to a chat app
        wanted = not room["lead"] and not room["parent_room"] and self.core.posts.wanted(room, run)
        said = short if room["lead"] or wanted else ""
        if (room["lead"] or state != "done" or error or wanted) and not self.core.routines.quiet(run["id"]):
            self.core._deliver(room["id"], run["id"], "result" if ended or (short and state == "done") else "failure",
                               "\n\n".join(filter(None, [ended, said, error, (failures.named(state, error) or {}).get("next")])) or f"The run ended: {state}.")
        if not run["parent_run"]:
            self.core.accounts.share.ended(run)
        if run["policy"].get("answers"):
            return self.core.peers.answered(run, state, wake)
        if run["flow"] and run["flow"].get("review"):     # the lead of shared work hears of it with the tasks (handout.py)
            return self.core.reviews.ended(run, state)
        task = self.core.tasks.ended(run, state)
        parent = self.core._run(run["parent_run"]) if run["parent_run"] else None
        if not parent or parent["state"] not in ACTIVE:
            return
        void = [q["seq"] for q in self.core._open_questions(parent["id"]) if q.get("ref_run") == run["id"]]
        for seq in void:
            self.core._message(parent["room"], parent["id"], "openteam", "notice", "The question is void: the work it came from has ended.",
                               reply_to=seq)
        if parent["state"] == "needs_input" and not (self.core.questions.next_question(parent, void[0]) if void else self.core._open_questions(parent["id"])):
            self.core._run_state(parent, "running")
        if not wake or task:
            return
        seq = self.core._message(parent["room"], parent["id"], "openteam", "notice",
                                 f"The room \"{room['name']}\" (room {room['id']}) ended: {state}." +
                                 (f" {error.rstrip('.')}." if error else ""),
                                 ["lead"], ref_run=run["id"])
        self.db.update("runs", parent["id"], deadline=self.core.lasting.deadline(parent))
        if not self._queue(parent, "lead", "inbox", [seq]):
            self.advance(parent["id"])

    def slept(self, seconds: float) -> None:
        """The machine was asleep: that time does not count for any run."""
        with self.db.tx():
            self.db.run(f"UPDATE runs SET deadline=deadline+?, until=until+? WHERE state IN {ACTIVE}", seconds, seconds)

    def expire(self) -> None:
        """End runs that are over their time. A running turn has its own, equal limit, and this is the net below; one that may last
        is ended here, unless it waits for the person."""
        rows = self.db.all(f"SELECT id, room, until FROM runs r WHERE state IN {LIVE} AND deadline<? AND NOT EXISTS (SELECT 1 FROM runs c "
                           f"WHERE c.parent_run=r.id AND c.state IN {ACTIVE})", time.time())
        for row in rows:
            if row["id"] in self.core.turns.waiting:        # for a free place: that time does not count
                continue
            at_work = [t["id"] for t in self.db.all(f"SELECT id FROM turns WHERE run=? AND state IN {LIVE}", row["id"]) if t["id"] in self.core.signals]
            if at_work and (not row["until"] or any(map(self.core.approvals.waiting, at_work))):
                continue
            now_tree = self.core.turns.turn_tree(at_work[0]) if at_work else {}
            why = self.core.lasting.over(row["room"]) if row["until"] and row["until"] < time.time() else "the time of this run was used up"
            with self.db.tx():
                for turn in self.db.all(f"SELECT * FROM turns WHERE run=? AND state IN {LIVE}", row["id"]):
                    self.core.turns.fail(turn if turn["id"] in at_work else {**turn, "tree": None}, "timeout", why, now_tree)
                self.advance(row["id"], now_tree or None)
            self.core.work.halt(at_work)
        self.core.groups.expire()
