"""GitHub Copilot, through the Agent Client Protocol like the others in known.py. What differs: its own settings can be read for `Tools`,
and it can be told about OpenTeam (`openteam install`). Its program did not start on the computer where this was written, so it stays
experimental."""
from __future__ import annotations

import os
from pathlib import Path

from ..foreign import servers_in, settings_file
from .acp import Acp
from .base import Registration, brought


class Copilot(Acp):
    icon = ":large_purple_circle:"
    registers = True
    private_env = r"(GITHUB_)?COPILOT_(?!HOME$|GITHUB_TOKEN$|GH_HOST$|PROVIDER)"      # COPILOT_ALLOW_ALL would let it do everything unasked

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("--env", pair)]
        return Registration(["mcp", "add", *flags, name, "--", *bridge], ["mcp", "remove", name], ["mcp", "get", name])

    def servers(self, folder=None):
        own = os.environ.get("COPILOT_HOME")
        found = servers_in(settings_file((Path(own) if own else Path.home() / ".copilot") / "mcp-config.json").get("mcpServers"), "you")
        return found + (servers_in(settings_file(Path(folder) / ".github" / "mcp.json").get("mcpServers"), "project") if folder else [])

    def refuses(self, cwd):
        # hooks, tool servers and extensions of a project need a trusted folder; for these its documentation does not say so
        code = brought(cwd, (".github/lsp.json",))
        return super().refuses(cwd) or code and (f"GitHub Copilot was not started, because it may run the language servers that this project brings: "
                                                 f"{', '.join(code)}. Use another agent here.") or None
