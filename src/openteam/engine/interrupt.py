"""A message that counts now: the running turn of a member is stopped, and the member goes on in a new turn of the same session.

Only that turn stops, never the run. Nothing is run again: the new turn is told what was said, and that its last step may be half done.

While a message still waits for a turn to begin, the person can have it told now, or take it back. The transcript only grows, so
a message that was taken back stays in it, with a notice; no member is shown either of the two.
"""
from __future__ import annotations

import json

from ..projects.folders import tree
from ..system import config
from ..system.callers import Refused
from ..system.routes import route

TAKEN_BACK = "Taken back before anyone read it."
RECORD = "While you were working, the person stopped you to say this. It counts now."
ADDED = "Before you started, the person added this. It counts too."


def tell(core, run: dict, seats: list[str], seq: int, stop: list[int], now: bool) -> bool:
    """Give message `seq` to these members of an active run. Without `now` it waits for the step they are on.
    False when the run has no turns left. The caller holds the transaction and ends the processes of `stop`."""
    ok = True
    for seat in seats:
        if not now and not _paused(core, run, seat):
            ok = core._queue(run, seat, "inbox", [seq]) and ok
            continue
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


def _paused(core, run: dict, seat: str) -> bool:
    """Did a used-up limit stop this member in the middle? Then what the person writes goes into that same turn, which tries it again."""
    return bool(core.db.one("SELECT 1 FROM turns WHERE run=? AND seat=? AND state='queued' AND error LIKE 'quota:%'", run["id"], seat))


def _replace(core, run: dict, old: dict, seq: int, stop: list[int]) -> None:
    stop.append(old["id"])
    core._turn_state(old["id"], "interrupted")
    keep = {k: old[k] for k in ("run", "room", "seat", "kind", "round", "depth", "parent_turn", "seqs", "note", "input_to_seq")}
    new = core.db.insert("turns", **keep, state="queued", told=json.dumps(json.loads(old["told"] or "[]") + [seq]))
    core.db.run("UPDATE files SET turn=? WHERE turn=?", new, old["id"])  # what it showed goes with its next answer
    core._turn_state(new, "queued")
    core.db.update("runs", run["id"], deadline=core.lasting.deadline(run))
    name = old["seat"]
    core._message(run["room"], run["id"], "openteam", "notice",
                  f"{'The lead' if name == 'lead' else name[:1].upper() + name[1:]} was stopped to read this. "
                  "The step it was on may be half done.", ["human"], turn=old["id"])


def withdrawn(core, room: str) -> set[int]:
    """Messages that were taken back, and the notices that say so: no prompt and no member may show them."""
    rows = core.db.all("SELECT seq, reply_to FROM messages WHERE room=? AND sender='openteam' AND kind='notice' AND text=?", room, TAKEN_BACK)
    return {n for row in rows for n in (row["seq"], row["reply_to"])}


def _already(seat: str):
    name = "The lead" if seat == "lead" else seat[:1].upper() + seat[1:]
    return Refused("too_late", f"{name} has read this already.", 409)


def _waiting(core, p, seq: int):
    """The message, its run, the queued turns that hold it, and whether a member has read it. The caller holds the transaction."""
    found = core._messages("seq=?", seq)
    message = found[0] if found else None
    if not message or message["sender"] != "human" or message["kind"] != "ask" or not message.get("run"):
        raise Refused("not_found", f"No message {seq} of yours that waits.", 404)
    core._room(p, message["room"])
    run = core._run(message["run"])
    turns = core.db.all("SELECT * FROM turns WHERE run=? ORDER BY id", run["id"])
    holding = [t for t in turns if seq in json.loads(t["seqs"]) + json.loads(t["told"] or "[]")]
    unread = [t for t in holding if t["state"] == "queued" and not t["started"]]
    # A round that began afterwards was given the history, this message included.
    readers = [t["seat"] for t in turns if t["started"] and (t in holding or (t["kind"] == "round" and t["input_to_seq"] >= seq))]
    if not unread or seq in withdrawn(core, run["room"]):
        raise _already(readers[0]) if readers else Refused("too_late", "This message is not waiting any more.", 409)
    return message, run, unread, readers


def _unqueue(core, turns: list[dict], seq: int) -> None:
    for turn in turns:
        seqs = [s for s in json.loads(turn["seqs"]) if s != seq]
        told = [s for s in json.loads(turn["told"] or "[]") if s != seq]
        if turn["kind"] == "inbox" and not seqs and not told:
            # It never began. A kept row would count as the member's last turn, and the run as not done.
            core._turn_state(turn["id"], "cancelled")
            core.db.run("DELETE FROM turns WHERE id=?", turn["id"])
        else:
            core.db.update("turns", turn["id"], seqs=json.dumps(seqs), told=json.dumps(told) if told else None)


def take_back(core, p, seq: int) -> dict:
    """Remove a message from what the members will read. Only while none of them has."""
    seq_room = core.db.value("SELECT room FROM messages WHERE seq=?", seq)
    now_tree = tree(core._room(p, seq_room)["cwd"]) if seq_room else None      # git, so before the transaction
    with core.db.tx():
        message, run, unread, readers = _waiting(core, p, seq)
        if readers:
            raise _already(readers[0])
        _unqueue(core, unread, seq)
        if run["flow"]:
            run["flow"]["wishes"] = [s for s in run["flow"]["wishes"] if s != seq]
            core.db.update("runs", run["id"], flow=json.dumps(run["flow"]))
        core._message(run["room"], run["id"], "openteam", "notice", TAKEN_BACK, reply_to=seq)
        core.advance(run["id"], now_tree)
    return {"text": message["text"], "files": message.get("files") or []}


def tell_now(core, p, seq: int) -> dict:
    """What "Interrupt and tell" does, for a message that was sent to wait."""
    stop: list[int] = []
    with core.db.tx():
        _, run, unread, _ = _waiting(core, p, seq)
        working = {t["seat"] for t in core.db.all("SELECT seat FROM turns WHERE run=? AND state='running' AND submitted IS NULL", run["id"])}
        busy = [t for t in unread if t["seat"] in working]
        if busy:
            _unqueue(core, busy, seq)
            if not tell(core, run, list(dict.fromkeys(t["seat"] for t in busy)), seq, stop, now=True):
                raise Refused("limit_turns", "This work has used all its turns.", 429, next="The member reads your message after its step.")
    core.work.halt(stop)
    return {"stopped": len(stop)}


@route("POST", r"/api/messages/(\d+)/now", "web")
def _now(call, seq):
    return tell_now(call.core, call.p, int(seq))


@route("POST", r"/api/messages/(\d+)/take-back", "web")
def _back(call, seq):
    return take_back(call.core, call.p, int(seq))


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
            parts.append(core.turns.changes_of(before, now_tree))
    return "\n\n".join(parts)
