"""Earlier sessions of the person's own CLIs, and how one becomes a conversation that goes on in the same session.

agents/history.py reads and keeps them. Here it is decided what the page sees and what bringing one in makes: a conversation in
the session's own folder with one member, the program of the session, that resumes it by its id under the login it was made with.
The first request and the latest messages are copied in, cleaned and with secrets removed, so that the person sees where it stands;
the program itself still knows all of it. Only from this computer, never from a phone: these files are the person's own.
"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import time
from pathlib import Path

from ..agents.adapters.past import Past, Unreadable
from ..agents.history import History, clean, logins, readers
from ..system import config
from ..system.callers import Principal, Refused
from ..system.routes import route

log = logging.getLogger("openteam")

KEPT = 200              # messages copied in, besides the first request
SHOWN = 30              # messages shown before it is brought in
LONGEST = 60_000        # characters of one message
IN_USE_S = 90           # a session that changed so recently may still be open in a terminal


def shown(path) -> str:
    """A path as people read it, with ~ for the home folder."""
    path, home = Path(str(path)), Path.home()
    return f"~/{path.relative_to(home).as_posix()}" if path.is_relative_to(home) else str(path)


def steps(label: str, lines: list[str]) -> str:
    """What the agent did between two messages, in one sentence: "Codex ran make test and changed price.py."."""
    words = [x[:1].lower() + x[1:] for x in lines if x.strip()]
    if len(words) > 6:
        listed = f"{', '.join(words[:6])} and {len(words) - 6} more"
    else:
        listed = " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else "worked"
    return f"{label} {listed}."


class Earlier:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.history = History()

    def chosen(self) -> list[str]:
        return [n for n in self.core._setting("earlier", []) if n in readers()]

    def programs(self) -> list[dict]:
        chosen = self.chosen()
        return [{"name": name, "label": a.label, "chosen": name in chosen,
                 "folders": [shown(f) for _, f in logins(name) if f.is_dir()]} for name, a in readers().items()]

    def _ours(self) -> list[str]:
        """The sessions that OpenTeam made itself: they are conversations here already."""
        return [r["s"] for r in self.db.all("SELECT DISTINCT session_id AS s FROM main.turns WHERE session_id IS NOT NULL "
                                            "UNION SELECT session_id FROM seats WHERE session_id IS NOT NULL")]

    def _here(self, harness: str, session: str, brought: str | None) -> str | None:
        """The conversation that goes on with this session, if there is one."""
        if brought and self.db.one("SELECT 1 FROM rooms WHERE id=?", brought):
            return brought
        if brought:
            self.history.unbring(brought)
        found = self.db.one("SELECT room FROM seats WHERE harness=? AND session_id=?", harness, session)
        return found and found["room"]

    def _project(self, folder: str | None) -> str | None:
        return self.core._project({"cwd": folder}) if folder else None

    def _shape(self, row: dict) -> dict:
        folder = row["folder"]
        return {"key": row["key"], "agent": row["harness"], "label": readers()[row["harness"]].label, "title": row["title"] or "Untitled session", "folder": folder and shown(folder),
                "project": self._project(folder), "branch": row["branch"], "model": row["model"], "count": row["count"],
                "started": row["started"], "updated": row["updated"], "room": self._here(row["harness"], row["id"], row.get("room")),
                "in_use": time.time() - row["mtime"] < IN_USE_S}

    def overview(self, p: Principal, q: str = "", after=0, project=None) -> dict:
        self.core._allow(p, "web")
        chosen, out = self.chosen(), {"programs": self.programs()}
        if not chosen:
            return {**out, "chosen": [], "sessions": [], "state": {"scanning": False}}
        folder = None
        if project:
            folder = config.load()["projects"].get(str(project))
            if not folder:
                raise Refused("not_found", f"There is no project {project!r}.", 404)
            folder = str(Path(str(folder)).expanduser().resolve())
        self.history.look(chosen)
        found = self.history.find(chosen, str(q or "")[:300], self._ours(), folder, max(0, int(after or 0)))
        return {**out, "chosen": chosen, "state": dict(self.history.state), **found, "sessions": [self._shape(r) for r in found["sessions"]],
                "problems": [{"agent": r["harness"], "path": shown(r["path"]), "problem": r["problem"]} for r in found["problems"]]}

    def choose(self, p: Principal, programs) -> dict:
        """Which programs' sessions are shown. Those taken away are forgotten here at once; their own files stay."""
        self.core._allow(p, "web")
        if not isinstance(programs, list) or any(n not in readers() for n in programs):
            raise Refused("invalid", "Name the programs whose sessions are shown.", allowed=list(readers()))
        before = self.chosen()
        with self.db.tx():
            self.core._set("earlier", list(dict.fromkeys(programs)))
        self.history.look(self.chosen(), again=True)
        self.history.forget([n for n in before if n not in programs])
        return {"chosen": self.chosen()}

    def _row(self, key) -> dict:
        row = self.history.row(str(key))
        if not row or row["harness"] not in self.chosen():
            raise Refused("not_found", "This session is not in the list any more.", 404, next="Look for it again.")
        return row

    def _read(self, row: dict) -> Past:
        try:
            return self.history.read(row)
        except Unreadable as why:
            raise Refused("unreadable", f"This session could not be read. {why}", 409) from None
        except (OSError, ValueError) as error:
            raise Refused("unreadable", f"This session could not be read: {type(error).__name__}.", 409) from None

    def preview(self, p: Principal, key) -> dict:
        """What the session holds, before it is brought in: its first request and its latest messages."""
        self.core._allow(p, "web")
        row = self._row(key)
        past, harness = self._read(row), row["harness"]
        said = [s for s in past.said if s.who != "tools"]
        first = said[:1]
        latest = [s for s in said[1:]][-SHOWN:]
        label = readers()[harness].label
        resume = self.core.adapters.resume_command(harness, past.id, past.folder or ".", None if row["account"] == "main" else row["account"])
        return {**self._shape({**row, "title": clean(past.title) or row["title"], "count": past.count}),
                "messages": [{"who": s.who, "text": (text := clean(s.text))[:4000], "at": s.at, **({"cut": True} if len(text) > 4000 else {})}
                         for s in first + latest],
                "left_out": max(0, len(said) - len(first) - len(latest)), "label": label, "id": past.id, "path": shown(row["path"]),
                "resume": resume, "folder_here": bool(past.folder and Path(past.folder).is_dir()), "account": None if row["account"] == "main" else row["account"]}

    def bring(self, p: Principal, key, request_id=None) -> dict:
        """A conversation that goes on in this session. One that exists already is opened, never made twice."""
        self.core._allow(p, "web")
        if self.core._seen(p, request_id):
            return self.core._once(p, request_id, dict)
        row = self._row(key)
        harness, label = row["harness"], readers()[row["harness"]].label
        past = self._read(row)
        there = self._here(harness, past.id, row.get("room"))
        if there:
            return {"room": there, "already": True}
        if not past.folder or not Path(past.folder).is_dir():
            raise Refused("folder_gone", f"The folder this session worked in{f', {shown(past.folder)},' if past.folder else ''} is not on this computer.", 409,
                          next="It can still be read in the list.")
        age = time.time() - Path(row["path"]).stat().st_mtime
        if age < IN_USE_S:
            raise Refused("in_use", f"It may still be open in a terminal: it changed {int(age)} s ago.", 409,
                          next=f"Close it in {label} first, then continue it here.")
        folder = str(Path(past.folder).resolve())
        self.core._readable(folder)
        project = self._project(folder)
        policy = self.core._policy(p.scope, project, None, bool(p.device))
        write = bool(policy["write"] and project)
        account = row["account"]
        roster = self.core._roster(p, [{"harness": harness, "account": account, "write": write}], config.load()["limits"])
        policy = {"door": p.scope, "write": write, **({"ask": True} if write and policy.get("ask") else {})}
        said = [s for s in past.said if s.text.strip()]
        talks = [i for i, s in enumerate(said) if s.who != "tools"]
        cut = talks[-KEPT] if len(talks) > KEPT + 1 else None       # the first request, then the latest messages with what was done between them
        kept = [said[0], *said[cut:]] if cut is not None and said else said
        dropped = sum(s.who != "tools" for s in said[1:cut]) if cut is not None else 0

        try:
            readers()[harness].past.carry(Path(row["path"]), config.home())
        except (OSError, sqlite3.Error) as error:       # then the member reads the conversation again, and says so
            log.warning("a session of %s could not be copied: %s", harness, type(error).__name__)

        def action():
            room = self.core._new_room(clean(past.title) or label, folder, project, "web", None, policy, roster, web=self.core.conversations.opens(p.scope))
            seat = self.db.one("SELECT * FROM seats WHERE room=?", room)
            last = 0
            for n, s in enumerate(kept):
                if n == 1 and dropped:
                    last = self._put(room, "openteam", "notice", f"{dropped} earlier messages are not shown here. {label} still knows them: they are in the same session.", s.at)
                text = clean(s.text)
                text = text if len(text) <= LONGEST else f"{text[:LONGEST]}\n\n[cut here: it had {len(text)} characters]"
                if s.who == "tools":
                    last = self._put(room, harness, "notice", steps(label, text.split("\n")), s.at)
                else:
                    last = self._put(room, "human" if s.who == "person" else seat["name"], "ask" if s.who == "person" else "answer", text, s.at,
                                     [seat["name"]] if s.who == "person" else ["human"])
            began = time.strftime("%-d %B %Y", time.localtime(past.started)) if past.started else None
            last = self._put(room, "openteam", "notice", f"Brought in from {label}{f', where it began on {began}' if began else ''}. What you write now goes on in the same session." +
                             ("" if project else f" This folder is not one of your projects, so {label} only reads here."), time.time())
            login = self.core.accounts.resolve(harness, seat["account"])
            session_key = self.core.turns._session_key(self.db.one("SELECT * FROM rooms WHERE id=?", room), seat, login)
            self.db.run("UPDATE seats SET session_id=?, session_key=?, last_seq_seen=? WHERE room=? AND name=?", past.id, session_key, last, room, seat["name"])
            self.db.update("rooms", room, updated=time.time())
            self.core._event("room", room, None, {"room": room, "name": clean(past.title) or label, "state": "created"})
            return {"room": room}
        done = self.core._once(p, request_id or secrets.token_hex(8), action)
        self.history.brought(harness, past.id, done["room"])
        return done

    def _put(self, room: str, sender: str, kind: str, text: str, at, to=()) -> int:
        # copied=-1: it was said before the conversation was here, so nobody goes back or branches from it
        return self.db.insert("messages", room=room, run=None, turn=None, sender=sender, recipients=json.dumps(list(to)), kind=kind, text=text,
                              at=at or time.time(), copied=-1 if kind != "notice" or sender != "openteam" else None)


@route("GET", r"/api/earlier", "web", here=True)
def _list(call):
    return call.core.earlier.overview(call.p, call.args.get("q", ""), call.args.get("after", 0), call.args.get("project"))


@route("POST", r"/api/earlier/programs", "web", here=True)
def _choose(call):
    return call.core.earlier.choose(call.p, call.args.get("programs"))


@route("GET", r"/api/earlier/([0-9a-f]{16})", "web", here=True)
def _preview(call, key):
    return call.core.earlier.preview(call.p, key)


@route("POST", r"/api/earlier/([0-9a-f]{16})/continue", "web", here=True)
def _continue(call, key):
    return call.core.earlier.bring(call.p, key, call.args.get("request_id"))
