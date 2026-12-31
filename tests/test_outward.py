"""What faces outward: the MCP revision without a handshake."""
from test_server import site  # noqa: F401  (fixture)

from openteam.server import mcp

META = {mcp.META + "protocolVersion": mcp.MODERN, mcp.META + "clientCapabilities": {}}


def test_requests_without_a_handshake_over_http(site):  # noqa: F811
    def ask(method, headers=None, meta=META, **params):
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**params, "_meta": meta}}
        sent = {**mcp.mirrored(message), **(headers or {})}
        status, body, _ = site.owner.call("POST", "/mcp", message, **sent)
        return status, body.get("result") or body["error"]

    assert ask("server/discover")[1]["supportedVersions"] == [mcp.MODERN]
    status, listed = ask("tools/list")
    assert (status, listed["resultType"], listed["cacheScope"]) == (200, "complete", "private")
    assert ask("tools/call", name="list_teams", arguments={})[1]["resultType"] == "complete"
    for given, status, code in ((ask("tools/list", {"Mcp-Method": "tools/call"}), 400, -32020),
                                (ask("tools/list", meta={**META, mcp.META + "protocolVersion": "2099-01-01"}), 400, -32022),
                                (ask("tools/list", meta={mcp.META + "protocolVersion": mcp.MODERN}), 400, -32602)):
        assert (given[0], given[1]["code"]) == (status, code)
