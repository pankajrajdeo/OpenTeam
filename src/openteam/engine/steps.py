"""What an agent does in a turn, step by step, for whoever watches. Agents do not get to see it."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ..crew.stall import Watch
from ..system.callers import Refused
from ..system.redact import redact
from ..system.routes import route
from .outcome import says

KINDS = ("command", "read", "edit", "search", "web", "tool", "plan", "think", "agent", "image", "say")
SHOWN = ("added", "removed", "exit", "items", "model", "effort", "tokens", "now")     # what one line about a step needs
CHANGES = ("command", "edit", "tool")          # after these the files may be other ones
TEXT = 20_000            # characters kept of one part of a step: the beginning and the end
PER_TURN = 1_000
EVENT_S = 3600           # how long the news about a step is kept for a page that reconnects


def shorten(text: str, most: int = TEXT) -> str:
    if len(text) <= most:
        return text
    return f"{text[:most // 2]}\n[... {len(text) - most} characters left out ...]\n{text[-most // 2:]}"


def _clean(value, most: int = TEXT):
    """The same shape with every text shortened and without secrets."""
    if isinstance(value, str):
        return redact(shorten(value, most))
    if isinstance(value, dict):
        return {str(k)[:80]: _clean(v, most) for k, v in list(value.items())[:60]}
    if isinstance(value, (list, tuple)):
        return [_clean(v, 2_000) for v in value[:200]]
    return value


class Steps:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.watch = Watch(core)

    def record(self, turn_id: int, step: dict) -> None:
        """Add a step, or bring the one with the same key up to date. `picture` is (kind, bytes) or a path."""
        picture = step.pop("picture", None)
        file = None
        turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
        if not turn or turn["state"] != "running":
            return
        if picture:
            path = None if isinstance(picture, bytes) else Path(picture)
            try:
                file = self.core.files.show(turn, data=picture if path is None else None, path=path, name=step.get("name"))
            except OSError:
                file = None
        now, key = time.time(), str(step["key"])
        with self.db.tx():
            if self.db.value("SELECT state FROM main.turns WHERE id=?", turn_id) != "running":
                return                  # it ended meanwhile, and its steps are closed
            old = self.db.one("SELECT * FROM steps WHERE turn=? AND key=?", turn_id, key)
            detail = {**(json.loads(old["detail"]) if old else {}), **_clean(step.get("detail") or {})}
            state = step.get("state") or (old["state"] if old else "running")
            values = dict(state=state, detail=json.dumps(detail, ensure_ascii=False), ended=None if state == "running" else now)
            if step.get("title"):
                values["title"] = redact(str(step["title"]).strip().replace("\n", " "))[:300]
            if file:
                values["file"] = file["id"]
            if old:
                self.db.update("steps", old["id"], **values)
                ident = old["id"]
            else:
                if self.db.value("SELECT count(*) FROM steps WHERE turn=?", turn_id) >= PER_TURN:
                    return
                kind = step["kind"] if step.get("kind") in KINDS else "tool"
                ident = self.db.insert("steps", **{"title": kind, **values}, room=turn["room"], run=turn["run"], turn=turn_id, seat=turn["seat"],
                                       key=key, parent=step.get("parent"), kind=kind, started=now)
            row = self.db.one("SELECT * FROM steps WHERE id=?", ident)
            self.core._event("step", turn["room"], turn["run"], self.shown(row))
        if turn["tree"] and row["kind"] in CHANGES and not row["parent"] and state in ("done", "failed"):
            self.core.states.after_step(row)
        self.watch.step(turn, row)

    def shown(self, row: dict) -> dict:
        """One line about a step. The latest plan comes whole; the rest of the details are fetched when a step is opened."""
        detail = json.loads(row["detail"])
        out = {k: row[k] for k in ("id", "turn", "run", "seat", "key", "kind", "title", "state", "started", "ended")}
        out.update({k: detail[k] for k in SHOWN if detail.get(k) is not None})
        if row["kind"] == "command" and (words := says(str(detail.get("command") or ""))):
            out["says"] = words
        if row["parent"]:
            out["parent"] = row["parent"]
        if row["file"]:
            found = self.db.one("SELECT * FROM files WHERE id=?", row["file"])
            out["file"] = found and self.core.files.shown(found)
        if row["saved"]:
            out["back"] = True          # the files can go back to here
        out["more"] = any(k not in SHOWN and v for k, v in detail.items())
        return out

    def of_room(self, room: str) -> list[dict]:
        """The steps of the last turns of a room."""
        return [self.shown(r) for r in self.db.all("SELECT * FROM steps WHERE turn IN (SELECT id FROM turns WHERE room=? ORDER BY id DESC "
                                                   "LIMIT 40) ORDER BY id", room)]

    def set_apart(self, turn_id: int) -> None:
        """A turn begins again under the same number, and its CLI counts its steps from the start."""
        self.close(turn_id, "stopped")
        self.db.run("UPDATE steps SET key=key||?, parent=parent||? WHERE turn=?", *[f"@{time.time():.3f}"] * 2, turn_id)

    def close(self, turn_id: int, state: str) -> None:
        """A turn has ended, so nothing of it runs any more."""
        self.watch.forget(turn_id)
        self.db.run("UPDATE steps SET state=?, ended=? WHERE turn=? AND state='running'", state, time.time(), turn_id)
        self.db.run("DELETE FROM events WHERE type='step' AND at<?", time.time() - EVENT_S)


@route("GET", r"/api/steps/(\d+)", "owner", "web")
def _step(call, ident):
    row = call.core.db.one("SELECT * FROM steps WHERE id=?", int(ident))
    if not row:
        raise Refused("not_found", "This step is not here any more.", 404)
    call.core._room(call.p, row["room"])
    return {**call.core.steps.shown(row), "detail": json.loads(row["detail"])}
