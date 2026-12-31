"""Saved teams: who may be in them, each way of working, where the person is asked, and that a run outlives a restart."""
import json
import threading
import time

from stage import SLACK, WEB, Stage, configure, git, refused, until

from openteam.crew import saved_teams
from openteam.projects import folders as projects
from openteam.system.callers import OWNER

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
    log.clear()                                                                 # silence is no yes
    room, team = start(core, ref="web:2")
    question(core, team, "plan")
    run = core._latest(team)
    run["flow"]["ask"]["at"] -= saved_teams.WAIT_S + 1
    core.db.update("runs", run["id"], flow=json.dumps(run["flow"]))
    ended(core, team, "cancelled")
    ended(core, room, "cancelled")
    assert log == [("builder", False)]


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


# ---- restart, stop ------------------------------------------------------------------------------------------

def test_a_run_goes_on_after_a_restart(stage, repo, home):
    configure(home, repo)
    core, log, held = stage.start().core, [], threading.Event()
    save(core, ask_me={"plan": True, "result": True})
    inner = worker(repo, log=log)

    def act(seat, spec, tools):
        if seat == "reviewer":
            held.set()
            time.sleep(20)
        return inner(seat, spec, tools)
    stage.act = act
    room, team = start(core)
    question(core, team, "plan")
    core.say(WEB, room, text="Go")
    assert held.wait(10)                                   # the check is under way when the daemon ends
    stage.stop()
    second = Stage(home)
    second.act = worker(repo, log=log)
    try:
        core = second.start().core
        question(core, team, "result")
        core.say(WEB, room, text="Keep")
        ended(core, room)
        assert [s for s, _ in log] == ["builder", "builder", "reviewer", "lead"]
        assert "+line of turn" in second.prompts("reviewer")[-1] and "line of turn 2" in (repo / "a.py").read_text()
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
