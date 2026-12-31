"""Saved teams: who may be in them, each way of working, where the person is asked, and that a run outlives a restart."""
import json
import threading
import time

import pytest
from stage import AGENT, SLACK, WEB, Stage, git, until
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures

from openteam.agents.adapters import TurnResult
from openteam.crew import saved_teams
from openteam.projects import folders as projects
from openteam.server import mcp
from openteam.system.callers import OWNER, Refused

BUILD = [{"harness": "codex", "part": "works"}, {"harness": "claude", "model": "big", "part": "checks"}]


def save(core, name="build", members=BUILD, way="review", **more):
    return core.teams.save(WEB, name=name, members=members, way=way, **more)


def start(core, team="build", ref="web:1", text="repair it", **more):
    done = core.say_in_thread(WEB, origin_ref=ref, text=text, to=[team], **{"project": "site", "access": "ask", **more})
    return done["room"], done.get("team_room", done["room"])


def run_of(core, room):
    return core.room(OWNER, room)["runs"][-1]


def question(core, room, about):
    """Wait until the team asks this; returns the words."""
    def look():
        run = core._latest(room)
        return run["state"] == "needs_input" and run["flow"]["ask"] and run["flow"]["ask"]["about"] == about and core._open_questions(run["id"])
    return until(look)[0]


def ended(core, room, state="done"):
    until(lambda: run_of(core, room)["state"] not in ("queued", "running", "needs_input"))
    run = run_of(core, room)
    assert run["state"] == state, run
    return run


def worker(repo, findings=(), log=None):
    """The builder writes to a file each time; the checkers answer from `findings`, one after another, then none."""
    left = list(findings)

    def act(seat, spec, tools):
        if log is not None:
            log.append((seat, spec.write))
        now = spec.prompt.split("## Now\n")[-1]
        if "Write the plan" in now:
            return "First this, then that."
        if seat == "lead":
            tools.submit_result(answer="summed up")
            return "ok"
        if "Hand it in with `submit_result` and its field" in now:
            tools.submit_result(answer=f"{seat} looked", findings=left.pop(0) if left else "none")
            return "ok"
        if spec.write:
            with open(repo / "a.py", "a") as out:
                out.write(f"line of turn {len(log or [])}\n")
        return f"work of {seat}"
    return act


# ---- the list -----------------------------------------------------------------------------------------

def test_a_team_is_checked_when_it_is_saved(stage):
    core = stage.core
    core.save_member(WEB, name="Ada", harness="claude", model="small")
    team = save(core, members=[{"harness": "codex", "part": "works"}, {"member": "ada", "part": "checks"}, {"harness": "claude", "part": "checks"}], about="Builds it")
    assert [(m["name"], m["part"]) for m in team["members"]] == [("builder", "works"), ("Ada", "checks"), ("reviewer", "checks")]
    assert core.state(WEB)["teams"] == [team] and team["rounds"] == 2 and not team["problem"]
    two = BUILD + [{"harness": "codex", "part": "works"}]
    for code, change in {"bad_team": dict(members=two), "limit_turns": dict(limits={"turns": 1}), "invalid": dict(rounds=4),
                         "invalid_model": dict(members=[{"harness": "codex", "part": "works", "model": "x"}, BUILD[1]])}.items():
        refused(code, save, core, "other", **change)
    refused("bad_team", save, core, "other", BUILD[:1])
    refused("bad_team", save, core, "other", [{"harness": "claude", "part": "checks"}] * 2, "relay")
    refused("bad_team", save, core, "other", [{"harness": "claude", "part": "checks"}], "deliberation")
    refused("invalid", save, core, "other", limits={"minutes": 31})                     # never above the config
    refused("invalid", save, core, "other", [{**BUILD[0], "write": True}, BUILD[1]])      # rights are not a part of a team
    refused("not_allowed", core.teams.save, SLACK, name="x", members=BUILD)
    refused("invalid_model", save, core, "other", [{**BUILD[0], "sub": {"model": "nothing"}}, BUILD[1]])


def test_one_provider_with_two_models_is_a_team(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    seats = [{"harness": "claude", "model": m, "part": "checks"} for m in ("small", "big")]
    assert [m["name"] for m in save(core, "views", seats, "parallel")["members"]] == ["small", "big"]
    room, team = start(core, "views", access="read")
    ended(core, room)
    assert {(s["name"], s["harness"], s["model"]) for s in core.room(OWNER, team)["seats"]} == {("small", "claude", "small"), ("big", "claude", "big")}


def test_no_two_share_a_name(stage):
    core = stage.core
    core.save_member(WEB, name="Ada", harness="claude")
    save(core)
    for name in ("ADA", "codex", "crew", "lead", "gemini", "two words"):
        refused("bad_name", save, core, name)
    refused("bad_name", save, core, "Build")
    refused("bad_name", core.save_member, WEB, name="BUILD", harness="claude")
    refused("bad_name", save, core, "other", [BUILD[0], {**BUILD[1], "name": "build"}])
    refused("bad_name", save, core, "other", [BUILD[0], {**BUILD[1], "name": "ada"}])
    assert save(core, "Build", was="build")["name"] == "Build"


def test_a_member_that_changes_changes_in_its_teams(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="claude", model="small")
    save(core, "solo", [{"member": "Ada", "part": "works"}], "parallel")
    core.save_member(WEB, name="Bea", harness="claude", model="big", was="Ada")
    assert [(m["name"], m["model"]) for m in core.teams.listed()[0]["members"]] == [("Bea", "big")]
    core.remove_member(WEB, "Bea")
    assert "no longer a member" in core.teams.listed()[0]["problem"]
    refused("member_gone", start, core, "solo")
    assert core.rooms(OWNER) == []


# ---- the ways of working --------------------------------------------------------------------------------

def test_one_builds_and_the_others_review(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core)
    stage.act = worker(repo, ["some", "none"], log)
    room, team = start(core)
    run = ended(core, room)
    assert log == [("builder", True), ("reviewer", False), ("builder", True), ("reviewer", False), ("lead", log[-1][1])]
    check, again = stage.prompts("reviewer")
    assert "+line of turn 1" in check and "work of builder" in check and "a.py (+1 -0)" in check
    assert "reviewer looked" in stage.prompts("builder")[1] and "You checked an earlier state" in again
    assert run["error"] is None and core.result(OWNER, team)["error"] is None
    whole = core.conversation(WEB, room)["rooms"]
    assert [r["room"]["id"] for r in whole] == [room, team] and whole[1]["room"]["team"] == "build"
    assert "reviewer looked" in stage.prompts("lead")[0]


def test_findings_that_are_left_are_said(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, rounds=1)
    stage.act = worker(repo, ["some"] * 5, log)
    room, team = start(core)
    ended(core, room)
    assert [s for s, _ in log] == ["builder", "reviewer", "builder", "reviewer", "lead"]
    assert "Reviewer still reports problems" in core.result(OWNER, team)["error"] and "still reports" in stage.prompts("lead")[0]


def test_a_checker_must_say_whether_it_found_something(stage, repo, home):
    configure(home, repo)
    core, seen = stage.start().core, {}
    save(core)

    def act(seat, spec, tools):
        listed = {t["name"]: t for t in mcp.tools(core, tools.p)}.get("submit_result")
        if seat != "lead":
            seen[seat] = listed["inputSchema"]["required"], "findings" in listed["inputSchema"]["properties"]
        if seat == "reviewer":
            refused("findings_needed", tools.submit_result, answer="fine, no problems")
            tools.submit_result(answer="fine", findings="none")
        return "done"
    stage.act = act
    room, _ = start(core)
    ended(core, room)
    assert seen == {"builder": (["answer"], False), "reviewer": (["answer", "findings"], True)}


def test_words_alone_do_not_count_as_no_findings(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core, rounds=1)
    stage.act = lambda seat, spec, tools: "I found no problems."          # never through the tool
    room, team = start(core)
    ended(core, room)
    assert "still reports problems" in core.result(OWNER, team)["error"]


def test_one_after_another(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, members=[BUILD[1], BUILD[0], {"harness": "claude", "part": "plans"}], way="relay")
    stage.act = worker(repo, log=log)
    room, _ = start(core)
    ended(core, room)
    assert log[:3] == [("planner", False), ("builder", True), ("reviewer", False)]
    assert "First this" in stage.prompts("builder")[0] and "work of builder" in stage.prompts("reviewer")[0] and "First this" in stage.prompts("reviewer")[0]


def test_each_on_their_own_and_checking_each_other(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    pair = [{"harness": "claude", "part": "checks"}, {"harness": "codex", "part": "checks"}]
    for way, turns in (("parallel", 2), ("deliberation", 4)):
        save(core, way[:4], pair, way)
        stage.turns.clear()
        room, team = start(core, way[:4], f"web:{way}")
        ended(core, room)
        assert len([s for s in stage.seats() if s != "lead"]) == turns
        assert ("This is the checking round" in stage.prompts("codex")[-1]) == (way == "deliberation")
        assert "answer of" not in stage.prompts("claude")[0]
        assert core.room(OWNER, team)["runs"][0]["mode"] == way


def test_a_member_that_fails(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core, members=BUILD + [{"harness": "claude", "part": "checks"}])
    stage.act = lambda seat, spec, tools: TurnResult("quota", error="used up") if seat == "builder" else "x"
    room, team = start(core)
    ended(core, room)
    assert run_of(core, team)["state"] == "failed" and "reviewer" not in stage.seats()
    plain = worker(repo)
    stage.act = lambda seat, spec, tools: TurnResult("quota", error="used up") if seat == "reviewer" else plain(seat, spec, tools)
    room, team = start(core, ref="web:2")
    ended(core, room)
    assert run_of(core, team)["state"] == "done" and "used up" in run_of(core, team)["error"]
    stage.act = lambda seat, spec, tools: TurnResult("quota", error="used up") if "reviewer" in seat else plain(seat, spec, tools)
    room, team = start(core, ref="web:3")
    ended(core, room)
    assert "The check was not completed" in run_of(core, team)["error"]


# ---- rights ---------------------------------------------------------------------------------------------

def test_a_team_brings_no_rights(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core)
    stage.act = worker(repo, log=log)
    room, team = start(core, access="read")
    ended(core, room)
    assert not any(w for _, w in log) and "give the exact change that you propose" in stage.prompts("builder")[0]
    check = stage.prompts("reviewer")[0]
    assert "Check what builder proposes" in check and "What changed in the files" not in check
    core.set_access(WEB, room, "ask")                       # the conversation gets it later, and only the one who works
    assert {s["name"]: s["write"] for s in core.room(OWNER, team)["seats"]} == {"builder": True, "reviewer": False}
    log.clear()
    assert start(core) == (room, team)
    ended(core, room)
    assert log[0] == ("builder", True)
    refused("no_write_grant", start, core, ref="web:9", access="write")


def test_from_a_chat_app(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, ask_me={"plan": True})
    stage.act = worker(repo, log=log)
    assert "build" in core.thread(SLACK, "D1:5")["members"]
    done = core.say_in_thread(SLACK, origin_ref="D1:5", text="repair it", to=["build"], project="site")
    question(core, done["team_room"], "plan")
    asked = [d for d in core.deliveries(SLACK) if d["kind"] == "question"]
    assert len(asked) == 1 and asked[0]["origin_ref"] == "D1:5" and "Go" in asked[0]["text"]
    core.say_in_thread(SLACK, origin_ref="D1:5", text="Go")
    ended(core, done["room"])
    assert not any(w for _, w in log) and [d["text"] for d in core.deliveries(SLACK) if d["kind"] == "result"] == ["summed up"]
    refused("one_team", core.say_in_thread, SLACK, origin_ref="D1:6", text="x", to=["build", "codex"])


def test_a_lead_and_a_coding_agent_start_a_team_by_name(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, about="Builds and reviews")
    plain = worker(repo, log=log)

    def act(seat, spec, tools):
        if seat == "lead" and "has ended" not in spec.prompt:
            assert "build (Builds and reviews)" in spec.prompt
            refused("invalid", tools.start_team, task="t", project="site", team="build", mode="parallel")
            tools.start_team(task="do it", project="site", team="build")
            return "started"
        return plain(seat, spec, tools)
    stage.act = act
    room = core.start_task(WEB, text="change it", project="site", access="ask")["room"]
    ended(core, room)
    assert log[:2] == [("builder", True), ("reviewer", False)]
    log.clear()
    own = core.start_team(AGENT, task="t", cwd=str(repo), team="build")["room"]
    ended(core, own)
    assert log == [("builder", False), ("reviewer", False)]
    assert core.start_team(AGENT, task="t", cwd=str(repo), team="build", write=True, dry_run=True)["seats"][0]["write"]
    names = mcp.handle(core, AGENT, {"id": 1, "method": "tools/call", "params": {"name": "list_models", "arguments": {}}})
    assert '"ready_teams"' in names["result"]["content"][0]["text"]


# ---- the person is asked -----------------------------------------------------------------------------------

def test_the_plan_waits_for_the_person(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, ask_me={"plan": True})
    stage.act = worker(repo, log=log)
    room, team = start(core)
    asked = question(core, team, "plan")
    assert asked["options"] == ["Go", "Stop"] and log == [("builder", False)]
    assert core.room(OWNER, room)["runs"][-1]["state"] == "needs_input"
    core.say(WEB, room, text="Go, but leave out the second part")              # not the word alone: a change
    until(lambda: len(log) == 2)
    question(core, team, "plan")
    assert log == [("builder", False)] * 2 and "leave out the second part" in stage.prompts("builder")[1].split("## Now")[1]
    core.say(WEB, room, text="go.")
    ended(core, room)
    assert log[2:4] == [("builder", True), ("reviewer", False)]
    assert "leave out the second part" in stage.prompts("reviewer")[0]


def test_stop_at_the_plan_ends_it_without_another_turn(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, ask_me={"plan": True})
    stage.act = worker(repo, log=log)
    room, team = start(core)
    question(core, team, "plan")
    core.say(WEB, team, text="Stop")
    ended(core, room, "cancelled")
    ended(core, team, "cancelled")
    assert log == [("builder", False)] and "Stopped at the plan" in stage.messages(team, "notice")[-1]["text"]


def test_the_result_waits_for_the_person(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, ask_me={"result": True})
    stage.act = worker(repo, log=log)
    room, team = start(core)
    asked = question(core, team, "result")
    assert asked["options"] == ["Keep", "Send back"] and "1 file: a.py" in asked["text"]
    core.say(WEB, room, text="Send back")
    question(core, team, "back")
    core.say(WEB, room, text="use shorter names")
    question(core, team, "result")
    assert [s for s, _ in log] == ["builder", "reviewer"] * 2 and "use shorter names" in stage.prompts("builder")[1].split("## Now")[1]
    core.say(WEB, room, text="Keep")
    ended(core, room)
    assert run_of(core, team)["state"] == "done" and "line of turn 1" in (repo / "a.py").read_text()
    stage.act = lambda seat, spec, tools: tools.submit_result(answer="nothing to do", findings="none") and "ok"
    room, team = start(core, ref="web:2")
    ended(core, room)                                      # nothing was changed, so nothing is asked


def test_discard_puts_a_separate_copy_back(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core, ask_me={"result": True})

    def act(seat, spec, tools):
        if spec.write:
            with open(f"{spec.cwd}/a.py", "a") as out:
                out.write("more\n")
            with open(f"{spec.cwd}/new.py", "w") as out:
                out.write("new\n")
        elif seat == "reviewer":
            tools.submit_result(answer="ok", findings="none")
        return "ok"
    stage.act = act
    room, team = start(core, place={})
    folder = projects.Path(core.room(OWNER, team)["room"]["cwd"])
    assert question(core, team, "result")["options"] == ["Keep", "Send back", "Discard"]
    core.share_room(OWNER, room, True, "slack")
    refused("not_allowed", core.say, SLACK, room, text="Discard")       # no write grant, and nothing is decided from there
    assert (folder / "new.py").exists()
    (folder / "a.py").write_text("the person was here\n")
    refused("changed_since", core.say, WEB, room, text="Discard")
    (folder / "a.py").write_text("one\nmore\n")
    git(folder, "status")
    core.db.update("runs", core._latest(team)["id"], tree_after=json.dumps(projects.tree(str(folder))))
    core.say(WEB, room, text="Discard")
    ended(core, room, "cancelled")
    assert (folder / "a.py").read_text() == "one\n" and not (folder / "new.py").exists()


def test_at_its_limit_a_team_asks(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, rounds=3, limits={"turns": 2})
    stage.act = worker(repo, ["some"] * 9, log)
    room, team = start(core)
    asked = question(core, team, "limit")
    assert asked["options"] == ["Go on", "Stop and report"] and "2 of its 2 turns" in asked["text"] and "the repair by Builder" in asked["text"]
    core.say(WEB, room, text="look at the tests first")                         # noted, but no yes
    question(core, team, "limit")
    assert len(log) == 2
    core.say(WEB, room, text="Go on")
    until(lambda: len(log) == 4)
    question(core, team, "limit")
    assert "look at the tests first" in stage.prompts("builder")[1].split("## Now")[1]
    core.say(WEB, room, text="Stop and report")
    ended(core, room)
    assert run_of(core, team)["state"] == "done" and "Stopped at its limit" in run_of(core, team)["error"] and log[-1][0] == "lead"


def test_waiting_takes_no_time_and_silence_is_no_yes(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    save(core, ask_me={"plan": True}, limits={"minutes": 10})
    stage.act = worker(repo, log=log)
    room, team = start(core)
    question(core, team, "plan")
    run = core._latest(team)
    core.db.update("runs", run["id"], flow=json.dumps({**run["flow"], "paused": time.time() - 3600}))
    core.say(WEB, room, text="Go")
    assert 3500 < core._latest(team)["deadline"] - run["deadline"] < 3700
    ended(core, room)
    room, team = start(core, ref="web:2")
    question(core, team, "plan")
    run = core._latest(team)
    run["flow"]["ask"]["at"] -= saved_teams.WAIT_S + 1
    core.db.update("runs", run["id"], flow=json.dumps(run["flow"]))
    ended(core, team, "cancelled")
    ended(core, room, "cancelled")
    assert "write to @build" in stage.messages(team, "notice")[-1]["text"] and log[-1] == ("builder", False)


def test_the_minutes_of_a_team_are_looked_at_between_turns(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core, limits={"minutes": 1})
    inner = worker(repo)

    def act(seat, spec, tools):
        if seat == "builder":
            core.db.run("UPDATE runs SET deadline=deadline-120 WHERE flow IS NOT NULL")
        return inner(seat, spec, tools)
    stage.act = act
    room, team = start(core)
    assert "1 minutes" in question(core, team, "limit")["text"]
    core.say(WEB, room, text="Go on")
    ended(core, room)
    assert "reviewer" in stage.seats()


def test_a_question_of_a_member_and_a_message_on_the_way(stage, repo, home):
    configure(home, repo)
    core, log, go = stage.start().core, [], threading.Event()
    save(core)
    inner = worker(repo, log=log)

    def act(seat, spec, tools):
        if seat == "builder" and "answered your question" not in spec.prompt and not log:
            log.append("asked")
            tools.ask_user(question="Which colour?")
            return "I wait."
        if seat == "builder" and len(log) == 1:
            go.wait(5)
        return inner(seat, spec, tools)
    stage.act = act
    room, team = start(core)
    until(lambda: run_of(core, team)["state"] == "needs_input")
    core.say(WEB, room, text="blue")
    until(lambda: stage.seats().count("builder") == 2)
    core.say(WEB, team, text="and keep it short")
    go.set()
    ended(core, room)
    assert [s for s in stage.seats()] == ["builder", "builder", "builder", "reviewer", "lead"]     # the checker did not begin early
    assert "keep it short" in stage.prompts("builder")[2] and "keep it short" in stage.prompts("reviewer")[0]


# ---- restart, stop ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("at", ["plan", "asked", "check", "result"])
def test_a_run_goes_on_after_a_restart(stage, repo, home, at):
    configure(home, repo)
    core, log, held = stage.start().core, [], threading.Event()
    save(core, ask_me={"plan": True, "result": True})
    inner = worker(repo, log=log)

    def act(seat, spec, tools):
        if (at == "plan" and seat == "builder") or (at == "check" and seat == "reviewer"):
            held.set()
            time.sleep(20)
        return inner(seat, spec, tools)
    stage.act = act
    room, team = start(core)
    if at in ("check", "result"):
        question(core, team, "plan")
        core.say(WEB, room, text="Go")
    held.wait(5) if at in ("plan", "check") else question(core, team, "plan" if at == "asked" else "result")
    stage.stop()
    second = Stage(home)
    second.act = worker(repo, log=log)
    try:
        core = second.start().core
        if at in ("plan", "asked"):
            question(core, team, "plan")
            core.say(WEB, room, text="Go")
        question(core, team, "result")
        core.say(WEB, room, text="Keep")
        ended(core, room)
        assert [s for s, _ in log] == ["builder", "builder", "reviewer", "lead"]
        assert "+line of turn" in (second.prompts("reviewer") or stage.prompts("reviewer"))[-1]
    finally:
        second.stop()


def test_a_crash_while_it_writes_ends_the_run(stage, repo, home):
    configure(home, repo)
    core = stage.core
    save(core)
    room, team = start(core)
    turn = core.claim()
    core.prepare(turn)
    second = Stage(home)
    second.act = worker(repo)
    try:
        second.start()
        until(lambda: run_of(second.core, team)["state"] == "needs_input")
        second.core.say(WEB, room, text="Stop")
        ended(second.core, room)
        assert run_of(second.core, team)["state"] == "lost" and second.seats() == ["lead"]
    finally:
        second.stop()


def test_stop_ends_the_team_with_its_lead(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core)
    stage.act = lambda seat, spec, tools: time.sleep(20) or "late"
    room, team = start(core)
    until(lambda: stage.turns)
    core.cancel(WEB, room)
    ended(core, room, "cancelled")
    ended(core, team, "cancelled")


def test_a_room_keeps_the_team_it_was_made_with(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core)
    stage.act = worker(repo)
    room, team = start(core)
    ended(core, room)
    again = start(core, text="and the tests")
    assert again == (room, team)                          # the same team goes on, with what it remembers
    ended(core, room)
    assert core.room(OWNER, team)["runs"][-1]["team"]["way"] == "review"
    save(core, was="build", rounds=1)
    changed = start(core, text="once more")
    assert changed[0] == room and changed[1] != team
    ended(core, room)
    assert [r["ask"] for r in core.teams.runs("build")] == ["once more", "and the tests", "repair it"]
    core.teams.remove(WEB, "build")
    with pytest.raises(Refused):
        start(core)


def test_members_named_in_a_message_work_in_a_way_without_a_saved_team(stage, repo, home):
    configure(home, repo)
    core, log = stage.start().core, []
    core.save_member(WEB, name="Kay", harness="claude")
    stage.act = worker(repo, ["some"], log)
    pair = dict(origin_ref="web:1", to=["codex", "Kay"], project="site", access="ask")
    done = core.say_in_thread(WEB, text="repair it", way="review", **pair)
    ended(core, done["room"])
    assert [seat for seat, _ in log] == ["codex", "Kay", "codex", "Kay", "lead"] and not any(write for seat, write in log if seat == "Kay")
    assert run_of(core, done["team_room"])["team"]["team"] == "Codex and Kay" and core.teams.names() == []
    again = core.say_in_thread(WEB, text="and the tests", way="review", **pair)
    assert again["team_room"] == done["team_room"]
    ended(core, done["room"])
    other = core.say_in_thread(WEB, text="and now you", way="relay", **{**pair, "to": ["Kay", "codex"]})
    assert other["team_room"] != done["team_room"]
    with pytest.raises(Refused):
        core.say_in_thread(WEB, text="alone", way="review", **{**pair, "origin_ref": "web:2", "to": ["Kay"]})


# ---- together with the rest --------------------------------------------------------------------------------

def test_each_member_of_a_team_has_its_own_helpers_web_and_tools(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    core.save_member(WEB, name="Ada", harness="claude", web=True, sub={"depth": 1})
    team = save(core, members=[{**BUILD[0], "sub": {"depth": 3, "model": "any"}}, {"member": "Ada", "part": "checks"}, {"harness": "claude", "part": "checks"}])
    assert [bool(m["sub"]) for m in team["members"]] == [True, True, False] and [m["web"] for m in team["members"]] == [False, True, False]
    stage.act = worker(repo)
    room, _ = start(core)
    ended(core, room)
    given = {seat: (spec.sub and (spec.sub["depth"], spec.sub["model"]), spec.web) for seat, spec in stage.turns if seat != "lead"}
    assert given == {"builder": ((3, "any"), False), "Ada": ((1, "same"), True), "reviewer": (None, False)}


def test_a_routine_can_be_for_a_team(stage, repo, home):
    configure(home, repo)
    core = stage.start().core
    save(core)
    assert "build" in core.routines.targets()
    core.routines.save(WEB, name="nightly", text="look", to="build", project="site", access="read", when={"every": "day", "at": "03:00"})
    room = core.routines.run_now(WEB, core.routines.named("nightly")["id"])["room"]
    ended(core, room)
    assert {"builder", "reviewer"} <= set(stage.seats())


def test_stopping_a_member_of_a_team_to_say_something(stage, repo, home):
    """Only the member at work is stopped. The team goes on in its way, and nobody is told twice."""
    configure(home, repo)
    core = stage.start().core
    save(core)
    begun, plain = threading.Event(), worker(repo)

    def act(seat, spec, tools):
        if seat == "builder" and not begun.is_set():
            begun.set()
            time.sleep(1)
        return plain(seat, spec, tools)
    stage.act = act
    room, team = start(core)
    assert begun.wait(10)
    core.say(WEB, team, text="use whole cents", now=True)
    ended(core, room)
    assert [s for s in stage.seats() if s != "lead"] == ["builder", "builder", "reviewer"]
    assert stage.prompts("builder")[1].count("use whole cents") == 1 and "use whole cents" in stage.prompts("reviewer")[0]
