"""Actions that wait for the person's yes, seen from the core: asking, answering, and what happens when nobody does."""
import threading

import pytest
from stage import SLACK, WEB, FakeAdapters, Stage, git, until

from openteam.engine import approvals, questions
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.system.callers import OWNER, Principal, Refused


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    git(tmp_path / "repo", "init", "-q")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_text(f'[projects]\nsite = "{(tmp_path / "repo").resolve()}"\n')
    return tmp_path / "home"


@pytest.fixture
def stage(home):
    made = Stage(home)
    yield made
    made.stop()


def command(text, **more):
    return dict(kind="command", title=f"Run {text}", detail={"command": text}, wide=True, edit=True, **more)


def edit(path):
    return dict(kind="edit", title=f"Change {path}", detail={"input": path}, wide=True)


def asking(stage, *questions):
    """A task that needs a yes; its lead asks these one after the other. Returns the room and the answers as they come."""
    heard = []

    def act(seat, spec, tools):
        for question in questions:
            heard.append(tools.ask(**question))
        return "done"
    stage.act = act
    stage.start()
    return stage.core.start_task(WEB, text="Work.", project="site", access="ask")["room"], heard


def pending(stage):
    return until(lambda: stage.core.approvals.pending())[0]


def answer(stage, *args, p=WEB, **more):
    return stage.core.approvals.decide(p, pending(stage)["id"], *args, **more)


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, caught.value.message


def test_an_action_waits_and_one_yes_is_for_one_action(stage):
    room, heard = asking(stage, command("make test"), command("make test"))
    first = pending(stage)
    assert (first["state"], first["title"], first["seat"]) == ("pending", "Run make test", "lead") and not heard
    assert stage.core.room(OWNER, room)["approvals"][0]["id"] == first["id"]
    answer(stage, True)
    until(lambda: heard)
    assert pending(stage)["id"] != first["id"] and heard == [{"allow": True, "message": "", "edited": None}]
    answer(stage, False, note="Not twice.")
    stage.finish(room)
    assert heard[1]["allow"] is False and "said no" in heard[1]["message"] and heard[1]["message"].endswith("Not twice.")


def test_allowing_for_the_task_covers_the_same_command_and_any_edit_but_not_another_command(stage):
    room, heard = asking(stage, command("ls"), command("ls"), edit("a.py"), edit("b.py"), command("rm -r x"))
    answer(stage, True, scope="run")
    until(lambda: len(heard) == 2)
    assert answer(stage, True, scope="run")["title"] == "Change a.py"
    until(lambda: len(heard) == 4)
    assert answer(stage, False)["title"] == "Run rm -r x"
    stage.finish(room)
    assert [h["allow"] for h in heard] == [True, True, True, True, False]


def test_a_changed_command_reaches_the_agent_and_is_allowed_once(stage):
    room, heard = asking(stage, command("rm -r build tmp"), command("rm -r build tmp"))
    done = answer(stage, True, scope="run", edited="rm -r build")
    assert done["scope"] == "once"
    until(lambda: heard)
    answer(stage, False)                 # asked again
    stage.finish(room)
    assert heard[0]["edited"] == "rm -r build"


def test_a_second_answer_cannot_change_the_first(stage):
    room, heard = asking(stage, command("ls"))
    ident = pending(stage)["id"]
    stage.core.approvals.decide(WEB, ident, False)
    assert stage.core.approvals.decide(WEB, ident, False)["state"] == "denied"     # the same click twice
    refused("too_late", stage.core.approvals.decide, WEB, ident, True)
    stage.finish(room)
    assert heard[0]["allow"] is False


def test_only_the_page_can_say_yes(stage):
    room, heard = asking(stage, command("ls"))
    ident = pending(stage)["id"]
    token = stage.turns[0][1].token
    for who in (OWNER, stage.core.principal(token), Principal("lead", room=room)):
        refused("not_allowed", stage.core.approvals.decide, who, ident, True)
    refused("invalid", stage.core.approvals.decide, WEB, ident, "yes")
    assert not heard and pending(stage)["id"] == ident


def test_no_answer_is_never_a_yes(stage, monkeypatch):
    monkeypatch.setattr(approvals, "WAIT_S", 0.05)
    room, heard = asking(stage, command("ls"))
    stage.finish(room)
    assert heard[0]["allow"] is False and "did not answer in time" in heard[0]["message"]
    [row] = stage.core.room(OWNER, room)["approvals"]
    assert row["state"] == "expired"
    refused("too_late", stage.core.approvals.decide, WEB, row["id"], True)


def test_stopping_the_work_ends_the_question(stage):
    room, heard = asking(stage, command("ls"))
    ident = pending(stage)["id"]
    stage.core.cancel(WEB, room)
    until(lambda: heard)
    assert heard[0]["allow"] is False and not stage.core.approvals.pending()
    refused("too_late", stage.core.approvals.decide, WEB, ident, True)


def test_a_restart_drops_the_question_and_does_not_run_the_turn_again(stage, home):
    room, heard = asking(stage, command("ls"))
    ident = pending(stage)["id"]
    later = Core(DB(home / "openteam.db"), FakeAdapters())       # OpenTeam starts again after a crash
    later.recover(lambda pid, started: True)
    refused("too_late", later.approvals.decide, WEB, ident, True)
    assert later.result(OWNER, room)["state"] not in ("queued", "running") and not later.approvals.pending()
    assert later.db.value("SELECT count(*) FROM turns WHERE state IN ('queued','running')") == 0
    until(lambda: heard)
    assert heard[0]["allow"] is False


def test_a_chat_app_decides_only_after_the_person_switched_that_on(stage):
    room, heard = asking(stage, command("ls"), command("pwd"))
    stage.core.share_room(OWNER, room, True, "slack")
    ident = pending(stage)["id"]
    refused("not_allowed", stage.core.approvals.decide, SLACK, ident, True)
    refused("not_allowed", stage.core.set_decide_from, SLACK, "slack", True)        # it cannot switch itself on
    assert not heard
    stage.core.set_decide_from(WEB, "slack", True)
    refused("invalid", stage.core.approvals.decide, SLACK, ident, True, scope="run")
    refused("invalid", stage.core.approvals.decide, SLACK, ident, True, edited="ls -a")
    assert stage.core.approvals.decide(SLACK, ident, True)["door"] == "slack"
    until(lambda: heard)
    stage.core.set_decide_from(WEB, "slack", False)
    refused("not_allowed", stage.core.approvals.decide, SLACK, pending(stage)["id"], True)
    answer(stage, False)
    stage.finish(room)


def test_a_chat_app_cannot_answer_for_a_conversation_it_does_not_show(stage):
    room, heard = asking(stage, command("ls"))
    stage.core.set_decide_from(WEB, "slack", True)
    refused("not_found", stage.core.approvals.decide, SLACK, pending(stage)["id"], True)
    assert not heard


def test_a_question_of_the_cli_itself_is_answered_in_the_same_turn_and_a_late_answer_begins_one(stage, monkeypatch):
    def put(tools, text, **more):
        return tools.ask(kind="question", title=text, detail={"options": ["Mon", "Tue"], "later": False, **more})
    got = []

    def act(seat, spec, tools):
        if len(stage.turns) == 1:
            got.append(put(tools, "Which day?"))
            monkeypatch.setattr(questions, "WAIT_S", 0)
            got.append(put(tools, "Which hour?"))
            put(tools, "And the colour?", later=True)
        return "done"
    stage.act = act
    core = stage.start().core
    begun = core.start_task(WEB, text="Work.", project="site", access="read")
    room, asked = begun["room"], lambda: [q["text"] for q in core._open_questions(begun["run"])]
    until(lambda: asked() == ["Which day?"])
    core.say(WEB, room, text="Tue")
    assert until(lambda: len(got) == 2 and got)[0] == {"allow": True, "message": "Tue", "edited": None}
    assert not got[1]["allow"] and "in a later turn" in got[1]["message"]
    until(lambda: asked() == ["Which hour?", "And the colour?"])
    core.say(WEB, room, text="Ten")
    until(lambda: len(stage.turns) == 2)
    assert "Ten" in stage.prompts("lead")[1] and "Tue" not in stage.prompts("lead")[1]
