"""What faces outward: the MCP revision without a handshake, a sign-in that stopped working, and the plugin files."""
import json
from pathlib import Path

from stage import until
from test_server import Bridge, daemon, site  # noqa: F401  (fixtures)

from openteam.agents.adapters import TurnResult
from openteam.server import mcp

ROOT = Path(__file__).resolve().parents[1]
META = {mcp.META + "protocolVersion": mcp.MODERN, mcp.META + "clientCapabilities": {}}


def test_requests_without_a_handshake_over_http(site):
    def ask(method, headers=None, meta=META, **params):
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**params, "_meta": meta}}
        sent = {**mcp.mirrored(message), **(headers or {})}
        status, body, _ = site.owner.call("POST", "/mcp", message, **sent)
        return status, body.get("result") or body["error"]

    assert ask("server/discover")[1]["supportedVersions"] == [mcp.MODERN]
    status, listed = ask("tools/list")
    assert (status, listed["resultType"], listed["cacheScope"], len(listed["tools"])) == (200, "complete", "private", 13)
    assert ask("tools/call", name="list_teams", arguments={})[1]["resultType"] == "complete"
    for given, status, code in ((ask("tools/list", {"Mcp-Method": "tools/call"}), 400, -32020),
                                (ask("tools/list", meta={**META, mcp.META + "protocolVersion": "2099-01-01"}), 400, -32022),
                                (ask("tools/list", meta={mcp.META + "protocolVersion": mcp.MODERN}), 400, -32602),
                                (ask("ping"), 404, -32601)):
        assert (given[0], given[1]["code"]) == (status, code)


def test_requests_without_a_handshake_over_stdio(daemon):
    daemon.start()
    bridge = Bridge(daemon)
    try:
        assert bridge.ask("server/discover", _meta=META)["result"]["supportedVersions"] == [mcp.MODERN]
        done = bridge.ask("tools/call", name="list_teams", arguments={}, _meta=META)["result"]
        assert done["resultType"] == "complete" and not done["isError"]
        assert bridge.ask("ping", _meta=META)["error"]["code"] == -32601      # the daemon's refusal reaches the client as it is
    finally:
        bridge.close()


def test_a_sign_in_that_a_turn_could_not_use_is_said(site, monkeypatch):
    core = site.core
    monkeypatch.setattr(core.accounts.adapter("claude"), "tested", "0.9")     # the installed one says 1.0: it was updated

    def account():
        claude = next(h for h in core.accounts.overview()["harnesses"] if h["name"] == "claude")
        until(lambda: not core.accounts.pending)
        return claude["logins"][0]["limits"] or {}

    def turn(result):
        site.act = lambda seat, spec, tools: result
        site.finish(site.team(site.repo, "a")["room"])

    turn(TurnResult("auth", error="Not logged in"))
    assert account()["refused"] and "tried with OpenTeam is 0.9" in account()["note"]
    turn("fine")
    assert not account().get("refused")


def test_the_plugin_starts_what_install_registers():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    plugin = ROOT / market["plugins"][0]["source"]
    for name in (".mcp.json", "mcp_config.json"):      # Claude Code and Codex read the first, Antigravity the second
        run = json.loads((plugin / name).read_text())["mcpServers"]["openteam"]
        assert run["args"][-1].endswith('"$HOME/.openteam/venv/bin/openteam" stdio')
    assert (plugin / "skills" / "call-the-team" / "SKILL.md").read_text().startswith("---\nname: call-the-team\n")
