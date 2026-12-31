"""The lead: the teams it starts, and the rights of a chat app over them."""
import threading
import time

import pytest
from stage import SLACK, WEB, both, configure, history, lead_act, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER, Refused


# ---- the lead ---------------------------------------------------------------------------------------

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
        stage.finish(core.start_task(WEB, text="look at it", project="site", access=access, web=False)["room"])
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
