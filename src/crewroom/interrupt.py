"""A message that counts now: the running turn of a member is stopped, and the member goes on in a new turn of the same session.

Only that turn stops, never the run. Nothing is run again: the new turn is told what was said, and that its last step may be half done.
"""
from __future__ import annotations

import json
import time

from . import config

RECORD = "While you were working, the person stopped you to say this. It counts now."
ADDED = "Before you started, the person added this. It counts too."


def tell(core, run: dict, seats: list[str], seq: int, stop: list[int], now: bool) -> bool:
    """Give message `seq` to these members of an active run. Without `now` it waits for the step they are on.
    False when the run has no turns left. The caller holds the transaction and ends the processes of `stop`."""
    if not now:
        return all([core._queue(run, seat, "inbox", [seq]) for seat in seats])
    ok = True
    for seat in seats:
        turns = core.db.all("SELECT * FROM turns WHERE run=? AND seat=? AND state IN ('running','queued') ORDER BY id", run["id"], seat)
        running = next((t for t in turns if t["state"] == "running"), None)
        queued = next((t for t in turns if t["state"] == "queued"), None)
        room_left = core.db.value("SELECT count(*) FROM turns WHERE run=?", run["id"]) < config.load()["limits"]["turns"]
        if running and not running["submitted"] and room_left:  # with the answer handed in there is nothing left to stop
            _replace(core, run, running, seq, stop)
        elif queued and not running:
            core.db.update("turns", queued["id"], told=json.dumps(json.loads(queued["told"] or "[]") + [seq]))
        else:
            ok = core._queue(run, seat, "inbox", [seq]) and ok
    return ok


def _replace(core, run: dict, old: dict, seq: int, stop: list[int]) -> None:
    stop.append(old["id"])
    core._turn_state(old["id"], "interrupted")
    keep = {k: old[k] for k in ("run", "room", "seat", "kind", "round", "depth", "parent_turn", "seqs", "note", "input_to_seq")}
    new = core.db.insert("turns", **keep, state="queued", told=json.dumps(json.loads(old["told"] or "[]") + [seq]))
    core.db.run("UPDATE files SET turn=? WHERE turn=?", new, old["id"])  # what it showed goes with its next answer
    core._turn_state(new, "queued")
    core.db.update("runs", run["id"], deadline=time.time() + config.load()["limits"]["minutes"] * 60)
    name = old["seat"]
    core._message(run["room"], run["id"], "crewroom", "notice",
                  f"{'The lead' if name == 'lead' else name[:1].upper() + name[1:]} was stopped to read this. "
                  "The step it was on may be half done.", ["human"], turn=old["id"])


def note(core, turn: dict, now_tree: dict | None) -> str:
    """What the turn that goes on is told."""
    said = []
    for seq in json.loads(turn["told"]):
        for m in core._messages("seq=?", seq):
            said.append(m["text"] + (core.files.told(m["files"]) if m.get("files") else ""))
    before = core.db.one("SELECT * FROM turns WHERE run=? AND seat=? AND state='interrupted' AND id<? ORDER BY id DESC LIMIT 1",
                         turn["run"], turn["seat"], turn["id"])
    parts = [RECORD if before else ADDED, "\n\n".join(said)]
    if before:
        parts.append("The step you were on may be half done. Look at what is there before you go on, do not do again what is "
                     "finished, and do not start over.")
        if before["tree"] and now_tree:
            parts.append(core._changes_of(before, now_tree))
    return "\n\n".join(parts)
