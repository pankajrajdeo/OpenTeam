"""Commands the person saved for the terminal: a name, one to four lines, how they start, and whether they belong to one project.

They are the person's own, typed on this computer, and run in the person's terminal as if typed there; no agent proposes or starts one.
"""
from __future__ import annotations

import secrets

from ..system import config
from ..system.callers import refuse
from ..system.routes import route

MOST, LINES, LONGEST = 20, 4, 1000
HOWS = ("tab", "split", "here")   # a new tab, one line after another; side by side, one terminal for each line; in the terminal in front
KEY = "terminal_commands"


def _all(core) -> list[dict]:
    found = core._setting(KEY, [])
    return found if isinstance(found, list) else []


def listed(core, project: str | None) -> list[dict]:
    """Those for every project, and those of this one, in the order the person gave them."""
    return [c for c in _all(core) if c.get("project") in (None, project)]


def find(core, ident, project: str | None) -> dict:
    found = next((c for c in listed(core, project) if c.get("id") == ident), None)
    if not found:
        raise refuse("not_found", "This saved command is not there any more.", 404)
    return found


def _checked(one, project: str | None) -> dict:
    one = one if isinstance(one, dict) else {}
    name = " ".join(str(one.get("name") or "").split())[:40]
    lines = [str(x).strip() for x in one.get("lines") or [] if isinstance(x, str) and x.strip()] if isinstance(one.get("lines"), list) else []
    if not name or not lines:
        raise refuse("invalid", "Each saved command needs a name and a command.", field="name" if not name else "lines")
    if len(lines) > LINES or any(len(x) > LONGEST or "\n" in x or "\r" in x for x in lines):
        raise refuse("invalid", f"A saved command has at most {LINES} lines of up to {LONGEST} characters.", field="lines")
    how = one.get("how") if one.get("how") in HOWS else "tab"
    ident = one.get("id") if isinstance(one.get("id"), str) and len(one["id"]) <= 24 else secrets.token_urlsafe(6)
    return {"id": ident, "name": name, "lines": lines, "how": how, "project": project if one.get("only_here") and project else None}


def save(core, project: str | None, commands) -> dict:
    """The list as the person sees it for this project: those of other projects stay as they are."""
    if not isinstance(commands, list):
        raise refuse("invalid", "Send `commands`, the whole list.")
    new = [_checked(one, project) for one in commands]
    with core.db.tx():
        others = [c for c in _all(core) if c.get("project") not in (None, project)]
        if len(new) + len(others) > MOST:
            raise refuse("too_many", f"At most {MOST} commands can be saved.")
        core._set(KEY, new + others)
    return {"commands": listed(core, project)}


def _project(call) -> str | None:
    name = call.args.get("project")
    if name is not None and name not in config.load()["projects"]:
        raise refuse("unknown_project", f"No project {name!r}.", 404)
    return name


@route("GET", r"/api/terminal-commands", "web", here=True)
def _list(call):
    return {"commands": listed(call.core, _project(call)), "most": MOST, "lines": LINES}


@route("POST", r"/api/terminal-commands", "web", here=True)
def _save(call):
    return save(call.core, _project(call), call.args.get("commands"))
