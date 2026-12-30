"""Puts what a CLI reports about its tools into the few kinds of steps that people see. Pure functions, used by adapters.py."""
from __future__ import annotations

import difflib
import json
import re
import shlex
from pathlib import Path

DIFF_FILE = 400_000      # a larger file is not compared, only its new text is shown

# The first pattern that fits the name of a tool decides.
NAMES = (("plan", r"todo|plan|^task_?(create|update|list)$"), ("agent", r"^(task|agent)$|sub_?agent"),
         ("web", r"web|url|browser"), ("search", r"grep|glob|search|find|^rg$|list_?dir|^ls$"),
         ("command", r"bash|shell|command|terminal|^exec$"), ("edit", r"edit|write|patch|create|replace|delete|notebook"),
         ("image", r"image|screenshot"), ("read", r"read|view|open|^cat$"))


def kind_of(name: str) -> str:
    return next((kind for kind, pattern in NAMES if re.search(pattern, name, re.I)), "tool")


def short(cwd: str, path) -> str:
    """A path as people read it: inside the folder without the folder, in the home folder with ~."""
    path = str(path or "")
    for folder in (Path(cwd), Path(cwd).resolve()):
        if path.startswith(f"{folder}/"):
            return path[len(str(folder)) + 1:]
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def unwrap(command: str) -> str:
    """The command itself, without the shell that a CLI puts around it."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    return parts[2] if len(parts) == 3 and re.fullmatch(r"(/\w+)*/?(ba|z|da)?sh", parts[0]) and re.fullmatch(r"-l?c", parts[1]) else command


def compare(before: str, after: str) -> str:
    lines = difflib.unified_diff(before.splitlines(), after.splitlines(), "before", "after", n=3, lineterm="")
    return "\n".join(list(lines)[2:])


def counts(diff: str) -> dict:
    rows = diff.splitlines()
    return {"added": sum(r.startswith("+") and not r.startswith("+++") for r in rows),
            "removed": sum(r.startswith("-") and not r.startswith("---") for r in rows)}


def as_new(text: str) -> str:
    return "\n".join("+" + line for line in text.splitlines())


def edited(cwd: str, given: dict) -> str:
    """The change that an edit tool is about to make, compared with the file as it is now."""
    path = Path(cwd) / str(given.get("file_path") or given.get("notebook_path") or given.get("path") or "")
    new = given.get("content", given.get("new_source"))
    try:
        now = path.read_text(errors="replace") if path.stat().st_size <= DIFF_FILE else None
    except (OSError, ValueError):
        now = "" if new is not None else None
    if new is not None:
        return as_new(new) if not now or "new_source" in given or len(new) > DIFF_FILE else compare(now, new)
    then, now_text = str(given.get("old_string") or ""), now
    if now_text is not None and then and then in now_text:
        times = -1 if given.get("replace_all") else 1
        return compare(now_text, now_text.replace(then, str(given.get("new_string") or ""), times))
    return compare(then, str(given.get("new_string") or ""))


def patched(result) -> str:
    """The change that was made, as Claude Code reports it."""
    hunks = result.get("structuredPatch") if isinstance(result, dict) else None
    return "\n".join(f"@@ -{h.get('oldStart')},{h.get('oldLines')} +{h.get('newStart')},{h.get('newLines')} @@\n" + "\n".join(h.get("lines") or [])
                     for h in hunks or [] if isinstance(h, dict))


def describe(cwd: str, name: str, given: dict) -> tuple[str, str, dict]:
    """(kind, title, details) of a call to a tool with an ordinary name."""
    server = re.match(r"mcp__(.+?)__(.+)", name)
    kind = "tool" if server else kind_of(name)   # find_issue of a tool server does not search files
    path = given.get("file_path") or given.get("notebook_path") or given.get("path") or given.get("Path") or given.get("filePath")
    if kind == "command" and given.get("command"):
        command = str(given["command"])
        return kind, str(given.get("description") or command), {"command": command}
    if kind == "edit" and path:
        diff = edited(cwd, given) if {"old_string", "content", "new_source"} & set(given) else ""
        return kind, short(cwd, path), {"path": short(cwd, path), **({"diff": diff, **counts(diff)} if diff else {})}
    if kind in ("read", "image") and path:
        lines = given.get("offset") and f" from line {given['offset']}"
        return "image" if re.search(r"\.(png|jpe?g|gif|webp|bmp|heic|tiff?)$", str(path), re.I) else "read", short(cwd, path) + (lines or ""), {"path": short(cwd, path)}
    if kind == "search":
        what = str(given.get("pattern") or given.get("query") or given.get("Query") or path or name)
        inside = f" in {short(cwd, path)}" if path and what != path else ""
        return kind, what + inside, {"query": what, **({"path": short(cwd, path)} if path else {})}
    if kind == "web":
        what = str(given.get("url") or given.get("Url") or given.get("query") or name)
        return kind, what, {"url": what} if re.match(r"https?:", what) else {"query": what}
    if kind == "plan":
        items = [{"text": str(t.get("content") or t.get("text") or t.get("subject")), "state": state(t.get("status"))}
                 for t in given.get("todos") or given.get("items") or [] if isinstance(t, dict)]
        return kind, "Plan", {"items": items}
    if kind == "agent":
        return kind, str(given.get("description") or name), {"task": str(given.get("prompt") or "")}
    title = f"{server[1]}: {server[2]}" if server else name
    return "tool", title.replace("_", " "), {"input": json.dumps(given, ensure_ascii=False, indent=1)} if given else {}


def state(word) -> str:
    """The state of one line of a plan."""
    word = str(word or "").lower()
    return "done" if word in ("completed", "done") else "running" if word in ("in_progress", "inprogress", "active") else "open"


def so_far(text: str, key: str) -> str:
    """The value of a text field in JSON that is still being written."""
    found = re.search(rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)*)', text, re.S)
    for cut in range(7) if found else ():
        try:
            return json.loads(f'"{found[1][:len(found[1]) - cut]}"', strict=False)
        except ValueError:  # it ends inside an escape such as \u00e
            pass
    return ""
