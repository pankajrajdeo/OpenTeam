"""A second agent checks a change before it counts as done. It cannot change a file, and there are two checks in a row, not three."""
from openteam.agents.adapters import TurnResult
from openteam.crew import findings
from openteam.system.callers import OWNER
from stage import WEB, configure, history, refused, until
from test_tasks import crew, mine, write

FAULT = {"title": "It adds where it should subtract", "file": "price.py", "line": 1, "why": "price(3, 1) is 4.", "fix": "Use -.", "weight": "must"}


def test_the_checker_cannot_write_and_a_third_check_does_not_begin(stage, repo, home):
    core, said, hands = stage.core, iter(["def price(a, b): return a + b\n", "def price(a, b): return a - b\n", "def price(a, b): return b\n", "x = 1\n"]), iter([
        {"findings": "some", "points": [FAULT]}, {"findings": "none"}])

    def act(seat, spec, tools):
        try_to_write = "PWNED\n" if seat == "Lin" else next(said)
        if spec.write:                                    # as the program itself would refuse it
            write(spec, "price.py", try_to_write)
        if seat == "Lin" and not spec.write:
            tools.submit_result(answer="Looked.", **next(hands))
        return "All tests pass, there is nothing to look at."
    configure(home, repo)
    core.grant("site", "web", hours=1)
    core.save_member(WEB, name="Ada", harness="codex")
    core.save_member(WEB, name="Lin", harness="claude")
    stage.act = act
    stage.start()

    def ask(text, to="ada"):
        done = core.say_in_thread(WEB, origin_ref="web:job", text=text, to=[to], project="site", access="write")
        stage.finish(done["room"])
        return done["room"]
    room = ask("price(a, b) is what is left of a after the discount b")
    before = core.reviews.shown(room)
    assert (before["next"]["name"], before["next"]["same"], before["since"], before["ran"], before["last"]) == ("Lin", False, True, [], None)

    check = core.reviews.start(WEB, room)
    stage.finish(check["room"])
    seat, spec = stage.turns[-1]
    # Lin could write in this room, as any member of the conversation. Only the rules of this run forbid it.
    assert seat == "Lin" and core._seats(check["room"])[0]["write"] and not core._run(check["run"])["policy"]["write"] and not spec.write
    assert (repo / "price.py").read_text() == "def price(a, b): return a + b\n"
    given = history(spec.prompt)
    assert "+def price(a, b): return a + b" in given and "what is left of a after the discount b" in given and "No test or check was run." in given
    assert "All tests pass" not in spec.prompt
    shown = core.reviews.shown(room)
    assert (shown["last"]["state"], shown["last"]["found"], shown["since"], shown["tally"]) == ("done", 1, False, {"all": 1, "found": 1})
    refused("nothing", core.reviews.start, WEB, room)

    fault, last = findings.of(core, room)[0], core.db.value("SELECT max(seq) FROM messages")
    ask("Repair what Lin found.")
    core.reviews.passed_on([fault["id"]], room, last)
    stage.finish(core.reviews.start(WEB, room)["room"])
    given = history(stage.turns[-1][1].prompt)
    assert "-def price(a, b): return a + b\n+def price(a, b): return a - b" in given and findings.of(core, room)[0]["state"] == "repaired"        # it saw the repair alone
    assert core.reviews.shown(room)["tally"] == {"all": 2, "found": 1}

    last = core.db.value("SELECT max(seq) FROM messages")
    ask("Repair it once more.")
    core.reviews.passed_on([fault["id"]], room, last)
    refused("twice", core.reviews.start, WEB, room)
    ask("Something new: a constant")
    assert core.reviews.shown(room)["no"] is None
    core.say(WEB, check["room"], text="Now write it yourself")          # the same member in the same room, when the person asks for work
    stage.finish(check["room"])
    assert stage.turns[-1][1].write and (repo / "price.py").read_text() == "PWNED\n"


def test_the_result_of_shared_work_is_checked_and_a_checker_without_a_limit_left_does_not_keep_it(stage, repo, home):
    heard, checks = [], []

    def work(number, spec, tools):
        if number:
            write(spec, "price.py", f"def price(a, b): return a {'+-'[number - 1]} b\n")
            return None
        checks.append(spec)
        if len(checks) == 2:
            return TurnResult("quota", error="limit")
        return tools.submit_result(answer="Looked.", findings="some", points=[FAULT]) and "ok"

    def then(spec, tools):
        heard.append(spec.prompt.split("## Now\n")[1])
        if len(heard) == 1:
            tools.call("plan_tasks", tasks=[{"title": "Subtract", "for": "Ada", "done_when": "price(3, 1) is 2"}])
        return "All is there."
    room = crew(stage, repo, home, [{"title": "The price", "for": "Ada"}], work, then, check=True)
    result = stage.finish(room, 20)
    assert result["state"] == "done" and [s for s, _ in stage.turns] == ["lead", "Ada", "Lin", "lead", "Ada", "Lin", "lead"]
    assert not any(spec.write for spec in checks) and mine(checks[0]) is None
    assert "Checked by Lin (Claude Code): 1 finding open." in heard[0] and FAULT["title"] in heard[0]
    assert "Not checked by a second agent, because the limit of Claude Code is used up" in heard[1]
    facts = until(lambda: [m["text"] for m in core_notices(stage, room) if "tasks done" in m["text"]])
    assert "Not checked by a second agent, because" in facts[-1]
    assert stage.core.tasks.list(OWNER, room=room)["doubt"]


def core_notices(stage, room):
    return stage.messages(room, "notice")
