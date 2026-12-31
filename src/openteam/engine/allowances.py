"""What the person allowed for longer than one action: a command that begins with these words, or a tool of a tool server, for the rest of a
conversation or in a project. Chosen on the page of this computer, listed with its project, taken back at any time.

Only what `standing` also allows can be: a plain command of the few everyday programs in `acts.AMONG`, that stays in the project. It is not offered for
one that sends something out, names a file with keys, is dangerous, starts programs of the repository, has a variable or `~` or `..`, or names a file that
always needs its own yes. And it counts only while nobody else took part: after a phone, a chat app or a colleague wrote in the work, everything asks again."""
from __future__ import annotations

import json
import time

from ..crew.standing import KNOWN, _stays
from ..system.acts import prefix_of
from ..system.callers import Refused
from ..system.routes import route

MOST = 100


class Allowances:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- while an action waits

    def offer(self, kind: str, title: str, detail: dict, cwd: str) -> dict | None:
        """What could be allowed for longer in place of this action: {"kind", "pattern", "words"}, or None."""
        if {k for k, v in detail.items() if v} - (KNOWN if kind == "command" else {"input", "step"}):
            return None
        if kind == "command" and detail.get("command"):
            prefix = prefix_of(detail["command"])
            return {"kind": "command", "pattern": prefix, "words": " ".join(prefix)} if prefix and _stays(cwd, detail) else None
        if kind == "tool" and title and ": " in title:
            return {"kind": "tool", "pattern": title, "words": title}
        return None

    def scopes(self, offer: dict, turn: dict) -> list[str]:
        return ["room", *(["project"] if self.core._project(self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])) else [])]

    def _where(self, room: dict) -> tuple[str, str | None]:
        return room["parent_room"] or room["id"], self.core._project(room)

    def allowed(self, turn: dict, offer: dict) -> bool:
        """Does a rule of the person cover this action, for work that is the person's own alone?"""
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        if not self.core.approvals.typed_alone(self.core._run(turn["run"]), room):
            return False
        top, project = self._where(room)
        rows = self.db.all("SELECT * FROM allowances WHERE kind=? AND ((scope='room' AND room=?) OR (scope='project' AND project=?))", offer["kind"], top, project)
        return any(json.loads(r["pattern"]) == offer["pattern"] for r in rows)

    def keep(self, row: dict, detail: dict, scope: str) -> None:
        """The caller holds the transaction, and has seen that the person decided on the page of this computer."""
        offer = detail.get("always")
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", row["room"])
        top, project = self._where(room)
        if not offer or scope not in ("room", "project") or scope == "project" and not project or detail.get("edited"):
            raise Refused("invalid", "This cannot be allowed for longer.")
        if self.db.value("SELECT count(*) FROM allowances WHERE scope=? AND room IS ? AND project IS ?", scope, top if scope == "room" else None, project if scope == "project" else None) >= MOST:
            raise Refused("limit", f"{MOST} are allowed here already. Take one back first.", 409)
        pattern = json.dumps(offer["pattern"])
        if not self.db.one("SELECT 1 FROM allowances WHERE scope=? AND kind=? AND pattern=? AND room IS ? AND project IS ?", scope, offer["kind"], pattern,
                           top if scope == "room" else None, project if scope == "project" else None):
            self.db.insert("allowances", scope=scope, room=top if scope == "room" else None, project=project if scope == "project" else None,
                           kind=offer["kind"], pattern=pattern, words=offer["words"], at=time.time())

    # ---- the list

    def of_project(self, name: str) -> list[dict]:
        """What is allowed in this project, and in the conversations in it."""
        found = []
        for r in self.db.all("SELECT * FROM allowances ORDER BY id"):
            room = self.db.one("SELECT * FROM main.rooms WHERE id=?", r["room"]) if r["room"] else None
            if r["project"] == name or room and self.core._project(room) == name:
                found.append({"id": r["id"], "scope": r["scope"], "kind": r["kind"], "words": r["words"], "conversation": room and room["name"], "at": r["at"]})
        return found

    def remove(self, ident: int) -> None:
        with self.db.tx():
            if not self.db.run("DELETE FROM allowances WHERE id=?", ident).rowcount:
                raise Refused("not_found", "That is taken back already.", 404)


@route("GET", r"/api/projects/([^/]+)/allowed", "owner", "web")
def _list(call, name):
    return {"allowed": call.core.allowances.of_project(name)}


@route("POST", r"/api/allowed/(\d+)/remove", "owner", "web")
def _remove(call, ident):
    """It asks again from the next time on."""
    call.core.allowances.remove(int(ident))
    return {"removed": True}
