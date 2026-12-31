"""The life of a turn, called by the scheduler: who is next, what a turn is told, and what becomes of its answer."""
from __future__ import annotations

import json
import logging
import secrets
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from ..agents import tools as toolbox
from ..crew import comparing, gate, orders, progress
from ..crew import findings as notes
from ..crew.memory import TIDY, TO_PERSON, rules, rules_told
from ..crew.routines import shown_time
from ..projects.folders import _files, _names, tree, tree_changes
from ..projects.links import strange
from ..projects.states import BRIEF
from ..system import config
from ..system.config import CHATS
from ..system.processes import free_memory
from ..system.redact import redact
from . import interrupt, pause, prompts
from .db import ACTIVE, TEAM_RUNS
from .posts import SPOKEN_CHARS, gist
from .sessions import _hash

log = logging.getLogger("openteam")

# Where a turn belongs: the project it takes a place of, and the conversation.
PLACE = "coalesce(r.project, r.cwd) project, coalesce(r.parent_room, r.id) talk"
ATTEMPTS = 2              # for read-only turns
LOW_MEMORY = 1 << 30      # bytes: with less free, no further turn begins while another one is at work
FULL = "The limit of this account is used up. Wait until it has room again, or choose another account or model for this member. "
INTERRUPTED = ("An earlier attempt at this turn was interrupted and its outcome is unknown. Some of the work may "
               "already be done: check before you repeat anything.")


class Turns:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.waiting: dict[int, float] = {}     # a run of which nobody is at work, because no place is free -> since when

    def _at_work(self) -> list[dict]:
        """The turns that have a place now. A cancelled one keeps it until its process is gone."""
        return [t for i in list(self.core.signals) for t in self.db.all(f"SELECT t.run, t.room, t.seat, {PLACE} FROM main.turns t JOIN main.rooms r ON r.id=t.room WHERE t.id=?", i)]

    def claim(self) -> int | None:
        """Take the next queued turn whose seat is free: of the project and the conversation with the fewest at work, the oldest."""
        with self.db.changed:  # look first: an empty transaction would wake the scheduler again
            rows = self.db.all(f"SELECT t.id, t.run, t.room, t.seat, t.told, {PLACE} FROM turns t JOIN rooms r ON r.id=t.room WHERE t.state='queued' AND coalesce(t.not_before,0)<=?", time.time())
            there = self._at_work()
            self._waits_since({t["run"] for t in rows} - {t["run"] for t in there})
            if not rows:
                return None
            # Two processes must not share a session.
            busy, projects, talks = {(t["room"], t["seat"]) for t in there}, Counter(t["project"] for t in there), Counter(t["talk"] for t in there)
            rows.sort(key=lambda t: (t["told"] is None, projects[t["project"]], talks[t["talk"]], t["id"]))
            turn = next((t for t in rows if (t["room"], t["seat"]) not in busy and not self.full(t, there) and (not self.behind(t) or self._leads(t) and not self._soon_free(t))), None)
            if not turn:
                return None
            folder, taken = self._changes_in(turn), self.behind(turn)
        with self.db.tx():
            if self.db.value("SELECT state FROM main.turns WHERE id=?", turn["id"]) != "queued":
                return None
            run = self.core._run(turn["run"])
            waited = time.time() - self.waiting.pop(run["id"], time.time())
            if waited > 1:                      # its time did not run meanwhile
                self.db.update("runs", run["id"], deadline=run["deadline"] + waited)
            if run["state"] == "queued":
                self.core._run_state(run, "running")
            self.core._turn_state(turn["id"], "running", started=time.time(), pid=None, pid_started=None, error=None)
            if folder and not taken:            # from now on, not only once it has begun: the next turn is claimed at once
                self.core.holding[turn["id"]] = folder
            return turn["id"]

    def _waits_since(self, runs: set[int]) -> None:
        now = time.time()
        self.waiting = {run: self.waiting.get(run, now) for run in runs}

    def waits(self, turn: dict) -> str | None:
        """What a queued turn waits for, in words for the person."""
        if pause.since(self.core):
            return "Paused with everything else. It goes on when you press Go on."
        return f"Goes on by itself at {shown_time(turn['not_before'])}." if (turn["not_before"] or 0) > time.time() else self.full(turn)

    def full(self, turn: dict, there: list[dict] | None = None) -> str | None:
        """Why there is no place for a turn, in words for the person. One project never has all places: another one can always begin soon."""
        places, there = int(config.load()["limits"]["parallel_turns"]), self._at_work() if there is None else there
        if there and (free := free_memory()) and free[0] < LOW_MEMORY:         # one always begins: a computer that is short of memory still works
            return "Starts when there is more free memory."
        most, project = places - places // 4, turn.get("project") or self.db.value(f"SELECT {PLACE} FROM main.rooms r WHERE id=?", turn["room"])
        others = places if len(there) >= places else most if sum(t["project"] == project for t in there) >= most else 0
        where = " in this project" if others == most < places else ""
        return f"Starts when {f'one of the {others} others' if others > 1 else 'the other one'}{where} is done." if others else None

    def writing(self, cwd: str) -> bool:
        """Is a turn at work now that may change files in this folder?"""
        return cwd in list(self.core.holding.values())

    def _changes_in(self, turn: dict) -> str | None:
        """The folder in which this turn may change files, if it may."""
        row = self.db.one("SELECT s.write, r.cwd, u.policy FROM seats s JOIN rooms r ON r.id=s.room JOIN runs u ON u.id=? WHERE s.room=? AND s.name=?",
                          turn["run"], turn["room"], turn["seat"])
        return row["cwd"] if row and row["write"] and json.loads(row["policy"])["write"] else None

    def behind(self, turn: dict) -> dict | None:
        """Two members never change the same folder at once, whichever conversations they belong to: who is there already."""
        folder = self._changes_in(turn) if self.core.holding else None
        there = next((i for i, f in list(self.core.holding.items()) if f == folder and i != turn["id"]), None) if folder else None
        if there is None:
            return None
        return self.db.one("SELECT t.seat, t.room, r.name FROM main.turns t JOIN main.rooms r ON r.id=t.room WHERE t.id=?", there) or {
            "seat": "openteam", "room": turn["room"], "name": "finished work is being joined"}

    def _soon_free(self, turn: dict) -> bool:
        """Is only OpenTeam in its folder, for a moment? A lead waits for that, or it could change nothing in its whole turn."""
        folder = self._changes_in(turn)
        return bool(folder) and any(i <= BRIEF and f == folder for i, f in list(self.core.holding.items()))

    def _leads(self, turn: dict) -> bool:
        """A lead does not wait for the folder: it answers, and only reads meanwhile."""
        return bool(self.db.value("SELECT lead FROM rooms WHERE id=?", turn["room"]))

    def prepare(self, turn_id: int) -> dict:
        """Everything the runner needs. Saves the input range and the session before launch."""
        turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        run = self.core._run(turn["run"])
        seats = self.core._seats(room["id"])
        seat = next(s for s in seats if s["name"] == turn["seat"])
        with self.db.tx():
            self.core._restrict(run, run["policy"]["door"])  # a grant may have ended since the run began
        broken = self._broken_write(run["id"], seat["name"])
        held = seat["write"] and run["policy"]["write"] and turn_id not in self.core.holding
        write = bool(seat["write"] and run["policy"]["write"] and not held and not broken and self.core.groups.may_write(run, seat["name"]))
        asks = write and (bool(run["policy"].get("ask")) or strange(room))
        edits = write and not asks and self.core._asks_beyond(run["policy"]["door"], seat["harness"])
        if asks and not self.core._can_ask(seat["harness"]) or self.core.adapters.outside(seat["harness"]):
            write = asks = edits = False
        mode = self.core.approvals.mode_of(run, room, seat["harness"]) if asks else ""
        edits = edits or mode == "edits"
        boxed = self.core.adapters.boxed(seat["harness"]) and not mode
        # Not where others can steer it: a chat app, or the code of somebody else's pull request.
        commands = bool(not write and boxed and self.core._project(room)) and run["policy"]["door"] not in CHATS and not strange(room)
        before = tree(room["cwd"]) if write else None
        if write:
            self.core.states.begin(room, turn=turn_id, seat=seat["name"])
        stage = self.core.groups.told(run, seat["name"], room["cwd"])
        last = self.db.value("SELECT max(started) FROM turns WHERE room=? AND seat=? AND state='done'", room["id"], seat["name"])
        mine = self.core.states.by_hand(room["cwd"], last) if last else ()
        files = []
        if not write and not room["lead"] and not self.core.adapters.lists_files(seat["harness"]):
            files = _files(room["cwd"])
        token = "crw_" + secrets.token_urlsafe(32)
        with self.db.tx():
            login = self.core.accounts.take(turn_id, seat["harness"], seat["account"])
            key = self._session_key(room, seat, login)
            if seat["session_id"] and seat["session_key"] != key:
                self._lose_session(turn, "its login, its folder or its helpers changed")
                seat = {**seat, "session_id": None}
            copy = self.core.backs.copy_of(turn, seat, key)
            session = seat["session_id"] or (copy and copy["session"])
            seqs = json.loads(turn["seqs"])
            start = seat["last_seq_seen"] if session else 0
            entries, note = [], [turn["note"]] if turn["note"] else []
            if copy:
                note.append(copy["note"])
            gone = interrupt.withdrawn(self.core, room["id"])
            if far := progress.told(self.core, turn, not session):
                note.append(far)
            if mine and session:
                note.append(f"The person changed these files by hand since your last turn: {_names(sorted(mine))}. Read them again before you rely on what you "
                            "remember, and keep what the person wrote unless the request says otherwise.")
            if turn["told"]:
                note.append(interrupt.note(self.core, turn, before))
            if held:
                note.append("Someone else is changing files in this folder now, so in this turn you only read. If the request needs a change, say that it "
                            "has to wait for them, or have it done in a separate copy.")
            if broken:
                note.append(f"An earlier turn of yours in this run could change files and ended as {broken}. Its work may be "
                            "half done. For the rest of this run you are read-only: check the files and report their state.")
            if turn["kind"] == "round" or not session:
                handled = self._handled(room["id"], seat["name"]) | set(seqs)
                for m in self.core._messages("room=? AND seq>? AND seq<=? AND seq!=?", room["id"], start, turn["input_to_seq"],
                                             run["base_seq"]):
                    if m["seq"] in gone or m["recipients"] == TO_PERSON:
                        continue
                    if m["sender"] == "openteam" and m["run"] == run["id"]:
                        if not m["recipients"] or seat["name"] in m["recipients"]:
                            note.append(m["text"])
                    elif m["seq"] not in handled and (m["sender"] != seat["name"] or not session):
                        entries.append(m)
            inbox = [m for s in seqs for m in self.core._messages("seq=?", s)]
            for m in (*entries, *inbox):
                if m.get("files"):
                    m["text"] += self.core.files.told(m["files"])
            asked = self.core._messages("seq=?", run["base_seq"])[0].get("files")
            run = {**run, "ask": run["ask"] + self.core.files.told(asked)} if asked else run
            attached = {}
            for m in inbox:
                if m.get("ref_run") and m["kind"] == "notice":
                    child = self.core._run(m["ref_run"])
                    attached[m["seq"]] = [a for _, a in self.core._final(child).values() if a]
                    note += filter(None, [comparing.told_lead(self.core, child)])
            first = self.db.one("SELECT ask, id FROM runs WHERE room=? ORDER BY id LIMIT 1", room["id"])
            before_usage = self.db.value("SELECT usage FROM turns WHERE session_id=? AND usage IS NOT NULL AND id!=? "
                                         "ORDER BY ended DESC LIMIT 1", session, turn_id) if session and not copy else None
            self.db.run("DELETE FROM tokens WHERE turn=? AND scope!='desk'", turn_id)
            self.db.insert("tokens", hash=_hash(token), scope="lead" if room["lead"] else "seat", room=room["id"],
                           seat=seat["name"], turn=turn_id)
            self.db.update("turns", turn_id, input_from_seq=start, session_id=seat["session_id"], session_key=key if session else None, model=seat["model"],
                           tree=json.dumps(before) if before is not None else None)
        still_s, left_s = config.load()["limits"]["turn_minutes"] * 60, run["deadline"] - time.time()
        # A turn that may last has no end of its own: `Runs.expire` ends it with the time of the whole work, which may change meanwhile.
        timeout_s = max(5.0, left_s if run["until"] else min(still_s, left_s))
        asker = self.core._run(run["parent_run"])["room"] if run["parent_run"] else room["id"]
        opened = bool(seat["web"]) or self.core._web(room["id"]) if room["id"] in self.core.family(asker) else self.core._web(asker)   # a lead may have gone on with the room of another conversation
        web = run["policy"]["door"] not in CHATS and self.core.adapters.reads_web(seat["harness"], write) and opened and run["policy"].get("web") is not False
        tools, withheld = toolbox.of_seat(json.loads(seat["tools"] or "[]"), write=write, asks=asks, lasts=min(timeout_s, 3600)) if self.core.adapters.tools(seat["harness"]) else ({}, {})
        skills, sub = self.core.skills.of_seat(seat, room), json.loads(seat["sub"] or "null")
        given = rules(room["cwd"], self.core.adapters.own_rules(seat["harness"])) if self.core._project(room) or run["policy"]["door"] == "owner" else None
        prompt = prompts.build(
            room=room, seat=seat, seats=seats, run=run, turn={**turn, "note": "\n".join(note)}, entries=entries, inbox=inbox,
            attached=attached, write=write, asks=asks and mode != "edits", edits=edits, boxed=edits and boxed or commands, skills=skills, sub=sub, web=web, tools=tools, withheld=withheld, memory=self.core.memory.told(room, seat, not self._goes_on(turn, session)), checks=self.core.checks.told(self.core._project(room), write), rules=given and rules_told(*given), lately="" if session or stage and stage.get("says") else self.core.recall.lately(run, room), fresh=not session, brief=first["ask"] if first["id"] != run["id"] else None,
            files=files, lead_note=self._lead_note(room, run) if room["lead"] else None, minutes=int(timeout_s / 60), still=int(still_s / 60) if run["until"] else None,
            messaging=not room["lead"] and self.core.seat_tools.may_message(turn), stage=stage, beside=comparing.told(self.core, turn), shared=bool(room["lead"] and self.core.tasks.of(room["id"])),
            order=orders.told(self.core, {**turn, "seqs": json.dumps(seqs)}))
        return {"harness": seat["harness"], "prompt": prompt, "cwd": room["cwd"], "model": seat["model"],
                "effort": seat["effort"], "write": write, "web": web, "tools": tools, "account": login,
                "session_id": seat["session_id"], "copy_of": copy and {k: copy[k] for k in ("session", "mark", "started", "ended")}, "token": token, "ask": asks or edits, "edits": edits, "mode": mode, "commands": commands, "sub": sub,
                "reads": [*self.core.files.reads(room["id"]), *(s["folder"] for s in skills)], "others": gate.others(self.core, room["id"]),
                "timeout_s": 7 * 86400 if run["until"] else timeout_s, "still_s": still_s if run["until"] else None,
                "usage_before": (copy["usage"] if copy else json.loads(before_usage).get("cumulative") if before_usage else None)}

    def _goes_on(self, turn: dict, session: str | None) -> bool:
        """Is what this session was told of the memory still in it? Not after a turn that did not end well, and in any case it is
        told in full again every 20th turn, because the CLI may have compacted it away."""
        if not session or turn["attempt"] > 1:
            return False
        before = self.db.value("SELECT state FROM turns WHERE room=? AND seat=? AND id<? ORDER BY id DESC LIMIT 1", turn["room"], turn["seat"], turn["id"])
        return before == "done" and self.db.value("SELECT count(*) FROM turns WHERE session_id=? AND id<?", session, turn["id"]) % 20 != 0

    def _session_key(self, room: dict, seat: dict, login: str | None) -> str:
        """A session belongs to the folder of the login it was made under. Its model may change, since each program goes on with
        another one; the empty second place is where the model stood."""
        entry = (config.load()["accounts"].get(seat["harness"]) or {}).get(login) if login else None
        return json.dumps([seat["harness"], None, login, entry, room["cwd"], *([True] if seat["sub"] and self.core.adapters.subs(seat["harness"])["fixed"] else []),
                           *filter(None, [self.core.adapters.session_form(seat["harness"])])])

    def _broken_write(self, run_id: int, seat: str) -> str | None:
        """How a write turn of this seat ended badly in this run. Only a new request may write again."""
        return self.db.value("SELECT state FROM turns WHERE run=? AND seat=? AND tree IS NOT NULL AND "
                             "state IN ('lost','failed','timeout')", run_id, seat)

    def _handled(self, room: str, seat: str) -> set[int]:
        """Entries this seat already got in a hand-off, follow-up or inbox turn."""
        rows = self.db.all("SELECT seqs, told FROM turns WHERE room=? AND seat=? AND state='done'", room, seat)
        born = json.loads(self.db.value("SELECT born FROM seats WHERE room=? AND name=?", room, seat) or "{}")         # in a branch, also before it began
        return set(born.get("had", ())) | {s for row in rows for s in json.loads(row["seqs"]) + json.loads(row["told"] or "[]")}

    def _lead_note(self, room: dict, run: dict) -> str:
        loaded = config.load()
        door = run["policy"]["door"]
        projects = [f"{n} ({'changes allowed' if self.core._may_write(door, n) else 'read-only'})" for n in loaded["projects"]]
        used = self.db.value(f"SELECT count(*) FROM runs {TEAM_RUNS}", run["id"])
        ready = [n for n, s in self.core._agents().items() if s["ok"]]
        teams = self.core._thread(door if door in CHATS and room["origin_ref"] else "web",
                                  room["origin_ref"] if door in CHATS and room["origin_ref"] else self.core.conversations.ref(room))[1]
        return "\n".join([
            *([TIDY] if run["policy"].get("tidy") else []),
            *self._crew_note(room),
            *(f"A room in this conversation: \"{t['name']}\" ({t['id']}): {', '.join(s['name'] for s in self.core._seats(t['id']))}."
              for t in teams[:5]),
            f"Current project: {room['project'] or 'none chosen'}. Projects: {', '.join(projects) or 'none configured'}.",
            f"Harnesses: {', '.join(ready)}. Models that the members of your rooms may use: {', '.join(loaded['lead']['models']) or 'any that list_models shows'}.",
            *(["Named members, whom the person knows by name. To use one, give its name as `harness`: " + "; ".join(
                f"{m['name']} ({' '.join(filter(None, [m['harness'], m['model']]))}){': ' + m['role'] if m['role'] else ''}"
                for m in self.core.members() if m["harness"] in ready) + "."] if any(m["harness"] in ready for m in self.core.members()) else []),
            *(["Groups that the person has set up. To use one, give its name as `team` to start_team: " + "; ".join(
                f"{t['name']} ({t['about'] or ', '.join(m['name'] for m in t['members'])})" for t in self.core.groups.listed() if not t["problem"]) + "."]
              if self.core.groups.names() else []),
            f"Runs of rooms left for this request: {loaded['lead']['max_teams'] - used}. A room has at most "
            f"{loaded['limits']['seats']} seats."])

    def _crew_note(self, room: dict) -> list[str]:
        """With whom the lead can share the work, and how far the shared work is."""
        hands, crew = self.core.tasks.hands(room), self.core.tasks.crew(room["project"])
        who = "; ".join(f"{s['name']} ({' '.join(filter(None, [s['harness'], s.get('model')]))}){': ' + s['role'] if s.get('role') else ''}" for s in hands.values())
        people = "; ".join(p["name"] + (f" ({p['about']})" if p["about"] else "") for p in crew["people"])
        now = self.core.tasks.words(room["id"])
        return [*([f"Whom plan_tasks can name in `for`: {who}; \"person\", who is the one you talk to" + (f"; and these people: {people}" if people else "") + "."] if hands else []),
                *(["When all tasks are joined, a second agent checks the whole by itself, before you hear of them. So plan no task that only checks."] if hands and self.core.reviews.on(room["project"]) else []),
                *([f"The task list of this conversation now:\n{now}"] if now else [])]

    def _lose_session(self, turn: dict, why: str) -> None:
        copying = self.db.value("SELECT copy_of FROM seats WHERE room=? AND name=?", turn["room"], turn["seat"])
        self.db.run("UPDATE seats SET session_id=NULL, session_key=NULL, copy_of=NULL WHERE room=? AND name=?", turn["room"], turn["seat"])
        name = "The lead" if turn["seat"] == "lead" else turn["seat"]
        self.core._message(turn["room"], turn["run"], "openteam", "notice", f"{name} could not go back in its own memory: {why.rstrip('.')}. It starts "
                           "fresh and reads the conversation up to here." if copying else f"{name} started fresh and reads the "
                           f"conversation again, because {why.rstrip('.')}.", [turn["seat"]], turn=turn["id"])

    def started(self, turn_id: int, pid: int, pid_started: float) -> None:
        self.db.update("turns", turn_id, pid=pid, pid_started=pid_started)

    def session_named(self, turn_id: int, session_id: str) -> None:
        with self.db.tx():
            turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
            seat = self.db.one("SELECT * FROM seats WHERE room=? AND name=?", turn["room"], turn["seat"])
            room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
            version = (self.core._agents().get(seat["harness"]) or {}).get("version")
            key = self._session_key(room, seat, self.core.accounts.of_turn(turn_id, seat))
            self.db.update("turns", turn_id, session_id=session_id, session_key=key)
            self.db.run("UPDATE seats SET session_id=?, session_key=?, cli_version=? WHERE room=? AND name=?", session_id, key, version,
                        turn["room"], turn["seat"])

    def tell_live(self, turn_id: int, text: str) -> None:
        """The answer of a running turn as far as it is written. It is not kept; the finished answer is."""
        with self.db.changed:
            self.core.live[turn_id] = {"n": self.core.live.get(turn_id, {"n": 0})["n"] + 1, "text": redact(text)}
            self.db.changed.notify_all()

    def limits_seen(self, turn_id: int, raw: dict) -> None:
        """What a CLI told about the limits of its account during a turn."""
        seat = self.db.one("SELECT s.* FROM seats s JOIN main.turns t ON t.room=s.room AND t.seat=s.name WHERE t.id=?", turn_id)
        if seat:
            self.core.accounts.seen(seat["harness"], self.core.accounts.of_turn(turn_id, seat), raw)

    def turn_tree(self, turn_id: int) -> dict:
        return tree(self.db.value("SELECT r.cwd FROM main.turns t JOIN main.rooms r ON r.id=t.room WHERE t.id=?", turn_id))

    def changes_of(self, turn: dict, now: dict) -> str:
        cwd = self.db.value("SELECT cwd FROM main.rooms WHERE id=?", turn["room"])
        before = json.loads(turn["tree"] or "{}")
        changed = tree_changes(cwd, before, now) if before and now else self.core.states.did(cwd, turn=turn["id"])
        if changed is None:
            return "Whether files changed is unknown."
        return f"Files changed during the turn: {_names(changed)}." if changed else "No file was changed."

    def finish_turn(self, turn_id: int, result, now_tree: dict) -> None:
        """Commit what a turn produced, retry it, or record why it failed; then move the run on."""
        self.core.holding.pop(turn_id, None)             # its process is gone
        with self.db.tx():
            turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
            self.core.accounts.turned(turn, result)   # before the usage is saved: it notes the login, and a limit that was hit
            usage = json.dumps(result.usage) if result.usage else None
            self.db.update("turns", turn_id, pid=None)  # the process is gone; see recover
            if turn["state"] != "running":  # cancelled or timed out meanwhile: the answer comes too late
                self.db.update("turns", turn_id, usage=usage)
                return
            self.db.update("turns", turn_id, usage=usage, model=result.model_used or turn["model"], mark=getattr(result, "mark", None))
            if result.session_id and result.session_id != turn["session_id"]:
                self.session_named(turn_id, result.session_id)
            submitted = json.loads(turn["submitted"] or "null")
            status, error = result.status, redact(str(result.error or result.status))[:1000]
            if status == "session_lost":
                if turn["session_id"] or self.db.value("SELECT copy_of FROM seats WHERE room=? AND name=?", turn["room"], turn["seat"]):
                    self._lose_session(turn, error)
                    if not result.began:
                        self.core._turn_state(turn_id, "queued", session_id=None, tree=None)
                        return
                status = "failed"
            self.db.run("UPDATE seats SET copy_of=NULL WHERE room=? AND name=? AND session_id IS NOT NULL", turn["room"], turn["seat"])     # it has its copy now
            if status == "done" and not submitted and not result.text.strip():
                status, error = "failed", "it returned an empty answer"
            if submitted or status == "done":
                if status != "done" and result.text.strip():
                    self._notice(turn, f"{turn['seat']} submitted its answer, and then its CLI ended with: {error}")
                self._commit(turn, submitted or {"answer": result.text, "summary": None}, result.denied)
            elif status == "failed" and self.core.lasting.pause(turn, error, now_tree) or status == "quota" and self.core.lasting.limit(turn, error, now_tree):
                return
            elif status == "failed" and not turn["tree"] and not turn["waits"] and turn["attempt"] < ATTEMPTS:
                self.core.steps.set_apart(turn_id)
                self.core._turn_state(turn_id, "queued", attempt=turn["attempt"] + 1, error=error, submitted=None,
                                      note=f"{INTERRUPTED} It ended with: {error}")
                return
            else:
                state = status if status in ("timeout", "cancelled") else "failed"
                self.fail(turn, state, f"{status}: {FULL if status == 'quota' else ''}{error}" if status in ("quota", "auth") else error, now_tree)
            self.core.advance(turn["run"], now_tree)

    def _commit(self, turn: dict, answer: dict, denied=()) -> None:
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        seqs = json.loads(turn["seqs"])
        to, reply_to = [], None
        if turn["kind"] == "handoff":
            reply_to = seqs[0]
            to = [self.core._messages("seq=?", reply_to)[0]["sender"]]
        elif room["lead"]:
            to = ["human"]
        shown = {f["id"]: f for f in [*self.core.files.of_turn(turn["id"]), *self.core.files.linked(room, turn, answer["answer"])]}
        self.core._message(turn["room"], turn["run"], turn["seat"], "answer", answer["answer"], to, turn=turn["id"],
                           reply_to=reply_to, summary=answer["summary"], files=list(shown.values()))
        if turn["kind"] == "round":
            self.db.run("UPDATE seats SET last_seq_seen=max(last_seq_seen,?) WHERE room=? AND name=?",
                        turn["input_to_seq"], turn["room"], turn["seat"])
        run, whole = self.core._run(turn["run"]), answer["answer"]
        if turn["round"] < run["rounds"] or len(whole) > SPOKEN_CHARS:  # the checked answer follows, or it is too long
            whole = gist({"text": whole, "summary": answer["summary"]}) + "\n\n(shortened)"
        if not any(q["turn"] == turn["id"] for q in self.core._open_questions(run["id"])):  # one that asked has nothing to report yet
            self.core._speak(room, run, turn["seat"], whole, to[0] if to else None)
        if answer.get("findings"):
            notes.record(self.core, turn, answer)
        # What the person refused, the person knows; the step says it too.
        if denied and not self.db.one("SELECT 1 FROM approvals WHERE turn=? AND state='denied'", turn["id"]):
            self._notice(turn, f"{turn['seat'][:1].upper()}{turn['seat'][1:]} was not allowed to use: {_names(sorted(set(denied)))}.")
        self.core._turn_state(turn["id"], "done", error=None)

    def _notice(self, turn: dict, text: str, to=(), reply_to=None) -> None:
        self.core._message(turn["room"], turn["run"], "openteam", "notice", text, to, turn=turn["id"], reply_to=reply_to)

    def fail(self, turn: dict, state: str, error: str, now_tree: dict) -> None:
        text = f"{turn['seat'][:1].upper()}{turn['seat'][1:]} was stopped." if state == "cancelled" else f"{turn['seat']} did not answer ({state}): {error}"
        if turn["tree"]:
            text += " " + self.changes_of(turn, now_tree)
        if turn["kind"] == "handoff":
            asked = json.loads(turn["seqs"])[0]
            self._notice(turn, text, [self.core._messages("seq=?", asked)[0]["sender"]], asked)
        else:
            self._notice(turn, text)
        self.core._turn_state(turn["id"], state, error=error)

    def interrupted(self, turn_id: int, now_tree: dict | None, clean: bool) -> None:
        """The daemon stopped (clean) or crashed while this turn was running."""
        self.core.holding.pop(turn_id, None)             # its process is gone
        with self.db.tx():
            self.db.update("turns", turn_id, pid=None)
            turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
            if turn["state"] != "running":
                return
            self.db.run("DELETE FROM tokens WHERE turn=?", turn_id)
            if turn["submitted"]:
                self._commit(turn, json.loads(turn["submitted"]))
            elif turn["tree"]:
                self.core.lasting.cut_off(turn, now_tree)
            elif clean or turn["attempt"] < ATTEMPTS:
                self.core.steps.set_apart(turn_id)
                self.core._turn_state(turn_id, "queued", attempt=turn["attempt"] + (not clean), note=INTERRUPTED)
                return
            else:
                self.fail(turn, "failed", "it was interrupted twice", now_tree)
            self.core.advance(turn["run"], now_tree)

    def recover(self, kill_orphan) -> None:
        """After a crash: stop what is left of the old processes, then settle every running turn."""
        self.core.backs.recover()
        # A cancelled turn keeps its pid until its process is gone.
        turns = self.db.all("SELECT * FROM main.turns WHERE state='running' OR pid IS NOT NULL")
        with ThreadPoolExecutor(8) as pool:  # each may take seconds to end, and the clients wait
            stopped = list(pool.map(lambda t: bool(t["pid"]) and kill_orphan(t["pid"], t["pid_started"]), turns))
        self.core.states.recover()
        self.core.checks.recover(kill_orphan)
        with self.db.tx():
            self.db.run("DELETE FROM tokens WHERE turn IS NOT NULL")
            away = time.time() - (self.db.value("SELECT max(at) FROM events") or time.time())     # it does not count
            self.db.run(f"UPDATE runs SET until=until+?, deadline=max(deadline+?,?) WHERE state IN {ACTIVE}", away, away, time.time() + config.load()["limits"]["minutes"] * 60)
        for turn, done in zip(turns, stopped):
            log.info("recovering turn %s of %s (process stopped: %s)", turn["id"], turn["room"], done)
            self.interrupted(turn["id"], self.turn_tree(turn["id"]) if turn["tree"] else None, clean=False)
        with self.db.tx():
            for run in self.db.all(f"SELECT id FROM runs WHERE state IN {ACTIVE}"):
                self.core.advance(run["id"])
