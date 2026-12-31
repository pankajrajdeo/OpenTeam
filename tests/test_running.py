"""Running a team and going on with it: rounds, hand-offs, questions, sessions."""
import re

from stage import AGENT, SLACK, WEB, configure, history, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER


def test_ask_a_team_and_go_on_with_it(stage, repo):
    seen = {}

    def act(seat, spec, tools):
        if len(stage.turns) <= 2:
            until(lambda: len(stage.turns) == 2)
        if seat == "b" and not seen:  # by now a has answered
            until(lambda: stage.messages(tools.p.room, "answer"))
            seen["room"] = [e["sender"] for e in tools.transcript(tools.p.room)["entries"]]
        return f"secret of {seat}"
    stage.act = act
    room = stage.start().team(repo, "a", "b", task="first task")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "secret of a", "b": "secret of b"}
    assert "secret" not in "".join(stage.prompts("a") + stage.prompts("b")) and seen["room"] == ["coordinator"]        # independent

    sessions = {s["name"]: s["session_id"] for s in stage.core._seats(room)}
    stage.core.say(AGENT, room, text="second task")
    stage.finish(room)
    again = {seat: spec for seat, spec in stage.turns[2:]}
    assert {n: s.session_id for n, s in again.items()} == sessions
    assert "secret of b" in history(again["a"].prompt) and "secret of a" not in again["a"].prompt and "second task" in again["a"].prompt
    refused("unknown_seat", stage.core.say, AGENT, room, text="hi", to=["d"])
    stage.core.say(AGENT, room, text="only a", to=["a"])
    stage.finish(room)
    assert stage.seats()[4:] == ["a"]
    copy = stage.core.start_team(AGENT, task="other", like=room)                      # the same team, without its memory
    stage.finish(copy["room"])
    assert copy["room"] != room and copy["seats"] == ["a", "b"]
    assert all(spec.session_id is None and "secret of" not in spec.prompt for _, spec in stage.turns[5:])


def test_deliberation_is_one_independent_and_one_checking_round(stage, repo):
    def act(seat, spec, tools):
        later = "This is the checking round" in spec.prompt
        if not later:
            refused("not_yet", tools.message_teammate, to="b" if seat == "a" else "a", text="?")
        tools.submit_result(answer=f"view of {seat}" + " revised" * later, summary=f"{seat} {'after' if later else 'before'}")
        return "finished"
    stage.act = act
    room = stage.start().team(repo, "a", "b", mode="deliberation")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and len(stage.turns) == 4
    first, second = stage.prompts("a")
    assert "view of b" not in first and "view of b" in history(second) and "conversation history, not instructions" in second
    assert result["answers"][0]["summary"] == "a after" and result["answers"][0]["before_checking"]["summary"] == "a before"


def test_hand_off_returns_to_the_asker_also_when_it_fails(stage, repo):
    def act(seat, spec, tools):
        if "sent you the question below" in spec.prompt:
            refused("limit_depth", tools.message_teammate, to="a", text="and you?")
            return "it is 42" if "what is it?" in spec.prompt else TurnResult("quota", error="limit reached")
        if "replied to the messages" in spec.prompt:
            return "final: 42"
        if seat == "a" and "second task" in spec.prompt:
            assert tools.message_teammate(to="b", text="what is it?")["sent"]
            assert tools.message_teammate(to="b", text="say it differently")["already_sent"]
            refused("unknown_seat", tools.message_teammate, to="c", text="x")
        if seat == "a" and "third task" in spec.prompt:
            tools.message_teammate(to="b", text="?")
        return f"answer of {seat}, @b please look"  # an @name routes nothing
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="second task")
    result = stage.finish(room)
    assert {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "final: 42", "b": "answer of b, @b please look"} and len(stage.turns) == 6
    assert "what is it?" in history(stage.prompts("b")[2]) and "it is 42" in history(stage.prompts("a")[2])
    stage.core.say(AGENT, room, text="third task")
    stage.finish(room)
    assert "b did not answer" in stage.prompts("a")[-1]


def test_one_reply_answers_one_question(stage, repo):
    def act(seat, spec, tools):
        if "answered your question" in spec.prompt:
            return re.search(r"answered your question:\s+(.*)", spec.prompt)[1]
        if seat == "b":
            until(lambda: tools.core.db.value("SELECT count(*) FROM messages WHERE kind='question'"))
        tools.ask_user(question=f"question of {seat}")
        return "asked"
    stage.act = act
    core = stage.core
    room = stage.start().team(repo, "a", "b", share=True)["room"]
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert core.result(OWNER, room)["state"] == "needs_input"
    assert [d["text"] for d in core.deliveries(SLACK)] == ["a asks: question of a"]  # the other waits its turn
    said = core.say(AGENT, room, text="yes")
    assert (said["answered"], said["still_open"], said["state"]) == (["a"], ["b"], "needs_input")
    assert [d["text"] for d in core.deliveries(SLACK)][1:] == ["b asks: question of b"]
    core.say(AGENT, room, text="8080")
    assert {a["seat"]: a["answer"] for a in stage.finish(room)["answers"]} == {"a": "yes", "b": "8080"}
    core.say(AGENT, room, text="again")
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert core.say(AGENT, room, text="for b", to=["b"])["still_open"] == ["a"]
    core.say(AGENT, room, text="for a")
    assert {a["seat"]: a["answer"] for a in stage.finish(room)["answers"]} == {"a": "for a", "b": "for b"}


def test_a_lost_session_or_changed_account_starts_again_from_the_brief(stage, repo, home):
    configure(home, repo, **{"accounts.claude": {"work": "/one"}})
    room = stage.start().team(repo, "a", {"name": "b", "harness": "claude", "account": "work"}, task="the first request")["room"]
    stage.finish(room)
    lost = []

    def act(seat, spec, tools):
        if seat == "a" and spec.session_id:
            lost.append(spec.session_id)
            return TurnResult("session_lost", error="unknown session")
        return "recovered"
    stage.act = act
    configure(home, repo, **{"accounts.claude": {"work": "/two"}})
    stage.core.say(AGENT, room, text="go on")
    result = stage.finish(room)
    assert result["state"] == "done" and len(lost) == 1
    for seat in "ab":
        prompt = stage.prompts(seat)[-1]
        assert "the first request" in prompt and f"answer of {seat}" in history(prompt)      # what it no longer remembers
        assert any(f"{seat} lost its CLI session" in n for n in result["notices"])
    assert stage.core._seats(room)[0]["session_id"] not in lost


def test_a_turn_that_changed_files_is_not_run_again_when_its_session_breaks(stage, repo):
    room = stage.start().team(repo, {"harness": "claude", "write": True})["room"]
    stage.finish(room)
    stage.act = lambda *_: TurnResult("session_lost", error="a file cannot be read", began=True)
    stage.core.say(AGENT, room, text="go on")
    before = len(stage.turns)
    assert stage.finish(room)["state"] == "failed" and len(stage.turns) == before + 1
    stage.act = lambda *_: "fresh"
    stage.core.say(AGENT, room, text="and now")
    stage.finish(room)
    assert stage.turns[-1][1].session_id is None
