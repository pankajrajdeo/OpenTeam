"""Work that goes on by itself: after OpenTeam was stopped in the middle, for hours, in several projects, and when it is stopped."""
import subprocess
import threading
import time
from pathlib import Path

from openteam.agents.adapters import TurnResult
from openteam.engine import awake, lasting
from openteam.system.callers import OWNER
from stage import AGENT, WEB, Stage, until
from test_core import configure, home, repo, stage  # noqa: F401  fixtures


def killed(home, act):
    """OpenTeam dies while a turn is at work and starts again: what `act` did before is all there is of it."""
    stage = Stage(home)
    turn = stage.core.claim()
    spec = stage.core.prepare(turn)
    stage.core.started(turn, 100 + turn, 5.0)
    stage.core.session_named(turn, "session-1")
    act(stage, turn, spec)
    after = Stage(home)
    after.core.recover(lambda pid, started: True)
    return after


def apart(stage, repo, home, text="change it", **more):
    configure(home, repo, **more)
    stage.core.grant("site", "web", hours=1)
    return stage.core.say_in_thread(WEB, origin_ref="web:1", text=text, to=["codex"], project="site", access="write", place={})["room"]


def test_a_writer_in_a_copy_goes_on_by_itself_twice_and_then_asks(stage, repo, home):
    room = apart(stage, repo, home)

    def work(stage, turn, spec):
        Path(spec["cwd"], "half.py").write_text("x")
        for key, command, state in (("1", "git push origin x", "done"), ("2", "sleep 100", "running")):
            stage.core.steps.record(turn, {"key": key, "kind": "command", "state": state, "detail": {"command": command}})
    for _ in range(2):
        after = killed(home, act=work)
        assert after.core.db.one("SELECT state, session_id FROM turns") == {"state": "queued", "session_id": "session-1"}
        assert after.core.db.value("SELECT DISTINCT state FROM steps WHERE title='command' AND detail LIKE '%sleep%'") == "stopped"
    after = killed(home, act=work)
    question = after.core.result(OWNER, room)["questions"][0]["text"]
    assert "third time" in question and "half.py" in question
    after.core.say(WEB, room, text="Go on")
    after.start()
    try:
        assert after.finish(room)["state"] == "done" and len(after.turns) == 1
        prompt = after.prompts("codex")[0]
        assert "You were interrupted" in prompt and "do not run them again:\n- `git push origin x`" in prompt and "you go on" in prompt
    finally:
        after.stop()


def test_what_may_have_gone_out_is_never_sent_again_without_the_person(stage, repo, home):
    room = apart(stage, repo, home)
    after = killed(home, act=lambda stage, turn, spec: stage.core.steps.record(turn, {"key": "1", "kind": "command", "detail": {"command": "git push origin x"}}))
    result = after.core.result(OWNER, room)
    assert result["state"] == "needs_input" and "git push origin x" in result["questions"][0]["text"] and after.core.claim() is None
    after.core.say(WEB, room, text="Stop")
    assert after.core.result(OWNER, room)["state"] == "lost" and after.core.claim() is None


def test_places_are_shared_out_between_projects_and_the_rest_waits_in_line(stage, repo, home, tmp_path):
    configure(home, repo, limits={"parallel_turns": 4})
    core, other = stage.core, tmp_path / "other"
    other.mkdir()
    first = [stage.team(repo, "a", "b")["room"], stage.team(repo, "a", "b")["room"]]
    late = stage.team(other, "a")["room"]

    def claims():
        out = []
        while turn := core.claim():
            core.signals[turn] = threading.Event()
            out.append(core.db.value("SELECT room FROM turns WHERE id=?", turn))
        return out
    assert claims() == [first[0], late, first[1], first[0]]           # each project and each conversation in its turn, though the late one came last
    turn = next(t for t in core.room(OWNER, first[1])["turns"] if t["state"] == "queued")
    assert turn["waits"] == "Starts when one of the 4 others is done."
    waits = stage.team(repo, "c")["room"]
    assert claims() == []
    core.db.run("UPDATE runs SET deadline=? WHERE room=?", time.time() - 5, waits)
    assert next(r for r in core.recall.at_work(WEB)["at_work"] if r["run"] == core._latest(waits)["id"])["waits"] == "place"
    core.expire()                                                     # its time does not run while it only waits
    assert core.status(OWNER, waits)["state"] == "queued" and claims() == []
    core.signals.pop(core.db.value("SELECT id FROM turns WHERE room=?", late))
    assert claims() == [] and "3 others in this project" in core.room(OWNER, waits)["turns"][0]["waits"]       # that place is for another project
    core.cancel(OWNER, waits)
    assert core.status(OWNER, waits)["state"] == "cancelled"


def test_work_in_a_copy_lasts_for_the_hours_of_the_conversation(stage, repo, home):
    """Not the minutes of a turn or a run end it, but the hours that the person chose, and their word begins them anew."""
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(20) and "done"
    stage.start()
    room = apart(stage, repo, home, limits={"minutes": 0.01, "turn_minutes": 0.01, "hours": 2})
    run = lambda: stage.core.db.one("SELECT * FROM runs WHERE room=?", room)
    left = lambda: round((run()["until"] - time.time()) / 3600, 1)
    until(lambda: stage.turns)
    time.sleep(1.5)                                                  # longer than both
    assert stage.core.status(OWNER, room)["state"] == "running" and left() == 2 and stage.turns[0][1].still_s < 1
    stage.core.lasting.set_hours(WEB, room, 1)
    assert left() == 1
    stage.core.db.run("UPDATE runs SET until=until-3000, deadline=deadline-3000")
    stage.core.say(WEB, room, text="and this")
    assert left() == 1
    stage.core.db.run("UPDATE runs SET until=1, deadline=1")
    result = stage.finish(room)
    assert result["state"] == "timeout" and "The 1 hour that work may go on here without you is used up." in result["error"]
    until(lambda: not stage.core.signals)
    own = stage.core.say_in_thread(WEB, origin_ref="web:2", text="x", to=["claude"], project="site")["room"]
    assert stage.core.db.value("SELECT until FROM runs WHERE room=?", own) is None and stage.finish(own)["state"] == "timeout"


def test_stopping_one_member_leaves_the_others_at_work(stage, repo):
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(20) and f"done by {seat}"
    room = stage.start().team(repo, "a", "b")["room"]
    until(lambda: len(stage.turns) == 2)
    stage.core.cancel(WEB, room, seat="a")
    until(lambda: len(stage.core.signals) == 1)
    assert stage.core.status(OWNER, room)["state"] == "running"
    go.set()
    result = stage.finish(room)
    assert result["state"] == "done" and [a["seat"] for a in result["answers"]] == ["b"] and result["not_done"][0]["state"] == "cancelled"


def test_a_failure_that_passes_is_a_pause_and_not_the_end(stage, repo, home, monkeypatch):
    monkeypatch.setattr(lasting, "PAUSES", (0, 0, 3600))
    down = TurnResult("failed", error="API Error: 529 overloaded")
    stage.act = lambda seat, spec, tools: down if len(stage.turns) < 4 else "done"
    room = apart(stage, repo, home)
    stage.start()
    turn = until(lambda: next((t for t in stage.core.room(OWNER, room)["turns"] if t["state"] == "queued" and t["waits"]), None))
    assert len(stage.turns) == 3 and "Goes on by itself at" in turn["waits"] and "Look at what is there first" in stage.prompts("codex")[2]
    stage.core.say(WEB, room, text="try it now")
    assert stage.finish(room)["state"] == "done" and len(stage.turns) == 5        # and one for the message


def test_nobody_goes_on_when_it_is_in_vain(stage, repo, home):
    """Two times in a row without doing anything, or three times the same error."""
    room, core = stage.start().team(repo, "a")["room"], stage.core
    stage.finish(room)
    core.db.run("UPDATE messages SET at=at-100")                      # the last word of the person
    for _ in range(2):
        assert core.lasting.in_vain(room) is None
        core.db.run("INSERT INTO turns (run, room, seat, kind, round, depth, seqs, state, input_to_seq, started, ended) "
                    "SELECT run, room, seat, kind, round, depth, seqs, state, input_to_seq, started, ended FROM turns LIMIT 1")
    assert core.lasting.in_vain(room) == "it went on twice and did nothing"
    core.db.insert("steps", room=room, run=1, turn=2, seat="a", key="1", kind="command", title="ls", state="done", detail="{}", started=1)
    assert core.lasting.in_vain(room) is None
    core.db.run("UPDATE turns SET error='no such model'")
    assert core.lasting.in_vain(room) == "the same error came 3 times: no such model"


def test_the_computer_stays_awake_only_while_somebody_works(stage, repo, tmp_path, monkeypatch):
    program = tmp_path / "awake"
    program.write_text("#!/bin/sh\nexec sleep 60\n")
    program.chmod(0o700)
    monkeypatch.setattr(awake, "PROGRAM", str(program))
    keeper = awake.Awake(stage.core)
    keeper.look()
    assert keeper.process is None
    room = stage.team(repo, "a")["room"]
    keeper.look()
    first = keeper.process
    keeper.look()
    assert keeper.process is first and first.poll() is None
    stage.core.cancel(OWNER, room)
    keeper.look()
    assert keeper.process is None and first.poll() is not None
    stage.core._set("keep_awake", False)
    stage.team(repo, "a")
    keeper.look()
    assert keeper.process is None
