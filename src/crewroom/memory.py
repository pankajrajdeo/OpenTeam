"""What the crew remembers about a project from one conversation to the next: one plain file that the person sees and edits.

An agent can only propose a line. It counts after the person has accepted it, because a line that a hostile text brought in would
otherwise work in every later conversation.
"""
from __future__ import annotations

import re
import time

from . import config
from .redact import redact
from .routes import route

MAX_TEXT = 6_000
MAX_LINE = 400
OPEN = 20                # proposals that may wait for one project


class Memory:
    def __init__(self, core):
        self.core, self.db = core, core.db

    @staticmethod
    def file(project: str | None):
        name = re.sub(r"[^\w.\-]", "_", project or "everywhere")
        if project and name.lower() == "everywhere":
            name += " (project)"           # that file is the one for all projects
        return config.home() / "memory" / f"{name}.md"

    def read(self, project: str | None) -> str:
        try:
            return self.file(project).read_text()[:MAX_TEXT]
        except OSError:
            return ""

    def write(self, project: str | None, text: str) -> dict:
        from .core import Refused
        text = redact(str(text or "")).strip()
        if len(text) > MAX_TEXT:
            raise Refused("too_long", f"The memory of a project may have {MAX_TEXT} characters; this has {len(text)}.")
        config.write_private(self.file(project), text + "\n" if text else "")
        return {"project": project, "text": text}

    def told(self, project: str | None) -> str:
        parts = [t for t in (self.read(None), self.read(project) if project else "") if t.strip()]
        return ("## What the person wants the crew to remember\n" + "\n".join(p.strip() for p in parts)) if parts else ""

    # ---- proposals

    def propose(self, p, *, text=None) -> dict:
        """The seat tool remember."""
        from .core import Refused, _text
        self.core._allow(p, "seat", "lead")
        text = redact(" ".join(_text(text, "text").split()))
        if len(text) > MAX_LINE:
            raise Refused("too_long", f"One thing to remember may have {MAX_LINE} characters.")
        turn = self.core._turn(p)
        room = self.db.one("SELECT * FROM rooms WHERE id=?", turn["room"])
        project = self.core._project(room)
        with self.db.tx():
            waiting = self.core._setting("proposals", [])
            if text in self.read(project) or any(w["text"] == text and w["project"] == project for w in waiting):
                return {"proposed": False, "next": "That is remembered or proposed already."}
            if sum(w["project"] == project for w in waiting) >= OPEN:
                raise Refused("limit", "Too many proposals wait for the person already.", 429)
            waiting.append({"id": int(time.time() * 1000), "project": project, "text": text, "by": turn["seat"], "room": room["id"], "at": time.time()})
            self.core._set("proposals", waiting)
            self.core._event("room", room["id"], None, {"room": room["id"], "state": "proposal"})
        return {"proposed": True, "next": "The person decides whether it is kept. Go on with your work."}

    def settle(self, ident: int, keep: bool, text=None) -> dict:
        from .core import Refused
        with self.db.tx():
            waiting = self.core._setting("proposals", [])
            one = next((w for w in waiting if w["id"] == ident), None)
            if not one:
                raise Refused("not_found", "This proposal is not here any more.", 404)
            if keep:
                line = " ".join(str(text or one["text"]).split())
                self.write(one["project"], f"{self.read(one['project']).strip()}\n- {line}".strip())
            self.core._set("proposals", [w for w in waiting if w is not one])
        return {"kept": keep}


@route("GET", "/api/memory", "owner", "web")
def _read(call):
    project = call.args.get("project") or None
    return {"project": project, "text": call.core.memory.read(project), "most": MAX_TEXT, "proposals": call.core._setting("proposals", [])}


@route("POST", "/api/memory", "owner", "web")
def _write(call):
    from .core import Refused
    project = call.args.get("project") or None
    if project and project not in config.load()["projects"]:
        raise Refused("unknown_project", f"No project {project!r}.", 404)
    return call.core.memory.write(project, call.args.get("text"))


@route("POST", r"/api/memory/(\d+)", "owner", "web")
def _settle(call, ident):
    return call.core.memory.settle(int(ident), bool(call.args.get("keep")), call.args.get("text"))
