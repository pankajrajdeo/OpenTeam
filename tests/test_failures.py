"""What happens when a turn fails: retries, cancel, timeout and recovery after a crash."""
import json
import threading

from stage import AGENT, WEB, Stage, Tools, configure, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER


def test_a_failed_turn_is_retried_only_where_that_is_safe(stage, repo):
    stage.act = lambda seat, spec, tools: TurnResult("failed", error="boom") if len(stage.turns) == 1 else "ok"
    room = stage.start().team(repo, "a")["room"]
    assert stage.finish(room)["state"] == "done" and len(stage.turns) == 2      # read-only: once more, in its session
    assert stage.turns[1][1].session_id and "outcome is unknown" in stage.turns[1][1].prompt
    stage.act = lambda seat, spec, tools: ""
    stage.core.say(AGENT, room, text="more")
    result = stage.finish(room)
    assert result["state"] == "failed" and "empty answer" in result["error"] and len(stage.turns) == 4
    assert stage.core._seats(room)[0]["last_seq_seen"] < stage.messages(room, "ask")[1]["seq"]  # nothing was taken in

    stage.act = lambda seat, spec, tools: TurnResult("quota", error="no more") if seat == "a" else "ok"      # final
    result = stage.finish(stage.team(repo, "a", "b")["room"])
    [left] = result["not_done"]
    assert len(stage.turns) == 6 and result["state"] == "done" and left["error"].startswith("quota: ")

    def writes(seat, spec, tools):
        (repo / "made.py").write_text("x")
        return TurnResult("failed", error="boom")
    stage.act = writes
    result = stage.finish(stage.team(repo, {"harness": "claude", "write": True})["room"])
    assert result["state"] == "failed" and len(stage.turns) == 7 and "made.py" in result["notices"][-1]


def test_cancel_wakes_who_waits_and_the_conversation_goes_on(stage, repo):
    release = threading.Event()
    stage.act = lambda seat, spec, tools: release.wait(20) and "late"
    room = stage.start().team(repo, "a", "b")["room"]
    until(lambda: len(stage.turns) == 2)
    waiter = threading.Thread(target=stage.core.wait, args=(OWNER, room, 30))
    waiter.start()
    stage.core.cancel(OWNER, room)
    waiter.join(5)
    assert not waiter.is_alive()
    until(lambda: not stage.core.signals)
    release.set()
    result = stage.finish(room)
    assert result["state"] == "cancelled" and result["answers"] == []
    refused("idle", stage.core.cancel, OWNER, room)
    stage.act = lambda seat, spec, tools: "ok"
    stage.core.say(AGENT, room, text="again")
    assert stage.finish(room)["state"] == "done"


def test_timeout(stage, repo, home):
    configure(home, repo, limits={"minutes": 0.01})
    release, run, given = threading.Event(), stage._run, []

    def sooner(spec, **how):              # a turn gets 5 s at the least; the stand-in need not wait that long
        given.append(spec.timeout_s)
        spec.timeout_s = 0.2
        return run(spec, **how)
    stage._run = sooner
    stage.act = lambda seat, spec, tools: release.wait(20) and "late"
    result = stage.finish(stage.start().team(repo, "a")["room"])
    release.set()
    assert given == [5.0] and result["state"] == "timeout" and "a" in result["error"] and len(stage.turns) == 1


def test_crash_recovery_rules(stage, repo):
    """Turns left `running` by a daemon that was killed."""
    core, killed = stage.core, []
    reader = stage.team(repo, "a", "b")["room"]
    writer = stage.team(repo, {"name": "w", "harness": "claude", "write": True})["room"]
    twice = stage.team(repo, "t")["room"]
    handed = stage.team(repo, "h")["room"]
    turns = {}
    for _ in range(5):
        turn = core.claim()
        core.signals[turn] = threading.Event()
        spec = core.prepare(turn)
        core.started(turn, 100 + turn, 5.0)
        core.session_named(turn, f"session-{turn}")
        turns[core.principal(spec["token"]).seat] = (turn, spec["token"])
    core.signals.clear()
    core.finish_turn(turns["b"][0], TurnResult("done", "b is ready"), {})
    core.db.update("turns", turns["t"][0], attempt=2)
    core.db.run("UPDATE runs SET deadline=1")  # the machine was off for a long time
    core.submit_result(core.principal(turns["h"][1]), answer="handed in before the crash")
    (repo / "half.py").write_text("x")

    core.recover(lambda pid, started: killed.append(pid) or True)
    assert sorted(killed) == sorted(100 + turns[n][0] for n in "awth")
    assert core.principal(turns["a"][1]) is None  # an orphan's token is dead
    rows = {t["seat"]: t for t in core.db.all("SELECT * FROM turns")}
    assert (rows["a"]["state"], rows["a"]["attempt"]) == ("queued", 2)
    assert rows["w"]["state"] == "lost" and rows["t"]["state"] == "failed" and rows["h"]["state"] == "done"
    asked = core.result(OWNER, writer)       # in the person's own folder nothing goes on without them
    assert asked["state"] == "needs_input" and "half.py" in asked["questions"][0]["text"]
    assert core.result(OWNER, twice)["state"] == "failed"
    assert core.result(OWNER, handed)["answers"][0]["answer"] == "handed in before the crash"

    stage.start()
    result = stage.finish(reader)
    assert result["state"] == "done" and stage.seats() == ["a"]
    assert stage.turns[0][1].session_id == f"session-{turns['a'][0]}" and "outcome is unknown" in stage.turns[0][1].prompt
    assert len(stage.messages(reader, "answer")) == 2


def test_clean_stop_leaves_turns_for_the_next_start(stage, repo, home):
    release = threading.Event()
    stage.act = lambda seat, spec, tools: release.wait(20) and "late"
    room = stage.start().team(repo, "a")["room"]
    until(lambda: stage.turns and stage.core.db.value("SELECT session_id FROM turns"))
    stage.stop()
    release.set()
    turn = stage.core.db.one("SELECT * FROM turns")
    assert (turn["state"], turn["attempt"]) == ("queued", 1)
    second = Stage(home)
    try:
        second.start()
        assert second.finish(room)["state"] == "done"
        assert second.turns[0][1].session_id == turn["session_id"]
    finally:
        second.stop()


def by_hand(core, *seats):
    """Claim and prepare the queued turns without a scheduler: {seat: (turn, tools)}."""
    out = {}
    while turn := core.claim():
        core.signals[turn] = threading.Event()
        token = core.prepare(turn)["token"]
        core.started(turn, 100 + turn, 5.0)
        out[core.principal(token).seat] = (turn, Tools(core, token))
    assert set(out) == set(seats)
    return out


def test_after_a_lost_write_turn_the_seat_is_read_only(stage, repo):
    core = stage.core
    room = stage.team(repo, {"name": "w", "harness": "claude", "write": True})["room"]
    turns = by_hand(core, "w")
    core.say(WEB, room, text="also do this")  # waits for the turn that is about to be lost
    core.db.run("UPDATE runs SET policy=?", json.dumps({"door": "owner", "write": True}))
    core.signals.clear()
    core.recover(lambda pid, started: turns and True)
    stage.start()
    until(lambda: stage.turns and not core.signals)
    core.say(OWNER, room, text="Stop")
    result = stage.finish(room)
    assert result["state"] == "lost" and [(m["seat"], m["state"]) for m in result["not_done"]] == [("w", "lost")]
    assert [spec.write for _, spec in stage.turns] == [False] and "ended as lost" in stage.prompts("w")[0]
    core.say(AGENT, room, text="I checked the files, go on", to=["w"])
    assert stage.finish(room)["state"] == "done" and stage.turns[-1][1].write


def test_a_cancelled_process_is_stopped_after_a_crash(stage, repo):
    core, killed = stage.core, []
    room = stage.team(repo, "a", "b")["room"]
    turns = by_hand(core, "a", "b")
    core.cancel(OWNER, room)
    core.finish_turn(turns["b"][0], TurnResult("cancelled"), {})  # b's process has ended, a's has not
    core.signals.clear()
    core.recover(lambda pid, started: killed.append(pid) or True)
    core.recover(lambda pid, started: killed.append(pid) or True)
    assert killed == [100 + turns["a"][0]] and core.result(OWNER, room)["state"] == "cancelled"
    before = core.db.value("SELECT deadline FROM runs")
    core.slept(100)                                               # time asleep does not count
    assert core.db.value("SELECT deadline FROM runs") >= before
