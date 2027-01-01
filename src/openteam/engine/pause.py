"""Two ways in which work waits: everything while the person has paused it, and what OpenTeam starts by itself while a plan is nearly
used up, so that a fifth stays for the person.

A pause ends nothing. The turns at work are stopped and queued again, in the same session; nothing begins until the person lets it
go on; and the time of the pause counts against no run.
"""
from __future__ import annotations

import json
import time

from ..crew.routines import shown_time
from ..system.callers import Refused
from ..system.config import CHATS
from ..system.routes import route

KEPT_ABOVE = 80         # per cent of a window of a plan
ASK_AGAIN_S = 15 * 60   # until then work that waits for this is looked at again: the numbers may have changed
NOTE = ("You were interrupted: the person paused all work. Some of yours may be done already. Look at what is there first, and go on "
        "from it. Do not repeat anything that has an effect outside this folder (a push, a message, a deployment) without checking "
        "whether it happened.")


def since(core) -> float | None:
    """Since when everything is paused."""
    return core._setting("paused")


def pause(core) -> None:
    with core.db.tx():
        if since(core):
            return
        core._set("paused", time.time())
        core._event("room", "", None, {"room": "", "state": "paused"})
    with core.db.changed:                       # no turn is claimed from here on, so these are all
        from ..crew import desk  # it imports the engine
        for signal in [*core.signals.values(), *desk.of(core).busy.values()]:
            signal.set()


def go_on(core) -> None:
    with core.db.tx():
        began, now = since(core), time.time()
        if not began:
            return
        core._set("paused", None)
        core.slept(now - began)                 # like a computer that slept: no run has lost time
        # What fell due meanwhile was not missed: it is done now, once.
        core.db.run("UPDATE checks SET retry=? WHERE state='open' AND at<=?", now, now)
        core.db.run("UPDATE routines SET retry=? WHERE paused IS NULL AND coalesce(retry, next)<=?", now, now)
        core._event("room", "", None, {"room": "", "state": "paused"})


def stopped(core, turn_id: int, now_tree: dict | None) -> None:
    """The process of a turn has ended because of the pause. The turn waits in the queue. One with a command under way that sends
    something out asks the person first, as after any other interruption."""
    with core.db.tx():
        turn = core.db.one("SELECT * FROM main.turns WHERE id=?", turn_id)
        if turn["state"] != "running":
            return
        core.db.run("DELETE FROM tokens WHERE turn=?", turn_id)
        core.db.update("turns", turn_id, pid=None)
        if turn["submitted"]:
            core.turns._commit(turn, json.loads(turn["submitted"]))
        elif turn["tree"] and (unsure := core.lasting._unsure(turn)):
            room = core.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
            core.lasting._ask(turn, room, "paused", f"You paused all work while {turn['seat']} was changing files.", unsure, now_tree)
        else:
            core.lasting._again(turn, turn["attempt"], NOTE)
        core.advance(turn["run"], now_tree)


# ---- the fifth that is kept ----------------------------------------------------------------------------------

def keeps(core) -> bool:
    return core._setting("keep_fifth", True)


def full_until(core, harness: str, account: str | None, model: str | None = None) -> float | None:
    """Until when work that starts by itself waits for this login: its plan is more than 80% used, in a window that this model uses up."""
    accounts = core.accounts
    login = accounts.resolve(harness, account)
    if accounts.kind(harness, login) != "subscription":
        return None
    accounts.want([(harness, login)])           # read anew when the numbers are old
    now, record = time.time(), accounts.record(harness, login)
    tight = [w["resets_at"] or now + ASK_AGAIN_S for w in record.get("windows") or []
             if accounts.draws(harness, w["name"], model) and (w["used"] or 0) > KEPT_ABOVE and (w["resets_at"] or now + 1) > now]
    return max(tight, default=None)


def held(core, seats) -> tuple[float, str] | None:
    """(when it is looked at again, what to say) when work of these seats that nobody asked for just now waits."""
    if not keeps(core):
        return None
    for seat in seats:
        if until := full_until(core, seat["harness"], seat.get("account"), seat.get("model")):
            name = core.accounts.called(seat["harness"], seat.get("account"))
            return min(until, time.time() + ASK_AGAIN_S), (f"Waits until {shown_time(until)}: more than {KEPT_ABOVE}% of the limit of "
                                                           f"{name} is used, and a fifth of your plan is kept for you.")
    return None


# ---- routes --------------------------------------------------------------------------------------------------

def _shown(core) -> dict:
    """What the settings page says about the fifth: who waits now, and for which programs nothing can be kept."""
    waits, untold = [], []
    used = {m["harness"] for m in core.members()}
    for harness, state in core._agents().items():
        adapter = core.accounts.adapter(harness)
        if not state["ok"] or not adapter:
            continue
        if adapter.experimental or adapter.kind != "cli":
            if harness in used:                 # a program the person added: nobody can ask it how much is used
                untold.append(harness)
            continue
        login = core.accounts.resolve(harness, None)
        record = core.accounts.record(harness, login)
        if core.accounts.kind(harness, login) != "subscription":
            continue
        if until := full_until(core, harness, None):
            waits.append({"name": harness, "until": until})
        elif record and not record.get("windows"):
            untold.append(harness)
    return {"since": since(core), "keep": {"on": keeps(core), "waits": waits, "untold": untold}}


@route("GET", "/api/pause", "owner", "web", *CHATS)
def _get(call):
    return _shown(call.core)


@route("POST", "/api/pause", "owner", "web", *CHATS)
def _set(call):
    on = call.args.get("on")
    if not isinstance(on, bool):
        raise Refused("invalid", "Say true or false.")
    (pause if on else go_on)(call.core)
    return {"since": since(call.core)}


@route("POST", "/api/keep-fifth", "owner", "web", here=True)
def _keep(call):
    on = call.args.get("on")
    if not isinstance(on, bool):
        raise Refused("invalid", "Say true or false.")
    with call.core.db.tx():
        call.core._set("keep_fifth", on)
    return _shown(call.core)
