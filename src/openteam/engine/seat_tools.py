"""What a member can do from inside its turn. The tools of a seat carry these names (mcp.py)."""
from __future__ import annotations

import json
import re

from ..crew import comparing
from ..crew import findings as notes
from ..system.callers import Principal, Refused, check_text
from ..system.redact import redact
from .runs import DEPTH


def _unwrap(answer: str, summary) -> tuple:
    """Small models sometimes write the rest of the tool call into `answer`: </answer><parameter name="summary">..."""
    found = re.search(r'</answer>\s*((?:<parameter name="\w+">.*)?)\Z', answer, re.S)
    if not found:
        return answer, summary
    rest = dict(re.findall(r'<parameter name="(\w+)">(.*?)\s*(?=</|<parameter |\Z)', found[1], re.S))
    return answer[:found.start()].rstrip() or answer, summary or rest.get("summary")


class SeatTools:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def message_teammate(self, p: Principal, *, to=None, text=None) -> dict:
        self.core._allow(p, "seat")
        text = check_text(text, "text")
        turn = self.core._turn(p)
        others = [s["name"] for s in self.core._seats(p.room) if s["name"] != p.seat]
        elsewhere = self.core.peers.of(p.room)
        if to in elsewhere:
            return self.core.peers.tell(p, turn, to, text)
        others += elsewhere
        if to not in others:
            raise Refused("unknown_seat", f"No teammate {to!r}.", allowed=others,
                          next="Use ask_user for the person." if to in ("human", "user", "coordinator") else None)
        if turn["depth"] >= DEPTH:
            raise Refused("limit_depth", "A turn that answers a teammate cannot message others.", 429,
                          next="Answer with what you know and say what is missing.")
        if not self.may_message(turn):
            raise Refused("not_yet", "In this round every seat answers on its own.", 409,
                          next="Submit your own answer; say in it what a teammate could settle.")
        with self.db.tx():
            # One message per teammate and turn. The turn keeps its id when it is retried, so a second
            # attempt cannot send again, however it words the message.
            sent = self.core._messages("turn=? AND kind='note' AND recipients=?", turn["id"], json.dumps([to]))
            if sent:
                return {"sent": False, "already_sent": sent[0]["seq"], "text": sent[0]["text"],
                        "next": f"One message per teammate in a turn. {to}'s reply comes in a later turn."}
            run = self.core._run(turn["run"])
            seq = self.core._message(p.room, run["id"], p.seat, "note", text, [to], turn=turn["id"])
            self.core._speak(self.db.one("SELECT * FROM rooms WHERE id=?", p.room), run, p.seat, text, to)
            queued = self.core._queue(run, to, "handoff", [seq], turn["depth"] + 1, turn["id"], turn["input_to_seq"])
        if not queued:
            raise Refused("limit_turns", f"The run has used up its turns, so {to} will not reply.", 429,
                          next="Finish with what you know.")
        return {"sent": True, "seq": seq, "next": f"Do not wait. {to}'s reply comes in a later turn of yours. "
                                                  "Now finish this turn with submit_result."}

    def may_message(self, turn: dict) -> bool:
        """Not while a team answers independently: a message would give the thinking away, and the reply would
        come after the answer. A turn that answers a teammate cannot message others either."""
        run = self.core._run(turn["run"])
        if run["policy"].get("answers"):
            return False
        if run["flow"]:                   # in a saved team the way of working decides who hears whom
            return False
        if self.core.peers.of(run["room"]):
            return True
        opening = self.db.value("SELECT min(id) FROM runs WHERE room=?", run["room"]) == run["id"] or run["mode"] == "deliberation"
        alone = len(self.core._seats(run["room"])) < 2
        return not (alone or turn["depth"] >= DEPTH or (opening and run["round"] == 1 and len(run["seats"]) > 1))

    def may_message_now(self, p: Principal) -> bool:
        return p.scope == "seat" and self.may_message(self.core._turn(p))

    def ask_user(self, p: Principal, *, question=None, options=None) -> dict:
        self.core._allow(p, "seat", "lead")
        question = check_text(question, "question")
        options = [redact(str(o).strip())[:200] for o in options or () if str(o).strip()][:6]
        with self.db.tx():
            turn = self.core._turn(p)
            if (self.core._run(turn["run"])["flow"] or {}).get("review"):
                raise Refused("not_now", "Nobody answers while a change is checked.", 409, next="Go on with what you can find out, and name the question in your answer.")
            asked = [q for q in self.core._open_questions(turn["run"]) if q["turn"] == turn["id"]]
            if asked:
                return {"asked": False, "already_asked": asked[0]["text"], "next": "One question per turn. End your turn now."}
            seq = self.core._ask(self.core._run(turn["run"]), p.seat, question, turn=turn["id"], options=options or None)
        return {"asked": True, "seq": seq, "next": "End your turn now. The answer comes in a later turn of yours."}

    def submit_result(self, p: Principal, *, answer=None, summary=None, findings=None, quiet=None, points=None, settled=None, goal=None, claims=None, compare=None) -> dict:
        self.core._allow(p, "seat", "lead")
        answer, summary = _unwrap(check_text(answer, "answer"), summary)
        turn = self.core._turn(p)
        handed = comparing.handed_in(self.core, turn, claims, compare)
        if self.core.groups.checking(turn):               # reads files, so before the transaction
            if points:
                if findings == "none":
                    raise Refused("invalid", "`points` go with `findings` \"some\".")
                handed["points"] = notes.points(self.db.value("SELECT cwd FROM rooms WHERE id=?", turn["room"]), points)
            if settled:
                handed["settled"] = notes.settled(self.core, turn, settled)
        with self.db.tx():
            turn = self.core._turn(p)
            if self.core.groups.checking(turn) and findings not in ("none", "some"):
                raise Refused("findings_needed", "Say whether you found problems that must be repaired.", allowed=("none", "some"),
                              next="Call submit_result again with your whole answer and `findings`.")
            self.db.update("turns", turn["id"], submitted=json.dumps({
                "answer": redact(answer), "summary": redact(str(summary))[:1000] if summary else None, "findings": findings,
                **({"quiet": True} if quiet is True and self.unasked(turn["run"]) else {}), **handed,
                **({"goal": goal} if goal in ("going", "reached", "blocked") and self.core._run(turn["run"])["policy"].get("goal") else {})}))
        return {"accepted": True, "next": "End your turn now with one short sentence."}

    def unasked(self, run_id: int) -> bool:
        """A run that OpenTeam started by itself: from a check-back or a routine."""
        return bool(self.core._run(run_id)["policy"].get("routine")
                    or self.db.value("SELECT m.sender='openteam' FROM runs r JOIN messages m ON m.seq=r.base_seq WHERE r.id=?", run_id))

    def record_refusal(self, p: Principal, refusal: Refused) -> None:
        """Limits and missing rights that an agent ran into stay visible in its room."""
        if p.turn and p.scope != "desk" and refusal.status in (403, 429):
            turn = self.db.one("SELECT * FROM turns WHERE id=?", p.turn)
            self.core._message(turn["room"], turn["run"], "openteam", "refused", f"{turn['seat']}: {refusal.message}", turn=p.turn)
