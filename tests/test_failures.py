"""What happens when a turn fails: retries, cancel, timeout and recovery after a crash."""
import json
import threading
import time

import pytest
from stage import AGENT, WEB, Stage, Tools, configure, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER


# ---- failure ----------------------------------------------------------------------------------------

def test_read_only_turn_is_retried_once_in_its_session(stage, repo):
    stage.act = lambda seat, spec, tools: TurnResult("failed", error="boom") if len(stage.turns) == 1 else "ok"
    room = stage.start().team(repo, "a")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and len(stage.turns) == 2
    assert stage.turns[1][1].session_id and "outcome is unknown" in stage.turns[1][1].prompt
    stage.act = lambda seat, spec, tools: ""
    stage.core.say(AGENT, room, text="more")
    result = stage.finish(room)
    assert result["state"] == "failed" and "empty answer" in result["error"] and len(stage.turns) == 4
    assert stage.core._seats(room)[0]["last_seq_seen"] < stage.messages(room, "ask")[1]["seq"]  # nothing was taken in


@pytest.mark.parametrize("status", ["quota", "auth"])
def test_quota_and_sign_in_errors_are_final(stage, repo, status):
    stage.act = lambda seat, spec, tools: TurnResult(status, error="no more") if seat == "a" else "ok"
    room = stage.start().team(repo, "a", "b")["room"]
    result = stage.finish(room)
    assert len(stage.turns) == 2 and result["state"] == "done"
    [left] = result["not_done"]
    assert (left["seat"], left["state"]) == ("a", "failed") and left["error"].startswith(f"{status}: ") and left["error"].endswith("no more")
    assert status in result["error"]


def test_write_turn_is_never_retried(stage, repo):
    def act(seat, spec, tools):
        assert spec.write
        (repo / "made.py").write_text("x")
        return TurnResult("failed", error="boom")
    stage.act = act
    room = stage.start().team(repo, {"harness": "claude", "write": True})["room"]
    result = stage.finish(room)
    assert result["state"] == "failed" and len(stage.turns) == 1 and "made.py" in result["notices"][-1]


def test_cancel(stage, repo):
    stage.act = lambda seat, spec, tools: time.sleep(5) or "late"
    room = stage.start().team(repo, "a", "b")["room"]
    until(lambda: len(stage.turns) == 2)
    waiter = threading.Thread(target=stage.core.wait, args=(OWNER, room, 30))
    waiter.start()
    began = time.monotonic()
    stage.core.cancel(OWNER, room)
    waiter.join(1)
    assert not waiter.is_alive() and time.monotonic() - began < 1  # woken, not polled
    until(lambda: not stage.core.signals)
    result = stage.finish(room)
    assert result["state"] == "cancelled" and result["answers"] == []
    refused("idle", stage.core.cancel, OWNER, room)
    stage.act = lambda seat, spec, tools: "ok"
    stage.core.say(AGENT, room, text="again")
    assert stage.finish(room)["state"] == "done"


def test_timeout(stage, repo, home):
    configure(home, repo, limits={"minutes": 0.01})
    stage.act = lambda seat, spec, tools: time.sleep(30) or "late"
    room = stage.start().team(repo, "a")["room"]
    result = stage.finish(room, 20)
    assert result["state"] == "timeout" and "a" in result["error"] and len(stage.turns) == 1


def test_time_asleep_does_not_count(stage, repo):
    stage.team(repo, "a")
    before = stage.core.db.value("SELECT deadline FROM runs")
    stage.core.slept(100)
    assert stage.core.db.value("SELECT deadline FROM runs") == before + 100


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
    stage.act = lambda seat, spec, tools: time.sleep(20) or "late"
    room = stage.start().team(repo, "a")["room"]
    until(lambda: stage.turns and stage.core.db.value("SELECT session_id FROM turns"))
    stage.stop()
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


def test_a_write_turn_that_the_person_gives_up_stays_lost(stage, repo):
    """The writer asked a teammate before the crash. The reply must not start it again, nor hide the loss."""
    core = stage.core
    room = stage.team(repo, {"name": "w", "harness": "claude", "write": True}, "b")["room"]
    for turn, _ in by_hand(core, "w", "b").values():
        core.finish_turn(turn, TurnResult("done", "ready"), {})
    core.signals.clear()
    core.say(AGENT, room, text="now change it")  # seats can message each other from the second request on
    turns = by_hand(core, "w", "b")
    turns["w"][1].message_teammate(to="b", text="is it safe?")
    core.signals.clear()
    core.finish_turn(turns["b"][0], TurnResult("done", "b is ready"), {})
    core.recover(lambda pid, started: True)
    stage.start()
    until(lambda: stage.turns and not core.signals)
    core.say(OWNER, room, text="Stop")
    result = stage.finish(room)
    assert result["state"] == "lost" and stage.seats() == ["b"]  # only the hand-off
    assert [(m["seat"], m["state"]) for m in result["not_done"]] == [("w", "lost")]
    core.say(AGENT, room, text="I checked the files, go on", to=["w"])
    assert stage.finish(room)["state"] == "done" and stage.turns[-1][1].write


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
    assert stage.finish(room)["state"] == "lost"
    assert [spec.write for _, spec in stage.turns] == [False] and "ended as lost" in stage.prompts("w")[0]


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
