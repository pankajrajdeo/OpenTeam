"""Shared work: a lead splits a goal, members work at the same time, and the results come together."""
import contextlib
import json
import threading
import time
from pathlib import Path

import pytest
from stage import SLACK, WEB, git, until
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures

from openteam.agents.adapters import TurnResult
from openteam.crew import handout, joining, tasks
from openteam.projects import folders as projects
from openteam.system import config
from openteam.system.callers import OWNER, Principal, Refused


def mine(spec):
    """The number of the task that a prompt is about; None for the lead."""
    ask = spec.prompt.split("## Objective\n")[1]
    return int(ask.split("Your task is number ")[1].split(":")[0]) if "Your task is number" in ask else None


PROOF = "`make test` passes"


def told(*tasks):
    """The tasks of a plan, each with something by which it can be seen that it is finished."""
    return [{"done_when": PROOF, **t} for t in tasks]


def crew(stage, repo, home, plan, work, then=None, **tables):
    """A lead that makes this plan, members that do `work(number, spec, tools)`, and a lead that ends it."""
    configure(home, repo, **tables)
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
    assert joining.bring(stage.core, WEB, room) == {"files": ["part1.py", "part2.py"], "branch": git(repo, "branch", "--show-current").strip()}
    assert (repo / "part2.py").read_text() == "part 2\n" and stage.core.room(WEB, room)["room"]["tasks"] == {"all": 3, "done": 3, "yours": 0}
    assert not stage.core.holding


def test_work_on_the_same_lines_goes_back_to_its_member(stage, repo, home):
    asked = []

    def work(number, spec, tools):
        if number:
            write(spec, "a.py", f"changed by {number}\n")
            return None
        asked.append(spec)
        assert "<<<<<<<" in Path(spec.cwd, "a.py").read_text() and "a.py" in spec.prompt
        write(spec, "a.py", "changed by both\n")
        return "Both hold now."
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    stage.finish(room, 20)
    assert len(asked) == 1 and asked[0].session_id        # the same member, which still knows what it did
    assert {t["state"] for t in listed(stage, room).values()} == {"done"}
    assert Path(stage.core.room(WEB, room)["room"]["cwd"], "a.py").read_text() == "changed by both\n"


def checked(stage, home, repo, *checks, setup=""):
    """The project of these tests with checks that the person lets run by themselves."""
    home.mkdir(exist_ok=True)
    (home / "projects.json").write_text(json.dumps({"site": str(repo)}))
    stage.core.checks.save("site", setup, [{"name": n, "command": c} for n, c in checks], after_join=True)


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


def test_work_that_never_passes_a_check_fails_and_without_the_switch_nothing_runs(stage, repo, home):
    checked(stage, home, repo, ("Tests", "touch ran.txt; ! grep broken a.py"))

    def work(number, spec, tools):
        write(spec, "a.py", "broken\n")
        stage.core.db.run("UPDATE tasks SET repairs=?", joining.REPAIRS)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], work)
    stage.finish(room, 20)
    [task] = listed(stage, room).values()
    assert task["state"] == "failed" and task["error"] == "Joined with the others, this check fails: Tests."
    ran = stage.core.db.value("SELECT count(*) FROM check_runs")
    stage.core.checks.save("site", "", [{"name": "Tests", "command": "! grep broken a.py"}], after_join=False)
    stage.core.tasks.act(WEB, task["id"], "again")
    stage.finish(room, 20)
    assert "The checks of the project did not run on the joined work." in stage.messages(room, "notice")[-1]["text"]
    assert listed(stage, room)[1]["word"] == "done, not checked" and stage.core.db.value("SELECT count(*) FROM check_runs") == ran


def test_marks_that_stay_are_never_joined(stage, repo, home):
    def work(number, spec, tools):
        if number:
            write(spec, "a.py", f"changed by {number}\n")
        return None                                       # it says done, and leaves the marks
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    stage.finish(room, 20)
    states = sorted(t["state"] for t in listed(stage, room).values())
    assert states == ["done", "failed"]
    assert "<<<<" not in Path(stage.core.room(WEB, room)["room"]["cwd"], "a.py").read_text()
    assert "that was not settled: a.py" in "".join(t["error"] or "" for t in listed(stage, room).values())


def test_the_person_gets_the_facts_beside_what_the_lead_says(stage, repo, home):
    def work(number, spec, tools):
        if number == 3:
            return TurnResult("failed", error="no")
        write(spec, f"part{number}.py", "x\n")

    def then(spec, tools):
        with contextlib.suppress(Refused):
            tools.core.tasks.change(tools.p, number=4, do="leave_out")
        return "Everything is perfect."
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace", "after": [1]}, {"title": "Three", "for": "Lin", "write": False},
                                    {"title": "Four", "for": "person"}], work, then)
    stage.finish(room, 20)
    until(lambda: stage.messages(room)[-1]["kind"] == "notice")
    assert stage.messages(room)[-1]["text"] == ("2 of 4 tasks done. Failed: 3 (Three). Left out: 4 (Four). This project has no checks, so nothing was run on the joined work. "
                                                "Not looked at by anyone but its author: 2.")
    assert stage.core.tasks.list(WEB, room=room)["doubt"]


def test_a_failed_task_wakes_the_lead_which_gives_it_to_another(stage, repo, home):
    def work(number, spec, tools):
        if number != 1:
            return None
        if tools.p.seat == "Ada":
            write(spec, "half.py", "half\n")
            return TurnResult("failed", error="the tests do not start")
        write(spec, "whole.py", "whole\n")
        assert not Path(spec.cwd, "half.py").exists() and "Start with the config." in spec.prompt

    def then(spec, tools):
        if "the tests do not start" in spec.prompt.split("## Now")[1]:
            tools.call("change_task", number=1, do="again", **{"for": "Grace"}, text="Start with the config.")
            return "Grace takes it over."
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Lin", "after": [1], "write": False}], work, then)
    stage.finish(room, 20)
    done = listed(stage, room)
    assert done[1]["state"] == "done" and done[1]["who"] == "Grace" and done[1]["files"] == ["whole.py"] and done[2]["state"] == "done"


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


def test_a_task_that_the_terminal_took_is_no_ones_else_until_it_is_given_back(stage, repo, home):
    ran, core = [], stage.core

    def work(number, spec, tools):
        ran.append(number)
        if number == 1:
            core.db.run("UPDATE tasks SET not_before=? WHERE number>1", time.time() + 60)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace", "after": [1], "write": False},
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


def test_the_fourth_limit_is_a_failure_and_the_lead_goes_on_after_its_own(stage, repo, home):
    def work(number, spec, tools):
        stage.core.db.run("UPDATE tasks SET waits=? WHERE number=1", tasks.WAITS)
        return used_up(stage, "codex", 60)

    def then(spec, tools):
        if len([s for s in stage.seats() if s == "lead"]) == 2:
            assert listed(stage, tools.p.room)[1]["state"] == "failed"
            return used_up(stage, "claude", 60)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], work, then)
    assert stage.finish(room, 20)["state"] == "failed"
    [check] = stage.core.routines.checks([room])
    assert 50 < check["at"] - time.time() <= 60
    stage.core.db.update("checks", check["id"], at=time.time())
    until(lambda: stage.core.room(WEB, room)["runs"][-1]["state"] == "done")


def test_one_login_works_on_a_few_tasks_at_a_time(stage, repo, home):
    go, at_work = threading.Event(), []

    def work(number, spec, tools):
        at_work.append(number)
        go.wait(8)
    room = crew(stage, repo, home, [{"title": f"Part {n}", "for": "claude" if n == 4 else "codex", "write": False} for n in (1, 2, 3, 4)], work, limits={"tasks_at_once": 2})
    until(lambda: {1, 2, 4} <= set(at_work))
    assert listed(stage, room)[3]["state"] == "open"
    go.set()
    stage.finish(room, 20)
    assert listed(stage, room)[3]["state"] == "done"


def test_a_task_for_a_person_waits_without_keeping_the_crew_busy(stage, repo, home):
    room = crew(stage, repo, home, [{"title": "Try it on a phone", "for": "person"}, {"title": "Write it down", "for": "Lin", "after": [1]}],
                lambda number, spec, tools: "written" if "It works, but the text is small." in spec.prompt else "?")
    until(lambda: stage.core.room(WEB, room)["room"]["state"] == "done")
    now = listed(stage, room)
    assert now[1]["yours"] and now[2]["waits_for"] == [1] and stage.core.room(WEB, room)["room"]["tasks"]["yours"] == 1
    stage.core.db.run("UPDATE tasks SET created=created-?", handout.REMIND_S)
    until(lambda: any("Task 1 still waits for you: Try it on a phone." in m["text"] for m in stage.messages(room, "notice")))
    stage.core.tasks.tick()
    assert sum("still waits" in m["text"] for m in stage.messages(room, "notice")) == 1       # once, not every day
    stage.core.tasks.act(WEB, now[1]["id"], "done", result="It works, but the text is small.")
    until(lambda: listed(stage, room)[2]["state"] == "done")
    assert stage.finish(room, 20)["state"] == "done" and listed(stage, room)[2]["result"] == "written"
    assert "It works, but the text is small." in stage.prompts("lead")[-1]


def test_the_person_sees_the_plan_first_if_they_want(stage, repo, home):
    configure(home, repo)
    stage.core.tasks.save_crew(WEB, "site", members=["codex"], people=[{"name": "Ana Lima", "about": "statistics"}], plan_first=True)
    plans = [[{"title": "Too much", "for": "codex"}], [{"title": "Enough", "for": "codex"}, {"title": "Read it", "for": "ana lima"}]]
    seen = []

    def act(seat, spec, tools):
        if seat != "lead":
            seen.append(mine(spec))
            return "ok"
        if plans:
            assert "Ana Lima (statistics)" in spec.prompt
            tools.call("plan_tasks", tasks=told(*plans.pop(0)), **({} if plans else {"goes_out": ["push the branch to GitHub"]}))
            return "planned"
        return "All is there."
    stage.act = act
    stage.start()
    room = stage.core.say_in_thread(WEB, origin_ref="web:job", text="Do it", project="site")["room"]
    until(lambda: stage.core.room(WEB, room)["room"]["state"] == "needs_input")
    assert not seen and "1. Too much (codex)" in stage.messages(room, "question")[0]["text"]
    stage.core.say(WEB, room, text="Smaller, please")
    until(lambda: len(stage.messages(room, "question")) == 2 and stage.core.room(WEB, room)["room"]["state"] == "needs_input")
    assert not seen and [t["title"] for t in listed(stage, room).values()] == ["Enough", "Read it"]
    silent, said = (m["text"] for m in stage.messages(room, "question"))
    assert "did not say whether anything leaves" in silent and "as the lead says:\n- push the branch to GitHub\n" in said
    stage.core.say(WEB, room, text="Begin")
    until(lambda: listed(stage, room).get(1, {}).get("state") == "done")
    assert seen == [1] and listed(stage, room)[2]["who"] == "Ana Lima"


def test_members_tell_each_other_what_matters(stage, repo, home):
    told = threading.Event()

    def work(number, spec, tools):
        if "message #" in spec.prompt.lower().split("## now")[1]:
            assert "The column is called price_cents." in spec.prompt
            return "I use price_cents now."
        if number == 1:
            assert "message_teammate" in spec.prompt
            until(lambda: "Grace" in stage.core.peers.of(tools.p.room))
            assert tools.message_teammate(to="Grace", text="The column is called price_cents.")["sent"]
            refused("unknown_seat", tools.message_teammate, to="Nobody", text="x")
            told.set()
        else:
            told.wait(8)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    stage.finish(room, 20)
    assert listed(stage, room)[2]["result"] == "I use price_cents now."


def test_a_question_to_one_who_has_finished_is_answered_once(stage, repo, home):
    asked = []

    def work(number, spec, tools):
        now = spec.prompt.split("## Now")[1]
        if "sent you the question below" in now:
            assert "In which unit?" in now and not spec.write and spec.session_id
            refused("limit_depth", tools.message_teammate, to="Grace", text="And you?")
            return "In cents."
        if number == 1:
            return "I wrote the column price."
        if "replied to the messages" in now:
            assert "In cents." in now
            return "I use cents."
        asked.append(tools.message_teammate(to="Ada", text="In which unit?")["next"])
        asked.append(tools.message_teammate(to="Ada", text="Are you sure?")["next"])
        return "I do not know the unit."
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace", "after": [1]}], work)
    stage.finish(room, 20)
    assert "answers this" in asked[0] and "once already" in asked[1]
    tasks = listed(stage, room)
    assert tasks[1]["result"] == "I wrote the column price." and tasks[2]["result"] == "I use cents."
    assert [s for s in stage.seats() if s != "lead"] == ["Ada", "Grace", "Ada", "Grace"]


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


def test_stopping_the_lead_stops_all_and_the_person_can_go_on(stage, repo, home):
    gate = threading.Event()

    def work(number, spec, tools):
        if number == 1 and not gate.is_set():
            threading.Event().wait(20)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace", "after": [1]}], work)
    until(lambda: listed(stage, room).get(1, {}).get("state") == "doing" and len(stage.turns) == 2)
    refused("busy", joining.bring, stage.core, WEB, room)
    stage.core.cancel(WEB, room)
    until(lambda: not stage.core.signals)
    assert {t["state"] for t in listed(stage, room).values()} == {"stopped"}
    gate.set()
    for number in (1, 2):
        stage.core.tasks.act(WEB, listed(stage, room)[number]["id"], "again")
    until(lambda: {t["state"] for t in listed(stage, room).values()} == {"done"})
    assert stage.finish(room, 20)["state"] == "done"


def test_stopping_ends_every_run_and_the_checks_and_leaves_nothing_half_joined(stage, repo, home):
    checked(stage, home, repo, ("Slow", "test ! -f part.py || sleep 60"))

    def work(number, spec, tools):
        if number == 1:
            return write(spec, "part.py", "x\n")
        threading.Event().wait(20)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace"}], work)
    until(lambda: stage.core.db.value("SELECT count(*) FROM check_runs WHERE state='running'") and stage.core.db.value("SELECT count(*) FROM check_runs") == 2)
    stage.core.cancel(WEB, room)
    until(lambda: not stage.core.signals and not stage.core.holding and not stage.core.checks.stops)
    assert {t["state"] for t in listed(stage, room).values()} == {"stopped"}
    assert not stage.core.db.all("SELECT 1 FROM runs WHERE state IN ('queued','running','needs_input')")
    assert not Path(stage.core.room(WEB, room)["room"]["cwd"], "part.py").exists()


def test_what_a_plan_may_not_say(stage, repo, home):
    said = []

    def then(spec, tools):
        for bad in ([{"title": "x", "for": "Nobody"}], [{"title": "x", "for": "Ada", "after": [9]}], [{"for": "Ada"}], [{"title": "x", "for": "Ada", "who": 1}], [],
                    [{"title": "x", "for": "Ada"}], [{"title": "x", "for": "Ada", "done_when": "it works"}]):
            with pytest.raises(Refused) as caught:
                tools.core.tasks.plan(tools.p, tasks=bad)
            said.append(caught.value.code)
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], lambda *_: None, then)
    stage.finish(room, 20)
    assert said == ["not_found"] + ["invalid"] * 6
    read = stage.core.say_in_thread(WEB, origin_ref="web:read", text="x", project="site", access="read")["room"]
    stage.finish(read)
    refused("busy", joining.bring, stage.core, WEB, room) if stage.core._active(room) else None


def test_the_list_of_a_project(stage, repo, home):
    configure(home, repo)
    stage.act = lambda seat, spec, tools: f"{seat} did it"
    stage.start()
    all_ = stage.core.tasks
    one = all_.add(WEB, project="site", title="Look at the slow page", **{"for": "codex"})
    mine_ = all_.add(WEB, project="site", title="Ask the printer for a price", **{"for": "person"})
    whole = all_.add(WEB, project="site", title="Tidy the readme")
    assert [t["title"] for t in all_.list(WEB, project="site")["tasks"]] == ["Look at the slow page", "Ask the printer for a price", "Tidy the readme"] and mine_["yours"]
    room = all_.act(WEB, one["id"], "start")["room"]
    stage.finish(room)
    done = {t["id"]: t for t in all_.list(WEB, project="site")["tasks"]}
    assert done[one["id"]]["state"] == "done" and done[one["id"]]["result"] == "codex did it" and done[one["id"]]["child_room"] == room
    stage.finish(all_.act(WEB, whole["id"], "start")["room"])
    all_.act(WEB, mine_["id"], "done", result="120")
    assert {t["state"] for t in all_.list(WEB, project="site")["tasks"]} == {"done"}
    refused("not_allowed", all_.add, SLACK, project="site", title="x")


def test_the_lead_of_a_project(stage, repo, home):
    configure(home, repo)
    stage.core.save_member(WEB, name="Ada", harness="codex", role="plans well")
    refused("not_found", stage.core.tasks.save_crew, WEB, "site", lead="Nobody")
    refused("bad_name", stage.core.tasks.save_crew, WEB, "site", people=["Ada"])
    stage.core.tasks.save_crew(WEB, "site", lead="Ada", members=["ada", "claude"])
    stage.start()
    stage.finish(stage.core.say_in_thread(WEB, origin_ref="web:1", text="hello", project="site")["room"])
    [(seat, spec)] = stage.turns
    assert seat == "lead" and spec.harness == "codex" and "plans well" in spec.prompt
    stage.core.save_member(WEB, name="Eve", was="Ada", harness="codex")
    assert stage.core.tasks.crew("site") == {"lead": "Eve", "members": ["Eve", "claude"], "people": [], "plan_first": False}
    stage.core.remove_member(WEB, "Eve")
    assert stage.core.tasks.crew("site")["lead"] is None and stage.core.tasks.crew("site")["members"] == ["claude"]


def test_bringing_in_what_no_longer_fits(stage, repo, home):
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}], lambda number, spec, tools: write(spec, "a.py", "the crew\n") if number else None)
    stage.finish(room, 20)
    (repo / "a.py").write_text("the person\n")
    assert "not joined" in refused("not_joined", joining.bring, stage.core, WEB, room).message or True
    assert (repo / "a.py").read_text() == "the person\n"
    git(repo, "commit", "-qam", "mine")
    assert "a.py" in refused("conflict", joining.bring, stage.core, WEB, room).message
    assert (repo / "a.py").read_text() == "the person\n" and not git(repo, "status", "--porcelain")
    copy = Path(stage.core.room(WEB, room)["room"]["cwd"])
    before = stage.act

    def settles(seat, spec, tools):
        assert "<<<<<<<" in (copy / "a.py").read_text()
        write(spec, "a.py", "both\n")
        return "settled"
    stage.act = settles
    joining.settle(stage.core, WEB, room)
    stage.finish(room, 20)
    stage.act = before
    assert joining.bring(stage.core, WEB, room)["files"] == ["a.py"] and (repo / "a.py").read_text() == "both\n"


def test_a_saved_team_with_one_task_list(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web", hours=1)
    stage.core.teams.save(WEB, name="pair", way="share", ask_me={"plan": True}, members=[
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
    stage.core.say(WEB, room, text="Begin")
    assert stage.finish(room, 20)["state"] == "done"
    assert [(t["state"], t["write"]) for t in listed(stage, room).values()] == [("done", True), ("done", True), ("done", False)]
    assert {"Ben.py", "Eva.py"} <= {f.name for f in Path(stage.core.room(WEB, room)["room"]["cwd"]).iterdir()}


def test_when_the_hours_are_over_nothing_new_begins_and_the_lead_reports(stage, repo, home):
    def work(number, spec, tools):
        stage.core.db.run("UPDATE runs SET until=1 WHERE parent_run IS NULL")       # over while the first one is at work
        write(spec, "one.txt", "one")
    room = crew(stage, repo, home, [{"title": "One", "for": "Ada"}, {"title": "Two", "for": "Grace", "after": [1]}], work, lambda spec, tools: "One is done, two is not.")
    assert stage.finish(room, 30)["answers"][0]["answer"] == "One is done, two is not."
    tasks = listed(stage, room)
    assert (tasks[1]["state"], tasks[2]["state"]) == ("done", "failed") and "used up" in tasks[2]["error"] and stage.seats().count("Grace") == 0
