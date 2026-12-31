"""Findings: what a checker found stands at its line, never outside the project, and is settled by its number."""
import pytest
from stage import configure, refused
from test_saved_teams import ended, save, start

from openteam.crew import findings
from openteam.server import mcp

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
    (repo / "price.py").write_text("import math\n\n" + CODE)                  # a finding follows its lines, or says that they changed
    assert found(team, room)[0]["at"] == 4
    (repo / "price.py").write_text("def total(lines):\n    return 0\n")
    assert found(team, room)[0]["at"] is None and found(team, room)[0]["quote"].startswith("    subtotal")
