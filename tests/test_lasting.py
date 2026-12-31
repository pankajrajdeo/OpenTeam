"""Work that goes on by itself after OpenTeam was stopped in the middle, or after a failure, and when it is stopped."""
import threading
import time
from pathlib import Path

from openteam.agents.adapters import TurnResult
from openteam.engine import lasting, pause
from openteam.system.callers import OWNER
from stage import WEB, Stage, configure, refused, until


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


def apart(stage, repo, home, **more):
    """A writer in a copy of the project."""
    configure(home, repo, **more)
    stage.core.grant("site", "web", hours=1)
    return stage.core.say_in_thread(WEB, origin_ref="web:1", text="change it", to=["codex"], project="site", access="write", place={})["room"]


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


def test_a_turn_that_goes_round_in_circles_or_makes_very_many_calls_is_stopped_and_asked_about(stage, repo, home):
    configure(home, repo, limits={"tool_calls": 10})

    def act(seat, spec, tools):
        turn = len(stage.turns)
        for n in range({1: 3, 2: 5, 3: 12}.get(turn, 0)):
            command = {1: "npm test", 2: f"make {n}", 3: f"cat {n}"}[turn]
            tools.step({"key": f"{turn}-{n}", "kind": "command", "title": command, "state": "failed" if turn == 2 else "done",
                        "detail": {"command": command, "output": f"{n} failing in 0.{n}s" if turn == 1 else "", "exit": int(turn == 2)}})     # the time a test took is no news
        time.sleep(10) if turn < 4 else None
        return "finally"
    stage.act = act
    stage.start()
    room = stage.team(repo, "a")["room"]
    for words in ("the same thing 3 times", "last 5 steps all failed", "10 calls since you last wrote"):      # a call counts once
        question = until(lambda: stage.core.result(OWNER, room)["questions"])[0]["text"]
        assert words in question and question.endswith("Shall A go on?"), question
        stage.core.say(WEB, room, text="Stop" if words.startswith("10") else "Go on")
        until(lambda: not stage.core.result(OWNER, room)["questions"])
    assert stage.finish(room)["state"] == "cancelled" and len(stage.turns) == 3       # "Stop" is a stop, not a loss
    assert "You were interrupted: you seemed to be going in circles" in stage.prompts("a")[1] and "lets you go on" in stage.prompts("a")[1]


def test_no_further_turn_begins_while_memory_is_short_and_one_that_takes_very_much_is_asked_about(stage, repo, monkeypatch):
    monkeypatch.setattr("openteam.engine.turns.free_memory", lambda: (200 << 20, 16 << 30))
    release = threading.Event()
    stage.act = lambda seat, spec, tools: release.wait(10) and "done"
    stage.start()
    room = stage.team(repo, "a", "b")["room"]
    until(lambda: len(stage.turns) == 1)                          # one always begins
    time.sleep(1.5)
    [waiting] = [t for t in stage.core.room(OWNER, room)["turns"] if t["state"] == "queued"]
    assert len(stage.turns) == 1 and waiting["waits"] == "Starts when there is more free memory."
    monkeypatch.setattr("openteam.engine.turns.free_memory", lambda: (8 << 30, 16 << 30))
    until(lambda: len(stage.turns) == 2)
    monkeypatch.setattr("openteam.crew.stall.tree_memory", lambda pids: {pid: 20 << 30 for pid in pids})
    turn = stage.core.db.value("SELECT id FROM turns WHERE seat='a'")
    stage.core.steps.watch.memory({turn: 4242})
    question = until(lambda: stage.core.result(OWNER, room)["questions"])[0]["text"]
    assert question.startswith("A takes 20.0 GB of memory, with what it started.") and "Shall A go on" in question
    release.set()


def test_what_may_have_gone_out_is_never_sent_again_without_the_person(stage, repo, home):
    room = apart(stage, repo, home)
    after = killed(home, act=lambda stage, turn, spec: stage.core.steps.record(turn, {"key": "1", "kind": "command", "detail": {"command": "git push origin x"}}))
    result = after.core.result(OWNER, room)
    assert result["state"] == "needs_input" and "git push origin x" in result["questions"][0]["text"] and after.core.claim() is None
    after.core.say(WEB, room, text="Stop")
    assert after.core.result(OWNER, room)["state"] == "lost" and after.core.claim() is None


def test_pause_everything_stops_the_turn_and_loses_nothing_also_over_a_restart(stage, repo, home):
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(20) and "done"
    stage.start()
    room = apart(stage, repo, home)
    until(lambda: stage.turns)
    pause.pause(stage.core)
    until(lambda: not stage.core.signals)
    assert stage.core.db.one("SELECT state FROM turns") == {"state": "queued"} and stage.core.db.value("SELECT state FROM runs") == "running"
    stage.stop()
    after = Stage(home)
    after.start()
    try:
        after.core.say(WEB, room, text="and this")                    # it waits as well
        until(lambda: after.scheduler.recovered.is_set())
        assert pause.since(after.core) and not after.turns and "Paused" in after.core.turns.waits(after.core.db.one("SELECT * FROM turns ORDER BY id LIMIT 1"))
        pause.go_on(after.core)
        assert after.finish(room)["state"] == "done" and "the person paused all work" in after.prompts("codex")[0]
    finally:
        after.stop()
        go.set()                                                    # the first turn's stand-in is let go


def test_work_without_the_person_ends_after_the_hours_that_they_chose(stage, repo, home):
    """Not the minutes of a turn or a run end it, and their word begins the hours anew."""
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(20) and "done"
    stage.start()
    room = apart(stage, repo, home, limits={"minutes": 0.01, "turn_minutes": 0.01, "hours": 2})
    run = lambda: stage.core.db.one("SELECT * FROM runs WHERE room=?", room)
    left = lambda: round((run()["until"] - time.time()) / 3600, 1)
    until(lambda: stage.turns)
    begun = time.monotonic()
    until(lambda: time.monotonic() > begun + 1)                     # longer than both
    assert stage.core.status(OWNER, room)["state"] == "running" and left() == 2 and stage.turns[0][1].still_s < 1
    stage.core.lasting.set_hours(WEB, room, 1)
    stage.core.db.run("UPDATE runs SET until=until-3000, deadline=deadline-3000")
    stage.core.say(WEB, room, text="and this")
    assert left() == 1
    stage.core.db.run("UPDATE runs SET until=1, deadline=1")
    result = stage.finish(room)
    assert result["state"] == "timeout" and "The 1 hour that work may go on here without you is used up." in result["error"]
    go.set()


def test_stopping_one_member_or_an_earlier_run_leaves_the_others_at_work(stage, repo):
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
    go.clear()
    second = stage.core.say(WEB, room, text="again")["run"]
    refused("not_active", stage.core.cancel, WEB, room, run=result["run"])       # a late stop does not stop the next run
    stage.core.cancel(WEB, room, run=second)
    assert stage.finish(room)["state"] == "cancelled"
    go.set()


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


def used_up(stage, harness, seconds):
    """The login of this program is at its limit from now on, for this long."""
    stage.core._set(f"limits:{harness}:", {"hit": {"at": time.time(), "until": time.time() + seconds, "window": "Day"}})          # the stand-in tells of other limits
    return TurnResult("quota", error="usage limit reached")


def waiting(stage, room):
    return until(lambda: next((t["paused"] for t in stage.core.room(OWNER, room)["turns"] if t.get("paused")), None))


def test_a_used_up_limit_pauses_a_conversation_and_it_goes_on_once_as_the_same_member(stage, repo, home):
    """In the person's own folder too: what was allowed stays allowed, nothing more, and no other login is taken."""
    configure(home, repo)
    config = home / "config.toml"
    config.write_text(config.read_text() + f'\n[accounts.codex]\nsecond = "{home}"\n')
    stage.core.grant("site", "web", hours=1)

    def act(seat, spec, tools):
        Path(spec.cwd, "half.py").write_text("x")
        return used_up(stage, "codex", 1.5)
    stage.act = act
    room = stage.core.say_in_thread(WEB, origin_ref="web:1", text="change it", to=["codex"], project="site", access="ask")["room"]
    stage.start()
    paused = waiting(stage, room)
    assert paused["harness"] == "codex" and paused["known"] and paused["instead"] == {"name": "claude", "harness": "claude"}
    session = stage.core.db.value("SELECT session_id FROM seats")
    stage.stop()
    again = Stage(home).start()                          # OpenTeam starts anew meanwhile
    try:
        assert again.core.room(OWNER, room)["runs"][-1]["state"] == "running" and not again.turns
        assert again.finish(room)["state"] == "done"
        [(seat, spec)] = again.turns
        assert (seat, spec.account, spec.session_id, spec.write, spec.ask) == ("codex", None, session, True, True)
        assert "Look at what is there first" in spec.prompt and again.core.claim() is None
        assert [m["text"][:29] for m in again.messages(room, "notice")] == ["Paused: the limit of Codex is"]
    finally:
        again.stop()


def test_the_person_ends_the_waiting_for_a_limit(stage, repo, home):
    """With "Stop", with a new message, or with another program instead."""
    core = stage.core
    stage.act = lambda seat, spec, tools: used_up(stage, "codex", 3600) if seat == "codex" else "done"
    configure(home, repo)
    stage.start()

    def ask(n, *to, text="look"):
        return core.say_in_thread(WEB, origin_ref=f"web:{n}", text=text, to=list(to), project="site")["room"]

    def states(room):
        return [r["state"] for r in core.room(OWNER, room)["runs"]]
    for n, end in enumerate((lambda room: core.cancel(WEB, room), lambda room: ask(1, "claude", text="something else"))):
        room = ask(n, "codex")
        waiting(stage, room)
        end(room)
        assert states(room) == ["cancelled"]
    assert "You wrote something new" in stage.messages(room, "notice")[-1]["text"]
    room, before = ask(5, "codex"), stage.seats().count("codex")
    waiting(stage, room)
    core.say(WEB, room, text="and this")                 # it is tried again with it at once, in the same turn
    until(lambda: stage.seats().count("codex") == before + 2)
    assert "and this" in stage.prompts("codex")[-1] and waiting(stage, room)
    other = core.lasting.instead(WEB, room, core.room(OWNER, room)["runs"][-1]["id"], "codex")["room"]
    assert stage.finish(other)["state"] == "done" and states(room) == ["cancelled"] and "look" in stage.prompts("claude")[-1]
    room = ask(7, "codex")
    waiting(stage, room)
    stage.act = lambda seat, spec, tools: "done"
    for later in (1, 400):                               # right after it was hit the program's own numbers lag behind; later they count
        assert states(room) == ["running"]
        core.accounts._keep("codex", None, {"windows": [{"name": "Day", "used": 3, "resets_at": None}]}, "cli", began=time.time() + later)
    assert stage.finish(room)["state"] == "done"
    stage.act = lambda seat, spec, tools: used_up(stage, "codex", 3600)
    used_up(stage, "claude", 3600)
    assert "instead" not in waiting(stage, ask(6, "codex"))         # nobody else has room, and a second login of the same program is never named
