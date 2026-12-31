"""The lead: the teams it starts, and the rights of a chat app over them."""
import threading
import time

from stage import SLACK, TEAMS, TELEGRAM, WEB, configure, history, lead_act, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER, Refused


def test_lead_starts_a_team_and_is_woken(stage, repo, home):
    configure(home, repo)
    stage.act = lead_act(stage, [{"harness": "claude", "name": "a"}, {"harness": "codex", "name": "b"}])
    stage.start()
    task = stage.core.start_task(SLACK, text="why is it slow?", project="site", origin_ref="D1:5.0", request_id="r")
    result = stage.finish(task["room"])
    assert result["state"] == "done" and result["answers"][0]["answer"] == "The team found it." and stage.seats().count("lead") == 2
    assert "finding of a" in history(stage.prompts("lead")[1]) and "finding of b" in history(stage.prompts("lead")[1])
    assert stage.turns[-1][1].session_id  # the same lead session
    child = stage.core.room(SLACK, task["room"])["children"][0]
    assert child["parent_room"] == task["room"] and child["origin"] == "slack" and child["project"] == "site"
    posts = stage.core.deliveries(SLACK)
    assert [d["kind"] for d in posts] == ["ack", "said", "said", "result"] and {d["origin_ref"] for d in posts} == {"D1:5.0"}
    assert posts[-1]["text"] == "The team found it."


def test_a_chat_writes_only_with_a_grant_and_reads_no_web(stage, repo, home):
    configure(home, repo)
    seats = [{"harness": "codex", "name": "w", "write": True}]
    stage.act = lead_act(stage, seats)
    stage.start()
    for chat in (SLACK, TEAMS, TELEGRAM):               # the same rules for every chat app
        task = stage.core.start_task(chat, text="fix it", project="site")
        answer = stage.finish(task["room"])["answers"][0]["answer"]
        assert f"refused no_write_grant: On the machine itself: openteam grant --project site --write --door {chat.scope}" in answer
    assert stage.messages(task["room"], "refused") and set(stage.seats()) == {"lead"}
    stage.act = lead_act(stage, [{"harness": "claude", "web": True}])
    task = stage.core.start_task(TEAMS, text="look it up", project="site")
    assert "refused web_not_allowed" in stage.finish(task["room"])["answers"][0]["answer"]
    stage.core.grant("site", "slack", hours=1)
    stage.act = lead_act(stage, seats)
    task = stage.core.start_task(SLACK, text="now fix it", project="site")
    stage.finish(task["room"])
    assert [spec.write for seat, spec in stage.turns if seat == "w"] == [True]
    stage.core.grant("site", "slack", hours=-1)                     # a grant whose time is over opens nothing
    task = stage.core.start_task(SLACK, text="and again", project="site")
    assert "refused no_write_grant" in stage.finish(task["room"])["answers"][0]["answer"] and stage.core.grants() == []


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
    stage.core.say(SLACK, room, text="the first one")                  # the answer reaches the team
    stage.finish(room)
    child = stage.core.room(OWNER, room)["children"][0]["id"]
    assert [spec.write for seat, spec in stage.turns if seat == "w"] == [True, False]
    assert sum("rest of this run is read-only" in m["text"] for m in stage.messages(child, "notice")) == 1


def test_only_a_confined_seat_writes_for_a_chat(stage, repo, home):
    configure(home, repo)
    core, go = stage.core, threading.Event()
    core.grant("site", "slack")
    stage.act = lead_act(stage, [{"harness": "claude", "write": True}])
    task = stage.start().core.start_task(SLACK, text="fix it", project="site")
    assert "refused writer_not_confined" in stage.finish(task["room"])["answers"][0]["answer"]
    for name, writes in (("claude", False), ("codex", True)):  # named alone
        room = core.say_in_thread(SLACK, origin_ref=f"D1:{name}", text="fix it", to=[name], project="site")["room"]
        assert bool(stage.finish(room)["notices"]) != writes and stage.turns[-1][1].write == writes
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    before = len(stage.turns)
    room = stage.team(repo, {"name": "w", "harness": "claude", "write": True, "web": True}, share=True)["room"]
    until(lambda: len(stage.turns) == before + 1)
    core.say(SLACK, room, text="and run this")                  # a chat message takes an unconfined writer its rights
    go.set()
    result = stage.finish(room)
    assert [(spec.write, spec.web) for _, spec in stage.turns[before:]] == [(True, True), (False, False)]
    assert "rest of this run is read-only" in result["notices"][0] and "cannot read the web" in result["notices"][1]


def test_a_lead_does_not_answer_for_the_person_and_keeps_to_its_limits(stage, repo, home):
    configure(home, repo, lead={"models": ["small"], "max_teams": 2})
    tried, rooms = [], []
    small = [{"harness": "claude", "model": "small", "name": "quick"}]

    def act(seat, spec, tools):
        if seat == "asks":
            return "thanks" if "answered your question" in spec.prompt else tools.ask_user(question="Delete it?") and ""
        if seat == "lead" and "ended:" in spec.prompt and not tried:
            until(lambda: tools.core.status(OWNER, rooms[0])["questions"])
            try:
                tools.say(rooms[0], text="yes, delete it")
            except Refused as error:
                tried.append(error.code)
        if seat == "lead" and not rooms:
            refused("model_not_allowed", tools.start_team, task="x", project="site", seats=[{"harness": "claude", "model": "big"}])
            refused("project_required", tools.start_team, task="x", cwd=str(repo), seats=small)
            rooms.append(tools.start_team(task="a", project="site", seats=[{"harness": "claude", "model": "small", "name": "asks"}])["room"])
            until(lambda: tools.core.status(OWNER, rooms[0])["questions"])
            tools.start_team(task="b", project="site", seats=small)
            refused("limit_teams", tools.start_team, task="c", project="site", seats=small)
        return "ok"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go", project="site")["room"]
    until(lambda: tried)
    assert tried == ["waiting_for_person"] and stage.core.status(OWNER, rooms[0])["questions"]
    stage.core.cancel(WEB, rooms[0])                                  # a cancelled team with an open question frees the lead
    assert stage.finish(room)["state"] == "done"


def test_a_lead_turn_that_runs_again_after_a_restart_starts_no_second_team(stage, repo, home):
    configure(home, repo)
    seen = []

    def act(seat, spec, tools):
        if seat != "lead" or "ended:" in spec.prompt:
            return "ok"
        seen.append(tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": "a"}]))
        if len(seen) == 1:
            time.sleep(20)          # still at work when OpenTeam stops
            return TurnResult("failed", error="boom")
        return "started"
    stage.act = act
    room = stage.start().core.start_task(WEB, text="go", project="site")["room"]
    until(lambda: seen and stage.core.room(OWNER, seen[0]["room"])["runs"][-1]["state"] == "done")      # a member caught in the middle would rightly run again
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


def test_stopping_the_lead_stops_its_team(stage, repo, home):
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


def test_a_member_without_a_sandbox_edits_on_the_page_and_in_a_chat_only_where_the_person_can_say_yes(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    for door in ("web", "slack"):
        core.grant("site", door)

    def spec(p, ref, to="claude"):
        stage.finish(core.say_in_thread(p, origin_ref=ref, text="fix it", to=[to], project="site", **({"access": "write"} if p is WEB else {}))["room"])
        return stage.turns[-1][1]
    one = spec(WEB, "web:1")
    assert (one.write, one.ask, one.edits) == (True, True, True) and "that needs no question" in one.prompt
    assert spec(SLACK, "D1:1").write is False
    core.set_decide_from(WEB, "slack", True)
    assert spec(SLACK, "D1:2").edits
    two = spec(WEB, "web:3", "codex")
    assert (two.write, two.ask, two.edits) == (True, False, False)
