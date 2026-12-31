"""A member asks the person for a tool server. It changes no right: the person connects or gives it, or says not now."""
from __future__ import annotations

import time

from ..agents import tools as toolbox
from ..system.callers import Principal, Refused, check_text
from ..system.redact import redact
from ..system.routes import route


class ToolAsks:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def ask_for_tool(self, p: Principal, *, name=None, why=None) -> dict:
        """The seat tool: one question per conversation and tool."""
        self.core._allow(p, "seat", "lead")
        name = " ".join(redact(check_text(name, "name")).split())[:40]
        why = " ".join(redact(check_text(why, "why")).split())[:200]
        with self.db.tx():
            turn = self.core._turn(p)
            room = self.db.one("SELECT * FROM rooms WHERE id=?", turn["room"])
            top = room["parent_room"] or room["id"]
            before = self.db.one("SELECT state FROM tool_asks WHERE top=? AND name=?", top, name)
            if before:
                said = {"open": "The person has not answered yet.", "given": "It was given; you have it from your next turn on, if it can work here.",
                        "later": "The person said not now."}[before["state"]]
                return {"asked": False, "next": f"That was asked in this conversation already. {said} Go on without it."}
            self.db.insert("tool_asks", top=top, room=turn["room"], seat=turn["seat"], name=name, why=why, at=time.time())
            self._changed(turn["room"])
        return {"asked": True, "next": "The person sees it. You have nothing new until they act, so go on without it and say what is missing."}

    def _changed(self, room: str) -> None:
        self.core._event("room", room, None, {"room": room, "state": "tool"})

    def member_of(self, room: str, seat: str) -> dict | None:
        """The named member behind a seat. The seat `lead` is the member who leads the team of the project."""
        if seat == "lead":
            project = self.db.value("SELECT project FROM rooms WHERE id=?", room)
            seat = self.core.tasks.crew(project)["lead"] or self.core._setting("lead")
        return self.core._member(seat) if seat else None

    def of_room(self, room: str) -> list[dict]:
        known = {n.lower(): n for n in toolbox.known()}
        out = []
        for row in self.db.all("SELECT * FROM tool_asks WHERE room=? ORDER BY id", room):
            member = self.member_of(room, row["seat"])
            tool = known.get(row["name"].lower())
            out.append({**{k: row[k] for k in ("id", "room", "seat", "name", "why", "state", "at")}, "tool": tool,
                        "member": member and member["name"], "has": bool(member and tool in member["tools"])})
        return out

    def decide(self, p: Principal, ident, do, named=None) -> dict:
        """`give`: the member gets the tool server that is connected (`named`, where it was connected under another name). `later`: not now."""
        self.core._allow(p, "web")
        row = self.db.one("SELECT * FROM tool_asks WHERE id=?", int(ident))
        if not row or do not in ("give", "later"):
            raise Refused("not_found" if not row else "invalid", "There is no such question." if not row else "Say give or later.", 404 if not row else 400)
        with self.db.tx():
            if do == "give":
                tool = next((n for n in toolbox.known() if n.lower() == str(named or row["name"]).lower()), None)
                members = self.core.members()
                member = (self.member_of(row["room"], row["seat"]) or {}).get("name")
                if not tool:
                    raise Refused("not_connected", f"There is no tool server {row['name']!r} yet. Connect it first.", 409)
                if not member:
                    raise Refused("no_member", f"{row['seat']} is not a named member, so it cannot be given tools. Add it as a member under Team > Members.", 409)
                self.core.giving.set("tools", tool, [m["name"] for m in members if tool in m["tools"] or m["name"] == member])
                # It works with what it had when its conversation began, so the seat gets it as well.
                self.db.run("UPDATE seats SET tools=(SELECT tools FROM members WHERE name=?) WHERE room=? AND name=?", member, row["room"], row["seat"])
            self.db.update("tool_asks", row["id"], state="given" if do == "give" else "later")
            self._changed(row["room"])
        return {"id": row["id"], "state": "given" if do == "give" else "later"}


@route("POST", r"/api/toolasks/(\d+)", "web", here=True)
def _decide(call, ident):
    return call.core.toolasks.decide(call.p, ident, call.args.get("do"), call.args.get("tool"))
