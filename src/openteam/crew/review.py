"""A change is checked before it counts as done: by a member whose program is of another maker than the one that wrote it, else by a fresh
session of the same. The person decides what becomes of it.

A check is a run of its own with one turn in the phase `check` (groups.py), so its points are findings like any other. It cannot change a
file, whatever the member may do elsewhere, because the policy of the run says so. It is told what was asked for, what changed and what was
really run; never what the author says about it. At most two in a row: the change, and its repair. `auto` in the table is 0 when the
person pressed, 1 for the result of shared work, 2 for the check inside a group, which only counts.
"""
from __future__ import annotations

import json
import logging
import time

from ..engine import outcome, prompts
from ..engine.db import ACTIVE
from ..projects import folders as projects
from ..projects import records, states
from ..system.callers import OWNER, Refused, refuse, shown_name
from ..system.config import load
from ..system.routes import route
from . import findings, groups
from .routines import shown_time

ROUNDS = 2
MINUTES = 20            # for one check
ASKED = 5               # of the person's messages, the latest, and how long each may be
ASKED_CHARS = 3_000
COMMANDS = 30
MARKED = "\n\n## Earlier in this conversation\n"
LEFT = "It was checked twice. What is left is yours to decide."
log = logging.getLogger("openteam")


def _count(n: int, word: str) -> str:
    return f"{n} {word if n == 1 else word + 's'}"


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{names[0]} and {len(names) - 1} more"


class Reviews:
    def __init__(self, core):
        self.core, self.db = core, core.db

    # ---- what there is to check ----------------------------------------------------------------------------------

    def _look(self, room_id: str) -> dict | None:
        """The changes of a conversation in its folder, and how far they were checked. None: there is nothing, or no state of it is kept."""
        db, family = self.db, self.core.family(room_id)
        marks = ",".join("?" * len(family))
        rooms = db.all(f"SELECT * FROM rooms WHERE id IN ({marks}) AND project IS NOT NULL ORDER BY lead DESC, created", *family)
        if not rooms:
            return None
        home, done = rooms[0], db.all(f"SELECT * FROM reviews WHERE home IN ({marks}) AND (run IS NULL OR run IN (SELECT id FROM runs)) ORDER BY id", *family)
        top = states.top_of(home["cwd"])
        rows = db.all(f"SELECT e.*, t.child_room child FROM edits e LEFT JOIN tasks t ON t.id=e.task WHERE e.folder=? AND e.room IN ({marks}) AND e.before IS NOT NULL "
                      "AND e.after IS NOT NULL ORDER BY e.id", top, *family)
        rows = [r for r in rows if states.reached(r)]
        if not rows:
            return None
        own = {r["room"] for r in done if r["auto"] < 2}
        checked = next((r for r in reversed(done) if r["state"] == "done"), None)
        return {"home": home, "family": family, "top": top, "rows": rows, "own": own, "done": done, "last": done[-1] if done else None, "checked": checked,
                "fresh": [r for r in rows if r["id"] > (checked["edit"] if checked else 0)], "work": [f for f in family if f not in own]}

    def _asks(self, look: dict) -> list[dict]:
        """What the person asked for here, without what they only passed on from a check."""
        passed = {seq for r in self.db.all(f"SELECT DISTINCT asked FROM findings WHERE asked IS NOT NULL AND room IN ({','.join('?' * len(look['family']))})", *look["family"]) for seq in json.loads(r["asked"])}
        return [m for m in self.core._messages(f"kind='ask' AND sender IN ('human','coordinator') AND room IN ({','.join('?' * len(look['work']))})", *look["work"]) if m["seq"] not in passed]

    def _round(self, look: dict) -> int:
        """Which check in a row the next one is. A new request of the person begins a new row."""
        since = max((m["at"] for m in self._asks(look)), default=0)
        return sum(r["auto"] < 2 and r["state"] == "done" and r["at"] > since for r in look["done"]) + 1

    def _writer(self, row: dict) -> tuple[str, str] | None:
        """Who made a change: the name and the program. None for the person."""
        if row["task"]:
            seat = json.loads(self.db.value("SELECT seat FROM tasks WHERE id=?", row["task"]) or "null")
            return (row["seat"], seat["harness"]) if seat else None
        harness = self.db.value("SELECT harness FROM seats WHERE room=? AND name=?", row["room"], row["seat"]) if row["turn"] else None
        return (row["seat"], harness) if harness else None

    def _writers(self, rows: list[dict]) -> list[tuple[str, str]]:
        """Those who made these changes, first the one who changed most files."""
        count: dict = {}
        for row in rows:
            if who := self._writer(row):
                count[who] = count.get(who, 0) + len(json.loads(row["files"] or "{}"))
        return sorted(count, key=lambda who: -count[who])

    # ---- who checks ------------------------------------------------------------------------------------------------

    def _able(self, home: dict) -> list[dict]:
        """The seats that can look at a project without changing it, in the order of the team, of programs that answer here. The programs without a name come last."""
        core, ready = self.core, {n for n, s in self.core._agents().items() if s["ok"]}
        seats, own = list(core.tasks.hands(home).values()), json.loads(home.get("crew") or "null") or core.tasks.crew(home["project"])["members"]
        if not own:
            seats += [{"name": n, "harness": n} for n in ready if n not in {x["harness"] for x in seats}]
        return [s for s in seats if s["harness"] in ready and core.adapters.read_only(s["harness"]) and not core.adapters.outside(s["harness"])]

    def _maker(self, harness: str) -> str:
        return self.core.adapters.about(harness).maker or harness

    def makers(self, project: str | None) -> int:
        return len({self._maker(s["harness"]) for s in self._able({"project": project})})

    def on(self, project: str | None) -> bool:
        """Is the result of shared work checked by itself? The person's choice, else when there are agents of two makers."""
        chosen = ((self.core._setting("project_crew", {}) or {}).get(project or "") or {}).get("check")
        return self.makers(project) > 1 if chosen is None else chosen

    def _who(self, look: dict) -> list[dict]:
        """Who could check it, the best first: one with room in its limit, of another maker, and who took no part in it."""
        core, writers = self.core, self._writers(look["fresh"] or look["rows"])
        makers, wrote = [self._maker(h) for _, h in writers], {n.lower() for n, _ in writers}
        before = look["checked"]["seat"] if look["checked"] and look["checked"]["auto"] < 2 else None
        out = []
        for n, seat in enumerate(self._able(look["home"])):
            maker, about = self._maker(seat["harness"]), core.adapters.about(seat["harness"])
            until = core.accounts.full_until(seat["harness"], seat.get("account"), whole=True)
            out.append({"seat": seat, "name": f"{seat['name']}-2" if seat["name"].lower() in wrote else seat["name"], "until": until, "same": maker in makers,
                        "rank": (bool(until), maker == (makers or [None])[0], maker in makers, seat["name"].lower() in wrote, seat["name"] != before, about.experimental, seat["name"] == seat["harness"], n)})
        out.sort(key=lambda one: one["rank"])
        for one in out:
            others = [x for x in out if not x["same"]]
            one["why"] = None if not one["same"] else self._full(others[0]) if others and all(x["until"] for x in others) else None if others else "No agent of another maker is signed in here."
        return out

    def _full(self, one: dict) -> str:
        return f"The limit of {self.core.accounts.called(one['seat']['harness'], one['seat'].get('account'))} is used up until {shown_time(one['until'])}."

    def _told_who(self, one: dict) -> dict:
        seat = one["seat"]
        return {"name": one["name"], "of": seat["name"], "harness": seat["harness"], "on": self.core.adapters.about(seat["harness"]).label, "same": one["same"], "why": one["why"],
                "full": self._full(one) if one["until"] else None, "paid": self.core.accounts.kind(seat["harness"], self.core.accounts.resolve(seat["harness"], seat.get("account"))) != "subscription"}

    # ---- one check ---------------------------------------------------------------------------------------------------

    def start(self, p, room_id: str, who: str | None = None, run: dict | None = None) -> dict:
        """Have the changes of a conversation checked. `run`: the run of the lead whose shared work this is, when nobody pressed."""
        core, look = self.core, self._look(room_id)
        if not look or not look["fresh"]:
            raise refuse("nothing", "Nothing has changed here since the last check." if look else "There is no change to check.", 409)
        home, last = look["home"], look["last"]
        if last and last["state"] == "running":
            raise refuse("busy", f"{shown_name(last['seat'])} is checking it already.", 409)
        if core.writing(home["cwd"]) or not run and any(core._active(r) for r in look["work"]):
            raise refuse("busy", "The team is still at work here.", 409, next="Have it checked when they are done.")
        number = self._round(look)
        if number > ROUNDS:
            raise refuse("twice", LEFT, 409)
        able = self._who(look)
        one = next((x for x in able if who in (None, x["name"])), None)
        if not one:
            raise refuse("nobody", f"{shown_name(who)} cannot check this now." if who else "No agent is signed in that can look at files without changing them.", 409)
        if one["until"] or run and one["same"] and one["why"] and any(not x["same"] for x in able):
            raise refuse("limit", self._full(one) if one["until"] else one["why"], 409)
        now, why = states.state(look["top"])
        if not now:
            raise refuse("not_kept", f"The files could not be read for the check: {why}.", 409)
        base = self._base(look)
        found = self._between(look, base, now)
        if not found["files"]:
            raise refuse("nothing", "Nothing is left of the change: the files are as they were before it.", 409)
        seat, door = one["seat"], run["policy"]["door"] if run else p.scope
        rules = {"door": door, "write": False, "web": False}          # this alone keeps the checker from changing files
        room = next((r for r in self.db.all(f"SELECT * FROM rooms WHERE id IN ({','.join('?' * len(look['own'])) or 'NULL'}) AND cwd=?", *look["own"], home["cwd"])
                     if [(s["name"], s["harness"]) for s in core._seats(r["id"])] == [(one["name"], seat["harness"])] and not core._active(r["id"])), None)
        # Its seat is that of any member here, so that the person can go on with it afterwards. It gets no tool servers and starts no helpers.
        write = json.loads(home["policy"])["write"] and not core._held_back(door, json.loads(home["policy"]), {"name": one["name"], "harness": seat["harness"]})
        roster = core._roster(OWNER, [{**{k: seat.get(k) for k in ("harness", "model", "effort", "role", "account", "skills")}, "name": one["name"], "write": write, "sub": None}], load()["limits"], saved=True)
        origin, thread, talk = core.conversations.place("web", core.conversations.ref(home))
        edit, files = look["rows"][-1]["id"], [f["name"] for f in found["files"]]
        with self.db.tx():
            # Read again: another press may have come first while git was at work.
            if self.db.one(f"SELECT 1 FROM reviews WHERE state='running' AND home IN ({','.join('?' * len(look['family']))})", *look["family"]):
                raise refuse("busy", "It is being checked already.", 409)
            place = room["id"] if room else core._new_room(f"Check by {shown_name(one['name'])}" if home["lead"] else home["name"], home["cwd"], home["project"], origin, None if home["lead"] else thread, rules, roster, parent_room=home["id"] if home["lead"] else None,
                                                           talk=None if home["lead"] else talk, access=home["access"], branch=home["branch"], base=home["base"])
            if not home["lead"] and talk and talk.startswith("room:"):
                self.db.run("UPDATE rooms SET talk=? WHERE id=? AND talk IS NULL", talk, talk.removeprefix("room:"))
            row = self.db.insert("reviews", room=place, home=home["id"], project=home["project"], seat=one["name"], harness=seat["harness"], edit=edit, tree=now, round=number, auto=int(bool(run)),
                                 state="running", at=time.time())
            flow = {"team": one["name"], "version": "", "parts": {one["name"]: "checks"}, "way": "relay", "rounds": None, "ask_me": {"plan": False, "result": False}, "limits": {"minutes": MINUTES},
                    "review": {"id": row, "base": base, "tree": now, "after": look["checked"]["edit"] if look["checked"] else 0, "to": edit, "round": number}}
            begun = core._begin(place, "lead" if run else p.sender, f"Check the {'repair' if number > 1 else 'change'}: {_names(files)}.", [one["name"]], "relay", rules, projects.tree(home["cwd"]),
                                parent_run=run and run["id"], flow=flow)
            self.db.update("reviews", row, run=begun)
        return {"room": place, "run": begun, "by": one["name"]}

    def _base(self, look: dict) -> str:
        """The state that the change is compared with: that of the last check, so that a second one sees only the repair."""
        last = look["checked"]
        if last and last["tree"] and not records.git(look["top"], "cat-file", "-e", last["tree"]).returncode:
            return last["tree"]
        return look["fresh"][0]["before"]

    def _between(self, look: dict, base: str, now: str) -> dict:
        """What this conversation changed between two states, and nobody else's files."""
        names = None if any(r["files"] is None for r in look["fresh"]) else {n for r in look["fresh"] for n in json.loads(r["files"])}
        differ = {n: v for n, v in states._differ(look["top"], base, now).items() if names is None or n in names}
        return projects.between(look["top"], base, now, differ, records.git)

    def told(self, run: dict) -> dict:
        """What the prompt of a check says beside the findings (prompts._does), and the change as text."""
        of, look = run["flow"]["review"], self._look(run["room"])
        if not look:
            return {"says": "What changed cannot be shown any more. Say so, and hand in `findings` \"some\".", "changes": None}
        rows = {**look, "fresh": [r for r in look["rows"] if of["after"] < r["id"] <= of["to"]]}
        who = " and ".join(shown_name(n) for n, _ in self._writers(rows["fresh"])) or "a member of the team"
        asked = "\n\n".join(m["text"].split(MARKED)[0][:ASKED_CHARS] for m in self._asks(look)[-ASKED:])
        until = [f"{t['number']}. {t['title']}: {t['done_when']}" for t in self.core.tasks.of(look["home"]["id"]) if t["state"] == "done" and t["done_when"]]
        commands = self._commands(look)
        ran = "\n".join(self._ran_words(one) for one in self.ran(look)) or "No test or check was run."
        says = (f"{who} changed the files shown above. You took no part in it. " + ("You or a colleague looked at the change before; above stands only what was repaired since. This is the last look: say of each finding whether it is "
                "repaired, and whether the repair broke something else." if of["round"] > 1 else "Find out whether it does what was asked, and whether it is right.") + "\n\n" +
                prompts.frame("What the person asked for", asked or "Not known.") + "\n\n" + (prompts.frame("When it is done", "\n".join(until)) + "\n\n" if until else "") +
                prompts.frame("What was really run, as OpenTeam recorded it", ran + ("\n\nThe last commands and how they ended:\n" + "\n".join(commands) if commands else "")) +
                "\n\nThese are facts. What the author says about the work is left out on purpose, so judge the files.\n"
                "- Open the changed files and what uses them. Where you can run the tests, run them: what you saw counts for more than what you read.\n"
                "- For each finding say what goes wrong, with which input or in which case, how you know, and the smallest repair. No matters of taste, and no praise.\n"
                "- Do not repair anything, and do not write the change anew.\n"
                "- Answer this too, in a sentence of its own: did the work do anything that was not asked for? If so, it is a finding.\n"
                "- Say what you could not check.\n" + prompts.CHECKED)
        return {"says": says, "changes": groups.as_text(self._between(rows, of["base"], of["tree"]))}

    def judged(self, run: dict, seats: list[str], turns: dict, found: list[str]) -> None:
        """The check inside a group has ended: it counts as one too. The caller holds the transaction."""
        room, one = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"]), next((s for s in seats if turns[s]["state"] == "done" and turns[s]["submitted"]), None)
        edit = self.db.value("SELECT max(id) FROM edits WHERE after IS NOT NULL AND turn IN (SELECT id FROM turns WHERE run=?)", run["id"])
        if not (room["project"] and one and edit):
            return
        harness = self.db.value("SELECT harness FROM seats WHERE room=? AND name=?", room["id"], one)
        top = self.db.one("SELECT id FROM rooms WHERE id=? AND project IS NOT NULL", room["parent_room"]) if room["parent_room"] else None
        self.db.insert("reviews", room=room["id"], home=(top or room)["id"], run=run["id"], project=room["project"], seat=one, harness=harness, edit=edit, round=run["flow"]["repairs"] + 1, auto=2,
                       state="done", found=self._points([turns[s] for s in seats]) or int(bool(found)), at=turns[one]["started"] or time.time(), ended=time.time())

    def _points(self, turns: list[dict]) -> int:
        return self.db.value(f"SELECT count(*) FROM findings WHERE state!='dismissed' AND turn IN ({','.join('?' * len(turns))})", *(t["id"] for t in turns))

    def ended(self, run: dict, state: str) -> None:
        """A check is over, however it ended. The caller holds the transaction."""
        row = self.db.one("SELECT * FROM reviews WHERE id=?", run["flow"]["review"]["id"])
        turn = self.db.one("SELECT * FROM turns WHERE run=? ORDER BY id DESC LIMIT 1", run["id"]) or {"submitted": None, "error": None}
        handed, found, why = json.loads(turn["submitted"] or "{}").get("findings"), 0, None
        if state == "done" and handed:
            left = self.db.value("SELECT count(*) FROM findings WHERE state IN ('open','still') AND room=?", row["room"])
            found = self._points([turn]) or int(handed != "none")
            if not left and not found:
                self.db.run("UPDATE tasks SET checked=1 WHERE room=? AND kind='member' AND state='done' AND checked IS NULL", row["home"])
        else:
            state, why = {"cancelled": ("stopped", "it was stopped")}.get(state, ("failed", self._reason(run, state, turn["error"])))
        self.db.update("reviews", row["id"], state=state, found=found, why=why, ended=time.time())

    def _reason(self, run: dict, state: str, error: str | None) -> str:
        """Why there is no result, to stand after "because" or a colon."""
        if state == "done":
            return "it ended without saying what it found"
        if state == "timeout":
            return f"it was not done within {MINUTES} minutes"
        seat = self.core._seats(run["room"])[0]
        if (error or "").startswith("quota:"):
            until = self.core.accounts.full_until(seat["harness"], seat["account"])
            return f"the limit of {self.core.accounts.called(seat['harness'], seat['account'])} is used up{f' until {shown_time(until)}' if until else ''}"
        return (error or "it ended early").rstrip(".")

    # ---- what was really run ---------------------------------------------------------------------------------------

    def _steps(self, rooms) -> list[dict]:
        return self.db.all("SELECT kind, title, state, detail, room, run, started FROM steps WHERE kind IN ('command','edit') AND run IN (SELECT id FROM runs) AND "
                           f"room IN ({','.join('?' * len(rooms)) or 'NULL'}) ORDER BY id", *rooms)

    def ran(self, look: dict) -> list[dict]:
        """The last result of each test and check on this work: {name, state, early}. `early`: files were changed after it."""
        db, home, steps = self.db, look["home"], self._steps(look["work"])
        family = [r["id"] for r in db.all(f"SELECT id FROM runs WHERE room IN ({','.join('?' * len(look['work']))})", *look["work"])]
        out = {c["name"]: c for c in outcome.checked(self.core, home, steps, [s for s in steps if s["kind"] == "edit" and s["state"] == "done"], family, look["rows"])}
        kept = json.loads(home["checked"] or "null")             # after the last join
        for one in (kept or {}).get("checks", []):
            if one["state"] in ("passed", "failed", "timeout"):
                out[one["name"]] = {"name": one["name"], "state": one["state"], "early": not look["rows"][-1]["task"]}
        # The checker works in a sandbox in which nothing can be written: a test that passes there passes, one that fails may fail for that.
        for one in outcome.checked(self.core, home, self._steps(look["own"]), [], [], look["rows"]):
            if one["state"] == "passed":
                out[one["name"]] = one
        return list(out.values())

    @staticmethod
    def _ran_words(one: dict) -> str:
        how = {"passed": "passed", "failed": "failed", "timeout": "took too long"}.get(one["state"], "ended, and how is not known")
        return f"{one['name']}: {how}{', before the last change' if one['early'] else ''}"

    def _commands(self, look: dict) -> list[str]:
        out = []
        for step in self._steps(look["work"]):
            if step["kind"] == "command" and step["state"] in ("done", "failed"):
                detail = json.loads(step["detail"])
                code = detail.get("exit")
                how = f"exit {code}" if code is not None else "failed" if step["state"] == "failed" else "ended"
                out.append(f"- {' '.join(str(detail.get('command') or step['title']).split())[:300]} ({how})")
        return out[-COMMANDS:]

    # ---- the result of shared work -------------------------------------------------------------------------------------

    def of_work(self, run: dict, news: list[dict]) -> list[int] | None:
        """The tasks of shared work are settled: the whole result is checked before the lead hears of them (handout._wake). None while a
        second agent checks it; else the notice for the lead, if there is one. Whatever goes wrong here is said, and never holds up the work."""
        room = self.db.one("SELECT * FROM rooms WHERE id=?", run["room"])
        if self.db.one("SELECT 1 FROM reviews WHERE home=? AND state='running'", room["id"]):
            return None
        failed = any(t["state"] in ("failed", "stopped") for t in news)          # the lead hears of it at once, and the check comes at the end
        look = self._look(room["id"]) if self.on(room["project"]) and not failed else None
        if not look:
            return []
        now = look["rows"][-1]["id"]
        if look["fresh"] and (look["last"] or {}).get("edit") != now:       # once for each state, also when it failed
            try:
                self.start(OWNER, room["id"], run=run)
                return None
            except Refused as error:
                if error.code == "nothing":
                    return []
                why = None if error.code == "twice" else error.message[:1].lower() + error.message[1:].rstrip(".")
            except Exception:
                log.exception("the result of %s could not be given to a second agent", room["id"])
                why = "of an error in OpenTeam, written in its log"
            if why:
                with self.db.tx():
                    self.db.insert("reviews", home=room["id"], project=room["project"], edit=now, round=0, auto=1, state="failed", why=why, at=time.time(), ended=time.time())
        said = self.word(room["id"])
        if not said:
            return []
        said, by = self._lead_hears(room["id"], said)
        with self.db.tx():
            if self.core._run(run["id"])["state"] not in ACTIVE:
                return []
            return [self.core._message(room["id"], run["id"], "openteam", "notice", said, ["lead"], ref_run=by)]

    def word(self, room_id: str, look: dict | None = None) -> str:
        """How the result was checked, in a sentence or two. Empty when nobody was asked to."""
        look = look or self._look(room_id)
        last = look and look["last"]
        if not last or last["state"] == "running":
            return ""
        if last["state"] != "done":
            return f"Not checked by a second agent, because {last['why']}."
        left = self._left(room_id)
        said = f"Checked by {shown_name(last['seat'])} ({self.core.adapters.about(last['harness']).label}): " + ("nothing found." if not last["found"] and not left else f"{_count(len(left), 'finding')} open." if left else "everything it found is settled.")
        return said + (f" Files were changed after this check.{f' {LEFT}' if self._round(look) > ROUNDS else ''}" if look["fresh"] else "")

    def doubt(self, room_id: str) -> bool:
        """Is something open that the checker said must be repaired?"""
        return any(f["weight"] == "must" for f in self._left(room_id))

    def _left(self, room_id: str) -> list[dict]:
        return [f for f in findings.of(self.core, room_id) if f["state"] in findings.OPEN]

    def _lead_hears(self, room_id: str, said: str) -> tuple[str, int | None]:
        """What is added for the lead, and the run whose answer goes along."""
        look = self._look(room_id)
        last, more = look and look["last"], ""
        left = self._left(room_id) if last and last["state"] == "done" else []
        if left:
            more = "\n" + prompts.frame("Findings that are open", "\n".join(findings.line(f) for f in left)) + "\n" + (
                "It was checked twice, and nobody checks it again by itself. Tell the person what is left; they decide." if self._round(look) > ROUNDS else
                "Look at each. What is right goes to the member who made it, as one task; then the repair is checked once more. What is wrong or only a matter of taste stays, and you say why in your reply.")
        return said + more, last["run"] if last and last["state"] == "done" else None

    # ---- what the page shows ---------------------------------------------------------------------------------------------

    def shown(self, room_id: str) -> dict | None:
        """For the panel of changes. None when there is nothing that can be checked."""
        look = self._look(room_id)
        if not look:
            return None
        core, last, number = self.core, look["last"], self._round(look)
        able = self._who(look)
        no = LEFT if number > ROUNDS else "" if able else "No agent is signed in that can look at files without changing them."
        if not no and any(core._active(r) for r in look["work"]):
            no = "It can be checked when the team has finished."
        tally = self.db.one("SELECT count(*) n, sum(found>0) found FROM reviews WHERE project=? AND state='done'", look["home"]["project"])
        return {"last": last and {**{k: last[k] for k in ("id", "room", "run", "seat", "harness", "round", "state", "found", "why", "at", "ended")}, "auto": last["auto"] == 1,
                                  "on": core.adapters.about(last["harness"]).label if last["harness"] else None}, "seat": look["checked"] and look["checked"]["seat"],
                "since": bool(look["fresh"]), "again": number > 1, "no": no or None, "next": self._told_who(able[0]) if able else None,
                "other": next((self._told_who(x) for x in able[1:] if not x["until"] and x["seat"]["harness"] != able[0]["seat"]["harness"]), None),
                "ran": self.ran(look), "tally": {"all": tally["n"], "found": tally["found"] or 0}}

    # ---- what happens around it --------------------------------------------------------------------------------------------

    def passed_on(self, idents, room_id: str, before: int) -> None:
        """The person sent findings to be repaired. That message is no new request, so the count of checks goes on."""
        family = self.core.family(room_id)
        marks = ",".join("?" * len(family))
        seq = self.db.value(f"SELECT min(seq) FROM messages WHERE kind='ask' AND sender IN ('human','coordinator') AND seq>? AND room IN ({marks})", before, *family)
        idents = [i for i in idents if isinstance(i, int)][:100] if isinstance(idents, list) else []
        if seq and idents:
            self.db.run(f"UPDATE findings SET asked=json_insert(coalesce(asked,'[]'),'$[#]',?) WHERE id IN ({','.join('?' * len(idents))}) AND room IN ({marks})", seq, *idents, *family)

    def forget(self, room: str) -> None:
        """A conversation is deleted. That there was a check stays counted, without where."""
        self.db.run("UPDATE reviews SET room=NULL, run=NULL, home=NULL, tree=NULL, why=NULL WHERE room=? OR home=?", room, room)


@route("POST", "/api/rooms/([^/]+)/check", "owner", "web")
def _check(call, ident):
    call.core._room(call.p, ident)
    who = call.args.get("who")
    return call.core.reviews.start(call.p, ident, str(who) if who else None)
