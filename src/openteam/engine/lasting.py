"""Work that goes on by itself: how long it may do so without a word of the person, and what becomes of a turn that was cut off.

A run is *lasting* (`runs.until`) when it works in a separate copy or is shared work, and did not come from a chat app. Then no
turn is ended because it is long, only because nothing new came from it for `turn_minutes`. All of it ends at `until`, which
every word of the person moves on by the hours that they chose for the conversation. Every other run has `minutes`.

A limit of a subscription that is used up is a pause, in every work of a person: the same turn goes on when there is room again, or
the person lets another program go on instead. No other login and nothing that is paid by use is ever taken by itself.
"""
from __future__ import annotations

import json
import re
import time

from ..crew import stall
from ..crew.routines import person_spoke, shown_time
from ..projects import folders as projects
from ..system import config
from ..system.acts import sends_out
from ..system.callers import Refused, shown_name
from ..system.config import CHATS
from ..system.routes import route
from .db import ACTIVE

HOURS = (1, 2, 4, 8, 12, 24)
PAUSES = (60, 300, 900)   # after a failure that passes: how long it waits, each time once for one turn
WAITS = 3                 # how often work goes on by itself after a used-up limit, without a word of the person
AGAIN_S = 30 * 60         # until then, when nobody says when a limit ends
IN_VAIN = 3               # the same error so many times
PASSES = re.compile(r"overloaded|temporarily limiting requests|at capacity|high demand|temporarily unavailable|service unavailable|bad gateway|gateway time.?out|internal server error|\b(?:500|502|503|504|529)\b|"
                    r"connection (?:\w+ )?(?:reset|refused|closed|lost|error|failed|aborted)|connection timed out|network (?:error|is unreachable)|stream disconnected|"
                    r"fetch failed|ECONN\w+|ENOTFOUND|EAI_AGAIN|ETIMEDOUT|could not resolve", re.I)
GOES_ON = 2               # how often one turn that could change files goes on by itself after it was cut off
OPTIONS = ["Go on", "Stop"]
NOTE = ("You were interrupted: OpenTeam stopped while you were at work, and some of the work is done already. Look at what is there first, and go on from it. "
        "Do not repeat anything that has an effect outside this folder (a push, a message, a deployment) without checking whether it happened. "
        "What waited for a yes then was not done; ask for it again if it is still needed.")


def _in_text(name: str) -> str:
    return "the lead" if name == "The lead" else name


def spoken(hours: float) -> str:
    return f"{hours:g} {'hour' if hours == 1 else 'hours'}"


class Lasting:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- how long

    def hours(self, room_id: str) -> float:
        """How long work may go on in this conversation without a word of the person."""
        family = self.core.family(room_id)
        chosen = self.db.value(f"SELECT max(hours) FROM rooms WHERE id IN ({','.join('?' * len(family))})", *family)
        return chosen or config.load()["limits"]["hours"]

    def begins(self, room_id: str, door: str, parent: dict | None) -> float | None:
        """Until when a new run may last; None for an ordinary one. What works for a lead has no more time than the lead."""
        if parent and parent["until"]:
            if parent["until"] < time.time():
                raise Refused("limit_time", f"{self.over(room_id)} Nothing new was begun.", 429, next="Say what is there and what is still open. The person can let it go on.")
            return parent["until"]
        if door in CHATS or not projects.is_copy(self.db.value("SELECT cwd FROM rooms WHERE id=?", room_id)):
            return None
        return time.time() + self.hours(room_id) * 3600

    def shares(self, run: dict) -> None:
        """The run of a lead became shared work."""
        if not run["until"] and run["policy"]["door"] not in CHATS:
            until = time.time() + self.hours(run["room"]) * 3600
            self.db.update("runs", run["id"], until=until, deadline=max(run["deadline"], until))

    def over(self, room_id: str) -> str:
        hours = self.hours(room_id)
        return f"The {spoken(hours)} that work may go on here without you {'is' if hours == 1 else 'are'} used up."

    @staticmethod
    def deadline(run: dict) -> float:
        """After a step of a run: until when it may go on now. Behind `until` there is time for a last turn, but nothing new begins."""
        soon = time.time() + config.load()["limits"]["minutes"] * 60
        return soon if run["flow"] or not run["until"] else max(soon, run["until"])

    def heard(self, run: dict) -> None:
        """A word of the person: from now on the lasting work of this conversation has its hours again. The caller holds the transaction."""
        self._move(run["room"], lambda one, until: max(one["until"], until), max)
        self.db.run("UPDATE turns SET not_before=NULL, waits=0 WHERE run=? AND state='queued'", run["id"])       # whoever waits for a better time tries it now
        run["until"] = self.db.value("SELECT until FROM main.runs WHERE id=?", run["id"])

    def _move(self, room_id: str, choose, bound) -> None:
        family, until = self.core.family(room_id), time.time() + self.hours(room_id) * 3600
        for one in self.db.all(f"SELECT * FROM runs WHERE until IS NOT NULL AND state IN {ACTIVE} AND room IN ({','.join('?' * len(family))})", *family):
            new = choose(one, until)
            # A saved team has a limit of its own, which may be shorter: its deadline only comes down.
            self.db.update("runs", one["id"], until=new, deadline=min(one["deadline"], new) if one["flow"] else bound(one["deadline"], new))

    def set_hours(self, p, room_id: str, hours) -> dict:
        self.core._allow(p, "owner", "web")
        if hours not in HOURS:
            raise Refused("invalid", "Choose one of these numbers of hours.", allowed=HOURS)
        with self.db.tx():
            for one in self.core.family(room_id):
                self.core._room(p, one)
                self.db.update("rooms", one, hours=hours)
            self._move(room_id, lambda one, until: until, lambda old, new: new)
        return {"hours": hours}

    # ---- a turn that was cut off, or failed for a reason that passes

    def cut_off(self, turn: dict, now_tree: dict | None) -> None:
        """In a separate copy it goes on by itself, at most GOES_ON times. Anywhere else, and when something may or may not have
        gone out of this computer, the person decides. The caller holds the transaction."""
        core, name, unsure = self.core, shown_name(turn["seat"]), self._unsure(turn)
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        if projects.is_copy(room["cwd"]) and turn["attempt"] <= GOES_ON and not unsure:
            self._again(turn, turn["attempt"] + 1, NOTE)
            core._message(turn["room"], turn["run"], "openteam", "notice", f"{name} was interrupted, because OpenTeam stopped. The work goes on from what is there.", ["human"])
            return
        self._ask(turn, room, "OpenTeam stopped during this turn, which could change files", f"OpenTeam stopped while {_in_text(name)} was changing files." +
                  (" That was the third time, so it does not go on by itself." if turn["attempt"] > GOES_ON else ""), unsure, now_tree)

    def pause(self, turn: dict, error: str, now_tree: dict | None) -> bool:
        """A turn of lasting work failed for a reason that passes: it goes on after a while. False when it is no such failure, or was that too often."""
        run, name = self.core._run(turn["run"]), shown_name(turn["seat"])
        if not run["until"] or turn["waits"] >= len(PAUSES) or not PASSES.search(error):
            return False
        room, unsure = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"]), self._unsure(turn) if turn["tree"] else []
        if turn["tree"] and (unsure or not projects.is_copy(room["cwd"])):
            self._ask(turn, room, error, f"{name} was changing files when this happened: {error.rstrip('.')}.", unsure, now_tree)
            return True
        at = time.time() + PAUSES[turn["waits"]]
        self._again(turn, turn["attempt"], NOTE.replace("OpenTeam stopped while you were at work", "the service of your model could not be reached"), not_before=at, waits=turn["waits"] + 1)
        self.core._message(turn["room"], turn["run"], "openteam", "notice", f"{name} could not go on: {error.rstrip('.')}. The work goes on by itself at {shown_time(at)}.", ["human"])
        return True

    # ---- a limit that is used up

    def again_at(self, seat: dict) -> tuple[float | None, float]:
        """When the limit of this member has room again, if anybody said so, and when its work is tried again."""
        known = self.core.accounts.full_until(seat["harness"], seat.get("account"))
        return known, known or time.time() + AGAIN_S

    def say_full(self, run: dict, seat: dict, known: float | None, at: float, turn: int | None = None) -> None:
        name = self.core.accounts.called(seat["harness"], seat.get("account"))
        text = f"Paused: the limit of {name} is used up until {shown_time(at)}. The work goes on by itself then." if known else \
            f"Paused: the limit of {name} is used up, and it does not say until when. The work is tried again at {shown_time(at)}."
        self.core._message(run["room"], run["id"], "openteam", "notice", text, turn=turn)
        self.core._deliver(run["room"], run["id"], "notice", text)

    def has_room(self, harness: str, login: str | None) -> None:
        """A limit ended before its time, or the person bought more: what waits for it goes on now. The caller holds the transaction."""
        for turn in self.db.all("SELECT * FROM main.turns WHERE state='queued' AND not_before>?", time.time()):
            seat = self._login(turn)
            if self.waits_for_limit(turn) and seat[0] == harness and self.core.accounts.resolve(*seat) == login:
                self.db.run("UPDATE main.turns SET not_before=NULL WHERE id=?", turn["id"])

    @staticmethod
    def waits_for_limit(turn: dict) -> bool:
        return turn["state"] == "queued" and (turn["error"] or "").startswith("quota: ") and (turn["not_before"] or 0) > time.time()

    def limit(self, turn: dict, error: str, now_tree: dict | None) -> bool:
        """The limit of a member is used up: the same turn goes on when it has room again. False where that is not wanted: a coding agent
        in a terminal is told at once, a lead hears it of the members it called, a task and a routine have a pause of their own, and somebody else
        can check a change."""
        core, run = self.core, self.core._run(turn["run"])
        room = self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        shared = bool(core.tasks.of(turn["room"]))
        if run["parent_run"] or run["flow"] and run["flow"].get("review") or turn["waits"] >= WAITS or self.db.one("SELECT 1 FROM tasks WHERE child_run=?", run["id"]) \
                or not shared and (run["policy"]["door"] == "owner" or run["policy"].get("routine")):
            return False
        unsure = self._unsure(turn) if turn["tree"] else []
        if unsure:
            self._ask(turn, room, error, f"The limit of {core.accounts.called(*self._login(turn))} was used up while {_in_text(shown_name(turn['seat']))} was changing files.", unsure, now_tree)
            return True
        harness, account = self._login(turn)
        known, at = self.again_at({"harness": harness, "account": account})
        others = [t for t in self.db.all("SELECT * FROM turns WHERE run=? AND id!=?", run["id"], turn["id"]) if self.waits_for_limit(t)]
        wait = max(0.0, at - max([time.time(), *(t["not_before"] for t in others)]))          # a pause does not count, and two at one time are one
        self._again(turn, turn["attempt"], NOTE.replace("OpenTeam stopped while you were at work", "the limit of your subscription was used up"),
                    not_before=at, waits=turn["waits"] + 1, error=f"quota: {error}")
        until, soon = run["until"] and run["until"] + wait, at + config.load()["limits"]["minutes"] * 60
        self.db.update("runs", run["id"], until=until, deadline=run["deadline"] + wait if run["flow"] else max(run["deadline"] + wait, until or 0, soon))
        if not any(self._login(t) == (harness, account) for t in others):
            self.say_full(run, {"harness": harness, "account": account}, known, at, turn["id"])
        return True

    def _login(self, turn: dict) -> tuple[str, str | None]:
        seat = self.db.one("SELECT harness, account FROM seats WHERE room=? AND name=?", turn["room"], turn["seat"])
        return seat["harness"], seat["account"]

    def paused(self, turn: dict, offer: bool = False) -> dict | None:
        """For the page: whose limit a queued turn waits for, until when, and with `offer` who could go on instead."""
        if not self.waits_for_limit(turn):
            return None
        harness, account = self._login(turn)
        out = {"harness": harness, "login": self.core.accounts.resolve(harness, account), "until": turn["not_before"], "known": bool(self.core.accounts.full_until(harness, account))}
        other = self._other(turn) if offer else None
        return {**out, **({"instead": other} if other else {})}

    def _other(self, turn: dict) -> dict | None:
        """Who could take over: a member or program of another maker, signed in with a subscription, with room, and with the same rights here.
        Never another login of the same program: that would be a way around its limit."""
        core, run, room = self.core, self.core._run(turn["run"]), self.db.one("SELECT * FROM main.rooms WHERE id=?", turn["room"])
        if run["flow"]:
            return None                          # in a group each one has its part
        there, accounts = {s["harness"] for s in core._seats(room["id"])}, core.accounts
        seat = next(s for s in core._seats(room["id"]) if s["name"] == turn["seat"])
        writes, plain = seat["write"] and run["policy"]["write"], room["lead"] or seat["name"] == seat["harness"]
        ready = {n: {"name": n, "harness": n} for n, s in core._agents().items() if s["ok"]}
        found = [s for s in (ready if room["lead"] else {**ready, **core.tasks.hands(room)}).values() if s["harness"] in ready and s["harness"] not in there]
        for one in sorted(found, key=lambda s: (s["name"] == s["harness"]) != plain):
            harness, account = one["harness"], one.get("account")
            adapter = accounts.adapter(harness)
            if adapter and not adapter.experimental and adapter.kind == "cli" and accounts.kind(harness, accounts.resolve(harness, account)) == "subscription" \
                    and not accounts.full_until(harness, account) and not (writes and core._held_back(run["policy"]["door"], run["policy"], one)):
                return {"name": one["name"], "harness": harness}
        return None

    def give_up(self, rooms: list[str], why: str) -> None:
        """What only waits for a limit in these rooms does not go on. Work that others still do there goes on. The caller holds the transaction."""
        for room in rooms:
            run = self.core._active(room)
            mine = [t for t in self.db.all("SELECT * FROM turns WHERE run=?", run["id"]) if self.waits_for_limit(t)] if run and not self.core.tasks.of(room) else []
            for turn in mine:
                self.core._turn_state(turn["id"], "cancelled", error=None)
            if mine:
                self.core._message(room, run["id"], "openteam", "notice", why, ["human"])
                self.core.advance(run["id"])

    def instead(self, p, room_id: str, run=None, seat=None) -> dict:
        """The person lets another program go on now. It gets the conversation and finds the files as they are; what the first one
        read and thought it does not know, and the person is told so."""
        core = self.core
        core._allow(p, "owner", "web")
        room = core._room(p, room_id)
        turn = next((t for t in self.db.all("SELECT * FROM turns WHERE room=? AND run=? AND seat=?", room_id, run, seat) if self.waits_for_limit(t)), None)
        other = turn and self._other(turn)
        if not other:
            raise Refused("not_active", "This does not wait any more, or nobody else is ready." if not turn else "Nobody else is ready now.", 409)
        was, label = (core.accounts.adapter(h).label for h in (self._login(turn)[0], other["harness"]))
        label = label if other["name"] == other["harness"] else other["name"]
        if room["lead"]:                         # the team keeps its lead, and the lead works with another program from now on
            with self.db.tx():
                turn = self.db.one("SELECT * FROM turns WHERE id=?", turn["id"])
                if not self.waits_for_limit(turn):
                    raise Refused("not_active", "This does not wait any more.", 409)
                self.db.run("UPDATE seats SET harness=?, model=NULL, effort=NULL, account=NULL, sub=NULL, session_id=NULL, session_key=NULL, cli_version=NULL, copy_of=NULL "
                            "WHERE room=? AND name=?", other["name"], room_id, seat)
                self.heard(core._run(run))
                self._again(turn, turn["attempt"], f"{NOTE.replace('OpenTeam stopped while you were at work', f'the limit of {was} was used up, and you take over')}", waits=0)
                core._message(room_id, run, "openteam", "notice", f"{label} goes on instead of {was}, from here on in this conversation.", ["human"])
            return {"room": room_id, "run": run}
        ref = core.conversations.ref(room)
        lead, teams = core._thread("web", ref)
        around = [r for r in (lead, *teams) if r]
        text = f"Go on with this instead of {was}. Its limit is used up. Look first at what is there already: some of it may be done."
        if any(other["name"] in [s["name"] for s in core._seats(r["id"])] for r in teams):      # it was here before, and knows only its own part
            text += core.conversations.earlier(around)
        done = core.conversations.said(p, origin_ref=ref, text=text, to=[other["name"]])
        with self.db.tx():
            self.give_up([room_id], f"{label} goes on instead of {was}.")
        return done

    def _ask(self, turn: dict, room: dict, error: str, text: str, unsure: list[str], now_tree: dict | None) -> None:
        self.core._turn_state(turn["id"], "lost", error=error)
        doubt = f" It is not known whether this still happened: {'; '.join(f'`{u}`' for u in unsure)}. Look before you choose." if unsure else ""
        self.core._ask(self.core._run(turn["run"]), "openteam", f"{text} {self._changes(room['cwd'], turn, now_tree)}{doubt} Shall {_in_text(shown_name(turn['seat']))} go on from there?",
                       turn=turn["id"], options=OPTIONS)

    def in_vain(self, room_id: str) -> str | None:
        """Why it makes no sense that a member goes on by itself once more: what its last turns came to since the person spoke."""
        turns = self.db.all("SELECT id, error FROM turns WHERE room=? AND ended>? AND state NOT IN ('interrupted','cancelled') ORDER BY id DESC LIMIT ?",
                            room_id, person_spoke(self.core, self.core.family(room_id)), IN_VAIN)
        if len(turns) < IN_VAIN:
            return None
        if turns[0]["error"] and len({t["error"] for t in turns}) == 1:
            return f"the same error came {IN_VAIN} times: {turns[0]['error'].rstrip('.')}"
        marks = ",".join("?" * (IN_VAIN - 1))                 # the first one was no going on
        did = self.db.value("SELECT 1 FROM steps WHERE turn IN (" + marks + ") AND state='done' AND kind NOT IN ('plan','think','say') AND title NOT LIKE 'room: %'",
                            *(t["id"] for t in turns[:IN_VAIN - 1]))
        return None if did else "it went on twice and did nothing"

    def _changes(self, cwd: str, turn: dict, now: dict | None) -> str:
        before = json.loads(turn["tree"] or "{}")
        changed = projects.tree_changes(cwd, before, now) if before and now else self.core.states.did(cwd, turn=turn["id"])
        if changed is None:
            return "What changed cannot be shown, because no state of the files from then is kept."
        return f"Changed so far: {projects._names(changed)}." if changed else "No file has changed."

    def _unsure(self, turn: dict) -> list[str]:
        """What was under way and reaches out of this computer, so that nobody can say whether it happened. What still waited for a yes did not."""
        waited = {json.loads(a["detail"]).get("step") for a in self.db.all("SELECT detail FROM approvals WHERE turn=? AND state='pending'", turn["id"])}
        out = []
        for step in self.db.all("SELECT * FROM steps WHERE turn=? AND state='running' ORDER BY id", turn["id"]):
            command = json.loads(step["detail"]).get("command")
            if step["key"] not in waited and (sends_out(command) if command else step["kind"] == "tool" and not step["title"].startswith("room: ")):
                out.append((command or step["title"]).strip()[:200].replace("`", "'"))
        return out

    def _again(self, turn: dict, attempt: int, note: str, **values) -> None:
        """The same turn once more, in the same session: whatever it handed out already is then known, and not handed out twice."""
        sent = [c for s in self.db.all("SELECT detail FROM steps WHERE turn=? AND kind='command' AND state='done' ORDER BY id", turn["id"])
                if (c := json.loads(s["detail"]).get("command")) and sends_out(c)]
        if sent:
            note += "\n\nThese commands of yours had ended before that, so do not run them again:\n" + "\n".join(f"- `{c[:300]}`" for c in sent[-20:])
        self.core.steps.set_apart(turn["id"])
        self.core._turn_state(turn["id"], "queued", attempt=attempt, note=note, tree=None, ended=None, submitted=None, **{"error": None, "not_before": None, **values})

    def asked(self, question: dict) -> dict | None:
        """The turn that a question is about, if it is one of these."""
        turn = self.db.one("SELECT * FROM turns WHERE id=?", question["turn"]) if question["sender"] == "openteam" and question["turn"] else None
        return turn if turn and turn["state"] == "lost" else None

    def answered(self, turn: dict, text: str, seq: int) -> None:
        """"Stop" leaves everything as it is. Any other word lets the member go on, and it is told what was said."""
        said = text.strip().rstrip(".!").strip().lower()
        why = stall.NOTES.get((turn["error"] or "").partition(": ")[0])         # OpenTeam stopped it: it went round in circles, and the like
        if said == "stop" and why:                     # the person ends what went wrong: that is a stop, not a loss
            return self.core.turns.fail({**turn, "tree": None}, "cancelled", "You chose to stop it. Its files are as they were left.", {})
        if said == "stop":
            return self.core.turns.fail({**turn, "tree": None}, "lost", "OpenTeam stopped during this work, and you chose not to go on. Its files are as they were left.", {})
        told = {} if said == "go on" else {"seqs": json.dumps([*json.loads(turn["seqs"]), seq])}
        note = NOTE.replace("OpenTeam stopped while you were at work", why) if why else NOTE
        return self._again(turn, 1, note + "\n\nThe person has looked at it and lets you go on.", waits=0, **told)


@route("POST", r"/api/rooms/([^/]+)/instead", "owner", "web")
def _instead(call, room):
    return call.core.lasting.instead(call.p, room, call.args.get("run"), call.args.get("seat"))


@route("POST", r"/api/conversations/([^/]+)/hours", "owner", "web")
def _hours(call, room):
    return call.core.lasting.set_hours(call.p, room, call.args.get("hours"))
