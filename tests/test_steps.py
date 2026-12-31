"""What whoever watches sees of a turn: its steps, and the answer while it is being written."""
import json
import threading

import pytest
from stage import SLACK, WEB, Stage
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


def test_long_output_is_cut_in_the_middle_and_secrets_are_not_kept(stage):
    token = "ghp_" + "a1B2" * 9

    def act(seat, spec, tools):
        tools.step({"key": "a", "kind": "command", "title": f"curl -H {token}", "detail": {"output": "START" + "x" * steps.TEXT + "END", "env": {"key": token}}})
        return "ok"
    room = turn(stage, act)
    [one] = seen(stage, room)
    kept = stage.core.db.value("SELECT detail FROM steps")
    output = json.loads(kept)["output"]
    assert output.startswith("START") and output.endswith("END") and "left out" in output and len(output) < steps.TEXT + 100
    assert token not in one["title"] + kept + json.dumps(stage.core.db.all("SELECT data FROM events"))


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
