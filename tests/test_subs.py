"""Sub-agents of a member: what they may do, who decides that, and what the person sees of them."""
import json

import pytest
from stage import Stage

from openteam.agents import adapters
from openteam.agents.adapters import Invalid, TurnSpec, check_sub
from openteam.engine import runner
from openteam.system import processes
from openteam.server import mcp

can = [n for n, a in adapters.ADAPTERS.items() if a.subs]


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)
    (tmp_path / "work").mkdir()


def spec(tmp_path, harness, prompt="[[fake subs]]", sub=True, **more):
    return TurnSpec(harness, prompt, str(tmp_path / "work"), sub=check_sub(harness, sub), token="tok", mcp_url="http://127.0.0.1:1/mcp", **more)


def test_sub_agents_only_read_and_only_where_the_person_set_them(tmp_path):
    argv, _, env = adapters.get("claude").build(spec(tmp_path, "claude", sub={"depth": 1, "at_once": 4, "model": "haiku"}, write=True), None)
    [kind] = json.loads(argv[argv.index("--agents") + 1]).items()
    assert kind[0] == "helper" and kind[1]["tools"] == ["Read", "Glob", "Grep"]
    shut = argv[argv.index("--disallowedTools") + 1].split(",")
    assert {"mcp__openteam", "Agent(general-purpose)", "Agent(Explore)"} <= set(shut)
    assert (env["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"], env["CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"]) == ("1", "4")
    for harness in can:
        argv, _, env = adapters.get(harness).build(spec(tmp_path, harness, sub=None), None)
        assert not {"--agents", "--enable", "--forward-subagent-text"} & set(argv) and not any("SUBAGENT" in k for k in env)
        assert harness != "claude" or "Agent" not in argv[argv.index("--tools") + 1]
    steps = {}                                                        # codex is stopped where it goes too deep
    runner.run_turn(spec(tmp_path, "codex", "[[fake subs=1]]", {"depth": 1}), on_step=lambda s: steps.setdefault(s["key"], {}).update(s))
    assert [s["state"] for s in steps.values() if s["kind"] == "agent"] == ["done", "denied"]
    for harness, wrong in (("claude", {"depth": 4}), ("claude", {"at_once": 9}), ("antigravity", True)):
        with pytest.raises(Invalid):
            check_sub(harness, wrong)


def test_a_codex_sub_agent_cannot_speak_for_the_member(tmp_path):
    """Codex gives its sub-agents the member's tool servers, with the member's token."""
    stage, said = Stage(tmp_path).start(), []

    def act(seat, spec, tools):
        def call(meta, answer):
            return mcp.handle(stage.core, tools.p, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "submit_result", "arguments": {"answer": answer}, "_meta": {"x-codex-turn-metadata": meta}}})["result"]
        said.append(call({"thread_id": "b", "parent_thread_id": "a", "subagent_kind": "thread_spawn"}, "of the sub-agent"))
        said.append(call({"thread_id": "a"}, "of the member"))
        return "x"
    stage.act = act
    result = stage.finish(stage.team(tmp_path / "work", "one")["room"])
    stage.stop()
    assert [r["isError"] for r in said] == [True, False] and "not_the_member" in said[0]["content"][0]["text"]
    assert "of the member" in json.dumps(result["answers"]) and "of the sub-agent" not in json.dumps(result)
