"""What a checking member found, as notes at their lines: the person can have each repaired, ask about it, or say that it is
not a problem, and after a repair the checker says for each whether it is repaired. Called by the core and by saved teams.

The answer of the checker stays the complete text. A CLI that hands in no points ends its check as before.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..engine import prompts
from ..projects import folders as projects
from ..system.callers import Refused
from ..system.redact import redact
from ..system.routes import route

MOST = 20              # points of one hand-in
QUOTE_LINES = 30       # of the lines that are kept with a finding
FILE = 1_000_000       # a larger file gets no quote
OPEN = ("open", "still")


def _refuse(message: str, **more):
    return Refused("invalid", message, **more)


def _lines(path: Path) -> list[str] | None:
    try:
        if not path.is_file() or path.stat().st_size > FILE:
            return None
        return redact(path.read_text()).split("\n")
    except (OSError, UnicodeDecodeError):
        return None


def top(cwd: str) -> str:
    return projects.git(cwd, "rev-parse", "--show-toplevel").stdout.strip() or cwd


def _place(cwd: str, root: str, point: dict) -> dict:
    """The file and lines that a point names, as far as they exist, and what stands there now."""
    named, line, end = str(point.get("file") or "").strip(), point.get("line"), point.get("end")
    if not named:
        return {"path": None, "line": None, "end": None, "quote": None}
    try:
        path = Path(os.path.realpath(os.path.join(cwd, named)))
        inside = path.is_relative_to(os.path.realpath(cwd))
    except (OSError, ValueError):
        inside = False
    lines = _lines(path) if inside else None
    out = {"path": os.path.relpath(path, os.path.realpath(root)) if lines is not None else redact(named)[:500], "line": None, "end": None, "quote": None}
    if lines is not None and isinstance(line, int) and 0 < line <= len(lines):
        end = min(end if isinstance(end, int) and end >= line else line, len(lines), line + QUOTE_LINES - 1)
        out.update(line=line, end=end, quote="\n".join(lines[line - 1:end]))
    return out


def points(cwd: str, raw) -> list[dict]:
    """The points of a hand-in, checked, with the lines taken from the files. Reads files, so it is called before the transaction."""
    if len(raw) > MOST:
        raise _refuse(f"At most {MOST} points: keep those that matter most, and put the rest in `answer`.")
    root, out = top(cwd), []
    for point in raw:
        title = str(point.get("title") or "").strip() if isinstance(point, dict) else ""
        if not title:
            raise _refuse("Each point needs a `title`.")
        out.append({**_place(cwd, root, point), "title": redact(title)[:120], "why": redact(str(point.get("why") or "")).strip()[:2000],
                    "fix": redact(str(point.get("fix") or "")).strip()[:2000], "weight": "should" if point.get("weight") == "should" else "must"})
    return out


def of(core, room: str, where: str = "1", *args) -> list[dict]:
    """Findings of the whole conversation that a room belongs to."""
    rooms = core.family(room)
    return core.db.all(f"SELECT * FROM findings WHERE room IN ({','.join('?' * len(rooms))}) AND {where} ORDER BY id", *rooms, *args)


def to_settle(core, turn: dict) -> list[dict]:
    """The findings that this member reported and nobody has closed. Who checks a change a second time settles those of the first time, whoever reported them."""
    again = core.db.value("SELECT flow IS NOT NULL AND json_extract(flow,'$.review.round')>1 FROM runs WHERE id=?", turn["run"])
    return of(core, turn["room"], "(seat=? OR ?) AND state IN ('open','still')", turn["seat"], bool(again))


def settled(core, turn: dict, raw) -> list[dict]:
    allowed = {f["id"] for f in to_settle(core, turn)}
    out = []
    for one in raw:
        if not isinstance(one, dict) or one.get("id") not in allowed or one.get("state") not in ("repaired", "still"):
            raise _refuse("Each entry of `settled` names one of your findings by its number, with `state` \"repaired\" or \"still\".", allowed=sorted(allowed))
        out.append({"id": one["id"], "state": one["state"], "note": redact(str(one.get("note") or ""))[:1000]})
    return out


def record(core, turn: dict, answer: dict) -> None:
    """When the answer of a checking turn is saved. The caller holds the transaction."""
    closed = [f for f in of(core, turn["room"]) if f["state"] == "dismissed"]
    for one in answer.get("settled") or []:
        core.db.run("UPDATE findings SET state=?, note=?, by=? WHERE id=? AND state!='dismissed'", one["state"], one["note"] or None, turn["seat"], one["id"])
    if answer.get("findings") == "none":            # nothing must be repaired: what it reported in this run, or was to look at again, is repaired
        named = {one["id"] for one in answer.get("settled") or []}
        again = [f["id"] for f in to_settle(core, turn) if f["id"] not in named and (f["run"] == turn["run"] or f["asked"] or f["weight"] == "must")]
        core.db.run(f"UPDATE findings SET state='repaired', by=? WHERE id IN ({','.join('?' * len(again)) or 'NULL'})", turn["seat"], *again)
    for one in answer.get("points") or []:
        # What the person has set aside does not come back under the same place or name.
        before = next((f for f in closed if f["path"] == one["path"] and (one["quote"] and f["quote"] == one["quote"] or f["title"] == one["title"])), None)
        core.db.insert("findings", room=turn["room"], run=turn["run"], turn=turn["id"], seat=turn["seat"], **one,
                       state="dismissed" if before else "open", note=before and before["note"], by="human" if before else None, at=time.time())


def stands(core, turn: dict) -> bool:
    """Is anything left of what this checker reported in this turn? Without points its word counts."""
    named = [s["id"] for s in json.loads(turn["submitted"] or "{}").get("settled") or [] if s["state"] == "still"]
    rows = core.db.all(f"SELECT state FROM findings WHERE turn=? OR id IN ({','.join('?' * len(named)) or 'NULL'})", turn["id"], *named)
    return not rows or any(r["state"] != "dismissed" for r in rows)


def line(f: dict) -> str:
    where = f"{f['path']}:{f['line']}" if f["line"] else f["path"] or "no place"
    return f"#{f['id']} ({f['weight']}, by {f['seat']}, {where}) {f['title']}"


def told(core, run: dict, seat: str, phase: str | None) -> str:
    """What the prompt of a repair or a check says about the findings so far."""
    found = of(core, run["room"])
    left = to_settle(core, {"room": run["room"], "run": run["id"], "seat": seat}) if phase == "check" else [f for f in found if f["state"] in OPEN]
    aside = [f for f in found if f["state"] == "dismissed"]
    out = []
    if phase == "check":
        out.append("Hand each problem in also in `points`, with its title, file, first and last line, how you know, the smallest repair and whether it "
                   "must or should be repaired. `answer` stays the complete text.")
        if left:
            out.append("You reported the findings listed below. Say in `settled` for each, by its number, whether it is \"repaired\" or \"still\" there. "
                       "Put only new problems in `points`.")
    if left and phase in ("check", "repair"):
        out.append(prompts.frame("Findings that are open", "\n".join(line(f) + (f"\n  {f['why']}" if f["why"] else "") for f in left)))
    if aside and phase in ("check", "repair"):
        out.append("The person decided that the following are not problems. Do not report or repair them.\n" +
                   prompts.frame("Not problems", "\n".join(line(f) + (f"\n  The person says: {f['note']}" if f["note"] else "") for f in aside)))
    return "\n\n".join(out)


def tally(core, run: int) -> str | None:
    states = [r["state"] for r in core.db.all("SELECT state FROM findings WHERE run=?", run)]
    if not states:
        return None
    parts = [f"{n} {words}" for words, n in (("repaired", states.count("repaired")), ("not a problem", states.count("dismissed")),
                                             ("left", sum(s in OPEN for s in states))) if n]
    return f"{len(states)} {'finding' if len(states) == 1 else 'findings'}: {', '.join(parts)}."


def listed(core, room: str, root: str) -> list[dict]:
    """For the panel of changes. `at` is where the quoted lines stand now; None when they are not in the file any more."""
    files: dict[str, list[str] | None] = {}
    out = []
    for f in of(core, room):
        at = None
        if f["quote"] is not None:
            if f["path"] not in files:
                files[f["path"]] = _lines(Path(root) / f["path"])
            lines, quote = files[f["path"]] or [], f["quote"].split("\n")
            there = [i + 1 for i in range(len(lines)) if lines[i:i + len(quote)] == quote]
            at = min(there, key=lambda n: abs(n - f["line"]), default=None)
        out.append({**{k: f[k] for k in ("id", "room", "run", "seat", "path", "line", "end", "quote", "title", "why", "fix", "weight", "state", "note")}, "at": at})
    return out


@route("POST", r"/api/findings/(\d+)/dismiss", "owner", "web")
def _dismiss(call, ident):
    """The person says that a finding is not a problem. The reason, if one is given, goes to the checker next time."""
    core = call.core
    with core.db.tx():
        found = core.db.one("SELECT * FROM findings WHERE id=?", int(ident))
        if not found:
            raise _refuse("This finding is not here any more.")
        core._room(call.p, found["room"])
        note = redact(str(call.args.get("note") or "")).strip()[:1000] or None
        core.db.run("UPDATE findings SET state='dismissed', note=?, by='human' WHERE id=?", note, found["id"])
    return {"id": found["id"], "state": "dismissed", "note": note}
