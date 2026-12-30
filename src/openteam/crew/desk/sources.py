"""What a channel agent may read: a private copy of the named sources, and the check of every quote against it."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from ...projects import files
from ...system import config
from ...system.redact import redact
from .text import addresses, line, refuse

BIG_FILE, BIG_COPY, MANY = 2_000_000, 300_000_000, 20_000     # of the sources; what is over is left out
SKIP = {"node_modules", "__pycache__", "venv", "dist", "build", "target"}     # and every hidden folder


def slug(text):
    return re.sub(r"[^\w.\-]+", "-", str(text)).strip("-.")[:60] or "source"


class Sources:
    def check_sources(self, sources) -> list[dict]:
        if not isinstance(sources, list) or len(sources) > 40:
            raise refuse("Sources must be a list of at most 40.")
        out = []
        for one in sources:
            if not isinstance(one, dict):
                raise refuse("A source is a folder of a project or a file.")
            public = one.get("public") is True
            if one.get("project"):
                sub = str(one.get("sub") or "").strip().strip("/")
                self.source_path({"project": one["project"], "sub": sub})
                out.append({"project": str(one["project"]), "sub": sub, "public": public})
            elif one.get("upload"):
                out.append({"path": self.keep_upload(one["upload"]), "public": public})
            else:
                path = str(one.get("path") or "")
                self.source_path({"path": path})
                out.append({"path": path, "public": public})
        return out

    def keep_upload(self, ident) -> str:
        [row] = self.core.files.check([ident])
        folder = config.home() / "desk" / "uploads" / str(ident)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(self.core.files.path(row), folder / row["name"])
        return str(folder / row["name"])

    def source_path(self, source) -> Path:
        """The folder or file of a source, or why it cannot be one."""
        if source.get("project"):
            projects = config.load()["projects"]
            if source["project"] not in projects:
                raise refuse(f"There is no project {source['project']}.")
            top = Path(str(projects[source["project"]])).expanduser().resolve()
            path = (top / source["sub"]).resolve()
            if path != top and top not in path.parents:
                raise refuse("That folder is not inside the project.")
            home = config.home().resolve()
            if path == home or home in path.parents or path in home.parents:
                raise refuse("That folder holds the files of OpenTeam itself, so it cannot be a source.")
            if not path.is_dir():
                raise refuse(f"There is no folder {source['sub']} in {source['project']}.")
            return path
        path = Path(str(source.get("path") or "")).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise refuse(f"{source.get('path') or 'That'} is not a file on this computer. Give the whole path.")
        home = config.home().resolve()
        if files.SECRET.match(path.name) or (home in path.resolve().parents and home / "desk" / "uploads" not in path.resolve().parents):
            raise refuse(f"{path.name} may hold passwords, so it cannot be a source.")
        return path.resolve()

    def roots(self, agent) -> tuple[Path, Path]:
        base = config.home() / "desk" / str(agent["id"])
        return base / "public", base / "internal"

    def labels(self, agent) -> list[tuple[str, dict]]:
        out, taken = [], set()
        for source in agent["sources"]:
            name = slug(f"{source['project']}-{source['sub']}" if source.get("sub") else source.get("project") or Path(source["path"]).name)
            number, label = 1, name
            while label in taken:
                number += 1
                label = f"{number}-{name}"
            taken.add(label)
            out.append((label, source))
        return out

    def sync(self, agent) -> list[str]:
        """Bring the reading copy up to date: plain files only, no links, hidden folders or password files, secrets
        removed. Returns what was left out."""
        public, internal = self.roots(agent)
        left, total, count = [], 0, 0
        with self.copying:
            wanted: dict[Path, Path] = {}
            for label, source in self.labels(agent):
                top = self.source_path(source)
                root = (public if source["public"] else internal) / label
                if top.is_file():
                    wanted[root] = top
                    continue
                for folder, folders, names in os.walk(top):
                    folders[:] = [f for f in folders if not f.startswith(".") and f not in SKIP]
                    for name in names:
                        path = Path(folder) / name
                        if path.is_symlink() or name.startswith(".") or files.SECRET.match(name):
                            continue
                        wanted[root / path.relative_to(top)] = path
            for root in (public, internal):
                root.mkdir(parents=True, exist_ok=True, mode=0o700)
                for folder, folders, names in os.walk(root, topdown=False):
                    for name in names:
                        path = Path(folder) / name
                        if path not in wanted and not (path.suffix == ".txt" and path.with_suffix("") in wanted):
                            path.unlink()
                    if Path(folder) != root and not os.listdir(folder):
                        os.rmdir(folder)
            for target, path in wanted.items():
                try:
                    stat = path.stat()
                    office = path.suffix.lower() in (".docx", ".pptx", ".xlsx", ".pdf")
                    if stat.st_size > (files.MAX_FILE if office else BIG_FILE) or total + stat.st_size > BIG_COPY or count >= MANY:
                        left.append(f"{path.name} is too large")
                        continue
                    total, count = total + stat.st_size, count + 1
                    if office:
                        target = target.with_name(target.name + ".txt")
                    if target.exists() and target.stat().st_mtime_ns == stat.st_mtime_ns:
                        continue
                    text = (files.office_text(path) or files.pdf_text(path)) if office else None
                    if text is None:
                        data = path.read_bytes()
                        if office or b"\0" in data[:8000]:
                            left.append(f"{path.name} is not text")
                            continue
                        text = data.decode("utf-8", "replace")
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    target.write_text(redact(text), encoding="utf-8")
                    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                except OSError as error:
                    left.append(f"{path.name}: {error.strerror}")
        return left

    def check_quotes(self, agent, sources, saved, known: set) -> list[dict]:
        """Each cited passage, checked against the file it names. The addresses of the files that count are added to `known`."""
        public, internal = self.roots(agent)
        answers = {f"saved:{a['id']}": a["text"] for a in saved}
        out = []
        for one in [s for s in sources if isinstance(s, dict)][:20] if isinstance(sources, list) else []:
            path, quote = str(one.get("path") or ""), " ".join(str(one.get("quote") or "").split())
            name, problem, text = path, "", None
            if path in answers:
                text = answers[path]
            else:
                for root in (public, internal):
                    top = root.resolve()
                    try:
                        found = Path(path).expanduser()
                        target = (found if found.is_absolute() else root / found).resolve()
                        there = top in target.parents and target.is_file()
                    except (OSError, ValueError, RuntimeError):       # no such user, a path that cannot be
                        break
                    if there:
                        name = str(target.relative_to(top))
                        name = name.removesuffix(".txt") if Path(name.removesuffix(".txt")).suffix in (".docx", ".pptx", ".xlsx", ".pdf") else name
                        text = target.read_text(encoding="utf-8", errors="replace")
                        if root == internal:
                            problem = "internal, so it may not be quoted"
                        break
            if text is None:
                problem = "not one of the sources"
                name = line(Path(path).name, 60)
            elif len(quote) < 8 or quote not in " ".join(text.split()):
                problem = problem or "the quote is not in it"
            if not problem:
                known |= addresses(text) | {name.lower(), Path(name).name.lower()}
            out.append({"path": name, "quote": quote[:2000], "ok": not problem, "problem": problem})
        return out

    @staticmethod
    def shown_sources(draft) -> str:
        """Short names of the sources that may be named in the open."""
        found = [s for s in draft.get("sources", []) if s["ok"]]
        return ", ".join(dict.fromkeys("an earlier answer of the team" if s["path"].startswith("saved:") else s["path"] for s in found))
