"""Order in the list of conversations: pinned to the top, archived out of sight until something new is said, or exported as Markdown.

A trigger of the database brings an archived conversation back with the next message in it, whoever writes it.
"""
from __future__ import annotations

import json
import re
import time

from ..crew import comparing
from ..system.callers import Refused
from ..system.routes import route


class Shelf:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.db.run("CREATE TRIGGER IF NOT EXISTS main.unarchive AFTER INSERT ON messages BEGIN UPDATE rooms SET archived=NULL WHERE archived IS NOT NULL AND ("
                    "id=new.room OR parent_room=new.room OR EXISTS (SELECT 1 FROM rooms n WHERE n.id=new.room AND "
                    "(rooms.id=n.parent_room OR rooms.parent_room=n.parent_room OR rooms.talk=n.talk OR rooms.origin_ref=n.origin_ref))); END")

    def listed(self, rows: list[dict], archived: bool) -> list[dict]:
        """The rooms of the conversations that are archived, or of those that are not. A team follows the lead it works for."""
        by = {r["id"]: r for r in rows}
        return [r for r in rows if bool((by.get(r["parent_room"]) or r)["archived"]) == archived]

    def put(self, p, room_id: str, *, archived=None, pinned=None) -> dict:
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            self.core._room(p, room_id)
            ours = self.core.family(room_id)
            if archived:
                self.core.lasting.give_up(ours, "You archived this, so it does not go on by itself.")
            if archived and any(self.core._active(r) for r in ours):
                raise Refused("busy", "The team is still at work here, or waits for you.", 409, next="Stop the work first, or archive this when it is done.")
            now = time.time()
            for name, value in (("archived", archived), ("pinned", pinned)):
                if value is not None:
                    self.db.run(f"UPDATE rooms SET {name}=? WHERE id IN ({','.join('?' * len(ours))})", now if value else None, *ours)
            if archived:                 # out of sight and at the top cannot both be
                self.db.run(f"UPDATE rooms SET pinned=NULL WHERE id IN ({','.join('?' * len(ours))})", *ours)
            self.core._event("room", room_id, None, {"room": room_id, "state": "shelved"})
            room = self.db.one("SELECT archived, pinned FROM rooms WHERE id=?", room_id)
        return {"room": room_id, **room}

    def _lists(self, room_id: str) -> dict[int, list[str]]:
        """Where two answers agree and differ, by the last message of their run."""
        found = {}
        for run in self.db.all("SELECT * FROM runs WHERE room=? AND flow IS NOT NULL", room_id):
            two = comparing.of_run(self.core, run, json.loads(run["flow"]))
            if two and two["read"]:
                found[self.db.value("SELECT max(seq) FROM messages WHERE run=? AND kind='answer'", run["id"])] = [comparing.lines(two)]
        return found

    def export(self, p, room_id: str) -> dict:
        """The whole conversation as Markdown, word for word: what was said in it first, then in each of its teams."""
        self.core._allow(p, "owner", "web")
        self.core._room(p, room_id)
        rooms = [r for r in (self.db.one("SELECT * FROM rooms WHERE id=?", i) for i in self.core.family(room_id)) if r]
        rooms.sort(key=lambda r: (not r["lead"], r["created"]))
        day = lambda at: time.strftime("%Y-%m-%d %H:%M", time.localtime(at))
        out = [f"# {rooms[0]['name']}", " · ".join(filter(None, [rooms[0]["project"], day(rooms[0]["created"])]))]
        for n, room in enumerate(rooms):
            out += [f"## {room['name']}"] if n else []
            lists = self._lists(room["id"])
            for m in self.db.all("SELECT * FROM messages WHERE room=? ORDER BY seq", room["id"]):
                who = {"human": m["who"] or "You", "openteam": "OpenTeam"}.get(m["sender"], m["sender"])
                out += [f"**{who}**, {day(m['at'])}", m["text"]]
                out += lists.pop(m["seq"], [])
        back = self.core.backs.told(room_id)
        out += ["*The person went back in this conversation. What was set aside then is not in this file.*"] if back else []
        name = re.sub(r"[^\w -]+", "", rooms[0]["name"]).strip()[:60] or "Conversation"
        return {"name": f"{name}.md", "text": "\n\n".join(out) + "\n"}


@route("POST", r"/api/conversations/([^/]+)/shelf", "owner", "web")
def _put(call, room):
    return call.core.shelf.put(call.p, room, **{k: bool(v) for k, v in call.args.items() if k in ("archived", "pinned")})


@route("GET", r"/api/conversations/([^/]+)/export", "owner", "web")
def _export(call, room):
    return call.core.shelf.export(call.p, room)
