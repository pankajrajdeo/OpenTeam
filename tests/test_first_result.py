"""The first result: two members answer the same question on their own, check each other, and the page gets where they agree and differ."""
from stage import WEB, configure, until

SAID = {"claude": ["Take the discount before tax", "Keep prices in cents", "Round once, at the end"],
        "codex": ["Take the discount after tax", "Prices belong in whole cents"]}
CHECK = {"claude": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "The receipt shows it before tax"}, {"claim": 2, "mine": 2, "verdict": "agree"}],
         "codex": [{"claim": 1, "mine": 1, "verdict": "differ", "why": "The law names the full price"}, {"claim": 2, "mine": 2, "verdict": "agree"}]}


def answers(checks, seen):
    """Two stand-ins that hand in what a real one would, over MCP."""
    def act(seat, spec, tools):
        seen[(seat, "compare" if "hand in `compare`" in spec.prompt else "claims")] = spec.prompt
        if seat == "lead":
            return "Ask your accountant which price the law means."
        if "hand in `claims`" in spec.prompt:
            tools.call("submit_result", answer=f"{seat} says", claims=SAID[seat])
        else:
            tools.call("submit_result", answer=f"{seat} checked", compare=checks[seat])
        return "ok"
    return act


def test_two_answers_and_where_they_differ(stage, repo, home):
    seen = {}
    stage.act = answers(CHECK, seen)
    configure(home, repo)
    core = stage.start().core
    room = core.say_in_thread(WEB, origin_ref="web:1", text="Before tax or after it?", to=["claude", "codex"], way="deliberation")["room"]
    until(lambda: core._latest(room)["state"] == "done")
    found = next(r["runs"][-1] for r in core.conversation(WEB, room)["rooms"] if not r["room"]["lead"])["two"]
    assert found["names"] == ["claude", "codex"] and found["read"] == ["claude", "codex"] and found["left"] == 1
    assert found["agree"] == [{"text": "Keep prices in cents", "changed": None}]
    assert found["differ"] == [{"sides": {"claude": {"text": SAID["claude"][0], "why": "The receipt shows it before tax"},
                                          "codex": {"text": SAID["codex"][0], "why": "The law names the full price"}}}]
    assert SAID["codex"][0] not in seen[("claude", "claims")] and SAID["codex"][0] in seen[("claude", "compare")]
