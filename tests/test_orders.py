"""Reading in order: the member only sorts parts of the diff, so nothing can be hidden or made up by an order."""
import pytest
from stage import WEB, git
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures

from crewroom.crew import orders
from crewroom.projects import folders as projects
from crewroom.server import mcp
from crewroom.system.callers import OWNER, Refused

LINES = "".join(f"line {i}\n" for i in range(40))


@pytest.fixture
def changed(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web")
    (repo / "a.py").write_text(LINES)
    (repo / "b.py").write_text("old\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "files")
    (repo / "a.py").write_text(LINES.replace("line 2\n", "two\n").replace("line 30\n", "thirty\n"))
    (repo / "b.py").write_text("new\n")
    stage.start()
    return stage


def panel(stage, room):
    core = stage.core
    found = projects.shown(core, core._room(OWNER, room), 0)
    return orders.listed(core, room, 0, found["files"]), found


def talk(stage, repo, steps=None):
    """A conversation with codex, and an order asked of it; `steps` is what it hands in."""
    seen = {}

    def act(seat, spec, tools):
        if "## Put the changes in order" not in spec.prompt:
            return "hello"
        seen["prompt"] = spec.prompt
        seen["offered"] = "order_changes" in [t["name"] for t in mcp.tools(stage.core, tools.p)]
        if steps:
            steps(tools)
        return "sorted"
    stage.act = act
    room = stage.core.say_in_thread(WEB, origin_ref="web:1", text="hi", to=["codex"], project="site")["room"]
    stage.finish(room)
    orders.ask(stage.core, WEB, room, "codex", 0)
    stage.finish(room)
    return room, seen


def test_what_an_order_leaves_out_stays_and_parts_are_checked(changed, repo):
    stage = changed

    def steps(tools):
        hand = lambda parts: orders.hand_in(stage.core, tools.p, [{"title": "The core", "text": "Look here.", "parts": parts}])
        refused("invalid", hand, ["a.py#1", "a.py#1"])
        refused("invalid", hand, ["a.py#1", "c.py#1"])
        assert hand(["a.py#2"])["the_rest"] == 2
    room, seen = talk(stage, repo, steps)
    assert seen["offered"] and "### a.py#1" in seen["prompt"] and "### b.py#1" in seen["prompt"]
    order, found = panel(stage, room)
    hashes = {p["id"]: [f["name"], p["hash"]] for f in found["files"] for p in f["parts"]}
    assert order["current"] and order["steps"] == [{"title": "The core", "text": "Look here.", "parts": [hashes["a.py#2"]]}]
    (repo / "b.py").write_text("newer\n")
    assert not panel(stage, room)[0]["current"]


def test_a_part_keeps_its_mark_when_lines_above_it_move(changed, repo):
    before = [p["hash"] for p in panel(changed, talk(changed, repo)[0])[1]["files"][0]["parts"]]
    (repo / "a.py").write_text((repo / "a.py").read_text().replace("line 3\n", "line 3\nadded\n"))
    after = [p["hash"] for f in projects.shown(changed.core, {"cwd": str(repo), "base": None, "id": ""}, 0)["files"] if f["name"] == "a.py" for p in f["parts"]]
    assert len(before) == len(after) == 2 and before[0] != after[0] and before[1] == after[1]


def test_no_order_handed_in_is_not_waited_for_and_only_the_asked_may_hand_in(changed, repo):
    stage = changed
    room, seen = talk(stage, repo)
    assert panel(stage, room)[0] == {"seat": "codex", "pending": False, "steps": None}
    other = {}

    def act(seat, spec, tools):
        other["offered"] = "order_changes" in [t["name"] for t in mcp.tools(stage.core, tools.p)]
        with pytest.raises(Refused):
            orders.hand_in(stage.core, tools.p, [{"title": "x", "parts": ["a.py#1"]}])
        return "ok"
    stage.act = act
    stage.core.say_in_thread(WEB, origin_ref="web:1", text="again", to=["codex"])
    stage.finish(room)
    assert other == {"offered": False}
