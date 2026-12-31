"""How work ends for the person: what was done, told from the record, and one number for what waits."""
from pathlib import Path

import pytest

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER, Refused
from stage import WEB, configure, until


def test_what_was_done_comes_from_the_record_and_not_from_the_member(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web", hours=1)

    def command(tools, text, state="done"):
        tools.step({"key": text, "kind": "command", "title": text, "state": state, "detail": {"command": text}})

    def act(seat, spec, tools):
        if "write the report" not in stage.prompts(seat)[-1]:
            return "Everything is changed and all tests pass."          # it only says so
        command(tools, "pytest -q", "failed")
        Path(spec.cwd, "report.html").write_text("<h1>x</h1>")
        Path(spec.cwd, "a.py").write_text("two\n")
        command(tools, "cd . && pytest -q")
        command(tools, "make test | tail -3")
        return "I did nothing."
    stage.act = act
    stage.start()

    def did(n, text):
        room = stage.core.say_in_thread(WEB, origin_ref=f"web:{n}", text=text, to=["codex"], project="site", access="write")["room"]
        stage.finish(room)
        return stage.core.room(OWNER, room)["runs"][-1]["did"]
    assert did(1, "talk") is None
    found = did(2, "write the report")
    assert found["files"] == {"made": 1, "changed": 1, "deleted": 0} and found["made"] == [{"name": "report.html", "path": "report.html"}] and found["own"]
    assert [(c["name"], c["state"]) for c in found["checks"]] == [("pytest", "passed"), ("make test", "unknown")]


def test_one_number_for_what_waits_and_one_stop_for_what_runs(stage, repo, home):
    """Failed work waits until the person looks, on whichever device, and finished work is only marked; the list never leaves out what waits."""
    configure(home, repo)
    core = stage.core
    held = []

    def act(seat, spec, tools):
        text = stage.prompts(seat)[-1]
        if "hold" in text:
            held.append(1)
            until(lambda: tools.p.turn not in core.signals or core.signals[tools.p.turn].is_set())
        return TurnResult("failed", error="no") if "break" in text else "done"
    stage.act = act
    stage.start()

    def ask(n, text, wait=True):
        room = core.say_in_thread(WEB, origin_ref=f"web:{n}", text=text, to=["codex"], project="site", access="read")["room"]
        if wait:
            stage.finish(room)
        return room
    good, bad = ask(1, "work"), ask(2, "break")
    ask(3, "hold on", wait=False)
    ask(4, "hold on", wait=False)
    until(lambda: len(held) == 2)

    def stands():
        found = core.recall.at_work(WEB)
        return found["waits"], found["works"], {r["room"]: r["news"] for r in found["at_work"] if r.get("news")}
    assert stands() == (1, 2, {good: "done", bad: "failed"})
    core.yours.looked(WEB, bad)
    assert stands() == (0, 2, {good: "done"})
    core.shelf.put(WEB, good, archived=True)
    core.yours.looked(WEB, bad, on=False)
    assert stands() == (0, 2, {bad: "unread"})
    assert core.yours.stop_everything(WEB) == {"stopped": 2} and stands() == (0, 0, {bad: "unread"})        # who stopped it knows


def test_each_thing_that_waits_is_one_entry_until_it_is_answered(stage, repo, home):
    """The page shows the entries and everything else shows their number (list, Dock, menu bar, phone), so none may be missed or stay."""
    configure(home, repo)
    core = stage.core
    core.save_member(WEB, name="Ada", harness="claude")
    core.grant("site", "web", hours=1)

    def act(seat, spec, tools):
        text = stage.prompts(seat)[-1]
        if "a yes" in text:
            tools.ask(kind="command", title="make deploy", detail={"command": "make deploy"}, key="c1")
        elif "a question" in text and "19" not in text:
            tools.ask_user(question="Which rate?", options=["7", "19"])
        elif "a tool" in text:
            tools.ask_for_tool(name="jira", why="to read the tickets")
        return "done"
    stage.act = act
    stage.start()

    def say(n, text, to="ada"):
        return core.say_in_thread(WEB, origin_ref=f"web:{n}", text=text, to=to and [to], project="site", access="ask", place={})["room"]

    def waits():
        found = core.recall.at_work(WEB)
        assert found["waits"] == len(found["items"])
        return {i["kind"]: i for i in found["items"]}
    yes, asked, tooled = say(1, "needs a yes"), say(2, "has a question"), say(3, "needs a tool", None)       # the team, which has a list of tasks
    stage.finish(tooled)
    core.tasks.add(WEB, room=tooled, title="Choose a picture", **{"for": "person"})
    core.memory.save(OWNER, project="site", text="Round once", why="said so")
    until(lambda: {"approval", "question"} <= set(waits()))
    found = waits()
    assert set(found) == {"approval", "question", "tool", "task", "memory"}
    assert found["approval"]["data"]["detail"]["command"] == "make deploy" and found["approval"]["project"] == "site" and found["approval"]["talk"] == yes

    core.approvals.decide(WEB, found["approval"]["data"]["id"], True)
    core.say(WEB, asked, text="19", to=found["question"]["data"]["to"])
    core.toolasks.decide(WEB, found["tool"]["data"]["id"], "later")
    core.tasks.act(WEB, found["task"]["data"]["id"], "done")
    core.memory.settle(found["memory"]["data"]["id"], False)
    for room in (yes, asked):
        stage.finish(room)
    assert waits() == {}

    for turn, ends in ((None, 1), ("x", 1), (core.db.value("SELECT max(id) FROM turns"), 1)):        # no turn, a wrong one, one that waits for no limit
        with pytest.raises(Refused) as refused:
            core.yours.wait_for_limit(WEB, turn, ends)
        assert (refused.value.code, refused.value.status) == ("invalid", 400)
