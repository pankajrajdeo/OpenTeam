"""Routines, check-backs, search and the message that interrupts."""
import json
import threading
import time
from datetime import datetime

import pytest
from stage import SLACK, WEB, Stage, configure, git, refused, until

from openteam.agents.adapters import TurnResult
from openteam.crew import goals, skills
from openteam.engine import interrupt
from openteam.system import routes
from openteam.system.callers import OWNER, Principal, Refused


def at(*when):
    return datetime(*when).timestamp()


@pytest.fixture
def berlin(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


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
    found = one(stage)
    if found["history"] and found["history"][0]["state"] == "running":
        stage.finish(found["history"][0]["room"])
        until(lambda: stage.core.routines.tick() or one(stage)["history"][0]["state"] != "running")       # it is noted a moment after the run has ended
    until(lambda: not stage.core.db.one("SELECT 1 FROM routine_runs WHERE state='looking'"))
    return one(stage)


# ---- times ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("schedule, after, expected", [
    ({"every": "day", "at": "09:00"}, (2026, 3, 28, 9, 0), (2026, 3, 29, 9, 0)),               # across the change to summer time
    ({"every": "day", "at": "09:00"}, (2026, 10, 24, 9, 0), (2026, 10, 25, 9, 0)),             # and back
    ({"every": "weekdays", "at": "09:00"}, (2026, 3, 27, 9, 0), (2026, 3, 30, 9, 0)),          # Friday to Monday
    ({"every": "week", "day": 2, "at": "18:30"}, (2026, 3, 25, 18, 30), (2026, 4, 1, 18, 30)),
])
def test_the_next_time_is_the_time_on_the_clock(berlin, schedule, after, expected):
    from openteam.crew.routines import following
    assert following(schedule, at(*after)) == at(*expected)


def test_a_time_that_the_clocks_skip_or_repeat_counts_once(berlin):
    from openteam.crew.routines import following
    half_past_two = {"every": "day", "at": "02:30"}
    skipped = following(half_past_two, at(2026, 3, 29, 0, 0))
    assert datetime.fromtimestamp(skipped).strftime("%d %H:%M") == "29 03:30"
    assert following(half_past_two, skipped) == at(2026, 3, 30, 2, 30)
    first = following(half_past_two, at(2026, 10, 25, 0, 0))
    assert datetime.fromtimestamp(first).strftime("%d %H:%M") == "25 02:30"
    assert following(half_past_two, first) == at(2026, 10, 26, 2, 30)


def test_a_routine_starts_a_conversation_of_its_own_each_time(berlin, stage, repo, home):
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
    room = stage.core.room(WEB, second["history"][0]["room"])
    assert room["room"]["name"] == "Morning check"
    assert any("Started by the routine" in m["text"] for m in room["messages"])
    assert not any(spec.write for _, spec in stage.turns)


def test_the_same_conversation_can_go_on(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    add(stage, same=True)
    run_due(stage, clock, at(2026, 3, 2, 9, 0))
    found = run_due(stage, clock, at(2026, 3, 3, 9, 0))
    assert len({h["room"] for h in found["history"]}) == 1
    assert len(stage.core.room(WEB, found["history"][0]["room"])["runs"]) == 2


def test_never_write_without_asking(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web")                # the page may change files without asking; a routine may not
    stage.start()
    refused("invalid", add, stage, project="site", access="write")
    ident = add(stage, project="site", access="ask")
    done = stage.core.routines.run_now(WEB, ident)
    stage.finish(done["room"])
    assert stage.turns[0][1].write and stage.core.db.one("SELECT policy FROM runs")["policy"] == '{"door": "web", "write": true, "ask": true, "routine": %d}' % ident


def test_a_missed_time_runs_once_or_not_at_all(berlin, stage):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    add(stage)
    found = run_due(stage, clock, at(2026, 3, 6, 10, 0))          # four days away: the last 09:00 was an hour ago
    assert len(found["history"]) == 1 and found["next"] == at(2026, 3, 7, 9, 0)
    found = run_due(stage, clock, at(2026, 3, 9, 8, 0))           # the last one was 23 hours ago
    assert len(found["history"]) == 1 and "left out" in found["note"] and found["next"] == at(2026, 3, 9, 9, 0)


def test_two_instances_start_one_run(stage, home):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    add(stage)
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


def test_no_second_run_while_the_last_one_goes(stage):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    ident = add(stage, when={"every": "hours", "hours": 1})
    clock.now = at(2026, 3, 2, 9, 0)
    stage.core.routines.tick()                    # nothing runs the turn, so it stays
    refused("busy", stage.core.routines.run_now, WEB, ident)
    clock.now = at(2026, 3, 2, 10, 0)
    stage.core.routines.tick()
    assert stage.core.db.value("SELECT count(*) FROM runs") == 1
    assert "still going" in one(stage)["note"] and one(stage)["next"] == at(2026, 3, 2, 11, 0)


def test_three_failures_pause_a_routine_and_say_so(stage):
    from openteam.agents.adapters import TurnResult
    clock = Clock(stage, at(2026, 3, 1, 8, 0))
    stage.act = lambda seat, spec, tools: TurnResult("quota", error="used up")
    stage.start()
    ident = add(stage)
    found = run_due(stage, clock, at(2026, 3, 1, 9, 0))
    assert found["history"][0]["state"] == "limit" and not stage.core.db.value("SELECT failures FROM routines")    # that says nothing about the routine
    stage.act = lambda seat, spec, tools: TurnResult("auth", error="sign in again")
    for day in (2, 3, 4):
        found = run_due(stage, clock, at(2026, 3, day, 9, 0))
    assert found["paused"] == "failures" and stage.core.state(WEB)["routines_stuck"] == 1
    assert len(run_due(stage, clock, at(2026, 3, 5, 9, 0))["history"]) == 4
    stage.core.routines.pause(WEB, ident, False)
    assert one(stage)["paused"] is None and one(stage)["next"] == at(2026, 3, 6, 9, 0)


def test_a_used_up_limit_is_no_failure_of_the_routine(stage):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.act = lambda *_: TurnResult("quota", error="usage limit reached")
    stage.start()
    add(stage)
    for day in (2, 3, 4):
        found = run_due(stage, clock, at(2026, 3, day, 9, 0))
    assert found["paused"] is None and [r["state"] for r in found["history"]] == ["limit"] * 3


def test_a_routine_that_looks_first_wakes_only_for_a_change(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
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


def test_a_look_that_cannot_be_made_fails_and_is_set_only_on_the_computer(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    look = {"kind": "command", "run": "no-such-command-here"}
    phone = Principal("web", device=1)
    refused("only_here", stage.core.routines.save, phone, name="x", text="y", project="site", look=look, when={"every": "hours", "hours": 1})
    add(stage, project="site", look=look)
    found = run_due(stage, clock, at(2026, 3, 2, 9, 0))
    assert found["history"][0]["state"] == "failed" and not stage.turns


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


def test_a_goal_that_changes_nothing_or_ran_often_enough_stops(stage, repo, home):
    clock = goal(stage, repo, home, hands_in(*["going"] * 4), most=4)
    for day in (2, 3, 4):
        found = run_due(stage, clock, at(2026, 3, day, 9, 0))
    assert found["paused"] == "circles" and found["until"]["runs"] == 3
    goals.decide(stage.core.routines, WEB, found["id"], "keep")
    assert run_due(stage, clock, at(2026, 3, 5, 9, 0))["paused"] == "most"
    assert run_due(stage, clock, at(2026, 3, 6, 9, 0))["until"]["runs"] == 4 and len(stage.turns) == 4


def test_only_the_person_ends_a_goal_and_what_is_missing_goes_into_the_next_run(stage, repo, home):
    clock = goal(stage, repo, home, hands_in("reached", "going"))
    found = run_due(stage, clock, at(2026, 3, 2, 9, 0))
    assert found["paused"] == "reached" and found["next"]
    refused("decide", stage.core.routines.pause, OWNER, found["id"], False)
    refused("not_allowed", goals.decide, stage.core.routines, OWNER, found["id"], "yes")
    goals.decide(stage.core.routines, WEB, found["id"], "no", "The totals are missing.")
    stage.finish(found["history"][0]["room"])
    assert "The totals are missing." in stage.prompts("lead")[1]


def test_once_runs_one_time(stage):
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    refused("invalid", add, stage, when={"every": "once", "date": "2026-03-01", "at": "09:00"})
    add(stage, when={"every": "once", "date": "2026-03-02", "at": "09:00"})
    found = run_due(stage, clock, at(2026, 3, 2, 9, 0))
    assert found["next"] is None and len(found["history"]) == 1


def test_only_the_person_makes_routines(stage):
    refused("not_allowed", stage.core.routines.save, OWNER, name="x", text="y", when={"every": "day", "at": "09:00"})
    refused("not_allowed", stage.core.routines.save, SLACK, name="x", text="y", when={"every": "day", "at": "09:00"})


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


def test_the_run_over_the_days_ceiling_waits_and_is_not_lost(stage, home):
    (home / "config.toml").write_text("[limits]\nauto_per_day = 1\n")
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    stage.start()
    add(stage, same=True)
    assert run_due(stage, clock, at(2026, 3, 2, 9, 0))["history"][0]["state"] == "done"
    found = run_due(stage, clock, at(2026, 3, 3, 9, 0))
    assert len(found["history"]) == 1 and len(stage.turns) == 1 and found["next"] == at(2026, 3, 3, 9, 0)
    stage.core.db.run("UPDATE runs SET started=started-90000")       # a day later there is room again
    assert len(run_due(stage, clock, at(2026, 3, 3, 9, 6))["history"]) == 2

def test_a_member_checks_back_once(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    said = []

    def act(seat, spec, tools):
        if "It is time to check" in spec.prompt:
            return "The job is done."
        for number in (1, 2, 3):
            tools.core.routines.check_back(tools.p, in_minutes=30, note=f"job {number}")
        refused("limit_checks", tools.core.routines.check_back, tools.p, in_minutes=30, note="job 4")
        refused("invalid", tools.core.routines.check_back, tools.p, in_minutes=2, note="too soon")
        said.append(seat)
        return "I will look later."
    stage.act = act
    stage.start()
    room = stage.core.start_task(WEB, text="Start the job.", project="site")["room"]
    stage.finish(room)
    checks = stage.core.conversation(WEB, room)["checks"]
    assert [c["note"] for c in checks] == ["job 1", "job 2", "job 3"]
    for check in checks[1:]:
        stage.core.routines.cancel_check(WEB, check["id"])
    clock.now += 1801
    stage.core.routines.tick()
    stage.finish(room)
    stage.core.routines.tick()
    messages = stage.messages(room)
    assert [m["sender"] for m in messages if "job 1" in m["text"] and m["kind"] == "ask"] == ["openteam"]
    assert messages[-1]["text"] == "The job is done."
    assert len(stage.core.room(WEB, room)["runs"]) == 2 and not stage.core.routines.checks()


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
    say = lambda text: dict(kind="command", title=text, detail={"command": text}, wide=True)
    waiting = lambda: until(core.approvals.pending)[0]
    asked = []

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


# ---- search -----------------------------------------------------------------------------------------

def search(stage, query):
    return [(f["sender"], "".join(t for t, _ in f["line"]), [t for t, hit in f["line"] if hit]) for f in stage.core.search.find(WEB, query)]


@pytest.fixture(params=["index", "no index"])
def searching(stage, request):
    if request.param == "no index":
        stage.core.search.fts = False
    stage.act = lambda seat, spec, tools: "The café charges 100% twice; see cart_total() in price.py."
    stage.start()
    room = stage.core.start_task(WEB, text="Why is the invoice wrong?")["room"]
    stage.finish(room)
    return stage, room


def test_search_finds_what_was_said_and_answered(searching):
    stage, room = searching
    [(sender, line, hit)] = search(stage, "invoice")
    assert sender == "human" and hit == ["invoice"]
    [(sender, line, hit)] = search(stage, "charges twice")
    assert sender == "lead" and hit == ["charges", "twice"]
    for query in ('100%', 'cart_total()', 'price.py', '"twice', 'twice OR', "(", "%"):
        stage.core.search.find(WEB, query)             # signs never break it
    assert search(stage, "cart_total()")[0][2] == ["cart_total"]
    assert not search(stage, "nothing-like-this") and not search(stage, "")
    refused("not_allowed", stage.core.search.find, SLACK, "invoice")
    stage.core.forget(WEB, room)
    assert not search(stage, "invoice") and not search(stage, "charges")


def test_search_finds_the_conversation_by_its_title_parts_of_words_and_misspelt_words(stage):
    stage.act = lambda seat, spec, tools: "computeCartTotal() forgets the receipt of customers in Zürich." if "empty" in spec.prompt else "Nothing about it."
    stage.start()
    pdf = stage.core.start_task(WEB, text="Why is the PDF empty?")["room"]
    other = stage.core.start_task(WEB, text="Mention the exporter once")["room"]
    stage.finish(pdf), stage.finish(other)
    stage.core.rename(WEB, pdf, "Exporter of invoices"), stage.core.rename(WEB, other, "Something else")
    rooms = lambda query: [f["room"] for f in stage.core.search.find(WEB, query)]
    assert rooms("exporter") == [pdf, other]                    # a title counts more than a mention
    for query in ("total", "zurich", "reciept", "invioces", "pdf zurich"):      # the last: words from two messages
        assert rooms(query) == [pdf], query
    assert not rooms("124")
    assert ["Exporter", True] in stage.core.search.find(WEB, "exporter")[0]["title"]


def test_old_messages_are_indexed_at_the_first_start(stage, home):
    stage.start()
    room = stage.core.start_task(WEB, text="A question about lighthouses")["room"]
    stage.finish(room)
    stage.stop()
    stage.core.db.run("DROP TRIGGER search_add")            # as if written before there was an index
    later = Stage(home)
    assert later.core.search.fts and later.core.db.value("SELECT count(*) FROM search") == 0
    later.core.search.index_old()
    assert later.core.db.value("SELECT count(*) FROM search") == 2
    assert [f["room"] for f in later.core.search.find(WEB, "lightho")] == [room]


# ---- interrupt and tell -----------------------------------------------------------------------------

def working(stage, write=False):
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


@pytest.mark.parametrize("write", [False, True], ids=["read turn", "write turn"])
def test_interrupt_stops_the_step_and_goes_on_in_the_same_session(stage, repo, home, write):
    configure(home, repo)
    if write:
        stage.core.grant("site", "web")
    hold = working(stage)
    seat = {"harness": "codex"}
    started = stage.core.say_in_thread(WEB, origin_ref="web:a", text="Read it all.", to=["codex"], project="site",
                                       access="write" if write else "read")
    room = started["room"]
    until(lambda: stage.turns)
    if write:
        (repo / "a.py").write_text("half\n")
    out = stage.core.say(WEB, room, text="Only look at the first file.", now=True)
    assert out["run"] == started["run"]                  # the run goes on
    assert stage.finish(room)["state"] == "done"
    hold.set()
    first, second = (spec for _, spec in stage.turns)
    assert second.session_id and "Only look at the first file." in second.prompt and "half done" in second.prompt
    assert second.write == write and ("a.py" in second.prompt.split("## Note")[1]) == write
    turns = stage.core.room(WEB, room)["turns"]
    assert [t["state"] for t in turns] == ["interrupted", "done"]
    assert [m["text"] for m in stage.messages(room, "answer")] == ["Done, with what you said."]
    assert any("stopped to read this" in m["text"] for m in stage.messages(room, "notice"))
    assert stage.core.room(WEB, room)["steps"][0]["state"] == "stopped"


def test_after_this_step_is_still_the_usual(stage, repo, home):
    hold = threading.Event()
    stage.act = lambda seat, spec, tools: hold.wait(10) and f"answer {len(stage.turns)}"
    stage.start()
    room = stage.core.start_task(WEB, text="Begin.")["room"]
    until(lambda: stage.turns)
    stage.core.say(WEB, room, text="And this.")
    hold.set()
    assert stage.finish(room)["state"] == "done"
    assert [t["state"] for t in stage.core.room(WEB, room)["turns"]] == ["done", "done"]


def test_interrupt_only_the_member_that_is_named(stage, repo):
    hold = threading.Event()
    stage.act = lambda seat, spec, tools: "heard" if "Stop that" in spec.prompt else hold.wait(10) and f"{seat} done"
    stage.start()
    room = stage.team(repo, "ada", "grace")["room"]
    until(lambda: len(stage.turns) == 2)
    stage.core.say(OWNER, room, text="Stop that.", to=["ada"], now=True)
    until(lambda: len(stage.turns) == 3)
    hold.set()
    assert stage.finish(room)["state"] == "done"
    assert {(t["seat"], t["state"]) for t in stage.core.room(OWNER, room)["turns"]} == {("ada", "interrupted"), ("ada", "done"), ("grace", "done")}
    assert {a["answer"] for a in stage.core.result(OWNER, room)["answers"]} == {"heard", "grace done"}


# ---- a message that waits -------------------------------------------------------------------------

def busy(stage, repo, *names):
    """A team whose members work until `go` is set."""
    go = threading.Event()
    stage.act = lambda seat, spec, tools: (go.wait(10) or True) and f"answer of {seat}"
    if not stage.scheduler:
        stage.start()
    before = len(stage.turns)
    room = stage.team(repo, *(names or ("ada",)))["room"]
    until(lambda: len(stage.turns) == before + len(names or ("ada",)))
    return room, go


def said(stage, room, text):
    stage.core.say(WEB, room, text=text)
    return stage.messages(room, "ask")[-1]["seq"]


def test_a_message_taken_back_reaches_no_member(stage, repo):
    room, go = busy(stage, repo)
    seq = said(stage, room, "Use the red button.")
    assert [t["seqs"] for t in stage.core.room(WEB, room)["turns"] if t["state"] == "queued"] == [[seq]]
    assert interrupt.take_back(stage.core, WEB, seq) == {"text": "Use the red button.", "files": []}
    go.set()
    assert stage.finish(room)["state"] == "done"
    assert [t["state"] for t in stage.core.room(WEB, room)["turns"]] == ["done"] and len(stage.turns) == 1
    assert stage.messages(room, "notice")[-1]["text"] == interrupt.TAKEN_BACK
    assert stage.messages(room, "ask")[-1]["text"] == "Use the red button."          # the transcript only grows
    stage.core.say(WEB, room, text="And now?")
    stage.finish(room)
    assert "red button" not in stage.prompts("ada")[-1] and interrupt.TAKEN_BACK not in stage.prompts("ada")[-1]
    with pytest.raises(Refused) as refused:
        interrupt.take_back(stage.core, WEB, seq)
    assert refused.value.code == "too_late"


def test_taking_back_one_message_leaves_the_others(stage, repo):
    room, go = busy(stage, repo)
    first, second = said(stage, room, "First wish."), said(stage, room, "Second wish.")
    interrupt.take_back(stage.core, WEB, first)
    go.set()
    stage.finish(room)
    assert "Second wish." in stage.prompts("ada")[1] and "First wish." not in stage.prompts("ada")[1]
    with pytest.raises(Refused) as refused:
        interrupt.take_back(stage.core, WEB, second)
    assert refused.value.message == "Ada has read this already."


def test_taken_back_as_the_turn_starts_only_one_wins(stage, repo):
    for round_ in range(4):
        room, go = busy(stage, repo, f"a{round_}")
        seq = said(stage, room, f"Wish {round_}.")
        go.set()                                    # the turn that reads it may begin at any moment now
        try:
            interrupt.take_back(stage.core, WEB, seq)
            taken = True
        except Refused:
            taken = False
        stage.finish(room)
        assert taken != any(f"Wish {round_}." in p for p in stage.prompts(f"a{round_}"))


def test_no_take_back_once_one_of_two_members_has_read_it(stage, repo):
    gates = {"ada": threading.Event(), "grace": threading.Event()}
    stage.act = lambda seat, spec, tools: (gates[seat].wait(10) or True) and "ok"
    stage.start()
    room = stage.team(repo, "ada", "grace")["room"]
    until(lambda: len(stage.turns) == 2)
    seq = said(stage, room, "For both of you.")
    gates["ada"].set()
    until(lambda: len(stage.prompts("ada")) == 2)
    with pytest.raises(Refused) as refused:
        interrupt.take_back(stage.core, WEB, seq)
    assert refused.value.message == "Ada has read this already."
    gates["grace"].set()
    stage.finish(room)


def test_tell_now_stops_the_step_of_a_message_that_waits(stage, repo):
    room, go = busy(stage, repo)
    seq = said(stage, room, "Only the first file.")
    assert interrupt.tell_now(stage.core, WEB, seq) == {"stopped": 1}
    go.set()
    assert stage.finish(room)["state"] == "done"
    assert [t["state"] for t in stage.core.room(WEB, room)["turns"]] == ["interrupted", "done"]
    assert "Only the first file." in stage.prompts("ada")[1] and len(stage.turns) == 2


def test_only_the_person_tells_now_or_takes_back(stage, repo):
    room, go = busy(stage, repo)
    seq = said(stage, room, "Mine.")
    for who in (OWNER, SLACK):
        found = routes.find("POST", f"/api/messages/{seq}/take-back")
        assert who.scope not in found[1]
    with pytest.raises(Refused):
        interrupt.take_back(stage.core, WEB, stage.messages(room, "ask")[0]["seq"])      # what began the work never waited
    go.set()
    stage.finish(room)


# ---- quiet runs -----------------------------------------------------------------------------------

def offers_quiet(stage, tools):
    from openteam.server import mcp
    return "quiet" in next(t for t in mcp.tools(stage.core, tools.p) if t["name"] == "submit_result")["inputSchema"]["properties"]


def test_quiet_is_offered_only_where_openteam_started_the_work(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    offered = []

    def act(seat, spec, tools):
        offered.append(offers_quiet(stage, tools))
        if len(stage.core.room(WEB, tools.p.room)["runs"]) == 1:
            tools.core.routines.check_back(tools.p, in_minutes=30, note="the job")
        elif "Ask" in spec.prompt:
            tools.ask_user(question="Go on?")
        tools.submit_result(answer="Nothing new.", quiet=True)
        return "handed in"
    stage.act = act
    stage.start()
    quiet = lambda room: [r["quiet"] for r in stage.core.room(WEB, room)["runs"]]
    for note, expected in (("Start the job.", [False, True]), ("Ask the question job.", [False, False])):
        room = stage.core.start_task(WEB, text=note, project="site")["room"]
        stage.finish(room)
        stage.core.db.run("UPDATE checks SET note=? WHERE room=?", note, room)
        clock.now += 1801
        stage.core.routines.tick()
        stage.core.wait(OWNER, room, 10)
        assert quiet(room) == expected, note
    assert offered == [False, True, False, True]


def test_a_quiet_routine_run_is_marked_and_one_with_a_file_is_not(stage, repo, home):
    configure(home, repo)
    clock = Clock(stage, at(2026, 3, 2, 8, 0))

    def act(seat, spec, tools):
        if len(stage.turns) == 2:
            (repo / "report.txt").write_text("found")
            stage.core.files.share(tools.p, path="report.txt")
        tools.submit_result(answer="Looked.", quiet=True)
        return "handed in"
    stage.act = act
    stage.start()
    add(stage, project="site", same=True)
    run_due(stage, clock, at(2026, 3, 2, 9, 0))
    found = run_due(stage, clock, at(2026, 3, 3, 9, 0))
    assert [r["quiet"] for r in stage.core.room(WEB, found["history"][0]["room"])["runs"]] == [True, False]


def test_a_result_is_posted_to_a_chosen_chat_and_waiting_is_told_when_asked(stage, repo, home):
    configure(home, repo)
    stage.start()
    (home / "telegram.json").write_text(json.dumps({"on": True, "link": {"user": 1, "channel": 1}}))
    clock = Clock(stage, at(2026, 3, 2, 8, 0))
    refused("not_connected", add, stage, post="slack")
    add(stage, post="telegram")
    found = run_due(stage, clock, at(2026, 3, 2, 9, 0))
    [one_delivery] = stage.core.posts.deliveries(Principal("telegram"))
    assert one_delivery["room"] == found["history"][0]["room"]

    room = stage.core.say_in_thread(WEB, origin_ref="web:q", text="short", project="site")["room"]
    stage.finish(room)
    stage.core.posts.set_tell(Principal("web"), "telegram", True)
    assert len(stage.core.posts.deliveries(Principal("telegram"))) == 1, "a short answer on the page stays on the page"
