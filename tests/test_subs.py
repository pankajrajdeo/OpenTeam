"""Sub-agents of a member: what they may do, who decides that, and what the person sees of them."""
import json

import pytest
from stage import AGENT, WEB, Stage

from openteam.agents import adapters
from openteam.agents.adapters import Invalid, TurnSpec, check_sub
from openteam.engine import runner
from openteam.system import processes
from openteam.server import mcp

can = pytest.mark.parametrize("harness", [n for n, a in adapters.ADAPTERS.items() if a.subs])


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)
    (tmp_path / "work").mkdir()


@pytest.fixture
def stage(tmp_path):
    stage = Stage(tmp_path).start()
    yield stage
    stage.scheduler.stop()


def spec(tmp_path, harness, prompt="[[fake subs]]", sub=True, **more):
    return TurnSpec(harness, prompt, str(tmp_path / "work"), sub=check_sub(harness, sub), token="tok", mcp_url="http://127.0.0.1:1/mcp", **more)


def run(tmp_path, harness, prompt="[[fake subs]]", sub=True, **more):
    steps, texts, asked = {}, [], []

    def on_step(step):
        old = steps.setdefault(step["key"], {"detail": {}})
        old.update({k: v for k, v in step.items() if k != "detail"}, detail={**old["detail"], **step.get("detail", {})})
    result = runner.run_turn(spec(tmp_path, harness, prompt, sub, **more), on_step=on_step, on_text=texts.append,
                             on_ask=lambda **q: asked.append(q) or {"allow": True, "message": "", "edited": None})
    return result, steps, texts, asked


@can
@pytest.mark.parametrize("rights", [{}, {"write": True}, {"write": True, "ask": True}])
def test_each_level_is_seen_under_the_one_that_started_it(tmp_path, harness, rights):
    result, steps, texts, asked = run(tmp_path, harness, **rights)
    assert (result.status, result.text) == ("done", f"fake {harness} answer"), result
    helpers = {k: s for k, s in steps.items() if s["kind"] == "agent"}
    first, second = list(helpers.values())[:2]
    assert not first.get("parent") and second["parent"] == next(iter(helpers))
    assert all(s["state"] == "done" and s["detail"]["model"] == "fake-small" and s["detail"]["tokens"] and s["detail"]["report"] for s in (first, second))
    looks = [s for s in steps.values() if s["kind"] in ("read", "command")]
    assert looks and all(s["parent"] in helpers for s in looks), "what a sub-agent does stands under it"
    assert not asked, "a sub-agent only reads, so nobody is asked for it"
    assert not any("not the answer" in t for t in texts)
    assert result.usage["helpers"] >= 140 and result.usage["output"] == 5, "its tokens are not counted as the member's own"


def test_the_last_words_of_a_sub_agent_are_told_once(tmp_path):
    _, steps, *_ = run(tmp_path, "claude")
    said = [s["title"] for s in steps.values() if s["kind"] == "say"]
    assert said == ["I ask another one."]
    assert steps["a1"]["detail"]["task"] == "Do: Look at both files"


def test_codex_is_stopped_where_it_goes_too_deep(tmp_path):
    _, steps, *_ = run(tmp_path, "codex", "[[fake subs=1]]", {"depth": 1})
    assert [(s["title"], s["state"]) for s in steps.values() if s["kind"] == "agent"] == [("Reader 1", "done"), ("Reader 2", "denied")]


@pytest.mark.parametrize("rights", [{}, {"write": True}, {"write": True, "ask": True}])
def test_claude_gets_one_type_that_reads(tmp_path, rights):
    argv, _, env = adapters.get("claude").build(spec(tmp_path, "claude", sub={"depth": 1, "at_once": 4, "model": "haiku"}, **rights), None)
    [kind] = json.loads(argv[argv.index("--agents") + 1]).items()
    assert kind[0] == "helper" and kind[1]["tools"] == ["Read", "Glob", "Grep"] and kind[1]["model"] == "haiku"
    shut = argv[argv.index("--disallowedTools") + 1].split(",")
    assert {"mcp__openteam", "Agent(general-purpose)", "Agent(Explore)"} <= set(shut)
    assert (env["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"], env["CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"]) == ("1", "4")
    assert (env["CLAUDE_CODE_SUBAGENT_MODEL"], env["CLAUDE_CODE_SUBAGENT_MODEL_FORCE"]) == ("haiku", "1")


@can
def test_without_them_there_is_no_way_to_start_one(tmp_path, harness):
    argv, _, env = adapters.get(harness).build(spec(tmp_path, harness, sub=None), None)
    assert not {"--agents", "--enable", "--forward-subagent-text"} & set(argv) and not any("SUBAGENT" in k for k in env)
    assert harness != "claude" or "Agent" not in argv[argv.index("--tools") + 1]
    assert not [s for s in run(tmp_path, harness, sub=None)[1].values() if s["kind"] == "agent"]


def test_settings_are_checked():
    assert check_sub("claude", None) is check_sub("claude", {"on": False}) is None
    assert check_sub("claude", True) == {"depth": 2, "at_once": 3, "model": "same", "effort": None}
    assert check_sub("claude", {"model": "opus", "effort": "low", "depth": 3})["model"] == "opus"
    for wrong in ({"depth": 4}, {"depth": True}, {"at_once": 9}, {"model": "nothing-like-it"}, {"more": 1}, {"model": 3}):
        with pytest.raises(Invalid):
            check_sub("claude", wrong)
    with pytest.raises(Invalid, match="cannot have sub-agents"):
        check_sub("antigravity", True)


def test_a_member_keeps_its_setting_and_brings_it_along(stage, tmp_path):
    core = stage.core
    saved = core.save_member(WEB, name="ada", harness="claude", sub={"depth": 1, "model": "haiku"})
    assert saved["sub"] == {"depth": 1, "at_once": 3, "model": "haiku", "effort": None}
    room = core.start_team(AGENT, task="look", seats=[{"harness": "ada"}, {"harness": "codex"}], cwd=str(tmp_path / "work"))["room"]
    stage.finish(room)
    specs = dict(stage.turns)
    assert specs["ada"].sub == saved["sub"] and specs["codex"].sub is None
    assert "## Sub-agents" in specs["ada"].prompt and "haiku; name no other" in specs["ada"].prompt and "Sub-agents" not in specs["codex"].prompt
    assert [s["sub"] for s in core.room(WEB, room)["seats"]] == [saved["sub"], None]
    again = core.start_team(AGENT, task="look", like=room)["room"]
    stage.finish(again)
    assert core.room(WEB, again)["seats"][0]["sub"] == saved["sub"]
    assert core.save_member(WEB, name="ada", harness="claude", was="ada")["sub"] is None


def test_a_codex_sub_agent_cannot_speak_for_the_member(stage, tmp_path):
    """Codex gives its sub-agents the member's tool servers, with the member's token."""
    said = []

    def act(seat, spec, tools):
        def call(meta, answer):
            return mcp.handle(stage.core, tools.p, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "submit_result", "arguments": {"answer": answer}, "_meta": {"x-codex-turn-metadata": meta}}})["result"]
        said.append(call({"thread_id": "b", "parent_thread_id": "a", "subagent_kind": "thread_spawn"}, "of the sub-agent"))
        said.append(call({"thread_id": "a"}, "of the member"))
        return "x"
    stage.act = act
    room = stage.team(tmp_path / "work", "one")["room"]
    result = stage.finish(room)
    assert [r["isError"] for r in said] == [True, False] and "not_the_member" in said[0]["content"][0]["text"]
    assert "of the member" in json.dumps(result["answers"])
    assert "of the sub-agent" not in json.dumps(result)


def test_every_harness_says_what_a_person_must_know():
    for name, adapter in adapters.ADAPTERS.items():
        told = adapters.subs(name)
        assert told["ok"] or told["note"], name
