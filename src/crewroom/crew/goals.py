"""A goal: a routine with an end. A member says how far it is, code counts and stops, and the person has the last word."""
from __future__ import annotations

import json
import logging

from ..system import config
from ..system.redact import redact

log = logging.getLogger("crewroom")

MARKS = ("going", "reached", "blocked")
WAITS = ("reached", "blocked", "circles", "most")       # paused until the person decides
DECIDE = {"yes": ("reached",), "no": ("reached",), "answer": ("blocked",), "keep": ("circles",), "more": ("most",), "stop": WAITS}
CIRCLES = 3
MOST = 10
MORE = 10
SAID = 3000


def _refuse(code: str, message: str, status: int = 400, **more):
    from ..engine.core import Refused
    return Refused(code, message, status, **more)


def check(value, old: dict | None) -> dict:
    """The end of a routine as it is saved. The counts of an earlier version are kept."""
    value = value if isinstance(value, dict) else {}
    done_when = redact(str(value.get("done_when") or "")).strip()
    if not 10 <= len(done_when) <= 600:
        raise _refuse("invalid", "Say when it is done, in 10 to 600 characters.")
    most = value.get("most", MOST)
    if isinstance(most, bool) or not isinstance(most, int) or not 1 <= most <= 100:
        raise _refuse("invalid", "The number of runs must be from 1 to 100.")
    return {"runs": 0, "still": 0, "last": "going", "said": "", "next": "", "word": "", **(old or {}), "done_when": done_when, "most": most}


def prompt(text: str, until: dict) -> str:
    """What the member is asked at each run. All of it is the person's own words."""
    said = f"\n\n## What the person said\n{until['word']}" if until["word"] else ""
    return (f"Go on with the goal. This is run {until['runs'] + 1} of at most {until['most']}.\n\n## Goal\n{text}\n\n"
            f"## Done when\n{until['done_when']}{said}\n\n"
            "Your earlier results are in this conversation. Look at what is done first, then do the next piece. End with `submit_result` "
            "and set `goal` to `going`, `reached` (every part of 'Done when' is met; give the proof for each) or `blocked` (you need something "
            "from the person; say exactly what). Do not replace the goal by an easier one.")


def ran(core, row: dict, run_id: int) -> str | None:
    """A run of a goal ended well: count it and see whether to stop. The caller holds the transaction.
    The reason it stops for, or None."""
    until = json.loads(row["until"])
    run = core._run(run_id)
    mark, said, summary = "going", "", ""
    for turn in core.db.all("SELECT submitted FROM turns WHERE run=? AND submitted IS NOT NULL ORDER BY id DESC", run_id):
        found = json.loads(turn["submitted"])
        said, summary = said or found.get("answer") or "", summary or found.get("summary") or ""
        if found.get("goal"):
            mark, said, summary = found["goal"], found.get("answer") or "", found.get("summary") or ""
            break
    until.update(runs=until["runs"] + 1, last=mark, said=said[:SAID], next=(summary or said.strip().split("\n")[0])[:160])
    same = (run["policy"].get("write") and run["tree_before"] == run["tree_after"]
            and not core.db.value("SELECT 1 FROM tasks WHERE room=? AND max(coalesce(ended,0), coalesce(started,0), created)>=?",
                                  run["room"], run["started"]))
    until["still"] = until["still"] + 1 if same else 0
    stop = (mark if mark in ("reached", "blocked") else "circles" if until["still"] >= CIRCLES
            else "most" if until["runs"] >= until["most"] else None)
    core.db.update("routines", row["id"], until=json.dumps(until), **({"paused": stop} if stop else {}))
    return stop


def tell(core, row: dict, run_id: int, stop: str) -> None:
    """Say in its conversation that the goal waits for the person, with the facts that code has."""
    from ..engine.core import Principal, Refused
    until, run = json.loads(row["until"]), core._run(run_id)
    who = row["target"] or "The crew"
    words = {"reached": f"{who} says the goal is reached.", "blocked": f"{who} needs something from you to go on with the goal.",
             "circles": f"The goal is paused: {CIRCLES} runs in a row changed nothing.",
             "most": f"The goal is paused: it ran {until['runs']} times."}[stop]
    room = core.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
    project = room and core._project(room)
    if stop == "reached" and project and config.project(project)["checks"]:
        # A check runs code that a member may have written, so by itself only where the person switched that on.
        automatic = getattr(core.checks, "automatic", None)
        ran_them = False
        if automatic and automatic(project):
            try:
                core.checks.run(Principal("web"), run["room"])
                ran_them = True
            except Refused as error:
                log.info("the checks of a goal did not start: %s", error.message)
        words += " The checks of the project are running." if ran_them else " The checks of the project were not run."
    with core.db.tx():
        text = f"{words} Decide on the Crewroom page, under Settings, Routines."
        core._message(run["room"], run_id, "crewroom", "notice", text, ["human"])
        core._deliver(run["room"], run_id, "result", text)


def decide(routines, p, ident: int, what: str, text=None) -> dict:
    """What the person says about a goal that waits. Only on the page of this computer."""
    routines.core._allow(p, "web")
    if what not in DECIDE:
        raise _refuse("invalid", "Choose what happens with this goal.", allowed=list(DECIDE))
    word = redact(str(text or "")).strip()[:4000]
    if what in ("no", "answer") and not word:
        raise _refuse("invalid", "Write what is missing." if what == "no" else "Write your answer.")
    db = routines.db
    with db.tx():
        row = routines._get(ident)
        if not row["until"] or row["paused"] not in DECIDE[what]:
            raise _refuse("conflict", "This goal does not wait for that any more. Reload the page.", 409)
        until = json.loads(row["until"])
        if what in ("yes", "stop"):
            until["last"] = "reached" if what == "yes" else "stopped"
            db.update("routines", ident, paused="done", next=None, retry=None, until=json.dumps(until))
            return {"id": ident}
        until.update(still=0, word=word, most=until["most"] + MORE if what == "more" else until["most"])
        schedule = json.loads(row["schedule"])
        stop = "most" if until["runs"] >= until["most"] else None
        db.update("routines", ident, paused=stop, failures=0, retry=None, note=None, until=json.dumps(until),
                  next=routines.following(schedule))
    if word and not stop:       # what the person said goes on at once; else with the next run
        try:
            routines.run_now(p, ident)
        except Exception as error:
            if getattr(error, "code", None) not in ("busy", "not_started"):
                raise
    return {"id": ident}
