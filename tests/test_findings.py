"""Findings: what a checker found stands at its line, is repaired or set aside, and is settled by its number."""
import pytest
from stage import SLACK, WEB, Stage, until
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures
from test_saved_teams import ended, save, start

from openteam.crew import findings
from openteam.server import mcp
from openteam.system.callers import OWNER

POINT = {"title": "The total is rounded twice", "file": "price.py", "line": 2, "end": 3, "why": "Two roundings add up.", "fix": "Round once.", "weight": "must"}
CODE = "def total(lines):\n    subtotal = [round(p * n, 2) for p, n in lines]\n    return round(sum(subtotal), 2)\n"


@pytest.fixture
def team(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web")
    (repo / "price.py").write_text(CODE)
    stage.start()
    save(stage.core)
    return stage


def play(stage, repo, checks):
    """The builder appends a line each turn; the checker hands in what `checks` says, one after another."""
    left = list(checks)

    def act(seat, spec, tools):
        now = spec.prompt.split("## Now\n")[-1]
        if "Hand it in with `submit_result` and its field" not in now:
            if spec.write:
                with open(repo / "notes.txt", "a") as out:
                    out.write("work\n")
            return "work done"
        check = left.pop(0) if left else {"findings": "none"}
        tools.submit_result(answer="looked", **(check(tools) if callable(check) else check))
        return "ok"
    stage.act = act


def found(stage, room):
    return findings.listed(stage.core, room, str(stage.core.db.value("SELECT cwd FROM rooms WHERE id=?", room)))


def test_points_are_kept_at_their_lines_and_settled_by_number(team, repo):
    offered = []

    def again(tools):
        schema = next(t for t in mcp.tools(team.core, tools.p) if t["name"] == "submit_result")["inputSchema"]["properties"]
        offered.append(sorted(set(schema) & {"points", "settled"}))
        ids = [f["id"] for f in findings.to_settle(team.core, team.core._turn(tools.p))]
        refused("invalid", tools.submit_result, answer="x", findings="some", settled=[{"id": 999, "state": "repaired"}])
        return {"findings": "some", "settled": [{"id": ids[0], "state": "repaired"}, {"id": ids[1], "state": "still", "note": "Line 3 rounds again."}]}

    def first(tools):
        schema = next(t for t in mcp.tools(team.core, tools.p) if t["name"] == "submit_result")["inputSchema"]["properties"]
        offered.append(sorted(set(schema) & {"points", "settled"}))
        return {"findings": "some", "points": [POINT, {**POINT, "title": "No test", "file": "nowhere.py"}, {**POINT, "title": "Outside", "file": "../../etc/hosts"}]}
    play(team, repo, [first, again, {"findings": "none"}])
    conv, room = start(team.core)
    ended(team.core, room)
    a, b, c = found(team, room)
    assert offered == [["points"], ["points", "settled"]]
    assert (a["path"], a["line"], a["end"], a["at"]) == ("price.py", 2, 3, 2) and a["quote"] == "\n".join(CODE.split("\n")[1:3])
    assert (b["path"], b["line"], b["quote"]) == ("nowhere.py", None, None) and c["line"] is None and c["quote"] is None
    assert [a["state"], b["state"], c["state"]] == ["repaired", "repaired", "repaired"]          # the third check said none
    repair, recheck = team.prompts("builder")[1], team.prompts("reviewer")[1]
    assert f"#{a['id']} (must, by reviewer, price.py:2)" in repair and "Say in `settled`" in recheck
    assert any(m["text"] == "3 findings: 3 repaired." for m in team.messages(room, "notice"))


def test_a_finding_follows_its_lines_or_says_that_they_changed(team, repo):
    play(team, repo, [{"findings": "some", "points": [POINT]}])
    conv, room = start(team.core)
    ended(team.core, room)
    (repo / "price.py").write_text("import math\n\n" + CODE)
    assert found(team, room)[0]["at"] == 4
    (repo / "price.py").write_text("def total(lines):\n    return 0\n")
    assert found(team, room)[0]["at"] is None and found(team, room)[0]["quote"].startswith("    subtotal")


def test_a_finding_that_the_person_set_aside_starts_no_repair_and_does_not_come_back(team, repo, home):
    play(team, repo, [{"findings": "some", "points": [POINT]}])
    conv, room = start(team.core)
    ended(team.core, room)
    one = found(team, room)[0]
    core = team.core
    core.db.run("UPDATE findings SET state='open' WHERE id=?", one["id"])
    findings._dismiss(type("Call", (), {"core": core, "p": WEB, "args": {"note": "Invoices need the lines."}})(), str(one["id"]))
    del team.turns[:]
    play(team, repo, [{"findings": "some", "points": [POINT]}])                  # the checker reports it once more
    core.say(WEB, room, text="Look again.")
    ended(core, room)
    assert [s for s in team.seats() if s != "lead"] == ["builder", "reviewer"]   # no repair round
    assert [f["state"] for f in found(team, room)] == ["dismissed", "dismissed"]
    check = team.prompts("reviewer")[0]
    assert "Do not report or repair them" in check and "Invoices need the lines." in check


def test_prose_findings_end_the_check_as_before(team, repo):
    play(team, repo, [{"findings": "some"}])
    conv, room = start(team.core)
    ended(team.core, room)
    assert team.seats() == ["builder", "reviewer", "builder", "reviewer"] and not found(team, room)
    assert [r["findings"] for r in team.core.room(OWNER, room)["runs"]] == [0]
