"""Named members: their rights, and what each chat app sees."""
import base64
import struct

from stage import AGENT, SLACK, TEAMS, WEB, configure, lead_act, refused

from openteam.system.callers import OWNER


def test_only_the_page_names_members_and_takes_only_real_pictures(stage):
    core, look = stage.core, lambda: stage.core.state(WEB)["pictures"]
    core.save_member(WEB, name="Ada", harness="claude")
    for name in ("ada", "codex", "crew", "lead", "human", "two words"):
        refused("bad_name", core.save_member, WEB, name=name, harness="claude")
    refused("invalid", core.save_member, WEB, name="Bo", harness="nothing")
    refused("not_allowed", core.save_member, SLACK, name="Bo", harness="claude")
    refused("not_allowed", core.set_crew, SLACK, off=[])
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 256, 256) + bytes(9)
    own = core.pictures.keep(WEB, base64.b64encode(png).decode())["picture"]
    core.pictures.set(WEB, "ada", own)
    core.save_member(WEB, name="Eve", harness="claude", was="Ada")
    assert look()["Eve"] == own and core.pictures.file(own).read_bytes() == png          # the picture stays with its member
    for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", png + bytes(400_000), png.replace(struct.pack(">I", 256), struct.pack(">I", 5000))):
        refused("invalid", core.pictures.keep, WEB, base64.b64encode(bad).decode())
    for bad in ("../../config.toml", "nobody", "f" * 32):
        refused("invalid", core.pictures.set, WEB, "human", bad)
    refused("not_allowed", core.pictures.set, AGENT, "lead", "cat")


def test_no_chat_app_sees_the_rooms_grants_or_budget_of_another(stage, repo, home):
    configure(home, repo, slack={"runs_per_day": 1}, teams={"runs_per_day": 1})
    core = stage.start().core
    core.grant("site", "slack")
    assert core._may_write("slack", "site") and not core._may_write("teams", "site")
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
        assert {r["id"] for r in core.thread(mine, "C1:1")["rooms"]} == {r["id"] for r in core.rooms(mine)}     # the same words for a place are two threads
        posts = core.deliveries(mine)
        assert posts and {d["room"] for d in posts} <= {r["id"] for r in core.rooms(mine)}
        refused("not_found", core.settle, other, posts[0]["id"], "sent")
    refused("limit_day", core.start_task, SLACK, text="x")
    shared = stage.team(repo, "a", share=True)["room"]                       # a shared room is in one chat app
    stage.finish(shared)
    assert shared in {d["room"] for d in core.deliveries(SLACK)}
    assert "--off" in refused("shared_elsewhere", core.share_room, OWNER, shared, True, "teams").next
    core.share_room(OWNER, shared, False)
    assert core.share_room(OWNER, shared, True, "teams")["door"] == "teams"
    assert shared not in {d["room"] for d in core.deliveries(SLACK)}
    refused("not_found", core.room, SLACK, shared)
