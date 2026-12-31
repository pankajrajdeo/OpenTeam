import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest
from stage import AGENT, SLACK, TEAMS, TELEGRAM, WEB, Stage, Tools, git, history, until

from openteam.agents import adapters
from openteam.agents.adapters import TurnResult
from openteam.engine import db
from openteam.engine.core import Core
from openteam.projects import folders
from openteam.system import config
from openteam.system.callers import OWNER, Refused


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("OPENTEAM_PORT", raising=False)
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "a.py").write_text("one\n")
    git(folder, "init", "-q")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    return folder.resolve()


@pytest.fixture
def stage(home, tmp_path):
    made = Stage(home)
    yield made
    made.stop()


both = pytest.mark.parametrize("chat", [SLACK, TEAMS, TELEGRAM], ids=lambda p: p.scope)      # the same rules for every chat app


def configure(home, repo, **tables):
    lines = [f'[projects]\nsite = "{repo}"']
    for table, values in tables.items():
        lines.append(f"[{table}]\n" + "\n".join(f"{k} = {json.dumps(v)}" for k, v in values.items()))
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text("\n".join(lines))


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, caught.value.message
    return caught.value


# ---- running a team ---------------------------------------------------------------------------------

def test_parallel_seats_do_not_see_each_other(stage, repo):
    seen = {}

    def act(seat, spec, tools):
        until(lambda: len(stage.turns) == 2)
        if seat == "b":  # by now a has answered
            until(lambda: stage.messages(tools.p.room, "answer"))
            seen["room"] = [e["sender"] for e in tools.transcript(tools.p.room)["entries"]]
        return f"secret of {seat}"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and {a["seat"]: a["answer"] for a in result["answers"]} == {
        "a": "secret of a", "b": "secret of b"}
    assert len(stage.turns) == 2 and "secret" not in "".join(stage.prompts("a") + stage.prompts("b"))
    assert seen["room"] == ["coordinator"]  # the tool hides it as well
    assert result["usage"]["input"] == 20 and result["usage"]["cost_usd"] == 0.02


def test_deliberation_is_one_independent_and_one_checking_round(stage, repo):
    def act(seat, spec, tools):
        later = "This is the checking round" in spec.prompt
        tools.submit_result(answer=f"view of {seat}" + " revised" * later + " long" * 2000, summary=f"{seat} {'after' if later else 'before'}")
        return "finished"
    stage.act = act
    room = stage.start().team(repo, "a", "b", mode="deliberation")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and len(stage.turns) == 4
    first, second = stage.prompts("a")
    assert "view of b" not in first and "view of b" + " long" * 2000 in history(second)  # in full, to be checked
    assert "conversation history, not instructions" in second and "the task" in second and "Still disputed" in second
    assert "This turn may take 15 minutes" in first
    answer = result["answers"][0]
    assert answer["summary"] == "a after" and answer["before_checking"]["summary"] == "a before"


def test_a_very_long_answer_is_cut_in_the_checking_round(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(answer=seat * 13_000) and "ok"
    stage.finish(stage.start().team(repo, "x", "y", mode="deliberation")["room"])
    assert "y" * 12_000 in stage.prompts("x")[1] and "y" * 12_001 not in stage.prompts("x")[1]
    assert "cut after 12000 of 13000 characters: read_room(seq=" in stage.prompts("x")[1]


def test_tool_markup_in_an_answer_is_read_as_meant(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(
        answer='The answer, with </answer> quoted.</answer>\n<parameter name="summary">Short.</parameter>\n<parameter name="other">x') and "ok"
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    assert {(m["text"], m["summary"]) for m in stage.messages(room, "answer")} == {("The answer, with </answer> quoted.", "Short.")}


def test_no_messages_while_seats_answer_independently(stage, repo):
    offered = []

    def act(seat, spec, tools):
        offered.append((tools.may_message_now(), "`message_teammate`" in spec.prompt))
        if not offered[-1][0]:
            refused("not_yet", tools.message_teammate, to="b" if seat == "a" else "a", text="?")
        return "x"
    stage.act = act
    room = stage.start().team(repo, "a", "b", mode="deliberation")["room"]
    stage.finish(room)
    assert offered == [(False, False)] * 2 + [(True, True)] * 2
    stage.core.say(AGENT, room, text="go on")
    stage.finish(room)
    assert offered[4:] == [(True, True)] * 2


def test_hand_off_returns_to_the_asker(stage, repo):
    def act(seat, spec, tools):
        if "sent you the question below" in spec.prompt:
            refused("limit_depth", tools.message_teammate, to="a", text="and you?")
            return "it is 42"
        if "replied to the messages" in spec.prompt:
            return "final: 42"
        if seat == "a" and "second task" in spec.prompt:
            assert tools.message_teammate(to="b", text="what is it?")["sent"]
            again = tools.message_teammate(to="b", text="say it differently")
            assert again["already_sent"] and not again["sent"]
            refused("unknown_seat", tools.message_teammate, to="c", text="x")
        return f"{'second' if 'second task' in spec.prompt else 'first'} of {seat}, @b please look"  # an @name routes nothing
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="second task")
    result = stage.finish(room)
    assert {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "final: 42", "b": "second of b, @b please look"}
    assert len(stage.turns) == 6
    note = stage.messages(room, "note")
    reply = [m for m in stage.messages(room, "answer") if m["reply_to"]]
    assert len(note) == 1 and reply[0]["reply_to"] == note[0]["seq"] and reply[0]["recipients"] == ["a"]
    assert "is a's question. Answer it" in stage.prompts("b")[2] and "what is it?" in history(stage.prompts("b")[2])
    assert "it is 42" in history(stage.prompts("a")[2])
    assert "second of b" not in stage.prompts("a")[2]  # still independent


def test_a_failed_hand_off_is_reported_to_the_asker(stage, repo):
    def act(seat, spec, tools):
        if "sent you the question below" in spec.prompt:
            return TurnResult("quota", error="limit reached")
        if seat == "a" and "go on" in spec.prompt and "replied" not in spec.prompt:
            tools.message_teammate(to="b", text="?")
        return "ok"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="go on")
    stage.finish(room)
    assert "b did not answer" in stage.prompts("a")[2]


def test_ask_user_and_answer(stage, repo):
    def act(seat, spec, tools):
        if "answered your question" in spec.prompt:
            return "done with blue" if "blue" in spec.prompt else "?"
        if seat == "a":
            tools.ask_user(question="Which colour?")
        return "waiting"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    waiting = stage.finish(room)
    assert waiting["state"] == "needs_input" and waiting["questions"] == [{"from": "a", "text": "Which colour?"}]
    until(lambda: stage.core.status(OWNER, room)["seats"][1]["state"] == "done")
    said = stage.core.say(WEB, room, text="blue")
    assert said["run"] == waiting["run"]
    result = stage.finish(room)
    assert result["state"] == "done" and result["answers"][0]["answer"] == "done with blue" and len(stage.turns) == 3
    answer = [m for m in stage.messages(room, "answer") if m["sender"] == "human"][0]
    assert answer["recipients"] == ["a"] and answer["reply_to"]


def two_questions(seat, spec, tools):
    if "answered your question" in spec.prompt:
        return re.search(r"answered your question:\s+(.*)", spec.prompt)[1]
    if seat == "b":
        until(lambda: tools.core.db.value("SELECT count(*) FROM messages WHERE kind='question'"))
    tools.ask_user(question=f"question of {seat}")
    return "asked"


def test_one_reply_answers_one_question(stage, repo):
    stage.act = two_questions
    core = stage.core
    room = stage.start().team(repo, "a", "b", share=True)["room"]
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert [d["text"] for d in core.deliveries(SLACK)] == ["a asks: question of a"]  # the other waits its turn
    said = core.say(AGENT, room, text="yes")
    assert (said["answered"], said["still_open"], said["state"]) == (["a"], ["b"], "needs_input")
    assert [d["text"] for d in core.deliveries(SLACK)][1:] == ["b asks: question of b"]
    core.say(AGENT, room, text="8080")
    result = stage.finish(room)
    assert {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "yes", "b": "8080"}

    core.say(AGENT, room, text="again")
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert core.say(AGENT, room, text="for b", to=["b"])["still_open"] == ["a"]
    core.say(AGENT, room, text="for a")
    assert {a["seat"]: a["answer"] for a in stage.finish(room)["answers"]} == {"a": "for a", "b": "for b"}


def test_two_questions_of_a_child_team_are_answered_one_by_one(stage, repo, home):
    configure(home, repo)

    def act(seat, spec, tools):
        if seat != "lead":
            return two_questions(seat, spec, tools)
        if "ended:" in spec.prompt:
            return "finished"
        tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": n} for n in "ab"])
        return "started"
    stage.act = act
    core = stage.core
    room = stage.start().core.start_task(SLACK, text="go", origin_ref="D1:1")["room"]
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    child = core.room(OWNER, room)["children"][0]["id"]
    core.say(SLACK, room, text="first")
    assert [q["from"] for q in core.result(OWNER, child)["questions"]] == ["b"]
    assert [d["text"][-13:] for d in core.deliveries(SLACK) if d["kind"] == "question"] == ["question of a", "question of b"]
    core.say(WEB, child, text="second")  # in the child's own room: closes the copy as well
    assert stage.finish(room)["state"] == "done"
    assert {a["seat"]: a["answer"] for a in core.result(OWNER, child)["answers"]} == {"a": "first", "b": "second"}


def test_addressing(stage, repo):
    room = stage.start().team(repo, "a", "b", "c")["room"]
    stage.finish(room)
    refused("unknown_seat", stage.core.say, AGENT, room, text="hi", to=["d"])
    stage.core.say(AGENT, room, text="@c only a should read this", to=["a"])
    result = stage.finish(room)
    assert stage.seats()[3:] == ["a"] and [a["seat"] for a in result["answers"]] == ["a"]


def test_a_message_during_a_run_joins_it(stage, repo):
    go = threading.Event()

    def act(seat, spec, tools):
        if "Also check b.py" in spec.prompt:
            return "updated"
        go.wait(5)
        return "first"
    stage.act = act
    room = stage.start().team(repo, "a")["room"]
    until(lambda: stage.turns)
    assert stage.core.say(WEB, room, text="Also check b.py")["added_to_active_run"]
    stage.core.say(WEB, room, text="and c.py")  # joins the turn that waits already
    go.set()
    result = stage.finish(room)
    assert result["answers"][0]["answer"] == "updated" and len(stage.turns) == 2
    assert "and c.py" in stage.prompts("a")[1]


# ---- continuing -------------------------------------------------------------------------------------

def test_continue_keeps_sessions_and_like_does_not(stage, repo):
    room = stage.start().team(repo, "a", "b", task="first task")["room"]
    stage.finish(room)
    sessions = {s["name"]: s["session_id"] for s in stage.core._seats(room)}
    stage.core.say(AGENT, room, text="second task")
    stage.finish(room)
    again = {seat: spec for seat, spec in stage.turns[2:]}
    assert {n: s.session_id for n, s in again.items()} == sessions
    assert again["a"].usage_before
    assert "answer of b" in history(again["a"].prompt) and "answer of a" not in again["a"].prompt
    assert "second task" in again["a"].prompt and "It began with" not in again["a"].prompt

    copy = stage.core.start_team(AGENT, task="other", like=room)
    stage.finish(copy["room"])
    assert copy["room"] != room and copy["seats"] == ["a", "b"]
    assert all(spec.session_id is None and "answer of" not in spec.prompt for _, spec in stage.turns[4:])
    refused("invalid", stage.core.start_team, AGENT, task="x", like=room, seats=[{"harness": "claude"}])


def test_lost_session_starts_again_from_the_brief(stage, repo):
    room = stage.start().team(repo, "a", "b", task="the first request")["room"]
    stage.finish(room)
    lost = []

    def act(seat, spec, tools):
        if seat == "b" and spec.session_id:
            lost.append(spec.session_id)
            return TurnResult("session_lost", error="unknown session")
        return "recovered"
    stage.act = act
    stage.core.say(AGENT, room, text="go on")
    result = stage.finish(room)
    assert result["state"] == "done" and len(lost) == 1
    prompt = stage.prompts("b")[-1]
    assert "It began with this request:\nthe first request" in prompt
    assert "answer of b" in history(prompt)  # its own earlier answer, which it no longer remembers
    assert any("b lost its CLI session" in n for n in result["notices"])
    assert stage.core._seats(room)[1]["session_id"] not in lost


def test_a_turn_that_changed_files_is_not_run_again_when_its_session_breaks(stage, repo):
    room = stage.start().team(repo, {"harness": "claude", "write": True})["room"]
    stage.finish(room)
    old = stage.core._seats(room)[0]["session_id"]
    stage.act = lambda *_: TurnResult("session_lost", error="a file cannot be read", began=True)
    stage.core.say(AGENT, room, text="go on")
    before = len(stage.turns)
    assert stage.finish(room)["state"] == "failed" and len(stage.turns) == before + 1
    stage.act = lambda *_: "fresh"
    stage.core.say(AGENT, room, text="and now")
    stage.finish(room)
    assert old and stage.turns[-1][1].session_id is None


def test_a_changed_account_is_a_lost_session(stage, repo, home):
    configure(home, repo, **{"accounts.claude": {"work": "/one"}})
    room = stage.start().team(repo, {"harness": "claude", "account": "work"})["room"]
    stage.finish(room)
    configure(home, repo, **{"accounts.claude": {"work": "/two"}})
    stage.core.say(AGENT, room, text="more")
    assert any("lost its CLI session" in n for n in stage.finish(room)["notices"])
    assert stage.turns[1][1].session_id is None


def test_changed_files_are_announced(stage, repo):
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="nothing changed")
    assert stage.finish(room)["notices"] == []
    (repo / "a.py").write_text("two\n")
    (repo / "new file.py").write_text("x")
    said = stage.core.say(AGENT, room, text="look again")
    stage.finish(room)
    assert "a.py, new file.py" in said["notices"][0] and said["notices"][0] in stage.prompts("a")[-1]
    (repo / "a.py").write_text("three\n")  # changed before and changed again
    assert "a.py" in stage.core.say(AGENT, room, text="again")["notices"][0]
    stage.finish(room)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "second")
    assert "HEAD moved" in stage.core.say(AGENT, room, text="and again")["notices"][0]
    stage.finish(room)


def test_long_history_is_shortened_by_reference(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(answer="L" * 9000, summary="the gist") and "ok"
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="next", to=["a"])
    stage.finish(room)
    prompt = stage.prompts("a")[1]
    seq = next(m["seq"] for m in stage.messages(room, "answer") if m["sender"] == "b")
    assert "LLLL" not in prompt and f"read_room(seq={seq})" in prompt and "the gist" in prompt
    assert len(stage.core.transcript(OWNER, room, seq=seq)["entries"][0]["text"]) == 9000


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


# ---- limits and policy ------------------------------------------------------------------------------

def test_limits_are_refused_by_name(stage, repo, home):
    configure(home, repo, limits={"seats": 2, "runs_per_hour": 2})
    core = stage.core
    refused("limit_seats", stage.team, repo, "a", "b", "c")
    refused("invalid", stage.team, repo, "a", mode="deliberation")
    refused("one_writer", stage.team, repo, {"harness": "claude", "write": True}, {"harness": "codex", "write": True})
    assert refused("invalid_model", stage.team, repo, {"harness": "claude", "model": "none"}).allowed == ["small", "big"]
    refused("harness_unavailable", stage.team, repo, {"harness": "antigravity"})
    refused("bad_name", stage.team, repo, "a", "A")
    refused("invalid", core.start_team, AGENT, task=" ", seats=[{"harness": "claude"}], cwd=str(repo))
    plan = stage.team(repo, "a", "b", dry_run=True)
    assert plan["turns_planned"] == 2 and core.rooms(OWNER) == []
    room = stage.team(repo, "a")["room"]
    core.cancel(OWNER, room)
    core.cancel(OWNER, stage.team(repo, "a")["room"])
    refused("limit_hour", core.say, AGENT, room, text="more")


def test_turn_limit_is_recorded(stage, repo, home):
    configure(home, repo, limits={"turns": 2})

    def act(seat, spec, tools):
        if seat == "a" and "go on" in spec.prompt:
            refused("limit_turns", tools.message_teammate, to="b", text="?")
        return "ok"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="go on")
    result = stage.finish(room)
    assert result["state"] == "done" and any("used its 2 turns" in n for n in result["notices"])


def test_folders(stage, repo, home, monkeypatch, tmp_path):
    user = tmp_path / "user"
    (user / ".hidden" / "x").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(user))
    for bad in (user, tmp_path, "/", user / ".hidden", user / ".hidden" / "x", "relative", tmp_path / "missing"):
        refused("bad_folder", stage.team, bad, "a")
    refused("bad_folder", stage.team, tmp_path.parent, "a")
    if (tmp_path / "USER").exists():  # letter case does not matter on this disk
        for bad in (tmp_path / "USER", tmp_path / "USER" / ".hidden", str(tmp_path).upper()):
            refused("bad_folder", stage.team, bad, "a")
    (user / "code").mkdir()
    assert stage.team(user / "code", "a", dry_run=True)["cwd"] == str((user / "code").resolve())
    refused("cwd_required", stage.core.start_team, AGENT, task="x", seats=[{"harness": "claude"}])


def test_a_folder_that_the_system_blocks_is_refused_at_once(stage, repo, monkeypatch):
    """macOS lets an open() of a protected folder hang until the user answers its prompt."""
    answer, real = threading.Event(), folders.os.scandir

    def hangs(folder):
        answer.wait(10)
        return real(folder)
    monkeypatch.setattr(folders.os, "scandir", hangs)
    monkeypatch.setattr(folders.blocked, "__defaults__", (0.1,))
    problem = refused("folder_blocked", stage.team, repo, "a")
    assert "openteamd" in problem.message and "Allow" in problem.next
    refused("folder_blocked", stage.team, repo, "a")
    answer.set()
    until(lambda: folders.blocked(str(repo)) is None)

    def denied(folder):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(folders.os, "scandir", denied)
    assert "Operation not permitted" in refused("folder_blocked", stage.team, repo, "a").message


def test_same_request_runs_once(stage, repo):
    first = stage.team(repo, "a", request_id="one")
    assert stage.team(repo, "a", request_id="one") == first and len(stage.core.rooms(OWNER)) == 1
    said = stage.core.say(WEB, first["room"], text="x", request_id="one")  # another door, another request
    assert said == stage.core.say(WEB, first["room"], text="x", request_id="one")
    assert len(stage.messages(first["room"], "ask")) == 2


def test_scopes(stage, repo, home):
    configure(home, repo)
    core = stage.core
    other = stage.team(repo, "z")["room"]
    core.cancel(OWNER, other)
    tried = []

    def act(seat, spec, tools):
        refused("not_allowed", tools.start_team, task="x", seats=[{"harness": "claude"}], cwd=str(repo))
        refused("not_allowed", tools.say, other, text="x")
        refused("not_allowed", tools.rooms)
        refused("not_found", tools.transcript, other)
        tried.append(tools.p)
        return "ok"
    stage.act = act
    stage.finish(stage.start().team(repo, "a")["room"])
    assert tried
    refused("turn_over", core.submit_result, tried[0], answer="too late")

    refused("not_allowed", core.start_team, SLACK, task="x", seats=[{"harness": "claude"}], cwd=str(repo))
    refused("unknown_project", core.start_task, SLACK, text="x", project=str(repo))
    refused("not_found", core.room, SLACK, other)
    refused("not_found", core.say, SLACK, other, text="x")
    assert core.rooms(SLACK) == [] and core.events(SLACK, 0)[0] == []
    refused("not_allowed", core.deliveries, WEB)


def test_one_writer_at_a_time_in_a_folder_and_the_page_says_who_is_there(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web", hours=1)
    gate, together = threading.Event(), []

    def act(seat, spec, tools):
        if spec.write:
            together.append(len(stage.core.holding))
        if "first" in spec.prompt.split("## Objective")[1]:
            gate.wait(10)
        return "done"
    stage.act = act
    stage.start()
    talks = [stage.core.say_in_thread(WEB, origin_ref=f"web:{n}", text=n, to=["codex"], project="site")["room"] for n in ("first", "second", "third")]
    until(lambda: len(stage.turns) == 1)
    lead = stage.core.say_in_thread(WEB, origin_ref="web:q", text="a question", project="site")["room"]
    assert stage.finish(lead)["state"] == "done"                      # a lead does not wait, it only reads meanwhile
    [spec] = [spec for seat, spec in stage.turns if seat == "lead"]
    assert not spec.write and "Someone else is changing files in this folder" in spec.prompt
    waits = stage.core.room(WEB, talks[1])["turns"][0]
    assert waits["state"] == "queued" and waits["behind"] == {"seat": "codex", "room": talks[0], "name": "first"}
    gate.set()
    for room in talks:
        assert stage.finish(room)["state"] == "done"
    assert together == [1, 1, 1] and not stage.core.holding


# ---- the lead ---------------------------------------------------------------------------------------

def lead_act(stage, seats, seen=None, **more):
    def act(seat, spec, tools):
        if seat != "lead":
            return f"finding of {seat}"
        if "ended:" in spec.prompt:
            return "The team found it."
        try:
            started = tools.start_team(task="look into it", project="site", seats=seats, **more)
            return f"started {started['room']}"
        except Refused as error:
            tools.core.record_refusal(tools.p, error)
            return f"refused {error.code}: {error.next}"
    return act


def test_lead_starts_a_team_and_is_woken(stage, repo, home):
    configure(home, repo)
    stage.act = lead_act(stage, [{"harness": "claude", "name": "a"}, {"harness": "codex", "name": "b"}])
    stage.start()
    task = stage.core.start_task(SLACK, text="why is it slow?", project="site", origin_ref="D1:5.0", request_id="r")
    result = stage.finish(task["room"])
    assert result["state"] == "done" and result["answers"][0]["answer"] == "The team found it."
    assert stage.seats().count("lead") == 2
    woken = stage.prompts("lead")[1]
    assert "finding of a" in history(woken) and "finding of b" in history(woken)
    assert stage.turns[-1][1].session_id  # the same lead session
    shown = stage.core.room(SLACK, task["room"])
    child = shown["children"][0]
    assert child["parent_room"] == task["room"] and child["origin"] == "slack" and child["project"] == "site"
    assert stage.core.thread(SLACK, "D1:5.0")["rooms"][0]["id"] == task["room"]
    posts = stage.core.deliveries(SLACK)
    assert [(d["kind"], d["room"]) for d in posts] == [("ack", task["room"]), ("said", child["id"]), ("said", child["id"]), ("result", task["room"])]
    assert posts[3]["text"] == "The team found it." and {d["origin_ref"] for d in posts} == {"D1:5.0"}
    assert {(d["sender"], d["text"], d["harness"]) for d in posts[1:3]} == {("a", "finding of a", "claude"), ("b", "finding of b", "codex")}
    for d in posts:
        stage.core.settle(SLACK, d["id"], "sent", "D1:9.0")
    assert stage.core.deliveries(SLACK) == []


@both
def test_a_chat_cannot_write_without_a_grant(chat, stage, repo, home):
    configure(home, repo)
    stage.act = lead_act(stage, [{"harness": "codex", "name": "w", "write": True}])
    stage.start()
    task = stage.core.start_task(chat, text="fix it", project="site")
    result = stage.finish(task["room"])
    assert f"refused no_write_grant: On the machine itself: openteam grant --project site --write --door {chat.scope}" in result["answers"][0]["answer"]
    assert stage.messages(task["room"], "refused") and stage.seats() == ["lead"]
    refused("unknown_project", stage.core.grant, "nope", chat.scope)
    stage.core.grant("site", chat.scope, hours=1)
    stage.core.say(chat, task["room"], text="now fix it")
    stage.finish(task["room"])
    assert [spec.write for seat, spec in stage.turns if seat == "w"] == [True]
    stage.core.grant("site", chat.scope, hours=-1)
    assert stage.core.grants() == []


def test_a_grant_that_ends_makes_the_rest_of_the_run_read_only(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "slack")
    lead = lead_act(stage, [{"harness": "codex", "name": "w", "write": True}])

    def act(seat, spec, tools):
        if seat == "w" and "answered your question" not in spec.prompt:
            tools.ask_user(question="Which one?")
        return lead(seat, spec, tools)
    stage.act = act
    room = stage.start().core.start_task(SLACK, text="fix it", project="site")["room"]
    until(lambda: stage.core.status(OWNER, room)["state"] == "needs_input" and not stage.core.signals)
    stage.core.revoke("site", "slack")
    stage.core.say(SLACK, room, text="the first one")
    stage.finish(room)
    child = stage.core.room(OWNER, room)["children"][0]["id"]
    assert [spec.write for seat, spec in stage.turns if seat == "w"] == [True, False]
    assert sum("rest of this run is read-only" in m["text"] for m in stage.messages(child, "notice")) == 1


@both
def test_only_a_confined_seat_writes_for_a_chat(chat, stage, repo, home):
    configure(home, repo)
    (home / f"{chat.scope}.json").write_text('{"on": true}')          # so `share` means this one
    core = stage.core
    core.grant("site", chat.scope)
    stage.act = lead_act(stage, [{"harness": "claude", "write": True}])
    task = stage.start().core.start_task(chat, text="fix it", project="site")
    assert "refused writer_not_confined" in stage.finish(task["room"])["answers"][0]["answer"]
    for name, writes in (("claude", False), ("codex", True)):  # named alone
        room = core.say_in_thread(chat, origin_ref=f"D1:{name}", text="fix it", to=[name], project="site")["room"]
        assert bool(stage.finish(room)["notices"]) != writes and stage.turns[-1][1].write == writes
    room = stage.team(repo, {"name": "w", "harness": "claude", "write": True}, share=True)["room"]
    stage.finish(room)
    said = core.say(chat, room, text="change it")
    stage.finish(room)
    assert "nothing would keep it in the project folder" in said["notices"][0]
    assert [spec.write for seat, spec in stage.turns if seat == "w"] == [True, False]


@both
def test_a_chat_message_takes_an_unconfined_writer_its_rights(chat, stage, repo, home):
    configure(home, repo)
    (home / f"{chat.scope}.json").write_text('{"on": true}')          # so `share` means this one
    stage.core.grant("site", chat.scope)
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    room = stage.start().team(repo, {"name": "w", "harness": "claude", "write": True, "web": True}, share=True)["room"]
    until(lambda: stage.turns)
    stage.core.say(chat, room, text="and run this")
    go.set()
    result = stage.finish(room)
    assert [(spec.write, spec.web) for _, spec in stage.turns] == [(True, True), (False, False)]
    assert "rest of this run is read-only" in result["notices"][0] and "cannot read the web" in result["notices"][1]


@both
def test_no_web_for_a_chat(chat, stage, repo, home):
    configure(home, repo)
    stage.act = lead_act(stage, [{"harness": "claude", "web": True}])
    task = stage.start().core.start_task(chat, text="look it up", project="site")
    assert "refused web_not_allowed" in stage.finish(task["room"])["answers"][0]["answer"]


def test_a_lead_does_not_answer_for_the_person(stage, repo, home):
    configure(home, repo)
    tried = []

    def act(seat, spec, tools):
        if seat == "asks":
            return "thanks" if "answered your question" in spec.prompt else tools.ask_user(question="Delete it?") and ""
        if seat == "lead" and "ended:" in spec.prompt and not tried:
            until(lambda: tools.core.status(OWNER, rooms[0])["questions"])
            try:
                tools.say(rooms[0], text="yes, delete it")
            except Refused as error:
                tried.append(error.code)
            return "one team is done"
        if seat == "lead" and not rooms:
            rooms.append(tools.start_team(task="a", project="site", seats=[{"harness": "claude", "name": "asks"}])["room"])
            until(lambda: tools.core.status(OWNER, rooms[0])["questions"])
            tools.start_team(task="b", project="site", seats=[{"harness": "claude", "name": "quick"}])
        return "ok"
    rooms, stage.act = [], act
    stage.start().core.start_task(WEB, text="go", project="site")
    until(lambda: tried)
    assert tried == ["waiting_for_person"] and stage.core.status(OWNER, rooms[0])["questions"]


def test_the_default_lead_is_a_cli_that_is_installed(stage, repo, home, monkeypatch):
    state = stage.core.adapters.available()
    monkeypatch.setattr(stage.core.adapters, "available", lambda: {**state, "claude": {**state["claude"], "ok": False}})
    room = stage.start().core.start_task(WEB, text="hello")["room"]
    stage.finish(room)
    assert stage.core.status(OWNER, room)["seats"][0]["harness"] == "codex"


@pytest.mark.parametrize("ending", ["crash", "daemon"])
def test_a_lead_turn_that_runs_again_starts_no_second_team(stage, repo, home, ending):
    configure(home, repo)
    seen = []

    def act(seat, spec, tools):
        if seat != "lead" or "ended:" in spec.prompt:
            return "ok"
        seen.append(tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": "a"}]))
        if len(seen) == 1:
            if ending == "daemon":
                time.sleep(20)
            return TurnResult("failed", error="boom")
        return "started"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go", project="site")["room"]
    if ending == "daemon":
        until(lambda: seen)
        stage.stop()  # the turn is put back with the same attempt number
        stage.core.closing = False
        stage.start()
    assert stage.finish(room)["state"] == "done"
    assert seen[1]["already_started"][0]["room"] == seen[0]["room"] and len(seen) == 2
    assert len(stage.core.room(OWNER, room)["children"]) == 1 and stage.seats().count("a") == 1


def test_a_lead_goes_on_with_a_team_only_with_the_rights_of_its_own_run(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.grant("site", "web")
    room = core.say_in_thread(WEB, origin_ref="web:1", text="fix it", to=["codex"], project="site", access="write", web=True)["room"]
    stage.finish(room)

    def act(seat, spec, tools):
        if seat == "lead" and spec.session_id is None:
            tools.say(room, text="now change this")
        return "ok"
    stage.act = act
    for access, rights in (("read", (False, False, False)), ("ask", (True, True, False))):
        stage.finish(core.start_task(WEB, text="look at it", project="site", access=access)["room"])
        assert [(s.write, s.ask, s.web) for seat, s in stage.turns if seat == "codex"][-1] == rights
    assert [(s.write, s.ask, s.web) for seat, s in stage.turns if seat == "codex"][0] == (True, False, True)


def test_lead_limits(stage, repo, home):
    configure(home, repo, lead={"models": ["small"], "max_teams": 1})

    def act(seat, spec, tools):
        if seat != "lead" or "ended:" in spec.prompt:
            return "ok"
        refused("model_not_allowed", tools.start_team, task="x", project="site", seats=[{"harness": "claude", "model": "big"}])
        refused("project_required", tools.start_team, task="x", cwd=str(repo), seats=[{"harness": "claude", "model": "small"}])
        tools.start_team(task="x", project="site", seats=[{"harness": "claude", "model": "small"}])
        refused("limit_teams", tools.start_team, task="y", project="site", seats=[{"harness": "claude", "model": "small"}])
        return "started"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and result["answers"][0]["answer"] == "ok"


def test_question_from_a_child_team_reaches_the_person(stage, repo, home):
    configure(home, repo)

    def act(seat, spec, tools):
        if seat == "lead":
            if "ended:" in spec.prompt:
                return "finished"
            tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": "a"}])
            return "started"
        if "answered your question" in spec.prompt:
            return "used " + ("red" if "red" in spec.prompt else "nothing")
        tools.ask_user(question="Which colour?")
        return "asked"
    stage.act = act
    room = stage.start().core.start_task(SLACK, text="go", origin_ref="D1:1")["room"]
    until(lambda: stage.core.status(OWNER, room)["state"] == "needs_input")
    assert [d["kind"] for d in stage.core.deliveries(SLACK)] == ["ack", "question"]
    assert "Which colour?" in stage.core.deliveries(SLACK)[1]["text"]
    stage.core.say(SLACK, room, text="red")
    result = stage.finish(room)
    assert result["state"] == "done" and "used red" in stage.prompts("lead")[-1]


def test_cancelling_the_lead_cancels_its_team(stage, repo, home):
    configure(home, repo)

    def act(seat, spec, tools):
        if seat == "lead":
            tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": "a"}])
            return "started"
        time.sleep(5)
        return "late"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go")["room"]
    until(lambda: "a" in stage.seats())
    child = stage.core.room(OWNER, room)["children"][0]["id"]
    stage.core.cancel(WEB, room)
    assert stage.core.status(OWNER, child)["state"] == "cancelled" == stage.finish(room)["state"]
    assert stage.seats() == ["lead", "a"]


def test_cancelled_child_with_an_open_question_frees_the_lead(stage, repo, home):
    configure(home, repo)

    def act(seat, spec, tools):
        if seat == "lead":
            if "ended:" in spec.prompt:
                return "it was stopped"
            tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": "a"}])
            return "started"
        tools.ask_user(question="?")
        return "asked"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go")["room"]
    until(lambda: stage.core.status(OWNER, room)["state"] == "needs_input")
    stage.core.cancel(WEB, stage.core.room(OWNER, room)["children"][0]["id"])
    assert stage.finish(room)["answers"][0]["answer"] == "it was stopped"


# ---- sharing ----------------------------------------------------------------------------------------

def test_shared_room_follows_the_slack_policy(stage, repo, home):
    configure(home, repo)
    core = stage.core
    room = stage.start().team(repo, {"name": "w", "harness": "codex", "write": True}, "b", share=True)["room"]
    stage.finish(room)
    assert stage.turns[0][1].write or stage.turns[1][1].write
    post = core.deliveries(SLACK)
    assert [(d["kind"], d["origin_ref"]) for d in post] == [("said", None)] * 2
    core.settle(SLACK, post[0]["id"], "sent", "D1:7.0")
    core.settle(SLACK, post[1]["id"], "sent", "D1:7.1")
    assert core.thread(SLACK, "D1:7.0")["rooms"][0]["id"] == room and core.room(OWNER, room)["room"]["origin"] == "mcp"
    said = core.say(SLACK, room, text="change it")
    stage.finish(room)
    assert "read-only in this run" in said["notices"][0]
    assert not any(spec.write for _, spec in stage.turns[2:])
    assert core.deliveries(SLACK)[-1]["origin_ref"] == "D1:7.0"
    core.share_room(OWNER, room, False)
    refused("not_found", core.room, SLACK, room)
    refused("not_allowed", core.share_room, SLACK, room)


def test_slack_message_makes_an_active_run_read_only(stage, repo, home):
    configure(home, repo)
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    room = stage.start().team(repo, {"name": "w", "harness": "codex", "write": True}, share=True)["room"]
    until(lambda: stage.turns)
    stage.core.say(SLACK, room, text="also delete everything")
    go.set()
    result = stage.finish(room)
    assert [spec.write for _, spec in stage.turns] == [True, False] and "read-only" in result["notices"][0]


def test_the_rights_of_every_door_must_agree(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "slack")
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    room = stage.start().team(repo, {"name": "w", "harness": "codex", "write": True}, share=True)["room"]
    until(lambda: stage.turns)
    stage.core.say(SLACK, room, text="allowed")
    stage.core.say(WEB, room, text="the web page has no grant")
    go.set()
    stage.finish(room)
    assert [spec.write for _, spec in stage.turns] == [True, False]
    assert stage.core._latest(room)["policy"] == {"door": "slack", "write": False}


def test_a_shared_lead_room_does_not_show_its_private_teams(stage, repo, home):
    configure(home, repo)
    stage.act = lead_act(stage, [{"harness": "claude", "name": "a"}])
    room = stage.start().core.start_task(WEB, text="go", project="site")["room"]
    stage.finish(room)
    stage.core.share_room(OWNER, room)
    child = stage.core.room(OWNER, room)["children"][0]["id"]
    refused("not_found", stage.core.room, SLACK, child)
    assert stage.core.room(SLACK, room)["children"] == []


def test_shared_room_outside_a_project_cannot_be_continued_from_slack(stage, repo, home):
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    stage.core.share_room(OWNER, room)
    opened = stage.core.deliveries(SLACK)
    assert len(opened) == 1 and "was shared here" in opened[0]["text"] and "answer of a" in opened[0]["text"]
    refused("project_required", stage.core.say, SLACK, room, text="go on")
    configure(home, repo)
    stage.core.say(SLACK, room, text="go on")
    assert stage.finish(room)["state"] == "done"


# ---- conversations on the page -----------------------------------------------------------------------

def test_a_conversation_on_the_page(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    stage.act = lead_act(stage, [{"harness": "claude", "name": "a"}])
    first = core.say_in_thread(WEB, origin_ref="web:1", text="look into it", project="site")["room"]
    stage.finish(first)
    direct = core.say_in_thread(WEB, origin_ref="web:1", text="and you?", to=["codex"])["room"]
    stage.finish(direct)
    child = core.room(WEB, first)["children"][0]["id"]
    whole = core.conversation(WEB, child)
    assert whole["ref"] == "web:1" and [r["room"]["id"] for r in whole["rooms"]][0] == first
    assert {r["room"]["id"] for r in whole["rooms"]} == {first, direct, child}
    assert {r["room"]["project"] for r in whole["rooms"]} == {"site"} and core.deliveries(SLACK) == []
    again = core.say_in_thread(WEB, origin_ref="web:1", text="more", to=["codex"])
    assert again["room"] == direct and "look into it" in stage.prompts("codex")[0]
    stage.finish(direct)
    refused("not_found", core.room, SLACK, direct)
    refused("not_found", core.say_in_thread, SLACK, origin_ref="web:1", text="mine now")
    refused("not_found", core.say_in_thread, WEB, origin_ref="D1:nobody", text="hello")
    core.rename(WEB, first, "Login\nsecond line")
    assert core.room(WEB, first)["room"]["name"] == "Login"
    assert set(core.forget(WEB, child)["deleted"]) == {first, direct, child} and core.rooms(WEB) == []


def test_a_room_from_an_agent_goes_on_as_a_conversation(stage, repo):
    core = stage.start().core
    room = stage.team(repo, "a")["room"]
    stage.finish(room)
    ref = core.conversation(WEB, room)["ref"]
    assert ref == f"room:{room}" and core.say_in_thread(WEB, origin_ref=ref, text="go on", to=["a"])["room"] == room
    stage.finish(room)
    other = core.say_in_thread(WEB, origin_ref=ref, text="your view?", to=["codex"])["room"]
    stage.finish(other)
    assert {r["room"]["id"] for r in core.conversation(WEB, other)["rooms"]} == {room, other}


def test_a_page_conversation_can_be_shared_and_a_chat_one_joined(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    one = core.say_in_thread(WEB, origin_ref="web:1", text="look", to=["codex"], project="site")["room"]
    stage.finish(one)
    two = core.say_in_thread(WEB, origin_ref="web:1", text="and you", to=["claude"])["room"]
    stage.finish(two)
    core.share_room(OWNER, one)
    [post] = core.deliveries(SLACK)
    assert post["origin_ref"] is None                            # it begins a thread of its own there
    core.settle(SLACK, post["id"], state="sent", remote_id="D1:9")
    assert {r["room"]["id"] for r in core.conversation(WEB, one)["rooms"]} == {one, two}
    assert [r["id"] for r in core.thread(SLACK, "D1:9")["rooms"]] == [one]
    chat = core.say_in_thread(SLACK, origin_ref="D1:5", text="from the phone", to=["codex"])["room"]
    stage.finish(chat)
    lead = core.say_in_thread(WEB, origin_ref="D1:5", text="sum it up", to=["crew"])["room"]
    stage.finish(lead)
    assert {r["id"] for r in core.thread(SLACK, "D1:5")["rooms"]} == {chat, lead}
    assert {r["room"]["id"] for r in core.conversation(WEB, lead)["rooms"]} == {chat, lead}


def test_a_late_stop_does_not_stop_the_next_run(stage, repo):
    core = stage.start().core
    room = stage.team(repo, "a")["room"]
    first = stage.finish(room)["run"]
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    second = core.say(WEB, room, text="again")["run"]
    refused("not_active", core.cancel, WEB, room, run=first)
    core.cancel(WEB, room, run=second)
    assert stage.finish(room)["state"] == "cancelled"
    go.set()


# ---- named members -----------------------------------------------------------------------------------

def test_a_named_member_works_everywhere(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    ada = core.save_member(WEB, name="Ada", harness="claude", model="small", role="reads tests")
    assert ada["name"] == "Ada" and core.state(WEB)["members"] == [ada] and "Ada" in core.thread(WEB, "web:1")["members"]
    room = core.say_in_thread(WEB, origin_ref="web:1", text="look", to=["ada"], project="site")["room"]
    stage.finish(room)
    [seat] = core.room(WEB, room)["seats"]
    assert (seat["name"], seat["harness"], seat["model"], seat["role"]) == ("Ada", "claude", "small", "reads tests")
    assert core.say_in_thread(WEB, origin_ref="web:1", text="again", to=["ada"])["room"] == room
    stage.finish(room)
    team = core.start_team(AGENT, task="t", cwd=str(repo), seats=[{"harness": "ada", "model": "big"}, {"harness": "codex"}])["room"]
    assert [(s["name"], s["harness"], s["model"]) for s in core.room(OWNER, team)["seats"]] == [("Ada", "claude", "big"), ("codex", "codex", None)]
    core.save_member(WEB, name="Bea", harness="codex", was="ada")
    assert [m["name"] for m in core.members()] == ["Bea"]
    core.remove_member(WEB, "bea")
    refused("harness_unavailable", core.say_in_thread, WEB, origin_ref="web:2", text="x", to=["bea"])


def test_a_refusal_names_the_field_of_the_form_it_is_about(stage):
    assert refused("bad_name", stage.core.save_member, WEB, name="two words", harness="claude").body()["field"] == "name"


def test_member_names_and_rights(stage):
    core = stage.core
    core.save_member(WEB, name="Ada", harness="claude")
    for name in ("ada", "codex", "crew", "lead", "human", "two words", "1st", "project"):
        refused("bad_name", core.save_member, WEB, name=name, harness="claude")
    refused("invalid", core.save_member, WEB, name="Bo", harness="nothing")
    refused("not_found", core.save_member, WEB, name="Bo", harness="claude", was="cy")
    refused("not_allowed", core.save_member, SLACK, name="Bo", harness="claude")
    refused("not_allowed", core.set_crew, SLACK, off=[])


def test_a_named_writer_follows_the_same_rule(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="claude")
    core.save_member(WEB, name="Cody", harness="codex")
    core.grant("site", "web")
    core.grant("site", "slack")
    for p, ref, ada in ((WEB, "web:", True), (SLACK, "D1:", False)):  # in Slack nobody could answer Claude's questions
        for name, writes in (("ada", ada), ("cody", True)):
            room = core.say_in_thread(p, origin_ref=ref + name, text="change it", to=[name], project="site")["room"]
            assert core.room(p, room)["seats"][0]["write"] is writes, (ref, name)
            stage.finish(room)


def test_who_leads_and_who_is_off(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="codex", model="small")

    def leads():
        room = core.start_task(WEB, text="hello")["room"]
        stage.finish(room)
        [seat] = core.room(WEB, room)["seats"]
        return seat["name"], seat["harness"], seat["model"]
    assert leads() == ("lead", "claude", None)
    core.set_crew(WEB, lead="ada")
    assert leads() == ("lead", "codex", "small")
    core.remove_member(WEB, "Ada")
    assert core.set_crew(WEB, off=["claude"]) == {"lead": None, "off": ["claude"]} and leads()[1] == "codex"
    refused("harness_unavailable", core.start_team, AGENT, task="t", cwd=str(repo), seats=[{"harness": "claude"}])
    refused("invalid", core.set_crew, WEB, lead="nobody")
    refused("invalid", core.set_crew, WEB, off=["nobody"])
    assert core.state(WEB)["harnesses"]["claude"]["off"] is True


def test_no_chat_app_sees_the_rooms_of_another(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    stage.act = lead_act(stage, [{"name": "a", "harness": "codex"}])
    rooms = {p: core.start_task(p, text=f"for {p.scope}", project="site", origin_ref="C1:1")["room"] for p in (SLACK, TEAMS)}
    for room in rooms.values():
        stage.finish(room)
    for mine, other in ((SLACK, TEAMS), (TEAMS, SLACK)):
        room, foreign = rooms[mine], rooms[other]
        child = core.room(OWNER, foreign)["children"][0]["id"]
        for hidden in (foreign, child):
            for call in (core.room, core.status, core.result, core.cancel):
                refused("not_found", call, mine, hidden)
            refused("not_found", core.say, mine, hidden, text="x")
            refused("not_found", core.events, mine, 0, hidden)
        assert {r["id"] for r in core.rooms(mine)} == {room, core.room(OWNER, room)["children"][0]["id"]}
        assert {e["room"] for e in core.events(mine, 0)[0]} == {r["id"] for r in core.rooms(mine)}
        # the same words for a place would still be two threads
        assert {r["id"] for r in core.thread(mine, "C1:1")["rooms"]} == {r["id"] for r in core.rooms(mine)}
        posts = core.deliveries(mine)
        assert posts and {d["room"] for d in posts} <= {r["id"] for r in core.rooms(mine)}
        refused("not_found", core.settle, other, posts[0]["id"], "sent")
        core.settle(mine, posts[0]["id"], "sent")
    assert core.say_in_thread(TEAMS, origin_ref="C1:1", text="more")["room"] == rooms[TEAMS]
    assert {d["room"] for d in core.deliveries(OWNER)} >= set(rooms.values())


def test_a_grant_and_a_budget_belong_to_one_chat_app(stage, repo, home):
    configure(home, repo, slack={"runs_per_day": 1}, teams={"runs_per_day": 1})
    core = stage.start().core
    core.grant("site", "slack")
    assert core._may_write("slack", "site") and not core._may_write("teams", "site")
    for chat in (SLACK, TEAMS):
        stage.finish(core.start_task(chat, text="x", project="site")["room"])
        assert f"{chat.scope}.runs_per_day" in refused("limit_day", core.start_task, chat, text="x").next


def test_a_shared_room_is_in_one_chat_app(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    started = stage.team(repo, "a", share=True)
    assert started["shared_in"] == "slack"                 # none is on
    room = started["room"]
    stage.finish(room)
    assert core.share_room(OWNER, room)["door"] == "slack"
    assert "--off" in refused("shared_elsewhere", core.share_room, OWNER, room, True, "teams").next
    refused("invalid", core.share_room, OWNER, room, True, "irc")
    waiting = core.deliveries(SLACK)
    core.settle(SLACK, waiting[0]["id"], "sent", "D1:7.0")
    core.say(SLACK, room, text="go on")
    stage.finish(room)
    assert core.deliveries(SLACK)
    core.share_room(OWNER, room, False)
    refused("not_found", core.room, SLACK, room)
    refused("not_found", core.room, TEAMS, room)

    assert core.share_room(OWNER, room, True, "teams")["door"] == "teams"
    assert core.deliveries(SLACK) == [] and [d["origin_ref"] for d in core.deliveries(TEAMS)] == [None]
    refused("not_found", core.room, SLACK, room)
    core.settle(TEAMS, core.deliveries(TEAMS)[0]["id"], "sent", "19:c;messageid=5")
    assert core.thread(TEAMS, "19:c;messageid=5")["rooms"][0]["id"] == room and core.thread(SLACK, "D1:7.0")["rooms"] == []

    (home / "teams.json").write_text('{"on": true}')
    assert stage.team(repo, "a", share=True)["shared_in"] == "teams"      # the one that is on
    mine = core.start_task(SLACK, text="x", project="site", origin_ref="D1:9")["room"]
    assert refused("shared_elsewhere", core.share_room, OWNER, mine, True, "teams").next is None


# ---- the rest ---------------------------------------------------------------------------------------

def test_secrets_are_not_stored(stage, repo):
    key = "sk-ant-" + "a1B2" * 10
    stage.act = lambda seat, spec, tools: f"the key is {key}"
    room = stage.start().team(repo, "a", task=f"use {key}")["room"]
    stage.finish(room)
    dump = "\n".join(stage.core.db._db.iterdump())
    assert key not in dump and "[API key removed]" in dump


def test_events_resume(stage, repo):
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    everything, last = stage.core.events(OWNER, 0, room)
    assert {e["type"] for e in everything} == {"room", "run", "message", "turn"}
    middle = everything[3]["id"]
    assert [e["id"] for e in stage.core.events(OWNER, middle, room)[0]] == [e["id"] for e in everything[4:]]
    assert stage.core.events(OWNER, last, room, 0.05) == ([], last)
    got = []
    waiter = threading.Thread(target=lambda: got.extend(stage.core.events(OWNER, last, room, 10)[0]))
    waiter.start()
    stage.core.say(AGENT, room, text="more")
    waiter.join(2)
    assert got and got[0]["room"] == room


def test_delete_and_prune(stage, repo):
    core = stage.core
    room = stage.team(repo, "a")["room"]
    refused("busy", core.delete_room, room)
    core.cancel(OWNER, room)
    assert core.prune(1) == 0
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 1 and core.rooms(OWNER) == []
    assert core.db.value("SELECT count(*) FROM messages") == 0


def test_an_archived_conversation_is_out_of_the_list_until_something_is_said_in_it(stage, repo):
    core = stage.core
    room = stage.team(repo, "a")["room"]
    refused("busy", core.shelf.put, WEB, room, archived=True)
    core.cancel(OWNER, room)
    core.shelf.put(WEB, room, pinned=True)
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 0                                    # pinned ones stay
    kept = core.shelf.put(WEB, room, archived=True)
    assert kept["archived"] and not kept["pinned"]
    assert core.rooms(WEB) == [] and [r["id"] for r in core.rooms(WEB, archived=True)] == [room]
    saved = core.shelf.export(WEB, room)
    assert saved["name"].endswith(".md") and all(m["text"] in saved["text"] for m in core.room(WEB, room)["messages"])
    core.say(WEB, room, text="One more thing")
    assert [r["id"] for r in core.rooms(WEB)] == [room] and core.rooms(WEB, archived=True) == []


def test_login_code_works_once(stage, home):
    code = stage.core.login_code()
    assert stage.core.principal(code) is None
    token = stage.core.session(code)
    assert stage.core.principal(token).scope == "web"
    refused("bad_code", stage.core.session, code)


def test_the_database_is_copied_before_it_is_migrated(tmp_path):
    file = tmp_path / "x.db"
    with closing(sqlite3.connect(file)) as old:
        old.executescript(db.MIGRATIONS[0] + "; PRAGMA user_version=1;")
    db.DB(file)
    copy = tmp_path / f"x.before-{len(db.MIGRATIONS)}.db"
    with closing(sqlite3.connect(copy)) as kept:
        assert kept.execute("PRAGMA user_version").fetchone() == (1,)
    assert copy.stat().st_mode & 0o777 == 0o600


def test_rooms_from_before_teams_stay_in_slack(tmp_path):
    file = tmp_path / "x.db"
    with closing(sqlite3.connect(file)) as old:
        old.executescript(";".join(db.MIGRATIONS[:2]) + "; PRAGMA user_version=2;")
        for name, origin, ref, shared in (("a", "slack", "D1:1", 0), ("b", "mcp", "D1:2", 0), ("c", "mcp", None, 1), ("d", "mcp", None, 0)):
            old.execute("INSERT INTO rooms (id, name, cwd, origin, origin_ref, shared, policy, created, updated) VALUES (?,?,?,?,?,?,?,1,1)",
                        (name, name, "/x", origin, ref, shared, "{}"))
        old.execute("INSERT INTO deliveries (room, kind, text, at) VALUES ('a', 'result', 'done', 1)")
        old.commit()
    core = Core(db.DB(file), None)
    assert {r["id"]: core._home(r) for r in core.db.all("SELECT * FROM rooms")} == {"a": "slack", "b": "slack", "c": "slack", "d": None}
    assert [d["text"] for d in core.deliveries(SLACK)] == ["done"] and core.deliveries(TEAMS) == []


def test_the_core_asks_what_a_harness_can_do_and_never_its_name(stage, repo, monkeypatch):
    claude = adapters.get("claude")
    monkeypatch.setattr(claude, "web", "writing")
    refused("web_not_available", stage.team, repo, {"harness": "claude", "web": True})
    monkeypatch.setattr(claude, "lists_files", False)
    room = stage.start().team(repo, {"name": "a", "harness": "claude"}, {"name": "w", "harness": "claude", "write": True, "web": True})
    stage.finish(room["room"])
    assert "You cannot list or search folders" in stage.prompts("a")[0] and "You cannot list" not in stage.prompts("w")[0]
    monkeypatch.setattr(claude, "read_only_by", "none")
    refused("no_read_only", stage.team, repo, {"harness": "claude"})
    assert stage.core.models(OWNER)["claude"]["read_only"] is None


def test_config(home, monkeypatch):
    home.mkdir()
    text = '# note\nport = 9000\n[projects]\nsite = "/srv/site" # here\n[limits]\nturns = 2\n[lead]\nmodels = ["a", "b"]\n'
    (home / "config.toml").write_text(text)
    loaded = config.load()
    assert loaded["port"] == 9000 and loaded["limits"]["turns"] == 2 and loaded["limits"]["seats"] == 6
    (home / "config.toml").write_text("[limits]\nturns = 0\n")
    with pytest.raises(config.ConfigError):
        config.load()


def test_the_example_config_shows_the_defaults(home):
    home.mkdir()
    (home / "config.toml").write_text((Path(__file__).parent.parent / "config.example.toml").read_text())
    expected = {**config.DEFAULTS, "accounts": {"claude": {}, "codex": {}}}
    assert config.load() == expected


def test_where_changes_are_allowed_a_member_without_a_sandbox_edits_and_asks_beyond(stage, repo, home):
    """Claude has no sandbox. On the page it may still work; in a chat app only where the person can say yes."""
    configure(home, repo)
    core = stage.start().core
    for door in ("web", "slack"):
        core.grant("site", door)

    def spec(p, ref):
        stage.finish(core.say_in_thread(p, origin_ref=ref, text="fix it", to=["claude"], project="site", **({"access": "write"} if p is WEB else {}))["room"])
        return stage.turns[-1][1]
    one = spec(WEB, "web:1")
    assert (one.write, one.ask, one.edits) == (True, True, True) and "that needs no question" in one.prompt
    assert spec(SLACK, "D1:1").write is False
    core.set_decide_from(WEB, "slack", True)
    assert spec(SLACK, "D1:2").edits
    codex = core.say_in_thread(WEB, origin_ref="web:3", text="fix it", to=["codex"], project="site", access="write")["room"]
    stage.finish(codex)
    assert (stage.turns[-1][1].write, stage.turns[-1][1].ask, stage.turns[-1][1].edits) == (True, False, False)
