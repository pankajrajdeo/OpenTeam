"""What goes out to a chat app: which one shows a room, and the posts that wait for it."""
from __future__ import annotations

import time

from ..system import config
from ..system.callers import Principal, Refused
from ..system.config import CHATS
from ..system.redact import redact

SPOKEN_CHARS = 1500       # one member's post in a chat thread


def gist(message: dict) -> str:
    return message.get("summary") or message["text"][:600]


class Posts:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def share_room(self, p: Principal, room_id: str, on: bool = True, door: str | None = None) -> dict:
        """Show a room in one chat app, or stop showing it. A room without a thread there gets one now."""
        self.core._allow(p, "owner", "web")
        with self.db.tx():
            room = self.core._room(p, room_id)
            if on:
                self.share(room, door)
            else:
                self.db.update("rooms", room_id, shared=0)
            now = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
            if on and not room["shared"] and not now["origin_ref"]:
                run = self.core._latest(room_id)
                state = f"It is {run['state'].replace('_', ' ')}." if run else "It has no work yet."
                short = self.core.reading.short(room, run) if run else ""
                self._deliver(room_id, run and run["id"], "result", f"\"{room['name']}\" was shared here. {state} "
                              f"Reply in this thread to continue it.\n\n{short}".strip())
        return {"room": room_id, "shared": bool(on), "door": self.core._home(now)}

    def share(self, room: dict, door: str | None = None) -> str:
        """Give a room to one chat app: the one named, else the one it was in, else the one that is on."""
        if door not in (None, *CHATS):
            raise Refused("invalid", f"No chat app {door!r}.", allowed=CHATS)
        home = self.core._home(room)
        door = door or home or next((d for d in CHATS if config.chat_is_on(d)), CHATS[0])
        if home and home != door:
            if self.core._chat(room):
                raise Refused("shared_elsewhere", f"This room is in {home.capitalize()}, and a room can be in one chat app only.", 409,
                              next=None if room["origin"] == home else f"First run `crewroom share {room['id']} --off`.")
            self.db.update("rooms", room["id"], origin_ref=None)      # its old thread stays behind
            self.db.run("UPDATE deliveries SET state='failed', error='The room moved.' WHERE room=? AND state='pending'", room["id"])
        self.db.update("rooms", room["id"], shared=1, shared_door=door)
        return door

    def _deliver(self, room_id: str, run_id: int, kind: str, text: str) -> None:
        room = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        if self.core._chat(room) and (room["shared"] or room["origin_ref"]):
            self.db.insert("deliveries", room=room_id, run=run_id, door=self.core._chat(room), kind=kind, text=redact(text), at=time.time())

    def _speak(self, room: dict, run: dict, sender: str, text: str, to: str | None = None) -> None:
        """A member of a team says something in the chat thread its room belongs to, under its own name."""
        door = self.core._chat(room)
        thread = door and (room["shared"] or room["origin_ref"] or self.db.value(
            "SELECT origin_ref FROM rooms WHERE id=?", room["parent_room"]))
        if thread and not room["lead"]:
            self.db.insert("deliveries", room=room["id"], run=run["id"], door=door, kind="said", sender=sender, at=time.time(),
                           text=redact(f"@{to} {text}" if to else text))

    def notify_chat(self, approval: dict) -> None:
        """An action waits for a yes, and the conversation is in a chat app: say so there. The caller holds the transaction."""
        room = self.db.one("SELECT * FROM rooms WHERE id=?", approval["room"])
        top = self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else room
        door = self.core._chat(room) or self.core._chat(top)
        if door and (top["shared"] or top["origin_ref"]):
            self.db.insert("deliveries", room=room["id"], run=approval["run"], door=door, kind="approval", sender=approval["seat"],
                           text=approval["title"], about=approval["id"], at=time.time())

    def deliveries(self, p: Principal) -> list[dict]:
        self.core._allow(p, "owner", *CHATS)
        return self.db.all("SELECT d.id, d.room, d.run, coalesce(r.origin_ref, p.origin_ref) origin_ref, d.kind, d.sender, "
                           "s.harness, d.text, d.state, d.about FROM deliveries d JOIN rooms r ON r.id=d.room "
                           "LEFT JOIN rooms p ON p.id=r.parent_room AND p.origin=d.door "
                           "LEFT JOIN seats s ON s.room=d.room AND s.name=d.sender "
                           "WHERE d.state='pending' AND (d.door=? OR ?='owner') ORDER BY d.id LIMIT 100", p.scope, p.scope)

    def settle(self, p: Principal, delivery_id: int, state=None, remote_id=None, error=None) -> dict:
        self.core._allow(p, "owner", *CHATS)
        if state not in ("sent", "failed"):
            raise Refused("invalid", "`state` must be sent or failed.", allowed=["sent", "failed"])
        with self.db.tx():
            row = self.db.one("SELECT * FROM deliveries WHERE id=?", delivery_id)
            if not row or p.scope not in ("owner", row["door"]):
                raise Refused("not_found", f"No delivery {delivery_id}.", 404)
            if row["state"] == "pending":
                self.db.update("deliveries", delivery_id, state=state, attempts=row["attempts"] + 1,
                               remote_id=remote_id, error=redact(str(error))[:500] if error else None)
                if state == "sent" and remote_id:
                    self.db.run("UPDATE rooms SET origin_ref=? WHERE id=? AND origin_ref IS NULL AND shared=1 AND shared_door=?",
                                remote_id, row["room"], row["door"])
            return {"id": delivery_id, "state": self.db.value("SELECT state FROM deliveries WHERE id=?", delivery_id)}
