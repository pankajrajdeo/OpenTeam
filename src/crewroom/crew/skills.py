"""Skills: folders with a SKILL.md that a member of the crew is given. Every CLI can use them, because a skill reaches the agent as
its name, what it is for and where to read it; nothing in it is run by Crewroom."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..system import config
from ..system.routes import route

PER_MEMBER = 20


def _places(cwd: str | None = None) -> list[tuple[str, Path]]:
    home = Path.home()
    places = [("Crewroom", config.home() / "skills"), ("Claude Code", home / ".claude" / "skills"), ("Codex", home / ".codex" / "skills"),
              ("Shared", home / ".agents" / "skills")]
    if cwd:
        places += [("Project", Path(cwd) / ".claude" / "skills"), ("Project", Path(cwd) / ".agents" / "skills")]
    return places


def _read(folder: Path) -> dict | None:
    """Name and description from the head of SKILL.md. Only the two plain lines are read; it is no YAML parser."""
    try:
        with open(folder / "SKILL.md", encoding="utf-8", errors="replace") as file:
            text = file.read(20_000)
    except OSError:
        return None
    head = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    found = {}
    if head:
        for key in ("name", "description"):
            line = re.search(rf"^{key}:[ \t]*([>|][-+]?[ \t]*\n(?:[ \t]+.*\n?)+|.*)", head[1], re.M)
            if line:
                found[key] = " ".join(re.sub(r"^[>|][-+]?", "", line[1].strip()).split()).strip("\"' ")
    return {"name": (found.get("name") or folder.name)[:64], "description": (found.get("description") or "")[:500], "folder": str(folder.resolve())}


def find(cwd: str | None = None) -> dict[str, dict]:
    """All skills on this computer by name. Those of Crewroom and of the person come before a project's: a repository cannot replace what
    a member was given."""
    out: dict[str, dict] = {}
    for place, root in reversed(_places(cwd)):
        try:
            folders = sorted(f for f in root.iterdir() if f.is_dir())
        except OSError:
            continue
        for folder in folders:
            skill = _read(folder)
            if skill:
                out[skill["name"]] = {**skill, "from": place}
    return dict(sorted(out.items()))


class Skills:
    def __init__(self, core):
        self.core = core

    def of_seat(self, seat: dict, room: dict) -> list[dict]:
        names = json.loads(seat["skills"] or "[]")
        found = find(room["cwd"])
        # the project's own are there for everyone who works in it
        return [found[n] for n in names if n in found] + [s for n, s in found.items() if s["from"] == "Project" and n not in names][:PER_MEMBER]

    @staticmethod
    def check(names, cwd: str | None = None) -> list[str]:
        from ..engine.core import Refused
        if not isinstance(names, list) or len(names) > PER_MEMBER:
            raise Refused("invalid", f"`skills` must be a list of at most {PER_MEMBER} names.")
        known = find(cwd)
        gone = [n for n in names if n not in known]
        if gone:
            raise Refused("unknown_skill", f"There is no skill {gone[0]!r} on this computer.", allowed=list(known)[:100])
        return list(dict.fromkeys(names))


@route("GET", "/api/skills", "owner", "web")
def _list(call):
    folder = None
    if call.args.get("project"):
        folder = call.core._folder(call.p, None, call.args["project"])[0]
    return [{k: s[k] for k in ("name", "description", "from")} for s in find(folder).values()]
