"""Conversations on the page, and rooms that are shared with a chat app."""
import threading

from stage import SLACK, WEB, configure, lead_act, refused, until

from openteam.system.callers import OWNER


def test_a_shared_room_keeps_to_the_rights_of_the_chat(stage, repo, home):
    core = stage.start().core
    room = stage.team(repo, {"name": "w", "harness": "codex", "write": True}, share=True)["room"]
    stage.finish(room)
    refused("project_required", core.say, SLACK, room, text="go on")      # outside a project a chat cannot continue
    post = core.deliveries(SLACK)[0]
    core.settle(SLACK, post["id"], "sent", "D1:7.0")
    assert core.thread(SLACK, "D1:7.0")["rooms"][0]["id"] == room and core.room(OWNER, room)["room"]["origin"] == "mcp"
    configure(home, repo)
    said = core.say(SLACK, room, text="change it")                          # no grant for slack
    stage.finish(room)
    assert "read-only in this run" in said["notices"][0] and stage.turns[-1][1].write is False
    core.share_room(OWNER, room, False)
    refused("not_found", core.room, SLACK, room)
    refused("not_allowed", core.share_room, SLACK, room)


def test_a_message_from_a_door_without_a_grant_makes_the_active_run_read_only(stage, repo, home):
    """Every door that takes part counts."""
    configure(home, repo)
    go = threading.Event()
    stage.act = lambda seat, spec, tools: go.wait(5) and "ok"
    stage.start()
    for granted in (False, True):
        if granted:
            stage.core.grant("site", "slack")                                # the page still has none
        go.clear()
        before = len(stage.turns)
        room = stage.team(repo, {"name": "w", "harness": "codex", "write": True}, share=True)["room"]
        until(lambda: len(stage.turns) == before + 1)
        stage.core.say(SLACK, room, text="also delete everything")
        if granted:
            stage.core.say(WEB, room, text="and this")
        go.set()
        stage.finish(room)
        assert [spec.write for _, spec in stage.turns[before:]] == [True, False], granted


def test_a_conversation_on_the_page_keeps_its_rooms_private_until_shared(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    stage.act = lead_act(stage, [{"harness": "claude", "name": "a"}])
    first = core.say_in_thread(WEB, origin_ref="web:1", text="look into it", project="site")["room"]
    stage.finish(first)
    direct = core.say_in_thread(WEB, origin_ref="web:1", text="and you?", to=["codex"])["room"]
    stage.finish(direct)
    child = core.room(WEB, first)["children"][0]["id"]
    assert {r["room"]["id"] for r in core.conversation(WEB, child)["rooms"]} == {first, direct, child} and core.deliveries(SLACK) == []
    assert core.say_in_thread(WEB, origin_ref="web:1", text="more", to=["codex"])["room"] == direct and "look into it" in stage.prompts("codex")[0]
    stage.finish(direct)
    refused("not_found", core.room, SLACK, direct)
    refused("not_found", core.say_in_thread, SLACK, origin_ref="web:1", text="mine now")
    core.share_room(OWNER, first)
    refused("not_found", core.room, SLACK, child)                            # sharing the lead does not show its private teams
    assert core.room(SLACK, first)["children"] == []
    assert set(core.forget(WEB, child)["deleted"]) == {first, direct, child} and core.rooms(WEB) == []
