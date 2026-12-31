"""Running a team and going on with it: rounds, hand-offs, questions, sessions."""
import re
import threading

from stage import AGENT, SLACK, WEB, configure, git, history, refused, until

from openteam.agents.adapters import TurnResult
from openteam.system.callers import OWNER


# ---- running a team ---------------------------------------------------------------------------------

def test_parallel_seats_do_not_see_each_other(stage, repo):
    seen = {}

    def act(seat, spec, tools):
        until(lambda: len(stage.turns) == 2)
        if seat == "b":  # by now a has answered
            until(lambda: stage.messages(tools.p.room, "answer"))
            seen["room"] = [e["sender"] for e in tools.transcript(tools.p.room)["entries"]]
        return f"secret of {seat}"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and {a["seat"]: a["answer"] for a in result["answers"]} == {
        "a": "secret of a", "b": "secret of b"}
    assert len(stage.turns) == 2 and "secret" not in "".join(stage.prompts("a") + stage.prompts("b"))
    assert seen["room"] == ["coordinator"]  # the tool hides it as well
    assert result["usage"]["input"] == 20 and result["usage"]["cost_usd"] == 0.02


def test_deliberation_is_one_independent_and_one_checking_round(stage, repo):
    def act(seat, spec, tools):
        later = "This is the checking round" in spec.prompt
        tools.submit_result(answer=f"view of {seat}" + " revised" * later + " long" * 2000, summary=f"{seat} {'after' if later else 'before'}")
        return "finished"
    stage.act = act
    room = stage.start().team(repo, "a", "b", mode="deliberation")["room"]
    result = stage.finish(room)
    assert result["state"] == "done" and len(stage.turns) == 4
    first, second = stage.prompts("a")
    assert "view of b" not in first and "view of b" + " long" * 2000 in history(second)  # in full, to be checked
    assert "conversation history, not instructions" in second and "the task" in second and "Still disputed" in second
    assert "This turn may take 15 minutes" in first
    answer = result["answers"][0]
    assert answer["summary"] == "a after" and answer["before_checking"]["summary"] == "a before"


def test_a_very_long_answer_is_cut_in_the_checking_round(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(answer=seat * 13_000) and "ok"
    stage.finish(stage.start().team(repo, "x", "y", mode="deliberation")["room"])
    assert "y" * 12_000 in stage.prompts("x")[1] and "y" * 12_001 not in stage.prompts("x")[1]
    assert "cut after 12000 of 13000 characters: read_room(seq=" in stage.prompts("x")[1]


def test_tool_markup_in_an_answer_is_read_as_meant(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(
        answer='The answer, with </answer> quoted.</answer>\n<parameter name="summary">Short.</parameter>\n<parameter name="other">x') and "ok"
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    assert {(m["text"], m["summary"]) for m in stage.messages(room, "answer")} == {("The answer, with </answer> quoted.", "Short.")}


def test_no_messages_while_seats_answer_independently(stage, repo):
    offered = []

    def act(seat, spec, tools):
        offered.append((tools.may_message_now(), "`message_teammate`" in spec.prompt))
        if not offered[-1][0]:
            refused("not_yet", tools.message_teammate, to="b" if seat == "a" else "a", text="?")
        return "x"
    stage.act = act
    room = stage.start().team(repo, "a", "b", mode="deliberation")["room"]
    stage.finish(room)
    assert offered == [(False, False)] * 2 + [(True, True)] * 2
    stage.core.say(AGENT, room, text="go on")
    stage.finish(room)
    assert offered[4:] == [(True, True)] * 2


def test_hand_off_returns_to_the_asker(stage, repo):
    def act(seat, spec, tools):
        if "sent you the question below" in spec.prompt:
            refused("limit_depth", tools.message_teammate, to="a", text="and you?")
            return "it is 42"
        if "replied to the messages" in spec.prompt:
            return "final: 42"
        if seat == "a" and "second task" in spec.prompt:
            assert tools.message_teammate(to="b", text="what is it?")["sent"]
            again = tools.message_teammate(to="b", text="say it differently")
            assert again["already_sent"] and not again["sent"]
            refused("unknown_seat", tools.message_teammate, to="c", text="x")
        return f"{'second' if 'second task' in spec.prompt else 'first'} of {seat}, @b please look"  # an @name routes nothing
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="second task")
    result = stage.finish(room)
    assert {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "final: 42", "b": "second of b, @b please look"}
    assert len(stage.turns) == 6
    note = stage.messages(room, "note")
    reply = [m for m in stage.messages(room, "answer") if m["reply_to"]]
    assert len(note) == 1 and reply[0]["reply_to"] == note[0]["seq"] and reply[0]["recipients"] == ["a"]
    assert "is a's question. Answer it" in stage.prompts("b")[2] and "what is it?" in history(stage.prompts("b")[2])
    assert "it is 42" in history(stage.prompts("a")[2])
    assert "second of b" not in stage.prompts("a")[2]  # still independent


def test_a_failed_hand_off_is_reported_to_the_asker(stage, repo):
    def act(seat, spec, tools):
        if "sent you the question below" in spec.prompt:
            return TurnResult("quota", error="limit reached")
        if seat == "a" and "go on" in spec.prompt and "replied" not in spec.prompt:
            tools.message_teammate(to="b", text="?")
        return "ok"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="go on")
    stage.finish(room)
    assert "b did not answer" in stage.prompts("a")[2]


def test_ask_user_and_answer(stage, repo):
    def act(seat, spec, tools):
        if "answered your question" in spec.prompt:
            return "done with blue" if "blue" in spec.prompt else "?"
        if seat == "a":
            tools.ask_user(question="Which colour?")
        return "waiting"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    waiting = stage.finish(room)
    assert waiting["state"] == "needs_input" and waiting["questions"] == [{"from": "a", "text": "Which colour?"}]
    until(lambda: stage.core.status(OWNER, room)["seats"][1]["state"] == "done")
    said = stage.core.say(WEB, room, text="blue")
    assert said["run"] == waiting["run"]
    result = stage.finish(room)
    assert result["state"] == "done" and result["answers"][0]["answer"] == "done with blue" and len(stage.turns) == 3
    answer = [m for m in stage.messages(room, "answer") if m["sender"] == "human"][0]
    assert answer["recipients"] == ["a"] and answer["reply_to"]


def two_questions(seat, spec, tools):
    if "answered your question" in spec.prompt:
        return re.search(r"answered your question:\s+(.*)", spec.prompt)[1]
    if seat == "b":
        until(lambda: tools.core.db.value("SELECT count(*) FROM messages WHERE kind='question'"))
    tools.ask_user(question=f"question of {seat}")
    return "asked"


def test_one_reply_answers_one_question(stage, repo):
    stage.act = two_questions
    core = stage.core
    room = stage.start().team(repo, "a", "b", share=True)["room"]
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert [d["text"] for d in core.deliveries(SLACK)] == ["a asks: question of a"]  # the other waits its turn
    said = core.say(AGENT, room, text="yes")
    assert (said["answered"], said["still_open"], said["state"]) == (["a"], ["b"], "needs_input")
    assert [d["text"] for d in core.deliveries(SLACK)][1:] == ["b asks: question of b"]
    core.say(AGENT, room, text="8080")
    result = stage.finish(room)
    assert {a["seat"]: a["answer"] for a in result["answers"]} == {"a": "yes", "b": "8080"}

    core.say(AGENT, room, text="again")
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    assert core.say(AGENT, room, text="for b", to=["b"])["still_open"] == ["a"]
    core.say(AGENT, room, text="for a")
    assert {a["seat"]: a["answer"] for a in stage.finish(room)["answers"]} == {"a": "for a", "b": "for b"}


def test_two_questions_of_a_child_team_are_answered_one_by_one(stage, repo, home):
    configure(home, repo)

    def act(seat, spec, tools):
        if seat != "lead":
            return two_questions(seat, spec, tools)
        if "ended:" in spec.prompt:
            return "finished"
        tools.start_team(task="x", project="site", seats=[{"harness": "claude", "name": n} for n in "ab"])
        return "started"
    stage.act = act
    core = stage.core
    room = stage.start().core.start_task(SLACK, text="go", origin_ref="D1:1")["room"]
    until(lambda: len(core.result(OWNER, room)["questions"]) == 2 and not core.signals)
    child = core.room(OWNER, room)["children"][0]["id"]
    core.say(SLACK, room, text="first")
    assert [q["from"] for q in core.result(OWNER, child)["questions"]] == ["b"]
    assert [d["text"][-13:] for d in core.deliveries(SLACK) if d["kind"] == "question"] == ["question of a", "question of b"]
    core.say(WEB, child, text="second")  # in the child's own room: closes the copy as well
    assert stage.finish(room)["state"] == "done"
    assert {a["seat"]: a["answer"] for a in core.result(OWNER, child)["answers"]} == {"a": "first", "b": "second"}


def test_addressing(stage, repo):
    room = stage.start().team(repo, "a", "b", "c")["room"]
    stage.finish(room)
    refused("unknown_seat", stage.core.say, AGENT, room, text="hi", to=["d"])
    stage.core.say(AGENT, room, text="@c only a should read this", to=["a"])
    result = stage.finish(room)
    assert stage.seats()[3:] == ["a"] and [a["seat"] for a in result["answers"]] == ["a"]


def test_a_message_during_a_run_joins_it(stage, repo):
    go = threading.Event()

    def act(seat, spec, tools):
        if "Also check b.py" in spec.prompt:
            return "updated"
        go.wait(5)
        return "first"
    stage.act = act
    room = stage.start().team(repo, "a")["room"]
    until(lambda: stage.turns)
    assert stage.core.say(WEB, room, text="Also check b.py")["added_to_active_run"]
    stage.core.say(WEB, room, text="and c.py")  # joins the turn that waits already
    go.set()
    result = stage.finish(room)
    assert result["answers"][0]["answer"] == "updated" and len(stage.turns) == 2
    assert "and c.py" in stage.prompts("a")[1]


# ---- continuing -------------------------------------------------------------------------------------

def test_continue_keeps_sessions_and_like_does_not(stage, repo):
    room = stage.start().team(repo, "a", "b", task="first task")["room"]
    stage.finish(room)
    sessions = {s["name"]: s["session_id"] for s in stage.core._seats(room)}
    stage.core.say(AGENT, room, text="second task")
    stage.finish(room)
    again = {seat: spec for seat, spec in stage.turns[2:]}
    assert {n: s.session_id for n, s in again.items()} == sessions
    assert again["a"].usage_before
    assert "answer of b" in history(again["a"].prompt) and "answer of a" not in again["a"].prompt
    assert "second task" in again["a"].prompt and "It began with" not in again["a"].prompt

    copy = stage.core.start_team(AGENT, task="other", like=room)
    stage.finish(copy["room"])
    assert copy["room"] != room and copy["seats"] == ["a", "b"]
    assert all(spec.session_id is None and "answer of" not in spec.prompt for _, spec in stage.turns[4:])
    refused("invalid", stage.core.start_team, AGENT, task="x", like=room, seats=[{"harness": "claude"}])


def test_lost_session_starts_again_from_the_brief(stage, repo):
    room = stage.start().team(repo, "a", "b", task="the first request")["room"]
    stage.finish(room)
    lost = []

    def act(seat, spec, tools):
        if seat == "b" and spec.session_id:
            lost.append(spec.session_id)
            return TurnResult("session_lost", error="unknown session")
        return "recovered"
    stage.act = act
    stage.core.say(AGENT, room, text="go on")
    result = stage.finish(room)
    assert result["state"] == "done" and len(lost) == 1
    prompt = stage.prompts("b")[-1]
    assert "It began with this request:\nthe first request" in prompt
    assert "answer of b" in history(prompt)  # its own earlier answer, which it no longer remembers
    assert any("b lost its CLI session" in n for n in result["notices"])
    assert stage.core._seats(room)[1]["session_id"] not in lost


def test_a_turn_that_changed_files_is_not_run_again_when_its_session_breaks(stage, repo):
    room = stage.start().team(repo, {"harness": "claude", "write": True})["room"]
    stage.finish(room)
    old = stage.core._seats(room)[0]["session_id"]
    stage.act = lambda *_: TurnResult("session_lost", error="a file cannot be read", began=True)
    stage.core.say(AGENT, room, text="go on")
    before = len(stage.turns)
    assert stage.finish(room)["state"] == "failed" and len(stage.turns) == before + 1
    stage.act = lambda *_: "fresh"
    stage.core.say(AGENT, room, text="and now")
    stage.finish(room)
    assert old and stage.turns[-1][1].session_id is None


def test_a_changed_account_is_a_lost_session(stage, repo, home):
    configure(home, repo, **{"accounts.claude": {"work": "/one"}})
    room = stage.start().team(repo, {"harness": "claude", "account": "work"})["room"]
    stage.finish(room)
    configure(home, repo, **{"accounts.claude": {"work": "/two"}})
    stage.core.say(AGENT, room, text="more")
    assert any("lost its CLI session" in n for n in stage.finish(room)["notices"])
    assert stage.turns[1][1].session_id is None


def test_changed_files_are_announced(stage, repo):
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="nothing changed")
    assert stage.finish(room)["notices"] == []
    (repo / "a.py").write_text("two\n")
    (repo / "new file.py").write_text("x")
    said = stage.core.say(AGENT, room, text="look again")
    stage.finish(room)
    assert "a.py, new file.py" in said["notices"][0] and said["notices"][0] in stage.prompts("a")[-1]
    (repo / "a.py").write_text("three\n")  # changed before and changed again
    assert "a.py" in stage.core.say(AGENT, room, text="again")["notices"][0]
    stage.finish(room)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "second")
    assert "HEAD moved" in stage.core.say(AGENT, room, text="and again")["notices"][0]
    stage.finish(room)


def test_long_history_is_shortened_by_reference(stage, repo):
    stage.act = lambda seat, spec, tools: tools.submit_result(answer="L" * 9000, summary="the gist") and "ok"
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="next", to=["a"])
    stage.finish(room)
    prompt = stage.prompts("a")[1]
    seq = next(m["seq"] for m in stage.messages(room, "answer") if m["sender"] == "b")
    assert "LLLL" not in prompt and f"read_room(seq={seq})" in prompt and "the gist" in prompt
    assert len(stage.core.transcript(OWNER, room, seq=seq)["entries"][0]["text"]) == 9000
