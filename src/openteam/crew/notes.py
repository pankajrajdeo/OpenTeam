"""The longer notes of a project's memory: one Markdown file for each, with a few lines of frontmatter, in the Open Knowledge Format (OKF).

Only the files are here; who may write one is decided in `memory.py`. The standard library reads no YAML, so only top-level `key: value`
lines of the keys in `KEYS` are read, and every other line of a frontmatter stays as it stands.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..system import config
from ..system.callers import refuse

NAME = re.compile(r"[a-z0-9-]{1,60}")
MOST_TEXT = 12_000       # of one note
MOST = 100               # notes of one project
MOST_FILE = 40_000       # read of one file, its frontmatter included
KEYS = ("type", "title", "description", "status", "superseded_by", "stale_after")
KINDS = {"decision": "Decision", "reference": "Reference"}
TOP = re.compile(r"([A-Za-z_][\w-]*):(.*)")


def path(folder: Path, name) -> Path:
    """Where a note stands. A name that could lead elsewhere is refused, and so is a link on the way."""
    if not NAME.fullmatch(str(name or "")):
        raise refuse("invalid", "The name of a note has small letters, digits and hyphens, at most 60, such as release-steps.", field="name")
    found = folder / "notes" / f"{name}.md"
    if folder.is_symlink() or found.parent.is_symlink() or found.is_symlink():
        raise refuse("not_there", "This note is behind a link, so it is neither read nor written.", 409)
    return found


def raw(folder: Path, name) -> str:
    """The whole file, or nothing."""
    try:
        return path(folder, name).read_text(errors="replace")[:MOST_FILE]
    except OSError:
        return ""


def parse(text: str) -> tuple[list[str], str]:
    """(the lines of the frontmatter, the text below it)."""
    lines = text.splitlines()
    if lines[:1] == ["---"] and "---" in lines[1:]:
        end = lines.index("---", 1)
        return lines[1:end], "\n".join(lines[end + 1:]).strip()
    return [], text.strip()


def fields(head: list[str]) -> dict:
    found = {}
    for line in head:
        top = TOP.fullmatch(line)
        if top and top[1] in KEYS:
            value = top[2].strip()
            try:
                value = str(json.loads(value)) if value.startswith('"') else value.strip("'")
            except ValueError:
                pass
            found[top[1]] = value
    return found


def _value(text: str) -> str:
    """As YAML reads it back: plain where that is safe, else quoted."""
    plain = re.fullmatch(r"[A-Za-z(][^:#\n]*", text) and text == text.strip() and text.lower() not in ("true", "false", "null", "yes", "no")
    return text if plain else json.dumps(text, ensure_ascii=False)


def compose(head: list[str], values: dict, body: str) -> str:
    """The file, with these keys set. A value of None takes its key out; a mapping is written on one line."""
    out, left, skip = [], dict(values), False
    for line in head:
        if skip and line[:1] in (" ", "\t", "-"):       # what belonged to a value that is replaced
            continue
        top, skip = TOP.fullmatch(line), False
        if top and top[1] in left:
            skip = True
            value = left.pop(top[1])
            if value is not None:
                out.append(_line(top[1], value))
        else:
            out.append(line)
    out += [_line(key, value) for key, value in left.items() if value is not None]
    return "\n".join(["---", *out, "---", body.strip()]) + "\n"


def _line(key: str, value) -> str:
    if isinstance(value, dict):
        return f"{key}: {{ {', '.join(f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in value.items())} }}"
    return f"{key}: {_value(value)}"


def stamp(who: str) -> dict:
    return {"by": who, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def listed(folder: Path) -> list[dict]:
    """The notes, the one changed last first. A file without a `type` is no note."""
    out = []
    if folder.is_symlink() or (folder / "notes").is_symlink():
        return out
    for file in (folder / "notes").glob("*.md"):
        if not NAME.fullmatch(file.stem) or file.is_symlink():
            continue
        head = parse(raw(folder, file.stem))[0]
        about = fields(head)
        if not about.get("type"):
            continue
        by = next((found[1] for line in head if line.startswith("generated:") and (found := re.search(r'by: "?(?:member:)?([^",}]+)', line))), None)
        out.append({"name": file.stem, "title": about.get("title") or file.stem, "about": about.get("description", ""), "kind": about["type"],
                    "status": about.get("status"), "replaced_by": about.get("superseded_by"), "at": file.stat().st_mtime,
                    "by": "you" if by == "human:owner" else by, "stale": bool(about.get("stale_after")) and about["stale_after"][:10] < time.strftime("%Y-%m-%d")})
    return sorted(out, key=lambda n: (-n["at"], n["name"]))


def index(folder: Path, project: str) -> str:
    """`index.md`, written after each change."""
    lines = [f"* [{n['title']}](notes/{n['name']}.md) - {n['about']}".rstrip(" -") for n in listed(folder) if n["status"] != "deprecated"]
    head = ["---", 'okf_version: "0.3"', f"title: {_value(f'What the team remembers about {project}')}",
            "description: Kept by OpenTeam. memory.md holds the lines every member is given; notes/ holds longer notes.", "---"]
    text = "\n".join([*head, "# Notes", "", *lines]) + "\n"
    config.write_private(folder / "index.md", text)
    return text
