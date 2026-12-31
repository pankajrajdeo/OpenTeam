"""Skills: folders with a SKILL.md that a member of the team is given. Every CLI can use them, because a skill reaches the agent as
its name, what it is for and where to read it; nothing in it is run by OpenTeam.

Those that are added on the page are kept in ~/.openteam/skills; `skills.json` beside it says where each came from. The others stay
where they are, in the folders of the coding agents, and are never changed or deleted from here."""
from __future__ import annotations

import difflib
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from ..system import config
from ..system.callers import Refused
from ..system.routes import route
from . import skill_sources as sources

PER_MEMBER = 20


def _places(cwd: str | None = None) -> list[tuple[str, Path]]:
    home = Path.home()
    places = [("OpenTeam", config.home() / "skills"), ("Claude Code", home / ".claude" / "skills"), ("Codex", home / ".codex" / "skills"),
              ("Shared", home / ".agents" / "skills")]
    if cwd:
        places += [("Project", Path(cwd) / ".claude" / "skills"), ("Project", Path(cwd) / ".agents" / "skills")]
    return places


def _read(folder: Path) -> dict | None:
    try:
        with open(folder / "SKILL.md", encoding="utf-8", errors="replace") as file:
            return {**_head(file.read(20_000), folder.name), "folder": str(folder.resolve())}
    except OSError:
        return None


def _head(text: str, name: str) -> dict:
    """Name and description from the head of SKILL.md. Only the two plain lines are read; it is no YAML parser."""
    head = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    found = {}
    if head:
        for key in ("name", "description"):
            line = re.search(rf"^{key}:[ \t]*([>|][-+]?[ \t]*\n(?:[ \t]+.*\n?)+|.*)", head[1], re.M)
            if line:
                found[key] = " ".join(re.sub(r"^[>|][-+]?", "", line[1].strip()).split()).strip("\"' ")
    return {"name": (found.get("name") or name)[:64], "description": (found.get("description") or "")[:500]}


def find(cwd: str | None = None) -> dict[str, dict]:
    """All skills on this computer by name. Those of OpenTeam and of the person come before a project's: a repository cannot replace what
    a member was given."""
    out: dict[str, dict] = {}
    for place, root in reversed(_places(cwd)):
        try:
            folders = sorted(f for f in root.iterdir() if f.is_dir() and not f.name.startswith("."))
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
        if not isinstance(names, list) or len(names) > PER_MEMBER:
            raise Refused("invalid", f"`skills` must be a list of at most {PER_MEMBER} names.")
        known = find(cwd)
        gone = [n for n in names if n not in known]
        if gone:
            raise Refused("unknown_skill", f"There is no skill {gone[0]!r} on this computer.", allowed=list(known)[:100])
        return list(dict.fromkeys(names))


# ---- the page ---------------------------------------------------------------------------------------------

def _own() -> Path:
    return config.home() / "skills"


def _origins() -> dict:
    """Where each folder in ours came from."""
    try:
        found = json.loads((config.home() / "skills.json").read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _refused(error: Exception):
    return Refused("skill_not_read", str(error))


def _files(files: dict[str, sources.File]) -> list[dict]:
    return [{"path": path, "size": len(file.data), "program": sources.is_program(path, file)} for path, file in sorted(files.items(), key=lambda f: (f[0] != "SKILL.md", f[0]))]


def _preview(path: str, files: dict[str, sources.File], source: dict, known: dict) -> dict:
    """One skill as the person reads it before it is added."""
    text = files["SKILL.md"].data.decode("utf-8", "replace")
    last = path.split("/")[-1] or source.get("path", "").rstrip("/").split("/")[-1] or source.get("url", "").split("/")[-1] or source.get("name", "").removesuffix(".zip")
    head = _head(text[:20_000], last)
    there = known.get(head["name"])
    return {**head, "path": path, "text": text[:200_000], "cut": len(text) > 200_000, "files": _files(files), "warnings": sources.warnings(files), "folder": _slug(head["name"]),
            "there": there and there["from"], "problem": None if _slug(head["name"]) else "Its name has no letter or digit. Give it another name in SKILL.md."}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")[:64]


def _look(found: sources.Found) -> dict:
    known = find()
    return {"token": sources.hold(found), "links": found.links, "source": found.source, "skills": [_preview(path, files, found.source, known) for path, files in found.skills.items()]}


@route("GET", "/api/skills", "owner", "web")
def _list(call):
    folder, origins = None, _origins()
    if call.args.get("project"):
        folder = call.core._folder(call.p, None, call.args["project"])[0]
    out = []
    for skill in find(folder).values():
        row = {k: skill[k] for k in ("name", "description", "from")}
        if not call.p.device:
            row["folder"] = skill["folder"]
            if skill["from"] == "OpenTeam":
                row["source"] = origins.get(Path(skill["folder"]).name) or {"from": "by hand"}
        out.append(row)
    return out


@route("GET", "/api/skills/one", "web", here=True)
def _one(call):
    """All of a skill that is there, to read it."""
    skill = find().get(call.args.get("name"))
    if not skill:
        raise _refused(sources.Trouble("This skill is no longer there."))
    try:
        [files] = list(sources.folder(skill["folder"]).skills.values())[:1]
    except sources.Trouble as error:
        raise _refused(error) from None
    return {**_preview("", files, {}, {}), "name": skill["name"], "from": skill["from"], "folder": skill["folder"]}


@route("POST", "/api/skills/look", "web", here=True)
def _look_at(call):
    """Read one from somewhere and show it. Nothing is kept yet."""
    given = call.args
    try:
        if given.get("folder"):
            found = sources.folder(given["folder"])
        elif given.get("github"):
            found = sources.github(given["github"])
        elif given.get("zip"):
            [row] = call.core.files.check([given["zip"]])       # it came as an upload
            found = sources.zipped(call.core.files.path(row), row["name"])
        else:
            found = sources.written(given.get("text"), given.get("name"), given.get("about"))
    except sources.Trouble as error:
        raise _refused(error) from None
    return _look(found)


@route("POST", "/api/skills", "web", here=True)
def _add(call):
    """Keep what was shown. `replace` says that the person knows that one of ours has this name."""
    try:
        found = sources.held(call.args.get("token"))
        files = found.skills.get(call.args.get("path") or "")
        if not files:
            raise sources.Trouble("Choose one of the skills that were shown.")
    except sources.Trouble as error:
        raise _refused(error) from None
    return {"added": keep(files, found.source, call.args.get("path") or "", call.args.get("replace") is True)}


def keep(files: dict[str, sources.File], source: dict, path: str = "", replace: bool = False) -> str:
    """Put one into our folder, after the person has read it and said yes. Gives its name."""
    try:
        shown = _preview(path, files, source, find())
        if shown["problem"]:
            raise sources.Trouble(shown["problem"])
        target = _own() / shown["folder"]
        if (shown["there"] == "OpenTeam" or os.path.lexists(target)) and not replace:
            raise sources.Trouble(f"There is a skill {shown['name']} in OpenTeam already.")
    except sources.Trouble as error:
        raise _refused(error) from None
    _own().mkdir(parents=True, exist_ok=True, mode=0o700)
    fresh = _own() / f".new-{secrets.token_hex(6)}"
    try:
        for name, file in files.items():
            place = fresh / name
            place.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(os.open(place, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700 if file.runs else 0o600), "wb") as out:
                out.write(file.data)
        _drop(target)
        os.replace(fresh, target)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)
    at = "/".join(filter(None, (source.get("path"), path))) if source["from"] == "github" else source.get("path")
    _note(target.name, {**source, **({"path": at} if at is not None else {}), "at": time.time()})
    return shown["name"]


def _drop(target: Path) -> None:
    if target.is_symlink():      # a link that the person put there: what it leads to is not ours
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)


def _note(name: str, origin: dict | None) -> None:
    found = {k: v for k, v in _origins().items() if k != name}
    config.write_private(config.home() / "skills.json", json.dumps({**found, **({name: origin} if origin else {})}, indent=1))


def _kept(name) -> Path:
    """The folder of one of ours."""
    skill = find().get(name)
    if not skill or skill["from"] != "OpenTeam":
        raise _refused(sources.Trouble("Only a skill that is kept in OpenTeam can be changed or removed here."))
    return next(f for f in _own().iterdir() if not f.name.startswith(".") and str(f.resolve()) == skill["folder"])


@route("POST", "/api/skills/remove", "web", here=True)
def _remove(call):
    target = _kept(call.args.get("name"))
    call.core.giving.set("skills", call.args["name"], [])       # a member with a skill that is gone could not be called
    _drop(target)
    _note(target.name, None)
    return {"removed": call.args["name"]}


@route("POST", "/api/skills/newer", "web", here=True)
def _newer(call):
    """What is different on GitHub now. Nothing is taken over before the person adds it."""
    target = _kept(call.args.get("name"))
    origin = _origins().get(target.name) or {}
    if origin.get("from") != "github":
        raise _refused(sources.Trouble("This skill did not come from GitHub."))
    try:
        found = sources.github(origin["url"], origin["ref"], origin["path"])
        if "" not in found.skills:
            raise sources.Trouble("The skill is no longer at its address on GitHub. The one you have goes on working.")
        old, new = next(iter(sources.folder(target).skills.values())), found.skills[""]
    except sources.Trouble as error:
        raise _refused(error) from None
    changes = [{"path": path, "state": "new" if path not in old else "gone" if path not in new else "changed", "program": sources.is_program(path, new.get(path) or old[path]),
                **_difference(old.get(path), new.get(path))} for path in sorted({*old, *new}) if path not in old or path not in new or old[path].data != new[path].data]
    if not changes:
        return {"changes": []}
    return {**_look(sources.Found({"": new}, found.links, found.source)), "changes": changes}


def _difference(old: sources.File | None, new: sources.File | None) -> dict:
    texts = []
    for file in (old, new):
        data = file.data if file else b""
        if b"\0" in data or len(data) > 300_000:
            return {"diff": None}
        texts.append(data.decode("utf-8", "replace").splitlines())
    lines = list(difflib.unified_diff(*texts, lineterm="", n=3))[2:]
    return {"diff": "\n".join(lines[:3000]), "cut": len(lines) > 3000}
