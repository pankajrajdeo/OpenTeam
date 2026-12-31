"""Shared work: a lead splits a goal, members work at the same time, and the results come together."""
import json
import threading
import time
from pathlib import Path

import pytest

from openteam.agents.adapters import TurnResult
from openteam.crew import joining, stall
from openteam.system.callers import OWNER, Principal, Refused
from stage import WEB, configure, git, refused, until


def mine(spec):
    """The number of the task that a prompt is about; None for the lead."""
    ask = spec.prompt.split("## Objective\n")[1]
    return int(ask.split("Your task is number ")[1].split(":")[0]) if "Your task is number" in ask else None


PROOF = "`make test` passes"


def told(*plan):
    """The tasks of a plan, each with something by which it can be seen that it is finished."""
    return [{"done_when": PROOF, **t} for t in plan]


def crew(stage, repo, home, plan, work, then=None, check=False, **tables):
    """A lead that makes this plan, members that do `work(number, spec, tools)`, and a lead that ends it. `check`: a second
    agent checks the result (test_review.py)."""
    configure(home, repo, **tables)
    stage.core.tasks.save_crew(WEB, "site", check=check)
    stage.core.grant("site", "web", hours=1)
    for name, harness in (("Ada", "codex"), ("Grace", "codex"), ("Lin", "claude")):
        stage.core.save_member(WEB, name=name, harness=harness)
    planned = []

    def act(seat, spec, tools):
        if seat != "lead":
            return work(mine(spec), spec, tools) or f"done by {seat}"
        if not planned:
            planned.append(tools.call("plan_tasks", tasks=told(*plan)))
            return "The crew is at it."
        return (then and then(spec, tools)) or "All is there."
    stage.act = act
    stage.start()
    return stage.core.say_in_thread(WEB, origin_ref="web:job", text="Build the shop", project="site", access="write")["room"]


def listed(stage, room):
    return {t["number"]: t for t in stage.core.tasks.list(WEB, room=room)["tasks"]}


def write(spec, name, text):
    Path(spec.cwd, name).write_text(text)


def test_members_work_at_the_same_time_and_their_work_comes_together(stage, repo, home):
    both = threading.Barrier(2, timeout=8)

    def work(number, spec, tools):
        if number in (1, 2):
            both.wait()                                   # neither gets on without the other
            write(spec, f"part{number}.py", f"part {number}\n")
            assert f"## Done when\n{PROOF}" in spec.prompt
            return f"I wrote part {number}." + "x" * 5_000 + " The end."
        assert (Path(spec.cwd) / "part1.py").exists() and (Path(spec.cwd) / "part2.py").exists()
        assert "I wrote part 1." in spec.prompt and spec.prompt.count("x The end.\nChanged, and joined into the files you have: part") == 2
        return "Checked: both parts fit."
    room = crew(stage, repo, home, [{"title": "Part one", "for": "Ada"}, {"title": "Part two", "for": "grace"},
                                    {"title": "Check the whole", "for": "Lin", "after": [1, 2], "write": False}], work)
    assert stage.finish(room, 20)["answers"][0]["answer"] == "All is there."
    done = listed(stage, room)
    assert {n: t["state"] for n, t in done.items()} == {1: "done", 2: "done", 3: "done"}
    assert done[1]["files"] == ["part1.py"] and done[2]["by"] == "Grace" and done[3]["result"] == "Checked: both parts fit."
    cwds = {mine(spec): spec.cwd for seat, spec in stage.turns if seat != "lead"}
    here = stage.core.room(WEB, room)["room"]
    assert len({cwds[1], cwds[2], str(repo), here["cwd"]}) == 4 and cwds[3] == here["cwd"] and here["copy"]
    assert not (repo / "part1.py").exists()               # the person has not brought it in
    [woken] = [spec for seat, spec in stage.turns if seat == "lead"][1:]
    assert "Task 1, Part one (Ada): done, not checked. Changed and joined: part1.py." in woken.prompt and "3. [done] Check the whole (Lin)" in woken.prompt
    (repo / "part1.py").write_text("the person's\n")
    with pytest.raises(Refused):
        joining.bring(stage.core, WEB, room)
    assert (repo / "part1.py").read_text() == "the person's\n" and not (repo / "part2.py").exists()
    (repo / "part1.py").unlink()
    assert joining.bring(stage.core, WEB, room) == {"files": ["part1.py", "part2.py"], "branch": git(repo, "branch", "--show-current").strip()}
    assert (repo / "part2.py").read_text() == "part 2\n" and stage.core.room(WEB, room)["room"]["tasks"] == {"all": 3, "done": 3, "yours": 0}
    assert not stage.core.holding


def checked(stage, home, repo, *checks, setup="", after_join=True):
    """The project of these tests with checks that the person lets run by themselves."""
    home.mkdir(exist_ok=True)
    (home / "projects.json").write_text(json.dumps({"site": str(repo)}))
    stage.core.checks.save("site", setup, [{"name": n, "command": c} for n, c in checks], after_join=after_join)


def test_work_that_breaks_a_check_goes_back_and_what_was_broken_before_does_not_count(stage, repo, home):
    asked = []

    def work(number, spec, tools):
        if number:
            return write(spec, "a.py", "broken\n")
        asked.append(spec)
        here = Path(stage.core.room(WEB, room)["room"]["cwd"])
        assert (here / "a.py").read_text() == "one\n" and not (here / "report.txt").exists()       # the join was taken back, and nothing of the check stays
        assert "a.py says broken" in spec.prompt and "Old" not in spec.prompt.split("## Objective")[1]
        write(spec, "a.py", "whole\n")
    checked(stage, home, repo, ("Tests", "echo x > report.txt; test -f ready || exit 9; ! grep broken a.py || { echo a.py says broken; exit 1; }"), ("Old", "exit 1"),
            setup="touch ready; echo ready >> \"$(git rev-parse --git-common-dir)/info/exclude\"")
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], work)
    stage.finish(room, 20)
    [task] = listed(stage, room).values()
    assert len(asked) == 1 and task["word"] == "done" and task["checked"] and task["files"] == ["a.py"]
    assert [m["text"] for m in stage.messages(room, "notice") if "failed already before" in m["text"]] == [
        "This check failed already before the work of the members came in: Old. Nobody's work is sent back for it."]
    assert "Checks after the last join: Tests passed, Old failed." in stage.prompts("lead")[-1]


def test_marks_that_stay_are_never_joined(stage, repo, home):
    """Work on the same lines goes back to its member. And without the person's switch no check runs on the joined work."""
    checked(stage, home, repo, ("Tests", "true"), after_join=False)
    asked = []

    def work(number, spec, tools):
        if number:
            write(spec, "a.py", f"changed by {number}\n")
        else:
            asked.append(spec)                            # it says done, and leaves the marks
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    stage.finish(room, 20)
    states = sorted(t["state"] for t in listed(stage, room).values())
    assert states == ["done", "failed"]
    assert "<<<<" not in Path(stage.core.room(WEB, room)["room"]["cwd"], "a.py").read_text()
    assert "that was not settled: a.py" in "".join(t["error"] or "" for t in listed(stage, room).values())
    assert asked and asked[0].session_id and stage.core.db.value("SELECT count(*) FROM check_runs") == 0


def test_the_lead_cannot_try_for_ever(stage, repo, home):
    ended = []

    def then(spec, tools):
        try:
            tools.core.tasks.change(tools.p, number=1, do="again")
        except Refused as error:
            ended.append(error.code)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], lambda *_: TurnResult("failed", error="it does not start"), then, limits={"runs_per_hour": 100})
    stage.finish(room, 20)
    assert ended == ["limit_tries"] and stage.seats().count("Ada") == 3       # the same error each time
    stage.core.tasks.act(WEB, listed(stage, room)[1]["id"], "again")       # the person looked at it: the count begins anew
    assert stage.core.tasks.of(room)[0]["tries"] == 0


def used_up(stage, harness, seconds):
    """The login of this program is at its limit from now on, for this long."""
    stage.core._set(f"limits:{harness}:", {"hit": {"at": time.time(), "until": time.time() + seconds, "window": "5 hours"}})
    return TurnResult("quota", error="usage limit reached")


def test_a_used_up_limit_is_a_pause_and_no_failure(stage, repo, home):
    ran = []

    def work(number, spec, tools):
        ran.append(number)
        if ran == [1]:
            write(spec, "half.py", "half\n")
            tools.call("progress", text="2 of 5 parts are done")
            return used_up(stage, "codex", 2)
        if number == 1:
            assert Path(spec.cwd, "half.py").exists() and "go on from it" in spec.prompt and "2 of 5 parts are done" in spec.prompt
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Ada", "write": False}, {"title": "Three", "for": "Ada", "write": False}], work)
    until(lambda: any(t["word"].startswith("waits for the limit until ") for t in listed(stage, room).values()))
    until(lambda: all(stage.core.tasks._waits(t) for t in stage.core.tasks.of(room)))        # the others are not started into it
    assert ran == [1] and stage.seats().count("lead") == 1
    stage.finish(room, 20)
    assert sorted(ran) == [1, 1, 2, 3] and {t["state"] for t in listed(stage, room).values()} == {"done"} and stage.seats().count("lead") == 2
    spent = listed(stage, room)[1]["used"]
    assert (spent["input"], spent["output"], spent["parts"], spent["untold"]) == (10, 2, 2, 1)           # both runs of it count, and what was not told is said
    assert len([m for m in stage.messages(room, "notice") if m["text"].startswith("Paused: the limit of Codex is used up until")]) == 1


def test_work_that_stands_still_wakes_the_lead_once_and_then_asks_once(stage, repo, home, monkeypatch):
    monkeypatch.setattr(stall, "STILL_S", 0)
    stage.core.tasks._begin = lambda *_: None                 # a task that never gets going
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada", "write": False}], lambda *_: None)
    until(lambda: stage.core.room(WEB, room)["runs"][-1]["state"] == "needs_input")
    [asked] = stage.messages(room, "question")
    assert asked["text"] == stall.QUESTION and asked["options"] == stall.OPTIONS and stage.seats() == ["lead", "lead"]
    stage.core.say_in_thread(WEB, origin_ref="web:job", text="Go on")
    until(lambda: stage.seats() == ["lead"] * 3 and not stage.core.signals)
    stall.look(stage.core)
    assert stage.seats() == ["lead"] * 3 and len(stage.messages(room, "question")) == 1      # never twice for the same standstill


def test_a_task_that_the_terminal_took_is_no_ones_else_until_it_is_given_back(stage, repo, home):
    ran, core = [], stage.core

    def work(number, spec, tools):
        ran.append(number)
        if number == 1:
            core.db.run("UPDATE tasks SET not_before=? WHERE number>1", time.time() + 60)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada", "write": False}, {"title": "Two", "for": "Grace", "after": [1], "write": False},
                                    {"title": "Three", "for": "Lin", "after": [1], "write": False}, {"title": "Four", "for": "Ada", "after": [2, 3], "write": False}], work)
    until(lambda: listed(stage, room).get(1, {}).get("state") == "done")
    ids = {n: t["id"] for n, t in listed(stage, room).items()}
    assert [t["title"] for t in core.terminal.take(OWNER, folder=str(repo))["open"]] == ["Two", "Three"]          # not the one that waits for others
    refused("not_allowed", core.terminal.take, WEB, task=ids[2], project="site")
    for number in (2, 3):
        given = core.terminal.take(OWNER, task=ids[number], project="site")
        assert given["folder"] == core.room(WEB, room)["room"]["cwd"] and "done by Ada" in given["done_before"][0]
        refused("not_open", core.terminal.take, OWNER, task=ids[number], project="site")
    core.db.run("UPDATE tasks SET not_before=NULL")                 # they could begin now, and nobody does
    core.tasks.tick()
    assert ran == [1] and core.room(WEB, room)["room"]["tasks"]["terminal"] == 2 and not listed(stage, room)[2]["yours"]
    core.tasks.act(WEB, ids[2], "give_back")
    until(lambda: listed(stage, room)[2]["state"] == "done")
    refused("not_yours", core.terminal.finish, OWNER, task=ids[2], result="Too late.")
    core.terminal.finish(OWNER, task=ids[3], result="I did it by hand.")
    stage.finish(room, 20)
    assert ran == [1, 2, 4] and {t["state"] for t in listed(stage, room).values()} == {"done"}
    assert {r["door"] for r in core.db.all("SELECT json_extract(policy,'$.door') door FROM runs")} == {"web"}      # no more rights than the conversation had


def test_stopping_ends_every_run_and_the_checks_and_leaves_nothing_half_joined(stage, repo, home, tmp_path):
    go = tmp_path / "go"
    checked(stage, home, repo, ("Slow", f"test ! -f part.py || test -f {go} || sleep 60"))

    def work(number, spec, tools):
        if number == 1:
            return write(spec, "part.py", "x\n")
        until(go.exists, 20)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    until(lambda: stage.core.db.value("SELECT count(*) FROM check_runs WHERE state='running'") and "Grace" in stage.seats())
    refused("busy", joining.bring, stage.core, WEB, room)
    stage.core.cancel(WEB, room)
    until(lambda: not stage.core.signals and not stage.core.holding and not stage.core.checks.stops)
    assert {t["state"] for t in listed(stage, room).values()} == {"stopped"}
    assert not stage.core.db.all("SELECT 1 FROM runs WHERE state IN ('queued','running','needs_input')")
    assert not Path(stage.core.room(WEB, room)["room"]["cwd"], "part.py").exists()
    go.touch()                                             # and the person can go on
    for number in (1, 2):
        stage.core.tasks.act(WEB, listed(stage, room)[number]["id"], "again")
    until(lambda: {t["state"] for t in listed(stage, room).values()} == {"done"}, 20)


def test_without_git_one_member_changes_the_folder_after_the_other(stage, tmp_path, home):
    folder = tmp_path / "paper"
    folder.mkdir()
    (folder / "text.md").write_text("A title\n")
    at_once = []

    def work(number, spec, tools):
        assert spec.cwd == str(folder.resolve())
        at_once.append(len(stage.core.holding))
        write(spec, f"section{number}.md", "words\n")
    room = crew(stage, folder, home, [{"title": "Methods", "for": "Ada"}, {"title": "Results", "for": "Grace"}], work)
    stage.finish(room, 20)
    assert at_once == [1, 1] and (folder / "section2.md").exists() and not stage.core.room(WEB, room)["room"]["copy"]
    refused("invalid", joining.bring, stage.core, WEB, room)


def test_after_a_message_from_a_phone_the_crew_asks_before_each_change(stage, repo, home):
    begun, go = threading.Event(), threading.Event()

    def work(number, spec, tools):
        begun.set()
        assert go.wait(8)
    room = crew(stage, repo, home, [{"title": "Part one", "for": "Ada"}, {"title": "Part two", "for": "Ada", "after": [1]}], work)
    assert begun.wait(8)
    stage.core.say(Principal("web", device=1), room, text="Also the prices.")
    go.set()
    stage.finish(room, 20)
    assert {mine(spec): (spec.write, spec.ask) for seat, spec in stage.turns if seat != "lead"} == {1: (True, False), 2: (True, True)}
    assert [(spec.write, spec.ask) for seat, spec in stage.turns if seat == "lead"][-1] == (True, True)
    assert any("every change needs your yes" in m["text"] for m in stage.messages(room, "notice"))


def test_a_saved_team_with_one_task_list(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web", hours=1)
    stage.core.groups.save(WEB, name="pair", way="share", ask_me={"plan": True}, members=[
        {"name": "Kim", "harness": "claude", "part": "plans"}, {"name": "Ben", "harness": "codex", "part": "works"},
        {"name": "Eva", "harness": "codex", "part": "works"}, {"name": "Tom", "harness": "claude", "part": "checks"}])
    planned = []

    def act(seat, spec, tools):
        if seat == "lead" and not planned:
            assert spec.harness == "claude" and "Ben (codex)" in spec.prompt
            refused("not_found", tools.core.tasks.plan, tools.p, tasks=[{"title": "x", "for": "antigravity"}])
            refused("read_only_member", tools.core.tasks.plan, tools.p, tasks=[{"title": "x", "for": "Tom", "write": True, "done_when": PROOF}])
            planned.append(tools.call("plan_tasks", tasks=told({"title": "A", "for": "Ben"}, {"title": "B", "for": "Eva"}, {"title": "Check", "for": "Tom", "after": [1, 2]})))
        elif seat in ("Ben", "Eva"):
            write(spec, f"{seat}.py", "x\n")
        return f"{seat} is done"
    stage.act = act
    stage.start()
    room = stage.core.say_in_thread(WEB, origin_ref="web:pair", text="Build it", to=["pair"], project="site", access="write")["room"]
    until(lambda: stage.core.room(WEB, room)["room"]["state"] == "needs_input")
    assert not {"Ben", "Eva", "Tom"} & set(stage.seats())         # nothing begins before the yes
    stage.core.say(WEB, room, text="Begin")
    assert stage.finish(room, 20)["state"] == "done"
    assert [(t["state"], t["write"]) for t in listed(stage, room).values()] == [("done", True), ("done", True), ("done", False)]
    assert {"Ben.py", "Eva.py"} <= {f.name for f in Path(stage.core.room(WEB, room)["room"]["cwd"]).iterdir()}
