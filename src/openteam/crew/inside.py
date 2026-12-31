"""A copy of a project's memory in the project's own folder, for teammates who use the same repository. What somebody else changed
there counts only after the person has taken it over: everyone who can write to the repository, a member included, can write there.
"""
from __future__ import annotations

import difflib
from pathlib import Path

from ..system import config
from ..system.callers import refuse
from ..system.redact import redact
from . import notes

INSIDE = Path(".openteam") / "memory"        # in the project's own folder, when the person wants to share it there
OF_INSIDE = "# What the team remembers"
MAX_FILE = 200_000       # a guard only: a file that is edited by hand may be longer than the limits, and nothing of it is dropped


def difference(before: str, after: str) -> list[list[str]]:
    """[" " or "+" or "-", line] for the page."""
    return [[d[0], d[2:]] for d in difflib.ndiff(before.splitlines(), after.splitlines()) if d[0] in " +-"]


class Inside:
    """Part of `memory.Memory`."""

    def inside(self, project: str | None) -> bool:
        return bool(project) and project in self.core._setting("memory_inside", [])

    @staticmethod
    def _inside_file(project: str, path: str | None = None) -> Path | None:
        """None when the place is not the project's own: a repository can bring a link that leads elsewhere."""
        folder = config.load()["projects"].get(project)
        root = Path(str(folder)).expanduser().resolve() if folder else None
        if not root or not root.is_dir():
            return None
        found = root / INSIDE / (path or "memory.md")
        return None if any(x.is_symlink() for x in (found, *found.parents) if x != root and x.is_relative_to(root)) else found

    def _put_inside(self, project: str, path: str | None, text: str) -> None:
        found = self._inside_file(project, path)
        if not found:
            raise refuse("not_there", "The memory could not be written into the project's folder. Look whether .openteam there is a link.", 409)
        if path and not text:
            found.unlink(missing_ok=True)
        else:
            found.parent.mkdir(parents=True, exist_ok=True)
            found.write_text(f"{OF_INSIDE}\n\n{text}\n" if path is None else text + "\n")
        listing = path and self._inside_file(project, "index.md")
        if listing:
            listing.write_text(notes.index(self.folder(project), project))

    def from_inside(self, project: str | None) -> dict:
        """What somebody else has changed in the project's own copy, by file (None: the lines). It counts only after the person has
        taken it over, because everyone who can write to the repository, a member included, can write there."""
        if not self.inside(project):
            return {}
        base = self._inside_file(project)
        there = sorted(base.parent.glob("notes/*.md"))[:notes.MOST] if base else []
        found = {}
        for path in (None, *(f"notes/{f.name}" for f in there if notes.NAME.fullmatch(f.stem))):
            file = self._inside_file(project, path)
            try:
                text = file.read_text(errors="replace")[:MAX_FILE if path is None else notes.MOST_FILE].strip() if file else ""
            except OSError:
                continue
            if path is None:
                text = text.removeprefix(OF_INSIDE).removeprefix("# What the crew remembers").strip()
            if text and text != self._current(project, path):
                found[path] = text
        return found

    def of_inside(self, project: str | None) -> dict:
        """For the page: whether there is a copy, what somebody changed in it, and the line that lets the person's own coding agent
        read it, which reads no memory of ours by itself."""
        changed, line = [], None
        for path, text in self.from_inside(project).items():
            changed += [*([[" ", f"Note {path[6:-3]}:"]] if path else []), *difference(self._current(project, path), text)]
        if self.inside(project):
            root = Path(str(config.load()["projects"][project])).expanduser()
            name = "CLAUDE.md" if (root / "CLAUDE.md").is_file() else "AGENTS.md"
            line = {"file": name, "text": "@.openteam/memory/memory.md" if name == "CLAUDE.md" else "Read .openteam/memory/memory.md before you begin."}
        return {"inside": self.inside(project), "changed_inside": changed or None, "paste": line}

    def keep_inside(self, project: str, on: bool) -> dict:
        with self.db.tx():
            now = [n for n in self.core._setting("memory_inside", []) if n != project]
            self.core._set("memory_inside", [*now, project] if on else now)
            if on and not self.from_inside(project):      # a copy that is there already is offered, not overwritten
                self._put_inside(project, None, self.read(project))
                for n in self.notes(project):
                    self._put_inside(project, f"notes/{n['name']}.md", self._current(project, f"notes/{n['name']}.md"))
        return {"inside": on}

    def take_over(self, project: str, keep: bool) -> dict:
        with self.db.tx():
            for path, text in self.from_inside(project).items():
                if not keep:
                    self._put_inside(project, path, self._current(project, path))
                elif path is None:
                    self._save(project, text, "taken from the project")
                else:
                    self._write(project, path, redact(text), "taken from the project")
        return {"project": project, "text": self.read(project)}
