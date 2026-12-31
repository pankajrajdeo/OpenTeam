"""Named members: their rights, who leads, and what each chat app sees."""

import base64
import struct

from stage import AGENT, SLACK, TEAMS, WEB, configure, lead_act, refused

from openteam.system.callers import OWNER


# ---- named members -----------------------------------------------------------------------------------

def test_a_named_member_works_everywhere(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    ada = core.save_member(WEB, name="Ada", harness="claude", model="small", role="reads tests")
    assert ada["name"] == "Ada" and core.state(WEB)["members"] == [ada] and "Ada" in core.thread(WEB, "web:1")["members"]
    room = core.say_in_thread(WEB, origin_ref="web:1", text="look", to=["ada"], project="site")["room"]
    stage.finish(room)
    [seat] = core.room(WEB, room)["seats"]
    assert (seat["name"], seat["harness"], seat["model"], seat["role"]) == ("Ada", "claude", "small", "reads tests")
    assert core.say_in_thread(WEB, origin_ref="web:1", text="again", to=["ada"])["room"] == room
    stage.finish(room)
    team = core.start_team(AGENT, task="t", cwd=str(repo), seats=[{"harness": "ada", "model": "big"}, {"harness": "codex"}])["room"]
    assert [(s["name"], s["harness"], s["model"]) for s in core.room(OWNER, team)["seats"]] == [("Ada", "claude", "big"), ("codex", "codex", None)]
    core.save_member(WEB, name="Bea", harness="codex", was="ada")
    assert [m["name"] for m in core.members()] == ["Bea"]
    core.remove_member(WEB, "bea")
    refused("harness_unavailable", core.say_in_thread, WEB, origin_ref="web:2", text="x", to=["bea"])


def test_a_refusal_names_the_field_of_the_form_it_is_about(stage):
    assert refused("bad_name", stage.core.save_member, WEB, name="two words", harness="claude").body()["field"] == "name"


def test_member_names_and_rights(stage):
    core = stage.core
    core.save_member(WEB, name="Ada", harness="claude")
    for name in ("ada", "codex", "crew", "lead", "human", "two words", "1st", "project"):
        refused("bad_name", core.save_member, WEB, name=name, harness="claude")
    refused("invalid", core.save_member, WEB, name="Bo", harness="nothing")
    refused("not_found", core.save_member, WEB, name="Bo", harness="claude", was="cy")
    refused("not_allowed", core.save_member, SLACK, name="Bo", harness="claude")
    refused("not_allowed", core.set_crew, SLACK, off=[])


def test_a_named_writer_follows_the_same_rule(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="claude")
    core.save_member(WEB, name="Cody", harness="codex")
    core.grant("site", "web")
    core.grant("site", "slack")
    for p, ref, ada in ((WEB, "web:", True), (SLACK, "D1:", False)):  # in Slack nobody could answer Claude's questions
        for name, writes in (("ada", ada), ("cody", True)):
            room = core.say_in_thread(p, origin_ref=ref + name, text="change it", to=[name], project="site")["room"]
            assert core.room(p, room)["seats"][0]["write"] is writes, (ref, name)
            stage.finish(room)


def test_who_leads_and_who_is_off(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="codex", model="small")

    def leads():
        room = core.start_task(WEB, text="hello")["room"]
        stage.finish(room)
        [seat] = core.room(WEB, room)["seats"]
        return seat["name"], seat["harness"], seat["model"]
    assert leads() == ("lead", "claude", None)
    core.set_crew(WEB, lead="ada")
    assert leads() == ("lead", "codex", "small")
    core.remove_member(WEB, "Ada")
    assert core.set_crew(WEB, off=["claude"]) == {"lead": None, "off": ["claude"]} and leads()[1] == "codex"
    refused("harness_unavailable", core.start_team, AGENT, task="t", cwd=str(repo), seats=[{"harness": "claude"}])
    refused("invalid", core.set_crew, WEB, lead="nobody")
    refused("invalid", core.set_crew, WEB, off=["nobody"])
    assert core.state(WEB)["harnesses"]["claude"]["off"] is True


def test_no_chat_app_sees_the_rooms_of_another(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    stage.act = lead_act(stage, [{"name": "a", "harness": "codex"}])
    rooms = {p: core.start_task(p, text=f"for {p.scope}", project="site", origin_ref="C1:1")["room"] for p in (SLACK, TEAMS)}
    for room in rooms.values():
        stage.finish(room)
    for mine, other in ((SLACK, TEAMS), (TEAMS, SLACK)):
        room, foreign = rooms[mine], rooms[other]
        child = core.room(OWNER, foreign)["children"][0]["id"]
        for hidden in (foreign, child):
            for call in (core.room, core.status, core.result, core.cancel):
                refused("not_found", call, mine, hidden)
            refused("not_found", core.say, mine, hidden, text="x")
            refused("not_found", core.events, mine, 0, hidden)
        assert {r["id"] for r in core.rooms(mine)} == {room, core.room(OWNER, room)["children"][0]["id"]}
        assert {e["room"] for e in core.events(mine, 0)[0]} == {r["id"] for r in core.rooms(mine)}
        # the same words for a place would still be two threads
        assert {r["id"] for r in core.thread(mine, "C1:1")["rooms"]} == {r["id"] for r in core.rooms(mine)}
        posts = core.deliveries(mine)
        assert posts and {d["room"] for d in posts} <= {r["id"] for r in core.rooms(mine)}
        refused("not_found", core.settle, other, posts[0]["id"], "sent")
        core.settle(mine, posts[0]["id"], "sent")
    assert core.say_in_thread(TEAMS, origin_ref="C1:1", text="more")["room"] == rooms[TEAMS]
    assert {d["room"] for d in core.deliveries(OWNER)} >= set(rooms.values())


def test_a_grant_and_a_budget_belong_to_one_chat_app(stage, repo, home):
    configure(home, repo, slack={"runs_per_day": 1}, teams={"runs_per_day": 1})
    core = stage.start().core
    core.grant("site", "slack")
    assert core._may_write("slack", "site") and not core._may_write("teams", "site")
    for chat in (SLACK, TEAMS):
        stage.finish(core.start_task(chat, text="x", project="site")["room"])
        assert f"{chat.scope}.runs_per_day" in refused("limit_day", core.start_task, chat, text="x").next


def test_a_shared_room_is_in_one_chat_app(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    started = stage.team(repo, "a", share=True)
    assert started["shared_in"] == "slack"                 # none is on
    room = started["room"]
    stage.finish(room)
    assert core.share_room(OWNER, room)["door"] == "slack"
    assert "--off" in refused("shared_elsewhere", core.share_room, OWNER, room, True, "teams").next
    refused("invalid", core.share_room, OWNER, room, True, "irc")
    waiting = core.deliveries(SLACK)
    core.settle(SLACK, waiting[0]["id"], "sent", "D1:7.0")
    core.say(SLACK, room, text="go on")
    stage.finish(room)
    assert core.deliveries(SLACK)
    core.share_room(OWNER, room, False)
    refused("not_found", core.room, SLACK, room)
    refused("not_found", core.room, TEAMS, room)

    assert core.share_room(OWNER, room, True, "teams")["door"] == "teams"
    assert core.deliveries(SLACK) == [] and [d["origin_ref"] for d in core.deliveries(TEAMS)] == [None]
    refused("not_found", core.room, SLACK, room)
    core.settle(TEAMS, core.deliveries(TEAMS)[0]["id"], "sent", "19:c;messageid=5")
    assert core.thread(TEAMS, "19:c;messageid=5")["rooms"][0]["id"] == room and core.thread(SLACK, "D1:7.0")["rooms"] == []

    (home / "teams.json").write_text('{"on": true}')
    assert stage.team(repo, "a", share=True)["shared_in"] == "teams"      # the one that is on
    mine = core.start_task(SLACK, text="x", project="site", origin_ref="D1:9")["room"]
    assert refused("shared_elsewhere", core.share_room, OWNER, mine, True, "teams").next is None


# ---- profile pictures ----------------------------------------------------------------------------------

def test_a_picture_stays_with_its_member_and_only_real_pictures_are_taken(stage):
    core, look = stage.core, lambda: stage.core.state(WEB)["pictures"]
    core.save_member(WEB, name="Ada", harness="claude")
    core.save_member(WEB, name="Bea", harness="claude")
    assert look()["Ada"] != look()["Bea"]                      # a new member gets one that nobody has
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 256, 256) + bytes(9)
    own = core.pictures.keep(WEB, base64.b64encode(png).decode())["picture"]
    core.pictures.set(WEB, "ada", own)
    core.pictures.set(WEB, "lead", "fox")
    core.save_member(WEB, name="Eve", harness="claude", was="Ada")
    assert look()["Eve"] == own and "Ada" not in look() and look()["lead"] == "fox" and core.pictures.file(own).read_bytes() == png
    core.remove_member(WEB, "Eve")
    assert "Eve" not in look()
    for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", png + bytes(400_000), png.replace(struct.pack(">I", 256), struct.pack(">I", 5000))):
        refused("invalid", core.pictures.keep, WEB, base64.b64encode(bad).decode())
    for bad in ("../../config.toml", "nobody", "f" * 32):
        refused("invalid", core.pictures.set, WEB, "human", bad)
    refused("not_allowed", core.pictures.set, AGENT, "lead", "cat")
