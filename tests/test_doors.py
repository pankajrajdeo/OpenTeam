"""Conversations on the page, and rooms that are shared with a chat app."""
import threading

from stage import SLACK, WEB, configure, lead_act, refused, until

from openteam.channels.door import names_in
from openteam.system.callers import OWNER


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


def test_team_and_crew_both_reach_the_lead_and_no_member_takes_the_name(stage):
    core = stage.start().core
    assert names_in("@team look") == names_in("@crew look") == ["crew"]          # how a chat door reads it
    for number, word in enumerate(("team", "crew")):                              # how the API takes it
        room = core.say_in_thread(WEB, origin_ref=f"web:{number}", text="sum it up", to=[word])["room"]
        assert core.room(WEB, room)["room"]["lead"]
        stage.finish(room)
    refused("bad_name", core.save_member, WEB, name="Team", harness="claude")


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
