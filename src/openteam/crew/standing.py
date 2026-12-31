"""Commands that the person allowed every time for one routine: exactly this text in this folder, kept with the routine.

Only a command that stays in the project can be allowed like that. One that sends something out, names a file with keys, or names
a file outside the folder, a hidden one or one that steers agents or runs by itself later is asked for each time, and so is
everything that this module does not know. The yes is given on this computer only."""
from __future__ import annotations

import hashlib
import json
import re
import time

from ..engine.acts import names_secret, sends_out
from ..system.callers import Refused
from ..system.routes import route

MOST = 50
KNOWN = {"command", "why", "step", "folder"}        # what else a question tells about an action makes it another one
CUT = re.compile(r"[\s;|&()<>=\"'`,:{}\[\]\\]+")


def key(detail: dict) -> str:
    return hashlib.sha256(json.dumps([detail["command"], detail.get("folder") or ""]).encode()).hexdigest()


def _stays(cwd: str, detail: dict) -> bool:
    """Does nothing in the text of the command point out of the folder, or to a file that always needs its own yes?"""
    from ..engine.approvals import guarded
    command = detail["command"]
    if sends_out(command) or names_secret(command) or re.search(r"\$[\w{]|~|\.\.", command):        # where a variable points to cannot be read here
        return False
    folder, words = detail.get("folder") or ".", set()
    for word in CUT.split(command):
        words |= {word, word.lstrip("-"), re.sub(r"^-\w", "", word), word[word.index("/"):] if word.startswith("-") and "/" in word else ""}       # -f.env, -I/etc
    return not guarded(cwd, folder) and not any(guarded(cwd, word if word.startswith("/") else f"{folder}/{word}") for word in words - {"", "/dev/null"})


def routine_of(core, turn: dict, kind: str, detail: dict) -> dict | None:
    """The routine for which this action can be allowed every time, or None."""
    if kind != "command" or not detail.get("command") or {k for k, v in detail.items() if v} - KNOWN:
        return None
    run = above = core._run(turn["run"])
    while above["parent_run"]:                    # a task of the shared work belongs to the routine that began it
        above = core._run(above["parent_run"])
    routine = above["policy"].get("routine")
    if not routine or run["policy"]["door"] != "web" or not run["policy"].get("ask"):      # somebody in a chat app took part
        return None
    cwd = core.db.value("SELECT cwd FROM main.rooms WHERE id=?", turn["room"])
    return core.db.one("SELECT * FROM routines WHERE id=?", routine) if _stays(cwd, detail) else None


def of(routine: dict) -> list[dict]:
    return json.loads(routine["allowed"] or "[]")


def allowed(routine: dict, detail: dict) -> bool:
    return any(one["key"] == key(detail) for one in of(routine))


def keep(core, ident: int, detail: dict) -> None:
    """The caller holds the transaction and has asked `routine_of` when the action began to wait."""
    routine = core.routines._get(ident)
    found = [one for one in of(routine) if one["key"] != key(detail)]
    if len(found) >= MOST:
        raise Refused("limit", f"This routine has {MOST} commands already that it may run without asking. Remove one first.", 409)
    core.db.update("routines", ident, allowed=json.dumps([*found, {"key": key(detail), "command": detail["command"], "folder": detail.get("folder"), "at": time.time()}]))


@route("POST", r"/api/routines/(\d+)/allowed", "web", here=True)
def _remove(call, ident):
    """It asks again from the next time on."""
    core = call.core
    with core.db.tx():
        found = of(core.routines._get(int(ident)))
        core.db.update("routines", int(ident), allowed=json.dumps([one for one in found if one["key"] != call.args.get("remove")]))
    return {"removed": True}
