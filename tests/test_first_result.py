"""The first result: two members answer the same question on their own, check each other, and the page gets where they agree and differ."""
from stage import OWNER, SLACK, WEB, configure, until

from openteam.crew import comparing
from openteam.server import mcp

SAID = {"claude": ["Take the discount before tax", "Keep prices in cents", "Round once, at the end"],
        "codex": ["Take the discount after tax", "Prices belong in whole cents"]}
CHECK = {"claude": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "The receipt shows it before tax"}, {"claim": 2, "mine": 2, "verdict": "agree"}],
         "codex": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "The law names the full price"}, {"claim": 2, "mine": 2, "verdict": "agree"}]}


def answers(checks, seen=None):
    """Two stand-ins that hand in what a real one would, over MCP."""
    def act(seat, spec, tools):
        if seen is not None:
            seen[(seat, "compare" if "hand in `compare`" in spec.prompt else "claims" if "hand in `claims`" in spec.prompt else "")] = (
                spec.prompt, next(t for t in mcp.tools(tools.core, tools.p) if t["name"] == "submit_result")["inputSchema"])
        if seat == "lead":
            return "Ask your accountant which price the law means."
        if "hand in `claims`" in spec.prompt:
            tools.call("submit_result", answer=f"{seat} says", claims=SAID[seat])
        elif seat in checks:
            tools.call("submit_result", answer=f"{seat} checked", compare=checks[seat])
        else:
            return f"{seat} checked, in words only"
        return "ok"
    return act


def ask(stage, home, repo, p=WEB, ref="web:1", **more):
    configure(home, repo)
    core = stage.start().core
    room = core.say_in_thread(p, origin_ref=ref, text="Before tax or after it?", to=["claude", "codex"], way="deliberation", **more)["room"]
    until(lambda: core._latest(room)["state"] == "done")
    return core, room


def two(core, room):
    return next(r["runs"][-1] for r in core.conversation(WEB, room)["rooms"] if not r["room"]["lead"])["two"]


def test_two_answers_and_where_they_differ(stage, repo, home):
    seen = {}
    stage.act = answers(CHECK, seen)
    core, room = ask(stage, home, repo)
    found = two(core, room)
    assert found["names"] == ["claude", "codex"] and found["read"] == ["claude", "codex"] and found["left"] == 1
    assert found["agree"] == [{"text": "Keep prices in cents", "changed": None}]
    assert found["differ"] == [{"sides": {"claude": {"text": SAID["claude"][0], "why": "The receipt shows it before tax"},
                                          "codex": {"text": SAID["codex"][0], "why": "The law names the full price"}}}]
    assert SAID["codex"][0] not in seen[("claude", "claims")][0] and SAID["codex"][0] in seen[("claude", "compare")][0]
    assert seen[("claude", "claims")][1]["required"] == ["answer", "claims"] and "claims" not in seen[("claude", "compare")][1]["properties"]
    assert "The person sees both answers side by side" in stage.prompts("lead")[0]
    text = core.shelf.export(WEB, room)["text"]
    assert "**They agree on**\n- Keep prices in cents" in text and SAID["codex"][0] in text.split("**They differ on**")[1]


def test_a_check_that_cannot_be_read_is_text_and_no_agreement(stage, repo, home):
    stage.act = answers({"claude": [{"claim": 9, "verdict": "agree"}]})
    core, room = ask(stage, home, repo)
    found = two(core, room)
    assert found["asked"] and (found["read"], found["agree"], found["differ"]) == ([], [], [])
    said = [m["text"] for r in core.conversation(WEB, room)["rooms"] for m in r["messages"] if m["kind"] == "answer"]
    assert {"claude checked", "codex checked, in words only"} <= set(said)
    assert "They agree on" not in core.shelf.export(WEB, room)["text"]


def test_who_disputes_wins_and_who_changed_its_mind_is_named():
    names = ["a", "b"]
    said = {"a": ["A1", "A2"], "b": ["B1", "B2"]}
    one_sided = comparing.join(names, said, {"a": [{"claim": 1, "mine": 1, "verdict": "agree", "why": ""}], "b": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "no"}]})
    assert not one_sided["agree"] and one_sided["differ"][0]["sides"]["b"] == {"text": "B1", "why": "no"}
    moved = comparing.join(names, said, {"a": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "no"}], "b": [{"claim": 1, "mine": 1, "verdict": "changed", "why": "yes"}]})
    assert moved["agree"] == [{"text": "A1", "changed": "b"}] and not moved["differ"]
    swapped = comparing.join(names, said, {n: [{"claim": 1, "mine": 1, "verdict": "changed", "why": ""}] for n in names})
    assert not swapped["agree"] and len(swapped["differ"]) == 1


def test_a_chat_app_is_asked_as_before(stage, repo, home):
    seen = {}
    stage.act = answers({}, seen)
    core, room = ask(stage, home, repo, SLACK, "C1:1.0")
    assert {key[1] for key in seen} == {""}
    assert "End it with two lists" in stage.prompts("claude")[1]
