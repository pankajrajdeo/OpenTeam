"""GitHub Copilot, through the Agent Client Protocol like the others in known.py. Besides, its own tool servers can be read for `Tools`,
and it can be told about OpenTeam (`openteam install`)."""
from __future__ import annotations

import os
from pathlib import Path

from ..foreign import servers_in, settings_file
from .acp import Acp
from .base import Registration


class Copilot(Acp):
    icon = ":large_purple_circle:"
    registers = True

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("--env", pair)]
        return Registration(["mcp", "add", *flags, name, "--", *bridge], ["mcp", "remove", name], ["mcp", "get", name])

    def servers(self, folder=None):
        own = os.environ.get("COPILOT_HOME")
        found = servers_in(settings_file((Path(own) if own else Path.home() / ".copilot") / "mcp-config.json").get("mcpServers"), "you")
        return found + (servers_in(settings_file(Path(folder) / ".github" / "mcp.json").get("mcpServers"), "project") if folder else [])
