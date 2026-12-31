"""Whether what a member wants to remember has to wait for the person's yes. A boundary of security: it is decided here, in code, from
what OpenTeam recorded, and never by a model. What cannot be known counts the strict way.
"""
from __future__ import annotations

import json

from ..engine import waiting
from ..engine.steps import PER_TURN
from ..projects import links
from . import routines

# Where text of other people stands in a conversation: the frames that OpenTeam puts it in (waiting.py, links.py, pullwatch.py, routines.py).
OTHERS = (waiting.COLLEAGUE.partition("{mark} ")[2][:60], waiting.EARLIER.partition("{mark} ")[2][:60], routines.FOUND.partition("{mark} ")[2][:40],
          f"## {links.ABOUT}\n")
BECAUSE = {"others": "this conversation carries other people's words", "web": "this conversation read the web",
           "tools": "this conversation used other services", "own agent": "your own coding agent had a part in this conversation",
           "many": "it had saved five things in this piece of work already", "asked": "you chose to be asked each time"}


def _around(core, room: str) -> list[dict]:
    """Every room whose text a session in this one may hold: its conversation, and what it was branched from."""
    found, more = {}, [room]
    while more:
        one = more.pop()
        row = one not in found and core.db.one("SELECT * FROM main.rooms WHERE id=?", one)
        if not row:
            continue
        found[one] = row
        more += [*core.family(one), row["parent_room"], row["branch_of"], *(r["id"] for r in core.db.all("SELECT id FROM main.rooms WHERE parent_room=?", one))]
    return list(found.values())


def _others(core, rooms: list[dict]) -> bool:
    ids = [r["id"] for r in rooms]
    marks, frames = ",".join("?" * len(ids)), " OR ".join("instr(text, ?)" for _ in OTHERS)
    return (any(core.read_by_others(r) or links.strange(r) for r in rooms)
            or bool(core.db.one(f"SELECT 1 FROM main.messages WHERE room IN ({marks}) AND ({frames})", *ids, *OTHERS)))


def others(core, room: str) -> bool:
    """Did people besides the person write in this conversation, or do they read it?"""
    return _others(core, _around(core, room))


def outside(core, turn: dict | None) -> str | None:
    """Why a save has to wait: the first that holds of text that the person did not write. It looks at the whole conversation, because a
    session keeps what it read. None: only the person's words and the project's files."""
    if not turn:
        return "own agent"          # the person's own coding agent: what its session read cannot be seen
    db, rooms = core.db, _around(core, turn["room"])
    ids = [r["id"] for r in rooms]
    marks = ",".join("?" * len(ids))
    if _others(core, rooms) or any(core.adapters.outside(s["harness"]) for r in ids for s in core._seats(r)):       # an agent on another computer answers there
        return "others"
    used = {r["kind"] for r in db.all(f"SELECT DISTINCT kind FROM steps WHERE room IN ({marks}) AND kind IN ('web','tool') "
                                      "AND key NOT LIKE 'without-%'", *ids)}          # a tool server that did not start told nothing
    if used:
        return "web" if "web" in used else "tools"
    if db.one(f"SELECT 1 FROM steps WHERE room IN ({marks}) GROUP BY turn HAVING count(*)>=?", *ids, PER_TURN):
        return "tools"          # later steps of such a turn were not kept, so what it used is not known
    if (db.one(f"SELECT 1 FROM main.messages WHERE room IN ({marks}) AND sender='coordinator'", *ids)
            or db.one(f"SELECT 1 FROM main.tasks WHERE room IN ({marks}) AND taken IS NOT NULL", *ids)       # done in the person's terminal
            or any(json.loads(r["policy"])["door"] == "owner" for r in db.all(f"SELECT policy FROM main.runs WHERE room IN ({marks})", *ids))):
        return "own agent"
    return None
