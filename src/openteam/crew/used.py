"""What a piece of work used: the tokens that the programs told, and the time their turns took. No money: a subscription has no price per task.
Where a program says nothing about a turn, that is counted as not told and never guessed."""
from __future__ import annotations

import json
import time

COUNTED = ("input", "cached", "output", "helpers")


def _sum(turns: list[dict]) -> dict:
    out = {**dict.fromkeys(COUNTED, 0), "seconds": 0, "parts": 0, "untold": 0}
    for turn in turns:
        told = json.loads(turn["usage"] or "{}")
        for name in COUNTED:
            out[name] += told.get(name) or 0
        out["seconds"] += (turn["ended"] or time.time()) - turn["started"]
        if turn["ended"]:
            out["parts"] += 1
            out["untold"] += told.get("input") is None and told.get("output") is None
    return {**out, "seconds": round(out["seconds"])}


# `main.`: what was set aside by going back was used all the same.
def of_tasks(db, tasks: list[int]) -> dict[int, dict]:
    found: dict[int, list] = {}
    for row in db.all("SELECT r.task, t.usage, t.started, t.ended FROM main.turns t JOIN main.runs r ON r.id=t.run WHERE t.started IS NOT NULL "
                      f"AND r.task IN ({','.join('?' * len(tasks))})", *tasks):
        found.setdefault(row["task"], []).append(row)
    return {task: _sum(turns) for task, turns in found.items()}


def of_rooms(db, rooms: list[str]) -> dict:
    return _sum(db.all(f"SELECT usage, started, ended FROM main.turns WHERE started IS NOT NULL AND room IN ({','.join('?' * len(rooms))})", *rooms))
