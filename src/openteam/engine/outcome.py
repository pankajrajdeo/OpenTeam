"""What a piece of work did: the files it made and changed, and what was checked. Only from what OpenTeam wrote down while it ran:
the saved states of the folder, the commands with how they ended, and the checks that the person ran. Never from what a member says.
"""
from __future__ import annotations

import json
import os
import re
import shlex

SOME = 20                 # files that are named; the rest is counted
JOINTS = {"&&", "||", ";", "|", "|&", "&"}
FIRST = {"env", "time", "npx", "bunx", "nice"}                    # words before the command itself
RUNNERS = {("uv", "run"), ("poetry", "run"), ("pipenv", "run"), ("pnpm", "exec"), ("bundle", "exec")}
PROGRAMS = {"pytest", "unittest", "tox", "nox", "mypy", "pyright", "tsc", "eslint", "jest", "vitest", "rspec", "phpunit"}
GOALS = {"make": r"test|tests|check|lint|build|all", "just": r"test|tests|check|lint|build", "cargo": r"test|check|clippy|build", "go": r"test|vet|build", "swift": r"test|build",
         "dotnet": r"test|build", "ruff": r"check", "mvn": r"test|verify", "gradle": r"test|check|build", "gradlew": r"test|check|build",
         **dict.fromkeys(("npm", "pnpm", "yarn", "bun"), r"t|(?:test|lint|build|check|typecheck|type-check)(?::[\w-]+)*")}
NO_CHECK = {"--help", "-h", "--version", "--collect-only", "--co", "--dry-run", "-n"}


def check_in(command: str) -> tuple[str, bool] | None:
    """(name, whether the end of the command says how it went) when a command tests, checks or builds. After a pipe or a `;` it is
    another command whose end is known."""
    if "\n" in command.strip() or len(command) > 2000:
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        return None
    parts, joints = [[]], []
    for word in words:
        if word in JOINTS:
            parts.append([])
            joints.append(word)
        else:
            parts[-1].append(word)
    for n, part in enumerate(parts):
        if name := _checks(part):
            return name, all(joint == "&&" for joint in joints[n:])
    return None


def _checks(words: list[str]) -> str | None:
    while words and (words[0] in FIRST or re.fullmatch(r"\w+=.*", words[0]) or tuple(words[:2]) in RUNNERS):
        words = words[2:] if tuple(words[:2]) in RUNNERS else words[1:]
    if not words:
        return None
    program, rest = words[0].rpartition("/")[2], words[1:]
    if re.fullmatch(r"python[\d.]*", program) and rest[:1] == ["-m"] and len(rest) > 1:
        program, rest = rest[1], rest[2:]
    if program in PROGRAMS:
        return None if NO_CHECK & set(rest) - {"-n"} else program          # `pytest -n 4` runs
    goal = next((w for w in rest if not w.startswith("-") and w != "run"), "")
    if program not in GOALS or NO_CHECK & set(rest) or not re.fullmatch(GOALS[program], goal):
        return None
    return f"{program}{' run' if 'run' in rest[:1] else ''} {goal}"


# What a check does, by its name from check_in or the last word of it. `check`, `all`, `tox` and the like can be anything.
DOES = {"Runs the tests": {"pytest", "unittest", "jest", "vitest", "rspec", "phpunit", "test", "t"}, "Checks the types": {"mypy", "pyright", "tsc", "typecheck", "type-check"},
        "Checks the code": {"eslint", "lint", "clippy", "vet", "ruff check"}, "Builds the project": {"build"}}


def says(command: str) -> str | None:
    """What a command does, in words for a person, and only where that is certain: one command that does this and nothing else."""
    one = re.sub(r"^\s*cd [\w./~-]+\s*&&|2>&1\s*$", "", command)
    if any(c in one for c in "\n;|&<>`()") or re.search(r"\s--?(fix|write)\b", one):
        return None
    name = (check_in(one) or (None,))[0]
    if not name or (name == "tsc" and "--noEmit" not in one):       # without it, it writes files
        return None
    word = name if name == "ruff check" else name.split()[-1].split(":")[0]
    return next((said for said, words in DOES.items() if word in words), None)


def of_run(core, run: dict) -> dict | None:
    """What this work and all that worked for it did, or None when it changed and checked nothing. `made` names files, with their path
    where they can be opened in this conversation; `more`: other files may have changed too, `own`: it changed some itself."""
    db, family = core.db, core.runs.below(run["id"])
    marks = ",".join("?" * len(family))
    steps = db.all(f"SELECT kind, title, state, detail, room, run, started FROM steps WHERE kind IN ('command','edit') AND turn IN (SELECT id FROM turns WHERE run IN ({marks})) ORDER BY id", *family)
    edited = [s for s in steps if s["kind"] == "edit" and s["state"] == "done"]
    rows = db.all(f"SELECT * FROM edits WHERE turn IN (SELECT id FROM turns WHERE run IN ({marks})) ORDER BY id", *family)
    files: dict[str, list] = {}                      # name: [how it began, how it ended, the folder]
    if rows and all(r["files"] for r in rows):
        for row in rows:
            for name, kind in json.loads(row["files"]).items():
                files.setdefault(name, [kind, kind, row["folder"]])[1:] = kind, row["folder"]
    else:                                            # no state of the folder was kept: what the members' own tools reported
        files = {s["title"]: ["changed", "changed", None] for s in edited}
    elsewhere = {s["title"]: ["changed", "changed", None] for s in edited if s["title"].startswith(("/", "~"))}      # no state is kept of other folders
    unsure = bool(rows) and not all(r["files"] for r in rows)
    names = {"made": [], "changed": [], "deleted": []}
    for name, (first, last, folder) in {**elsewhere, **files}.items():
        if not (first == "made" and last == "deleted"):
            names["deleted" if last == "deleted" else "made" if first == "made" else "changed"].append((name, folder))
    room = db.one("SELECT * FROM rooms WHERE id=?", run["room"])
    shared = bool(core.tasks.of(run["room"]))
    checks = [] if shared else checked(core, room, steps, edited, family)        # shared work: its lead says how the checks stood
    if not any(names.values()) and not checks and not unsure:
        return None
    asked = db.value(f"SELECT count(*) FROM approvals WHERE run IN ({marks}) AND state IN ('allowed','denied')", *family)
    return {"files": {k: len(v) for k, v in names.items()}, "made": [{"name": name.rpartition("/")[2], "path": _path(room, name, folder)} for name, folder in names["made"][:SOME]],
            "more": unsure, "own": any(s["run"] == run["id"] for s in edited) or bool(db.one("SELECT 1 FROM edits WHERE after IS NOT NULL AND turn IN (SELECT id FROM turns WHERE run=?)", run["id"])), "asked": asked, "checks": None if shared else checks}


def _path(room: dict, name: str, folder: str | None) -> str | None:
    """The path of a file as this conversation opens it: only in its own folder."""
    here = os.path.realpath(room["cwd"])
    path = os.path.relpath(os.path.join(folder or here, name), here)
    return None if path.startswith("..") else path


def checked(core, room: dict, steps: list[dict], edited: list[dict], family: list[int], rows=()) -> list[dict]:
    """The last result of each check. `early`: files were changed after it. `rows` are the changes of others in the same work (`edits`); that the
    work of a member was joined (`child` is its room) changes nothing for what it had tested itself."""
    from ..system import config
    project = core._project(room)
    saved = {c["command"].strip(): c["name"] for c in config.project(project)["checks"]} if project else {}
    found, out = [], {}
    for step in steps:
        if step["kind"] != "command" or step["state"] not in ("done", "failed"):
            continue
        detail = json.loads(step["detail"])
        command = str(detail.get("command") or step["title"]).strip()
        name, sure = (saved[command], True) if command in saved else check_in(command) or (None, False)
        if name:
            state = "unknown" if not sure else "failed" if step["state"] == "failed" or detail.get("exit") else "passed"
            found.append({"name": name, "state": state, "at": step["started"], "early": any(e["started"] > step["started"] for e in edited if e["room"] == step["room"]) or
                          any(r["at"] > step["started"] and r.get("child") != step["room"] for r in rows)})
    for row in core.db.all(f"SELECT * FROM check_runs WHERE kind='check' AND state IN ('passed','failed','timeout') AND run IN ({','.join('?' * len(family))})", *family):
        found.append({"name": row["name"], "state": row["state"], "at": row["started"], "early": any(r["at"] > row["started"] for r in rows)})
    for one in sorted(found, key=lambda c: c.pop("at")):
        out[one["name"]] = one
    return list(out.values())
