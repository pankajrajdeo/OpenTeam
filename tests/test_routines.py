"""Routines, check-backs and the message that interrupts."""
import threading
import time
from datetime import datetime

from openteam.agents.adapters import TurnResult
from openteam.crew import goals, skills
from openteam.engine import pause
from openteam.system import routes
from openteam.system.callers import OWNER, Principal, Refused
from stage import SLACK, WEB, Stage, configure, refused, until


def at(*when):
    return datetime(*when).timestamp()


class Clock:
    def __init__(self, stage, now):
        self.now = now
        stage.core.routines.clock = lambda: self.now


def add(stage, **more):
    values = {"name": "Morning check", "text": "Run the checks.", "when": {"every": "day", "at": "09:00"}, **more}
    return stage.core.routines.save(WEB, **values)["id"]


def one(stage):
    [found] = stage.core.routines.list(WEB)["routines"]
    return found


def run_due(stage, clock, when):
    """Let the clock reach `when`, and wait until what it started has ended."""
    clock.now = when
    stage.core.routines.tick()
    begun = lambda: not stage.core.db.one("SELECT 1 FROM routine_runs WHERE state IN ('starting','looking')")
    until(begun)                                                      # another tick, the scheduler's, may be the one that starts it
    found = one(stage)
    if found["history"] and found["history"][0]["state"] == "running":
        stage.finish(found["history"][0]["room"])
        until(lambda: stage.core.routines.tick() or one(stage)["history"][0]["state"] != "running")       # it is noted a moment after the run has ended
    until(begun)
    return one(stage)


# ---- times ------------------------------------------------------------------------------------------


def test_a_routine_starts_a_conversation_of_its_own_each_time(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    add(stage, project="site", access="read")
    assert one(stage)["next"] == at(2026, 3, 2, 9, 0)
    first = run_due(stage, clock, at(2026, 3, 2, 9, 0))
    second = run_due(stage, clock, at(2026, 3, 3, 9, 0))
    assert [h["state"] for h in second["history"]] == ["done", "done"]
    rooms = {h["room"] for h in second["history"]}
    assert len(rooms) == 2 and first["next"] == at(2026, 3, 3, 9, 0)
    assert not any(spec.write for _, spec in stage.turns)
    found = run_due(stage, clock, at(2026, 3, 7, 10, 0))          # days away: the last 09:00 was an hour ago, so it runs once
    assert len(found["history"]) == 3 and found["next"] == at(2026, 3, 8, 9, 0)
    found = run_due(stage, clock, at(2026, 3, 10, 8, 0))          # the last one was 23 hours ago
    assert len(found["history"]) == 3 and "left out" in found["note"]


def test_never_write_without_asking(stage, repo, home):
    configure(home, repo)
    for who in (OWNER, SLACK):                     # only the person makes routines
        refused("not_allowed", stage.core.routines.save, who, name="x", text="y", when={"every": "day", "at": "09:00"})
    stage.core.grant("site", "web")                # the page may change files without asking; a routine may not
    stage.start()
    refused("invalid", add, stage, project="site", access="write")
    ident = add(stage, project="site", access="ask")
    done = stage.core.routines.run_now(WEB, ident)
    stage.finish(done["room"])
    assert stage.turns[0][1].write and stage.core.db.one("SELECT policy FROM runs")["policy"] == '{"door": "web", "write": true, "ask": true, "routine": %d}' % ident


def test_two_instances_start_one_run(stage, home):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    ident = add(stage, when={"every": "hours", "hours": 1})
    other = Stage(home)
    other.core.routines.clock = stage.core.routines.clock
    clock.now = at(2026, 3, 2, 9, 0)
    threads = [threading.Thread(target=s.core.routines.tick) for s in (stage, other)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert stage.core.db.value("SELECT count(*) FROM runs") == 1
    assert stage.core.db.value("SELECT count(*) FROM routine_runs") == 1
    refused("busy", stage.core.routines.run_now, WEB, ident)                  # nothing runs the turn, so it stays
    clock.now = at(2026, 3, 2, 10, 0)
    stage.core.routines.tick()
    assert stage.core.db.value("SELECT count(*) FROM runs") == 1 and "still going" in one(stage)["note"]


def test_a_routine_that_fails_waits_longer_each_time_and_pauses_only_for_a_lasting_reason(stage):
    clock = Clock(stage, at(2026, 3, 1, 8, 0))
    stage.act = lambda seat, spec, tools: TurnResult("quota", error="used up")
    stage.start()
    ident = add(stage)
    found = run_due(stage, clock, at(2026, 3, 1, 9, 0))
    assert found["history"][0]["state"] == "limit" and not stage.core.db.value("SELECT failures FROM routines")    # that says nothing about the routine

    stage.act = lambda seat, spec, tools: TurnResult("failed", error="getaddrinfo ENOTFOUND api.example.com")      # no network
    when, waits = at(2026, 3, 2, 9, 0), []
    for _ in range(6):
        found = run_due(stage, clock, when)
        waits.append((found["again"] - when) / 3600)
        when = found["again"]
    assert waits == [0.5, 1, 2, 4, 6, 6] and found["paused"] is None and "ENOTFOUND" in found["why"]
    assert [e for e in stage.core.db.all("SELECT data FROM events WHERE type='room'") if '"failed"' in e["data"]].__len__() == 1      # told once

    stage.act = lambda seat, spec, tools: TurnResult("auth", error="sign in again")
    for _ in range(3):
        found = run_due(stage, clock, when)
        when = found["again"] or when
    assert found["paused"] == "failures" and found["again"] is None and stage.core.state(WEB)["routines_stuck"] == 1
    stage.core.routines.pause(WEB, ident, False)

    # More than 80% of the plan is used: what starts by itself waits and says until when, what the person starts does not.
    stage.act = lambda seat, spec, tools: "done"
    stage.core._set("limits:claude:", {"windows": [{"name": "5 hours", "used": 81, "resets_at": time.time() + 3600}]})
    runs, when = len(one(stage)["history"]), one(stage)["next"]
    found = run_due(stage, clock, when)
    assert len(found["history"]) == runs and "a fifth of your plan is kept for you" in found["note"]
    done = stage.core.routines.run_now(WEB, ident)
    stage.finish(done["room"])


def test_a_limit_of_antigravity_counts_for_the_models_of_its_group(stage):
    core, later = stage.core, time.time() + 3600
    core._set("limits:antigravity:", {"windows": [{"name": "Week, Gemini", "used": 95, "resets_at": later}, {"name": "Week, Claude and GPT", "used": 10, "resets_at": later}],
                                      "hit": {"at": time.time(), "until": later, "window": "Week, Gemini"}})
    for model, full in ((None, True), ("gemini-4-neon", True), ("claude-opus-5-5", False)):
        seat = {"harness": "antigravity", "model": model}
        assert bool(pause.held(core, [seat])) == bool(core.accounts.no_room_until(seat)) == full
    core._set("limits:claude:", {"windows": [{"name": "Week, Opus", "used": 95, "resets_at": later}]})
    assert not pause.held(core, [{"harness": "claude", "model": "opus"}])


def test_a_routine_that_looks_first_wakes_only_for_a_change(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    command = {"kind": "command", "run": "true"}
    refused("only_here", stage.core.routines.save, Principal("web", device=1), name="x", text="y", project="site", look=command, when={"every": "hours", "hours": 1})
    (repo / "docs").mkdir()
    (repo / "docs" / "one.md").write_text("one")
    add(stage, project="site", when={"every": "minutes", "minutes": 5}, look={"kind": "files", "paths": ["docs"]})
    for minute in (5, 10):
        found = run_due(stage, clock, at(2026, 3, 2, 8, minute))
    assert [(r["state"], r["looks"]) for r in found["history"]] == [("nothing", 2)] and not stage.turns
    assert not stage.core.db.value("SELECT count(*) FROM rooms")
    (repo / "docs" / "new.md").write_text("two")
    assert run_due(stage, clock, at(2026, 3, 2, 8, 15))["history"][0]["state"] == "done"
    [prompt] = stage.prompts("lead")
    mark = prompt.split("<<<")[-1].split()[0]
    assert "new: docs/new.md" in prompt.split(f"<<<{mark}")[1].split(f"{mark}>>>")[0]


def goal(stage, repo, home, act, most=10):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.act = act
    stage.start()
    add(stage, text="Make the report.", project="site", access="ask", until={"done_when": "The report has all figures.", "most": most})
    return clock


def hands_in(*marks):
    said = iter(marks)

    def act(seat, spec, tools):
        tools.core.submit_result(tools.p, answer="I looked.", goal=next(said))
        return "handed in"
    return act


def test_only_the_person_ends_a_goal_and_what_is_missing_goes_into_the_next_run(stage, repo, home):
    clock = goal(stage, repo, home, hands_in("reached", "going"))
    run_due(stage, clock, at(2026, 3, 2, 9, 0))
    until(lambda: one(stage)["paused"] == "reached")          # noted a moment after the run
    found = one(stage)
    assert found["next"]
    refused("decide", stage.core.routines.pause, OWNER, found["id"], False)
    refused("not_allowed", goals.decide, stage.core.routines, OWNER, found["id"], "yes")
    goals.decide(stage.core.routines, WEB, found["id"], "no", "The totals are missing.")
    stage.finish(found["history"][0]["room"])
    assert "The totals are missing." in stage.prompts("lead")[1]


# ---- check-backs ------------------------------------------------------------------------------------

def test_a_conversation_wakes_itself_only_six_times_without_the_person(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    refusals = []

    def act(seat, spec, tools):
        try:
            tools.step({"key": "1", "kind": "command", "title": "look", "state": "done"})
            tools.core.routines.check_back(tools.p, in_minutes=5, note="the job")
        except Refused as error:
            refusals.append(error.code)
        return "Not there yet."
    stage.act = act
    stage.start()
    room = stage.core.start_task(WEB, text="Start the job.", project="site")["room"]

    def go_on():
        stage.finish(room)
        while stage.core.routines.checks():
            clock.now += 301
            stage.core.routines.tick()
            stage.finish(room)
    go_on()
    assert len(stage.turns) == 7 and refusals == ["limit_chain"]
    stage.core.say(WEB, room, text="Go on looking.")
    go_on()
    assert len(stage.turns) == 14


def test_a_check_back_never_gets_more_rights_than_its_run_had(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.act = lambda seat, spec, tools: "ok" if "It is time" in spec.prompt else (
        tools.core.routines.check_back(tools.p, in_minutes=5, note="again") and "ok")
    stage.start()
    room = stage.core.start_task(WEB, text="Look.", project="site")["room"]
    stage.finish(room)
    stage.core.grant("site", "web")               # allowed afterwards: the check still only reads
    clock.now += 301
    stage.core.routines.tick()
    stage.finish(room)
    assert [spec.write for _, spec in stage.turns] == [False, False]


def test_what_a_member_proposes_waits_for_the_page_and_never_gets_more_rights(stage, repo, home):
    """Neither counts before the yes; the yes is the person's on this computer; and a routine keeps to what its conversation may do then."""
    configure(home, repo)
    core, said = stage.core, []

    def act(seat, spec, tools):
        said.append(core.proposals.routine(tools.p, name="Links", text="Look for dead links.", when={"every": "day", "at": "09:00"}, access="ask"))
        said.append(core.proposals.skill(tools.p, name=f"notes-{len(said)}", about="How notes are written.", text="1. Read the log.\n2. Write."))
        return "ok"
    stage.act = act
    stage.start()
    for access in ("read", "ask"):
        room = core.start_task(WEB, text="Look.", project="site", access=access)["room"]
        stage.finish(room)
    assert [s.get("access") for s in said] == ["read", None, "ask", None]
    waiting = core.proposals.list()
    assert [(w["kind"], w.get("access"), w["project"]) for w in waiting] == [("routine", "read", "site"), ("skill", None, "site"), ("routine", "ask", "site"), ("skill", None, "site")]
    assert not core.routines.list(WEB)["routines"] and "notes-1" not in skills.find()
    assert routes.find("POST", "/api/proposals/1")[1:3] == (("web",), True)      # not a chat, a phone, or the owner's token that a coding agent has
    core.set_access(WEB, room, "read")                      # the person took it back in between
    assert core.proposals.settle(WEB, waiting[2]["id"], True) == {"kept": True, "name": "Links"}
    core.proposals.settle(WEB, waiting[1]["id"], True)
    assert (one(stage)["name"], one(stage)["access"]) == ("Links", "read") and skills.find()["notes-1"]["from"] == "OpenTeam"
    core.proposals.settle(WEB, waiting[3]["id"], False)
    assert "notes-3" not in skills.find() and [w["name"] for w in core.proposals.list()] == ["Links"]


def test_a_command_can_be_allowed_every_time_for_one_routine_on_this_computer(stage, repo, home):
    """Exactly this text, for this routine. Never what sends something out, names keys, or reaches a guarded file."""
    configure(home, repo)
    core, heard = stage.core, []
    asked = []

    def say(text):
        return {"kind": "command", "title": text, "detail": {"command": text}, "wide": True}

    def waiting():
        return until(core.approvals.pending)[0]

    def act(seat, spec, tools):
        heard.append([tools.ask(**say(text))["allow"] for text in asked])
        return "ok"
    stage.act = act
    ident = add(stage, project="site", access="ask")
    core.routines.save(WEB, name="Other", text="Run them too.", when={"every": "day", "at": "10:00"}, project="site", access="ask")
    other = core.routines.named("Other")["id"]
    stage.start()

    asked[:] = ["git push", "cat keys/server.pem", "python -m pytest -c../x.ini", "cat -- .github/workflows/ci.yml", "python setup.py build", "ls $HOME", "make -f/etc/x", "make test > /tmp/out", "make test"]
    room = core.routines.run_now(WEB, ident)["room"]
    for text in asked[:-1]:
        until(lambda: core.approvals.pending() and waiting()["title"] == text)
        assert "every" not in waiting()["scopes"], text
        refused("invalid", core.approvals.decide, WEB, waiting()["id"], True, "every")
        core.approvals.decide(WEB, waiting()["id"], False)
    until(lambda: core.approvals.pending() and waiting()["title"] == "make test")
    refused("only_here", core.approvals.decide, Principal("web", device="phone"), waiting()["id"], True, "every")
    core.approvals.decide(WEB, waiting()["id"], True, "every")
    stage.finish(room)

    asked[:] = ["make test"]
    stage.finish(core.routines.run_now(WEB, ident)["room"])                    # nobody is asked
    assert heard[-1] == [True] and [a["command"] for a in core.routines.list(WEB)["routines"][0]["allowed"]] == ["make test"]
    for go in (lambda: core.routines.run_now(WEB, other), lambda: core.start_task(WEB, text="Look.", project="site", access="ask")):
        room = go()["room"]                                                     # another routine and the person's own work still ask
        core.approvals.decide(WEB, waiting()["id"], False)
        stage.finish(room)
        assert heard[-1] == [False]


# ---- interrupt and tell -----------------------------------------------------------------------------

def working(stage):
    """A member that stays at its first step until it is stopped."""
    hold = threading.Event()

    def act(seat, spec, tools):
        if "stopped you to say this" in spec.prompt or "the person added this" in spec.prompt:
            return "Done, with what you said."
        tools.step({"key": "a", "kind": "read", "title": "a.py"})
        hold.wait(20)
        return "too late"
    stage.act = act
    stage.start()
    return hold


def test_interrupt_stops_the_step_and_goes_on_in_the_same_session(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web")
    hold = working(stage)
    started = stage.core.say_in_thread(WEB, origin_ref="web:a", text="Read it all.", to=["codex"], project="site",
                                       access="write")
    room = started["room"]
    until(lambda: stage.turns)
    (repo / "a.py").write_text("half\n")
    out = stage.core.say(WEB, room, text="Only look at the first file.", now=True)
    assert out["run"] == started["run"]                  # the run goes on
    assert stage.finish(room)["state"] == "done"
    hold.set()
    first, second = (spec for _, spec in stage.turns)
    assert second.session_id and "Only look at the first file." in second.prompt and "half done" in second.prompt
    assert second.write and "a.py" in second.prompt.split("## Note")[1]
    turns = stage.core.room(WEB, room)["turns"]
    assert [t["state"] for t in turns] == ["interrupted", "done"]
    assert [m["text"] for m in stage.messages(room, "answer")] == ["Done, with what you said."]
    assert any("stopped to read this" in m["text"] for m in stage.messages(room, "notice"))
    assert stage.core.room(WEB, room)["steps"][0]["state"] == "stopped"


def test_do_this_again_is_never_allowed_more_than_the_conversation_was(stage, repo, home):
    configure(home, repo)
    stage.start()
    core = stage.core
    core.grant("site", "web", hours=1)
    for chosen, filled in (("read", "read"), ("ask", "ask"), ("write", "ask"), (None, "ask")):     # None: write, by the grant
        room = core.start_task(WEB, text=f"Sum up the week ({chosen}).", project="site", access=chosen)["room"]
        stage.finish(room)
        found = core.routines.again(WEB, room)
        assert (found["access"], found["text"], found["project"]) == (filled, f"Sum up the week ({chosen}).", "site"), chosen
    assert found["web"] is True
    core.conversations.set_web(WEB, room, False)
    assert core.routines.again(WEB, room)["web"] is False
    seen = []
    stage.act = lambda seat, spec, tools: seen.append(spec.web) or "ok"
    core.save_member(WEB, name="Ada", harness="claude", web=True)         # her own right does not open what the routine closed
    form = {"name": "No web", "text": "Look.", "to": "Ada", "project": "site", "when": {"every": "day", "at": "09:00"}, "web": False}
    ident = routes.find("POST", "/api/routines")[0](routes.Call(None, core, WEB, form))["id"]      # as the page sends it
    stage.finish(core.routines.run_now(WEB, ident)["room"])
    assert seen == [False]
    core.routines.delete(WEB, ident)
    core.set_access(WEB, room, "read")                      # the person took it back since
    assert core.routines.again(WEB, room)["access"] == "read" and not core.routines.list(WEB)["routines"], "nothing is saved"
