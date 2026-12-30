"""The terminal view of a conversation."""
from stage import WEB
from test_core import configure, home, repo, stage  # noqa: F401  fixtures

from crewroom.system import watch


def test_every_sub_agent_is_seen_below_the_one_that_started_it(stage, repo, home):
    configure(home, repo)
    core, seen = stage.start().core, []

    def act(seat, spec, tools):
        for n in range(6):
            tools.step({"key": f"r{n}", "kind": "read", "title": f"file{n}.py", "state": "done"})
        tools.step({"key": "a", "kind": "agent", "title": "Look for callers", "state": "running", "detail": {"model": "haiku", "tokens": 12_400}})
        tools.step({"key": "b", "kind": "agent", "title": "Read the tests", "state": "running", "parent": "a"})
        tools.step({"key": "c", "kind": "command", "title": "pytest -q", "state": "running", "parent": "b"})
        seen.extend(watch.lines(core.conversation(WEB, room_of()), 0))
        return "done"
    room_of = lambda: core.db.value("SELECT id FROM rooms ORDER BY created LIMIT 1")
    stage.act = act
    room = core.say_in_thread(WEB, origin_ref="web:1", text="Repair it\nplease", to=["codex"], project="site", access="read")["room"]
    stage.finish(room)
    text = "\n".join(seen)
    assert seen[0] == "Repair it" and "site · at work" in seen[1]
    assert "3 more steps before" in text and "file5.py" in text and "file0.py" not in text
    a, b, c = (next(line for line in seen if words in line) for words in ("Look for callers", "Read the tests", "pytest -q"))
    assert a.index("●") < b.index("●") < c.index("●") and "haiku" in a and "12k tokens" in a and "runs pytest -q" in c
    after = "\n".join(watch.lines(core.conversation(WEB, room), 0))
    assert "2 sub-agents, 7 steps" in after and "pytest" not in after


def test_a_question_is_shown(stage, repo, home):
    configure(home, repo)
    core = stage.start().core

    def act(seat, spec, tools):
        if "answered your question" not in spec.prompt:
            tools.ask_user(question="Blue or green?")
        return "ok"
    stage.act = act
    room = core.say_in_thread(WEB, origin_ref="web:1", text="Choose", to=["codex"])["room"]
    stage.finish(room)
    assert "? codex asks: Blue or green?" in watch.lines(core.conversation(WEB, room), 0)
