"""How work ends for the person: what was done, told from the record, and one number for what waits."""
from pathlib import Path

from stage import WEB, configure, until

from openteam.agents.adapters import TurnResult
from openteam.engine.outcome import check_in
from openteam.system.callers import OWNER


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
    assert [check_in(c) for c in ("uv run python -m pytest tests -n 4 && git push", "npm run lint; true", "echo pytest", "pytest --help", "cat <<E\npytest\nE")] == [
        ("pytest", True), ("npm run lint", False), None, None, None]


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
    assert {bad} <= {r["id"] for r in core.rooms(WEB, 1)}
    core.yours.looked(WEB, bad)
    assert stands() == (0, 2, {good: "done"})
    core.shelf.put(WEB, good, archived=True)
    core.yours.looked(WEB, bad, on=False)
    assert stands() == (0, 2, {bad: "unread"})
    assert core.yours.stop_everything(WEB) == {"stopped": 2} and stands() == (0, 0, {bad: "unread"})        # who stopped it knows
