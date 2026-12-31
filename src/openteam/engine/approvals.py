"""Actions that wait for the person's yes.

In a conversation with the access "ask", an agent may change files and run commands only after the person allowed that very
action. The CLI of the agent waits inside its turn. No answer never means yes; and a decision that comes after the turn has
ended, or for another action, has no effect.
"""
from __future__ import annotations

import hashlib
import json
import time

from ..crew import gate, standing
from ..projects.links import strange
from ..system import config
from ..system.acts import dangerous, names_secret, push_hooks, sends_out, touches
from ..system.callers import Refused
from ..system.config import CHATS
from ..system.redact import marked, redact
from ..system.routes import route
from .steps import _clean

WAIT_S = 4 * 3600        # then the answer is no
KINDS = ("command", "edit", "read", "web", "tool")
NOBODY = "The person did not answer in time, so this was not done. Finish without it and say what is left to do."


class Approvals:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.originals: dict[int, dict] = {}      # what waits now and was cut or had a secret removed, as it would be done; never stored

    def typed_alone(self, run: dict, room: dict) -> bool:
        """Is the whole of this work the person's own, typed on the page? Nothing from a chat app, a colleague, a routine or the code of somebody else
        took part, so nothing that was read there can have steered a choice that asks less. (Rights that an agent could change by itself: none.)"""
        return run["policy"]["door"] == "web" and not strange(room) and not gate.others(self.core, room["id"])

    def mode_of(self, run: dict, room: dict, harness: str) -> str:
        """"edits" or "auto" while the person chose it, the work is typed alone, and this CLI keeps to it. Else "": everything asks."""
        mode = run["policy"].get("mode")
        return mode if mode and mode in self.core.adapters.modes(harness) and self.typed_alone(run, room) else ""

    # ---- asked by an agent's CLI

    def ask(self, turn_id: int, kind: str, title: str, detail: dict, *, key=None, wide: bool = False, edit: bool = False,
            gone=lambda: False) -> dict:
        """Wait for the decision: {"allow": bool, "message": str, "edited": str or None}.

        `wide`: the person may allow the like of it for the rest of this task: for an edit every edit inside the folder,
        for anything else only the very same action. `edit`: a command may be changed by the person."""
        same = hashlib.sha256(json.dumps([kind, title, detail.get("command") or detail.get("input")], sort_keys=True).encode()).hexdigest()
        title, detail = title.strip(), {**detail, "step": key}
        short, clean = redact(title)[:2_000], _clean(detail)
        cwd = self.db.value("SELECT cwd FROM main.rooms WHERE id=(SELECT room FROM main.turns WHERE id=?)", turn_id) or "."
        # The title of a command is the command again, or words about it.
        hidden = json.dumps(clean) != json.dumps(detail) or (kind != "command" and short != title)
        if detail.get("command") and sends_out(detail["command"]):
            detail["sends"] = clean["sends"] = True
            if names_secret(detail["command"]):      # then only once, and only where the whole warning is seen
                detail["secret"], wide = True, False
                clean["secret"] = True
        # A command that no mode may let run unasked, or a push that starts programs of the repository: asked each time, and remembered for nothing.
        if detail.get("command") and (why := dangerous(detail["command"], cwd)):
            detail["danger"] = clean["danger"] = why
            wide = False
        if detail.get("command") and (hooks := push_hooks(cwd, detail["command"])):
            detail["hooks"] = clean["hooks"] = hooks["hooks"]
            clean["branch"], wide = hooks["branch"], False
        offer = None if hidden or not wide or detail.get("danger") else self.core.allowances.offer(kind, title, clean, cwd)
        if offer:
            clean["always"] = offer
        # Added after the comparison above: these are OpenTeam's own words and no part of the action.
        clean.update(touches(kind, clean, hidden))
        undo = self.core.states.would_undo(turn_id, kind, detail)
        if undo is not None:
            clean["undo"] = undo
        with self.db.changed:
            turn = self.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
            if not turn or turn["state"] != "running":
                return {"allow": False, "message": "This turn has ended."}
            for row in self.db.all("SELECT * FROM approvals WHERE run=? AND seat=? AND state='allowed' AND scope='run' AND kind=?",
                                   turn["run"], turn["seat"], kind) if wide else ():
                if kind == "edit" or row["key"] == same:
                    return {"allow": True, "message": "", "edited": None}
            routine = None if hidden or not wide else standing.routine_of(self.core, turn, kind, detail)
            if routine and standing.allowed(routine, detail):
                return {"allow": True, "message": "", "edited": None}
            if offer and self.core.allowances.allowed(turn, offer):
                return {"allow": True, "message": "", "edited": None}
            if routine:
                clean["routine"] = {"id": routine["id"], "name": routine["name"]}
            with self.db.tx():
                ident = self.db.insert("approvals", room=turn["room"], run=turn["run"], turn=turn_id, seat=turn["seat"], key=same,
                                       kind=kind if kind in KINDS else "tool", title=short,
                                       detail=json.dumps({**clean, **({"hidden": True} if hidden else {})}, ensure_ascii=False),
                                       scopes=json.dumps(["once", *(["run"] if wide else []), *(["every"] if routine else []), *(["edit"] if edit and not hidden else []),
                                              *(self.core.allowances.scopes(offer, turn) if offer else [])]), state="pending", at=time.time())
                if hidden:
                    self.originals[ident] = {"title": title, **detail}
                self._tell(ident)
            began = time.time()
            end = time.monotonic() + WAIT_S
            while True:
                row = self.db.one("SELECT * FROM approvals WHERE id=?", ident)
                if not row or row["state"] != "pending":
                    break
                if self.core.closing or gone():
                    return {"allow": False, "message": "OpenTeam is stopping."}
                if time.monotonic() > end:
                    with self.db.tx():
                        self.db.update("approvals", ident, state="expired", decided=time.time())
                        self._tell(ident)
                    continue
                self.db.changed.wait(5)
            self.originals.pop(ident, None)
            self.db.run("UPDATE runs SET deadline=deadline+?, until=until+? WHERE id=?", *[time.time() - began] * 2, turn["run"])
            if not row or row["state"] != "allowed":
                why = NOBODY if row and row["state"] == "expired" else "The person said no to this."
                return {"allow": False, "message": f"{why} {row['note'] or '' if row else ''}".strip()}
            return {"allow": True, "message": row["note"] or "", "edited": json.loads(row["detail"]).get("edited")}

    def waiting(self, turn_id: int) -> bool:
        """While a turn waits for the person, its time does not run."""
        return bool(self.db.one("SELECT 1 FROM approvals WHERE turn=? AND state='pending'", turn_id))

    def void(self, turn_id: int) -> None:
        """The turn is over, so nobody waits for these answers any more. The caller holds the transaction."""
        for row in self.db.all("SELECT id FROM approvals WHERE turn=? AND state='pending'", turn_id):
            self.db.update("approvals", row["id"], state="void", decided=time.time())
            self._tell(row["id"])

    # ---- answered by the person

    def decide(self, p, ident: int, allow, scope=None, note=None, edited=None) -> dict:
        # Not the owner's token: a coding agent that is connected as a client works with it, and it could say yes to itself.
        self.core._allow(p, "web", *CHATS)
        if not isinstance(allow, bool):
            raise Refused("invalid", "`allow` must be true or false.")
        with self.db.tx():
            row = self.db.one("SELECT * FROM approvals WHERE id=?", int(ident))
            if not row:
                raise Refused("not_found", f"No approval {ident}.", 404)
            self.core._room(p, row["room"])
            if p.scope in CHATS and p.scope not in self.core._setting("decide_from", []):
                raise Refused("not_allowed", "Decisions are made on the OpenTeam page.", 403,
                              next=f"To decide in {config.app_name(p.scope)}, switch that on in the page's settings, on the computer itself.")
            state = "allowed" if allow else "denied"
            if row["state"] != "pending":
                if row["state"] == state:
                    return self.shown(row)
                words = {"allowed": "It was allowed already.", "denied": "It was refused already.", "expired": "Nobody answered in time, so it was refused."}
                raise Refused("too_late", words.get(row["state"], "The turn that asked has ended, so there is nothing to decide."), 409)
            scopes, detail = json.loads(row["scopes"]), json.loads(row["detail"])
            scope = scope or "once"
            if allow and detail.get("hidden") and (p.device or p.scope != "web"):
                raise Refused("only_here", "A part of this was cut or removed as a secret. It can be allowed only on the computer that OpenTeam runs on, where all of it is shown.", 403)
            if allow and detail.get("secret") and (p.device or p.scope != "web"):
                raise Refused("only_here", "This would send a file out that looks like it holds keys or passwords. It can be allowed only on the computer that OpenTeam runs on.", 403)
            if p.device and (scope != "once" or (allow and edited not in (None, detail.get("command")))):
                raise Refused("only_here", "From a phone, an action can only be allowed once, as it is, or refused.", 403)
            if scope not in ("once", "run", "every", "room", "project") or scope not in scopes or (scope != "once" and p.scope in CHATS):
                raise Refused("invalid", "This can only be allowed once.", allowed=["once"])
            if edited is not None and allow and edited != detail.get("command"):
                if "edit" not in scopes or p.scope in CHATS or not str(edited).strip():
                    raise Refused("invalid", "This action cannot be changed, only allowed or refused.")
                detail["edited"], scope = str(edited), "once"
            if allow and scope == "every":
                standing.keep(self.core, detail["routine"]["id"], detail)
            if allow and scope in ("room", "project"):
                self.core.allowances.keep(row, detail, scope)
            self.db.update("approvals", row["id"], state=state, scope=scope if allow else None, door=p.scope, decided=time.time(),
                           note=redact(str(note).strip())[:2_000] if note else None, detail=json.dumps(detail, ensure_ascii=False))
            self._tell(row["id"])
            return self.shown(self.db.one("SELECT * FROM approvals WHERE id=?", row["id"]))

    def shown(self, row: dict) -> dict:
        return {**{k: row[k] for k in ("id", "room", "run", "turn", "seat", "kind", "title", "state", "scope", "note", "door", "at", "decided")},
                "until": row["at"] + WAIT_S, "scopes": json.loads(row["scopes"]), "detail": json.loads(row["detail"])}

    def _tell(self, ident: int) -> None:
        row = self.db.one("SELECT * FROM approvals WHERE id=?", ident)
        self.core._event("approval", row["room"], row["run"], self.shown(row))
        if row["state"] == "pending":
            self.core.posts.notify_chat(row)

    def of_room(self, room: str) -> list[dict]:
        return [self.shown(r) for r in self.db.all("SELECT * FROM approvals WHERE room=? AND (turn IS NULL OR turn IN (SELECT id FROM turns)) ORDER BY id DESC LIMIT 200", room)][::-1]

    def pending(self, room: str | None = None) -> list[dict]:
        rows = self.db.all("SELECT * FROM approvals WHERE state='pending' AND (? IS NULL OR room=?) ORDER BY id", room, room)
        return [self.shown(r) for r in rows]




@route("GET", r"/api/approvals/(\d+)/original", "web", here=True)
def _original(call, ident):
    """All of an action of which the card shows only a part: each text in pieces, [text, is it a secret]."""
    found = call.core.approvals.originals.get(int(ident))
    if not found:
        raise Refused("not_found", "This action does not wait any more.", 404)
    return {name: marked(text) for name, text in found.items() if isinstance(text, str)}


@route("POST", r"/api/approvals/(\d+)", "web", "slack", "teams", "telegram")
def _decide(call, ident):
    return call.core.approvals.decide(call.p, int(ident), **{k: call.args.get(k) for k in ("allow", "scope", "note", "edited")})
