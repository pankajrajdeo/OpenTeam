"""Reading a large change in order: a member sorts the parts of the diff into steps, and the server keeps them honest.

A part is one hunk of a file's patch, named `file#1`, `file#2`. The member only names parts; what is shown is always
drawn from the diff. "Seen" marks are kept per part, so both views of the changes agree."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

from ..engine import prompts
from ..projects import folders as projects
from ..system.routes import route

STEPS = 10
SHOWN = 60_000      # characters of the diff that go along with the task; parts beyond are only named


def cut(patch: str) -> list[str]:
    """The hunks of one file's patch; a file without any is one part. The page cuts the same way."""
    found = re.split(r"(?m)^(?=@@)", patch)
    return found[1:] or [""]


def parts(top: str, file: dict) -> list[dict]:
    """Each part with what a "Seen" mark holds on to: its changed lines, not where they stand. Where they are not all
    shown, the file's size and time stand in."""
    out, again = [], {}
    for number, hunk in enumerate(cut(file["patch"]), 1):
        body = hunk.partition("\n")[2].rstrip("\n")
        of = [body, file["new"], file["gone"], again.setdefault(body, 0)]
        again[body] += 1
        if not hunk or len(file["patch"]) >= projects.MAX_DIFF:
            of += [file["added"], file["removed"]]
            try:
                info = os.lstat(os.path.join(top, file["name"]))
                of += [info.st_size, info.st_mtime_ns]
            except OSError:
                pass
        out.append({"id": f"{file['name']}#{number}", "hash": hashlib.sha256(json.dumps(of).encode()).hexdigest()[:16], "text": hunk})
    return out


def state(files: list[dict]) -> str:
    """One name for the state of the files that an order was made for."""
    return hashlib.sha256(json.dumps(sorted((f["name"], p["hash"]) for f in files for p in f["parts"])).encode()).hexdigest()[:16]


def _text(value, name: str) -> str:
    from ..engine.core import _text as text  # core imports this module
    return text(value, name)


def _working(core, row: dict) -> bool:
    """Whether the member still has the request before it."""
    for turn in core.db.all("SELECT t.seqs, r.base_seq FROM turns t JOIN runs r ON r.id=t.run WHERE t.seat=? AND "
                            "t.state IN ('queued','running')", row["seat"]):
        if turn["base_seq"] == row["seq"] or row["seq"] in json.loads(turn["seqs"]):
            return True
    return False


def ask(core, p, ident: str, to: str, run: int) -> dict:
    """Ask a member to put the changes in order. It is an ordinary message of the person, so it shows in the chat."""
    room = core._room(p, ident)
    to = _text(to, "to")
    found = projects.shown(core, room, run)
    offered = {part["id"]: [f["name"], part["hash"]] for f in found["files"] for part in f["parts"]}
    if not offered:
        raise projects.refuse("nothing", "There are no changes to put in order.", 409)
    last = core.db.one("SELECT * FROM orders WHERE room=? AND run=? ORDER BY id DESC LIMIT 1", ident, run)
    if last and last["steps"] is None and _working(core, last):
        raise projects.refuse("busy", "The changes are being put in order already.", 409, next="Wait for it, or stop the work.")
    before = core.db.value("SELECT max(seq) FROM messages") or 0
    core.say_in_thread(p, origin_ref=core._ref(room), text="Put these changes in an order to read.", to=["crew" if to == "lead" else to])
    family = core.family(ident)
    marks = ",".join("?" * len(family))
    seq = core.db.value(f"SELECT max(seq) FROM messages WHERE kind='ask' AND seq>? AND room IN ({marks})", before, *family)
    if not seq:
        raise projects.refuse("busy", "Your message answered an open question, so no order was asked for.", 409, next="Try again.")
    with core.db.tx():
        core.db.insert("orders", room=ident, run=run, tree=state(found["files"]), parts=json.dumps(offered), seq=seq,
                       seat="lead" if to in ("lead", "crew") else to, at=time.time())
    return {"asked": to}


def asked(core, turn: dict) -> dict | None:
    """The request for an order that this turn works on, while none was handed in."""
    base = core.db.value("SELECT base_seq FROM runs WHERE id=?", turn["run"])
    seqs = {base, *json.loads(turn["seqs"])}
    for row in core.db.all("SELECT * FROM orders WHERE seat=? AND steps IS NULL ORDER BY id DESC LIMIT 20", turn["seat"]):
        if row["seq"] in seqs:
            return row
    return None


def told(core, turn: dict) -> str:
    """What goes into the prompt: how to order, and the parts by their names."""
    row = asked(core, turn)
    if not row:
        return ""
    offered = json.loads(row["parts"])
    room = core.db.one("SELECT * FROM rooms WHERE id=?", row["room"])
    by_id = {part["id"]: part["text"] for f in projects.shown(core, room, row["run"])["files"] for part in f["parts"]}
    listed, used = [], 0
    for ident in offered:
        text = by_id.get(ident, "") if used < SHOWN else ""
        used += len(text)
        listed.append(f"### {ident}\n{text}".rstrip())
    return (f"## Put the changes in order\nThe person wants to read this change step by step. Hand the order in with `order_changes`: at "
            f"most {STEPS} steps, what is hard to undo first, then the core, then what uses it. Each step has a short title, two to "
            "four plain sentences on what to look at, and the names of its parts. Each part stands once at most. Leave imports, lock "
            "files and repetition out: they are shown under \"The rest\". Change no file. Then submit one sentence as your answer.\n\n"
            + prompts.frame("The parts of the change", "\n\n".join(listed)))


def hand_in(core, p, steps) -> dict:
    core._allow(p, "seat", "lead")
    row = asked(core, core._turn(p))
    if not row:
        raise projects.refuse("not_allowed", "Nobody asked you to put changes in order.", 403)
    offered = json.loads(row["parts"])
    if not isinstance(steps, list) or not 0 < len(steps) <= STEPS:
        raise projects.refuse("invalid", f"Give from 1 to {STEPS} steps.")
    kept, used = [], set()
    for step in steps:
        step = step if isinstance(step, dict) else {}
        title, names = _text(step.get("title"), "title"), step.get("parts")
        if not isinstance(names, list) or not names:
            raise projects.refuse("invalid", f"The step {title[:60]!r} names no parts.", allowed=list(offered))
        for name in names:
            if name not in offered or name in used:
                why = "stands in an order twice" if name in used else "is not a part of this change"
                raise projects.refuse("invalid", f"{str(name)[:200]!r} {why}. Name each part once at most, from the list.",
                              allowed=[n for n in offered if n not in used])
            used.add(name)
        kept.append({"title": title[:120], "text": str(step.get("text") or "")[:800], "parts": [offered[n] for n in names]})
    with core.db.tx():
        core.db.run("UPDATE orders SET steps=?, at=? WHERE id=?", json.dumps(kept), time.time(), row["id"])
    return {"steps": len(kept), "the_rest": len(offered) - len(used), "next": "Submit one sentence as your answer."}


def listed(core, ident: str, run: int, files: list[dict]) -> dict | None:
    """The latest order for these changes, for the page. Parts are named by file and hash, so a step shows today's lines
    only where they are the ones that were ordered."""
    row = core.db.one("SELECT * FROM orders WHERE room=? AND run=? ORDER BY id DESC LIMIT 1", ident, run)
    if not row:
        return None
    if row["steps"] is None:
        return {"seat": row["seat"], "pending": _working(core, row), "steps": None}
    return {"seat": row["seat"], "steps": json.loads(row["steps"]), "current": row["tree"] == state(files), "at": row["at"]}


@route("POST", "/api/rooms/([^/]+)/order", "owner", "web")
def _order(call, ident):
    """Ask the member `to` to put the changes in order; `run` when the panel shows one run only."""
    run = call.args.get("run")
    return ask(call.core, call.p, ident, call.args.get("to"), run if isinstance(run, int) else 0)
