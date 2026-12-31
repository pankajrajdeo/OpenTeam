"""How far a task is, in one line that its member writes. It wakes nobody. The person sees it at the task, and the member gets it back
when it goes on after a break: it is the one thing that a lost session leaves behind."""
from __future__ import annotations

import time

from ..system.callers import check_text
from ..system.redact import redact
from .routines import shown_time

MOST = 160


def _task(core, room: str) -> dict | None:
    task = core.tasks._of_child(room)
    return task if task and task["state"] == "doing" else None


def offered(core, turn: dict) -> bool:
    """Only who works on a task of the list, not who answers a question in between."""
    return bool(_task(core, turn["room"])) and not core._run(turn["run"])["policy"].get("answers")


def note(core, p, text=None) -> dict:
    """The tool `progress`."""
    core._allow(p, "seat", "lead")
    turn, said = core._turn(p), redact(" ".join(check_text(text, "text").split()))
    said = said if len(said) <= MOST else said[:MOST - 1].rstrip() + "…"
    with core.db.tx():
        task = _task(core, turn["room"]) if offered(core, turn) else None
        if not task:
            return {"noted": False, "next": "This is no task of the list. Go on with your work."}
        if task["progress"] != said:
            core.db.update("tasks", task["id"], progress=said, progress_at=time.time())
            core.tasks._changed(task["room"])
    return {"noted": True, "next": "Go on with your work."}


def told(core, turn: dict, fresh: bool) -> str:
    """For the member, when it was interrupted, waited for a limit, or begins without its memory."""
    task = _task(core, turn["room"])
    if not task or not task["progress"] or not (turn["note"] or fresh or task["waits"]):
        return ""
    return f"How far you were with task {task['number']}, in your own words at {shown_time(task['progress_at'])}: {task['progress']}"
