"""What a member asks the person, and the answer to it."""
from __future__ import annotations

import time

from ..crew import stall
from ..system.redact import redact
from .approvals import WAIT_S
from .db import ACTIVE

LATE = "The person has not answered yet. Go on without it, and say what is left open. If an answer comes, you get it in a later turn."


class Questions:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.held: dict[int, str | None] = {}      # a question for whose answer a CLI waits in the middle of its turn -> the answer

    def put(self, turn_id: int, text: str, options=(), later: bool = False, gone=lambda: False) -> dict:
        """The CLI of a member asks something itself, in the middle of its turn, and waits: {"allow": is there an answer, "message": its words}.
        With `later` it does not wait. An answer for which nobody waits any more begins a turn, like the answer to `ask_user`."""
        with self.db.changed:
            with self.db.tx():
                turn = self.db.one("SELECT * FROM turns WHERE id=?", turn_id)
                if not turn or turn["state"] != "running":
                    return {"allow": False, "message": "This turn has ended.", "edited": None}
                seq = self._ask(self.core._run(turn["run"]), turn["seat"], text[:4000], turn=turn_id, options=[redact(o)[:200] for o in options] or None)
                if not later:
                    self.held[seq] = None
            end = time.monotonic() + WAIT_S
            try:
                while not later and self.held[seq] is None and not (self.core.closing or gone() or time.monotonic() > end):
                    self.db.changed.wait(5)
                said = self.held.get(seq)
            finally:
                self.held.pop(seq, None)
        return {"allow": said is not None, "message": LATE if said is None else said, "edited": None}

    def _open_questions(self, run_id: int) -> list[dict]:
        return self.core._messages("run=? AND kind='question' AND seq NOT IN (SELECT reply_to FROM messages "
                                   "WHERE run=? AND reply_to IS NOT NULL)", run_id, run_id)

    def _ask(self, run: dict, sender: str, text: str, turn=None, ref_run=None, copy_of=None, options=None) -> int:
        """Questions are put to the person one at a time, so that a plain reply can only mean the oldest."""
        waiting, who = self._open_questions(run["id"]), "OpenTeam" if sender == "openteam" else sender
        self.core.groups.pause(run)
        seq = self.core._message(run["room"], run["id"], sender, "question", text, ["human"], turn=turn, ref_run=ref_run,
                                 reply_to=copy_of, options=options)
        self.core._run_state(run, "needs_input", {"question": redact(text)})
        if not waiting:
            choices = "".join(f"\n{n}. {o}" for n, o in enumerate(options or (), 1))
            self.core._deliver(run["room"], run["id"], "question", f"{who} asks: {text}{choices}")
        parent = self.core._run(run["parent_run"]) if run["parent_run"] else None
        if parent and parent["state"] in ACTIVE:
            name = self.db.value("SELECT name FROM rooms WHERE id=?", run["room"])
            self._ask(parent, f"{who} in \"{name}\"", text, ref_run=run["id"], copy_of=seq, options=options)
        return seq

    def next_question(self, run: dict, closed: int) -> bool:
        """After question `closed`: post the one that waited behind it. False when none is open."""
        left = self._open_questions(run["id"])
        if left and left[0]["seq"] > closed:
            self.core._deliver(run["room"], run["id"], "question", f"{left[0]['sender']} asks: {left[0]['text']}")
        return bool(left)

    def answer(self, run: dict, sender: str, text: str, door: str, to=None, files=(), phone=False) -> list[str]:
        """Answer the oldest open question, or the oldest of each seat in `to`. Returns who had asked."""
        questions = self._open_questions(run["id"])
        oldest = {q["sender"]: q for q in reversed(questions)}
        chosen = [oldest[name] for name in to if name in oldest] if to else questions[:1]
        for question in chosen:
            # The same question may also be open in the lead's room (a copy, in reply to it) or in the child room.
            both = [question, *self.core._messages("kind='question' AND (seq=? OR reply_to=?)", question["reply_to"], question["seq"])]
            for one in sorted(both, key=lambda q: "ref_run" not in q):     # the copy first: the answer may end the run that asked
                self._close(self.core._run(one["run"]), one, sender, text, door, self.core.files.attach(files, one["room"]) if files else None, phone)
                files = [self.db.one("SELECT * FROM files WHERE id=?", f["id"]) for f in files or ()]
        return [q["sender"] for q in chosen]

    def _close(self, run: dict, question: dict, sender: str, text: str, door: str, files=None, phone=False) -> None:
        self.core._restrict(run, door, phone)
        self.core.lasting.heard(run)
        copy = "ref_run" in question
        seq = self.core._message(run["room"], run["id"], sender, "answer", text, [] if copy else [question["sender"]],
                                 reply_to=question["seq"], files=files)
        if not copy and stall.asked(self.core, run, question["seq"]):
            return stall.answered(self.core, run, text, seq)
        cut_off = None if copy else self.core.lasting.asked(question)
        if cut_off:
            self.core.lasting.answered(cut_off, text, seq)
        elif not copy and self.core.groups.asked(run, question["seq"]):
            self.core.groups.answered(run, text, seq)
        elif not copy and self.core.tasks.asked(run, question["seq"]):
            self.core.tasks.answered(run, text, seq)
        elif not copy and question["seq"] in self.held:
            found = self.core._messages("seq=?", seq)[0]
            self.held[question["seq"]] = found["text"] + self.core.files.told(found.get("files") or [])
        elif not copy:
            self.core._queue(run, question["sender"], "inbox", [seq])
        more = self.next_question(run, question["seq"])
        self.core._run_state(run, "needs_input" if more else "running", deadline=(run["deadline"] if more else self.core.groups.resume(run)) if run["flow"]
                             else self.core.lasting.deadline(run))
        self.core.advance(run["id"])
