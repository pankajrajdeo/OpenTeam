"""What whoever watches sees of a turn: its steps, and the answer while it is being written."""
import http.client
import json
import threading

import pytest
from stage import SLACK, WEB, Stage, until
from test_server import Client, site  # noqa: F401  the server inside the test

from openteam.engine import steps
from openteam.system.callers import OWNER


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def stage(home, tmp_path):
    made = Stage(home)
    made.repo = tmp_path
    yield made
    made.stop()


def turn(stage, act, **more):
    stage.act = act
    if not stage.scheduler:
        stage.start()
    room = stage.team(stage.repo, "a", **more)["room"]
    stage.finish(room)
    return room


def seen(stage, room):
    return stage.core.room(OWNER, room)["steps"]


def working(stage, act):
    """A turn that does this and then waits, until the test lets it end."""
    ready, go = threading.Event(), threading.Event()

    def waits(seat, spec, tools):
        act(tools)
        ready.set()
        go.wait(10)
        return "the whole answer"
    stage.act = waits
    stage.start()
    room = stage.team(stage.repo, "a")["room"]
    assert ready.wait(10)
    return room, go


def test_steps_are_kept_with_the_sub_agent_they_belong_to(stage):
    def act(seat, spec, tools):
        tools.step({"key": "s", "kind": "agent", "title": "Look into the data", "detail": {"model": "small"}})
        tools.step({"key": "r", "kind": "read", "title": "data.csv", "parent": "s", "detail": {"output": "a,b"}})
        tools.step({"key": "r", "state": "failed", "detail": {"exit": 1}})
        tools.step({"key": "x", "kind": "something new", "title": "odd\nthing", "state": "done"})
        tools.step({"key": "s", "state": "done"})
        return "ok"
    room = turn(stage, act)
    agent, read, odd = seen(stage, room)
    assert (agent["kind"], agent["state"], agent["model"], "parent" in agent) == ("agent", "done", "small", False)
    assert (read["parent"], read["title"], read["state"], read["exit"], read["more"]) == ("s", "data.csv", "failed", 1, True)
    assert (odd["kind"], odd["title"]) == ("tool", "odd thing")


@pytest.mark.parametrize("end,state", [("answers", "done"), ("is stopped", "stopped")])
def test_no_step_is_left_running_when_the_turn_ends(stage, end, state):
    room, go = working(stage, lambda tools: tools.step({"key": "a", "kind": "command", "title": "make"}))
    assert seen(stage, room)[0]["state"] == "running"
    if end == "is stopped":
        stage.core.cancel(OWNER, room)
    go.set()
    stage.finish(room)
    [one] = seen(stage, room)
    assert one["state"] == state and one["ended"]


def test_a_step_that_comes_after_the_turn_has_ended_is_not_kept(stage):
    room = turn(stage, lambda seat, spec, tools: tools.step({"key": "a", "kind": "read", "title": "a.py", "state": "done"}) or "ok")
    ident = stage.core.db.value("SELECT id FROM turns")
    before = seen(stage, room)
    stage.core.steps.record(ident, {"key": "a", "state": "failed", "title": "changed"})
    stage.core.steps.record(ident, {"key": "late", "kind": "read", "title": "late.py"})
    assert seen(stage, room) == before


def test_a_turn_keeps_only_so_many_steps_and_those_still_change(stage, monkeypatch):
    monkeypatch.setattr(steps, "PER_TURN", 2)

    def act(seat, spec, tools):
        for key in "abc":
            tools.step({"key": key, "kind": "read", "title": key})
        tools.step({"key": "a", "state": "failed"})
        return "ok"
    assert [(s["title"], s["state"]) for s in seen(stage, turn(stage, act))] == [("a", "failed"), ("b", "done")]


def test_long_output_is_cut_in_the_middle_and_secrets_are_not_kept(stage):
    token = "ghp_" + "a1B2" * 9

    def act(seat, spec, tools):
        tools.step({"key": "a", "kind": "command", "title": f"curl -H {token}",
                    "detail": {"output": "START" + "x" * steps.TEXT + "END", "env": {"key": token}}})
        return "ok"
    room = turn(stage, act)
    [one] = seen(stage, room)
    kept = stage.core.db.value("SELECT detail FROM steps")
    output = json.loads(kept)["output"]
    assert output.startswith("START") and output.endswith("END") and "left out" in output and len(output) < steps.TEXT + 100
    assert token not in one["title"] + kept + json.dumps(stage.core.db.all("SELECT data FROM events"))


def test_a_missing_picture_does_not_lose_the_step(stage):
    room = turn(stage, lambda seat, spec, tools: tools.step(
        {"key": "a", "kind": "image", "title": "Looks", "picture": "/nowhere/" + "x" * 300}) or "ok")
    assert [s["title"] for s in seen(stage, room)] == ["Looks"]


def test_the_details_of_a_step_are_for_the_person_and_no_agent_hears_of_steps(site):
    def act(seat, spec, tools):
        if len(site.turns) == 1:
            tools.step({"key": "a", "kind": "command", "title": "secret-looking step", "detail": {"output": "all of it"}})
        else:
            assert Client(site.port, spec.token).call("GET", "/api/steps/1")[0] == 403
        return "ok"
    site.act = act
    room = site.team(site.repo, "a")["room"]
    site.finish(room)
    site.core.say(OWNER, room, text="next")
    assert site.finish(room)["state"] == "done"
    assert "secret-looking" not in site.turns[1][1].prompt and "all of it" not in site.turns[1][1].prompt
    status, one, _ = site.owner.call("GET", "/api/steps/1")
    assert status == 200 and one["detail"] == {"output": "all of it"}
    assert site.owner.call("GET", "/api/steps/99")[0] == 404


# ---- the answer while it is written -----------------------------------------------------------------

def texts(events):
    return [(e["id"], e["data"]["from"], e["data"]["text"]) for e in events if e["type"] == "text"]


def test_words_of_a_running_answer_go_to_the_page_and_are_not_saved(stage):
    token = "ghp_" + "a1B2" * 9
    say = []
    room, go = working(stage, lambda tools: say.append(tools.text))
    after = stage.core.events(WEB, 0)[1]
    live, chat = {}, {}
    stage.core.share_room(OWNER, room, True, "slack")
    after = stage.core.events(WEB, after)[1]
    say[0]("The answer")
    assert texts(stage.core.events(WEB, after, room, 2, live)[0]) == [(None, 0, "The answer")]
    say[0]("The answer is 4")
    assert texts(stage.core.events(WEB, after, room, 2, live)[0]) == [(None, 10, " is 4")]
    say[0](f"Rewritten {token}")
    [(_, start, words)] = texts(stage.core.events(WEB, after, room, 2, live)[0])
    assert start == 0 and words.startswith("Rewritten") and token not in words
    assert stage.core.events(SLACK, after, room, 0, chat)[0] == [] and chat == {}
    [running] = stage.core.room(OWNER, room)["live"].values()          # a page that opens now sees it
    assert running["text"] == words
    saved = json.dumps([stage.core.db.all(f"SELECT * FROM {t}") for t in ("events", "messages", "turns", "steps")])
    assert "Rewritten" not in saved
    go.set()
    stage.finish(room)
    assert stage.core.room(OWNER, room)["live"] == {}
    assert not texts(stage.core.events(WEB, after, room, 0, {})[0])


def test_the_event_stream_of_the_page_carries_the_words(site):
    say, go = [], threading.Event()

    def act(seat, spec, tools):
        say.append(tools.text)
        go.wait(10)
        return "done"
    site.act = act
    room = site.team(site.repo, "a")["room"]
    until(lambda: say)
    connection = http.client.HTTPConnection("127.0.0.1", site.port, timeout=5)
    connection.request("GET", f"/api/events?room={room}", headers={"Authorization": f"Bearer {site.owner.token}"})
    reply = connection.getresponse()
    say[0]("Half an ans")
    while (line := reply.readline().decode()) != "event: text\n":
        assert line
    assert json.loads(reply.readline()[6:])["data"]["text"] == "Half an ans"
    reply.close()
    connection.close()
    go.set()
    site.finish(room)
