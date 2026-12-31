"""What goes out to a chat app: which one shows a room, and the posts that wait for it."""
from __future__ import annotations

import time

from ..system import config
from ..system.callers import Principal, Refused
from ..system.config import CHATS
from ..system.redact import redact
from ..system.routes import route
from .waiting import saved

SPOKEN_CHARS = 1500       # one member's post in a chat thread
LONG_S = 300              # work of the page that took this long is told when it ends
TOLD = 2                  # rooms.shared: the room is in the chat app only for what waits (1: the person shared it there)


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
                raise Refused("shared_elsewhere", f"This conversation is in {config.app_name(home)}, and a conversation can be in one chat app only.", 409,
                              next=None if room["origin"] == home else f"First run `openteam share {room['id']} --off`.")
            self.db.update("rooms", room["id"], origin_ref=None)      # its old thread stays behind
            self.db.run("UPDATE deliveries SET state='failed', error='The room moved.' WHERE room=? AND state='pending'", room["id"])
        self.db.update("rooms", room["id"], shared=1, shared_door=door)
        return door

    # ---- what waits reaches the person where they are ----------------------------------------------

    def set_tell(self, p: Principal, door: str, on) -> str | None:
        """The one chat app that is also told when something waits in a conversation of the page."""
        self.core._allow(p, "owner", "web")
        if door not in CHATS or not isinstance(on, bool):
            raise Refused("invalid", "Name a chat app and say on or off.", allowed=CHATS)
        with self.db.tx():
            chosen = door if on else None if self.core._setting("tell_me") == door else self.core._setting("tell_me")
            self.core._set("tell_me", chosen)
        return chosen

    def places(self) -> list[dict]:
        """Where something can be posted: the person's own chat with each connected app, and the channels of projects."""
        out = []
        for door in CHATS:
            kept = saved(door)
            if not (kept.get("on") and kept.get("link")):
                continue
            out.append({"id": door, "app": door, "project": None})
            out += [{"id": f"{door}:{channel}", "app": door, "project": project} for channel, project in (kept.get("channels") or {}).items()]
        return out

    def told_to(self) -> str | None:
        return self.core._setting("tell_me")

    def _long(self, run: dict) -> bool:
        return run["state"] in ("done", "failed", "timeout", "lost") and time.time() - run["started"] >= LONG_S

    def wanted(self, room: dict, run: dict) -> bool:
        """Should the end of this run go to a chat app, although the conversation was not begun or shared there? A routine that
        posts its result does, and long work of the page where the person asked to be told."""
        top = self._top(room)
        if top["origin"] != "web" or top["shared"] == 1:
            return False
        return bool(run["policy"].get("post") or self.told_to() and self._long(run))

    def _top(self, room: dict) -> dict:
        return self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else room

    def _tell(self, room: dict, run: dict, kind: str) -> None:
        """Give a conversation of the page to a chat app, for what waits there. The caller holds the transaction."""
        top = self._top(room)
        if top["origin"] != "web" or top["shared"] or top["origin_ref"]:
            return
        door = (run["policy"].get("post") or "").partition(":")[0] or self.told_to()
        if door and (kind in ("question", "approval") or self.wanted(top, run)):
            self.db.update("rooms", top["id"], shared=TOLD, shared_door=door)

    def _quietly(self, room: dict, run: dict | None, kind: str) -> bool:
        """A room that is there only for what waits says nothing else of the work of the page."""
        if not run or self._top(room)["shared"] != TOLD or run["policy"]["door"] in CHATS or kind == "question":
            return False
        return kind not in ("result", "failure") or not (run["policy"].get("post") or self._long(run))

    def _deliver(self, room_id: str, run_id: int, kind: str, text: str) -> None:
        room = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        run = self.core._run(run_id) if run_id else None
        if run and kind in ("question", "result", "failure"):
            self._tell(room, run, kind)
            room = self.db.one("SELECT * FROM rooms WHERE id=?", room_id)
        if self.core._chat(room) and (room["shared"] or room["origin_ref"]) and not self._quietly(room, run, kind):
            door, _, channel = ((run or {}).get("policy", {}).get("post") or "").partition(":")
            place = f"{channel};messageid=" if door == "teams" else f"{channel}:"
            self.db.insert("deliveries", room=room_id, run=run_id, door=self.core._chat(room), kind=kind, text=redact(text), at=time.time(),
                           place=place if channel and door == self.core._chat(room) else None)

    def _speak(self, room: dict, run: dict, sender: str, text: str, to: str | None = None) -> None:
        """A member of a room says something in the chat thread its room belongs to, under its own name."""
        door = self.core._chat(room)
        thread = door and (room["shared"] or room["origin_ref"] or self.db.value(
            "SELECT origin_ref FROM rooms WHERE id=?", room["parent_room"]))
        if thread and not room["lead"] and not self._quietly(room, run, "said"):
            self.db.insert("deliveries", room=room["id"], run=run["id"], door=door, kind="said", sender=sender, at=time.time(),
                           text=redact(f"@{to} {text}" if to else text))

    def notify_chat(self, approval: dict) -> None:
        """An action waits for a yes, and the conversation is in a chat app: say so there. The caller holds the transaction."""
        room = self.db.one("SELECT * FROM rooms WHERE id=?", approval["room"])
        self._tell(room, self.core._run(approval["run"]), "approval")
        room = self.db.one("SELECT * FROM rooms WHERE id=?", approval["room"])
        top = self.db.one("SELECT * FROM rooms WHERE id=?", room["parent_room"]) if room["parent_room"] else room
        door = self.core._chat(room) or self.core._chat(top)
        if door and (top["shared"] or top["origin_ref"]):
            self.db.insert("deliveries", room=room["id"], run=approval["run"], door=door, kind="approval", sender=approval["seat"],
                           text=approval["title"], about=approval["id"], at=time.time())

    def deliveries(self, p: Principal) -> list[dict]:
        self.core._allow(p, "owner", *CHATS)
        return self.db.all("SELECT d.id, d.room, d.run, coalesce(r.origin_ref, p.origin_ref, d.place) origin_ref, d.kind, d.sender, "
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
                    self.db.run("UPDATE rooms SET origin_ref=? WHERE id=? AND origin_ref IS NULL AND shared>0 AND shared_door=?",
                                remote_id, row["room"], row["door"])
            return {"id": delivery_id, "state": self.db.value("SELECT state FROM deliveries WHERE id=?", delivery_id)}


@route("GET", "/api/chats", "web")
def _places(call):
    return call.core.posts.places()
