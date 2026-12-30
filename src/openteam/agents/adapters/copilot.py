"""GitHub Copilot CLI. Experimental: written from its documentation."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ...engine import acts
from ...system import config
from ..foreign import servers_in, settings_file
from .base import SERVER, Adapter, Parser, Registration, brought, classify


class CopilotParser(Parser):
    """One JSON object per line: the session events of docs.github.com/copilot/how-tos/copilot-sdk/features/streaming-events,
    and a last record `result`. Its exit code decides; an error event alone may have been recovered from."""

    def __init__(self, spec):
        super().__init__(spec)
        self.failure: tuple[str, str] | None = None
        self.asked: dict[str, str] = {}
        self.shown: set = set()
        self.counts: dict = {"input": None, "cached": None, "output": None}
        self.started = self.resumed = False
        self.exit_code = 0

    def event(self, event):
        kind, data = str(event.get("type")), event.get("data")
        data = data if isinstance(data, dict) else {}
        if kind == "session.start":
            self.started, self.model = True, data.get("selectedModel") or self.model
            self.session(data.get("sessionId"))
        elif kind == "session.resume":
            self.resumed, self.model = True, data.get("selectedModel") or self.model
            self.session(self.spec.session_id)
        elif kind == "result":
            self.finished, self.exit_code = True, event.get("exitCode") or 0
            self.session(event.get("sessionId"))
        elif kind == "session.error":
            self.failure = self.why(data), str(data.get("message") or data.get("errorType") or "the turn failed")[:800]
        elif kind == "session.mcp_servers_loaded":
            for server in data.get("servers") or []:
                if server.get("name") == SERVER and server.get("status") in ("connected", "failed"):
                    self.mcp = server["status"] == "connected"
        elif kind == "permission.requested":
            wanted = data.get("permissionRequest") or {}
            self.asked[str(data.get("requestId"))] = str(wanted.get("toolName") or wanted.get("kind") or "a tool")
        elif kind == "permission.completed" and str((data.get("result") or {}).get("kind")).startswith("denied"):
            self.deny(self.asked.get(str(data.get("requestId")), "a tool"))
        elif kind == "tool.execution_start" and data.get("mcpServerName") == SERVER:
            self.mcp = True
        elif kind == "tool.execution_start":
            given = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
            what, title, detail = acts.describe(self.spec.cwd, str(data.get("toolName")), given)
            self.shown.add(data.get("toolCallId"))
            self.step(data.get("toolCallId"), what, title, "running", **detail)
        elif kind == "tool.execution_complete" and data.get("toolCallId") in self.shown:
            output = (data.get("result") or {}).get("content") or (data.get("error") or {}).get("message")
            self.step(data["toolCallId"], state="done" if data.get("success", True) else "failed", **({"output": str(output)} if output else {}))
        elif kind.startswith("assistant."):
            self.assistant(kind, data, event.get("agentId"))

    def assistant(self, kind, data, helper):
        if self.spec.session_id and self.started and not self.resumed:
            # it made a new session under the old id; stop before that session does any work
            self.status, self.abort = "session_lost", True
            self.error = "the CLI started a new session instead of resuming the old one"
        elif kind == "assistant.message" and not helper:
            self.text = data.get("content") or ""  # the last one is the answer, also when it is empty
        elif kind == "assistant.usage":  # one model call
            self.model = data.get("model") or self.model
            for key, name in (("input", "inputTokens"), ("cached", "cacheReadTokens"), ("output", "outputTokens")):
                if data.get(name) is not None:
                    self.counts[key] = (self.counts[key] or 0) + data[name]

    @staticmethod
    def why(data):
        kind, code = data.get("errorType"), data.get("statusCode")
        if kind in ("quota", "rate_limit") or code == 429:
            return "quota"
        if kind == "authentication" or code in (401, 403):
            return "auth"
        return classify(str(data.get("message")))

    def finish(self, code, stderr):
        code = code or self.exit_code
        self.usage = {**self.counts, "cost_usd": None, "cumulative": {}}  # counted call by call, so this turn only
        if code and not self.status:
            if self.spec.session_id and re.search(r"no (session|task)\b.*\b(found|match)|session\b.*\bnot found",
                                                  f"{stderr} {self.failure}", re.I):
                self.status, self.error = "session_lost", stderr.strip()[-400:] or self.failure[1]
            elif self.failure:
                self.status, self.error = self.failure
        return super().finish(code, stderr)


class Copilot(Adapter):
    """Written from the documentation alone; docs/ADAPTERS.md quotes the sentence behind each flag."""
    name = program = "copilot"
    label = "GitHub Copilot"
    icon = ":large_purple_circle:"
    experimental = ("written from its documentation (version 1.0.129) and not yet tried with the real CLI. Check its "
                    "answers, and do not rely on its read-only mode for files that matter")
    own_memory, own_rules = "off", ("AGENTS.md",)
    efforts = ("low", "medium", "high", "xhigh", "max")
    read_only_by = "tools removed"
    read_only = ("Experimental. Only the view, grep and glob tools, in the working folder; no shell. Enforced by removing "
                 "tools and by deny rules, not by an OS sandbox. Refused in a project that brings its own language servers.")
    reads = "can read and search files but not run commands"
    web = "always"
    private_env = r"(GITHUB_)?COPILOT_(?!HOME$|GITHUB_TOKEN$|GH_HOST$|PROVIDER)"
    login = "copilot login"  # it has no command that tells whether you are signed in
    parser = CopilotParser

    READS = ("view", "grep", "rg", "glob")
    WRITES = ("bash", "list_bash", "read_bash", "stop_bash", "write_bash", "apply_patch", "create", "edit")

    @staticmethod
    def seat_home() -> Path:
        """A settings folder of our own. It hides the user's MCP servers, hooks and plugins, and no folder is trusted
        in it, so that a project's hooks and MCP servers are not loaded either. It also holds the sessions."""
        return config.home() / "copilot"

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("--env", pair)]
        return Registration(["mcp", "add", *flags, name, "--", *bridge], ["mcp", "remove", name], ["mcp", "get", name])

    def servers(self, folder=None):
        own = os.environ.get("COPILOT_HOME")
        found = servers_in(settings_file((Path(own) if own else Path.home() / ".copilot") / "mcp-config.json").get("mcpServers"), "you")
        return found + (servers_in(settings_file(Path(folder) / ".github" / "mcp.json").get("mcpServers"), "project") if folder else [])

    def login_help(self, folder):
        return f"if its seats say that they are not signed in, run `COPILOT_HOME={self.seat_home()} copilot login`"

    def refuses(self, cwd):
        # hooks, MCP servers and extensions of a project need a trusted folder; for these the documentation does not say so
        code = brought(cwd, (".github/lsp.json",))
        return code and (f"GitHub Copilot was not started, because it may run the language servers that this project brings: "
                         f"{', '.join(code)}. Use another harness here.") or None

    def env(self, spec):
        # again after the config: COPILOT_ALLOW_ALL would undo read-only
        env = {k: v for k, v in super().env(spec).items() if not re.match(self.private_env, k)}
        home = self.seat_home()
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        env["COPILOT_HOME"] = str(home)
        return env

    def build(self, spec, rundir):
        from ...server import mcp

        # no -p: it takes the prompt as an argument, and piped input is then ignored
        argv = [self.binary() or self.program, "--output-format=json", "--stream=off", "--no-ask-user", "--no-auto-update",
                "--disable-builtin-mcps", "--disable-mcp-server=computer-use", "--disallow-temp-dir"]
        if spec.model:
            argv.append(f"--model={spec.model}")
        if spec.effort:
            argv.append(f"--effort={spec.effort}")
        tools = [*self.READS, *(self.WRITES if spec.write else ()), *(["web_fetch"] if spec.web else ())]
        if spec.mcp_url:
            server = {"type": "http", "url": spec.mcp_url, "tools": ["*"], "deferTools": "never",
                      # expanded by the CLI from its environment, so no token in argv
                      "headers": {"Authorization": "Bearer ${OPENTEAM_TOKEN}"}}
            argv.append("--additional-mcp-config=" + json.dumps({"mcpServers": {SERVER: server}}))
            tools += dict.fromkeys(f"{SERVER}-{tool['name']}" for scope in ("seat", "lead") for tool in mcp.TOOLS[scope])
        argv.append("--available-tools=" + ",".join(tools))  # the model gets these and no others
        if spec.write:
            argv += [f"--allow-tool=shell,write,{SERVER}", "--deny-tool=memory"]
        else:
            argv += [f"--allow-tool={SERVER}", "--deny-tool=shell,write,memory" + ("" if spec.web else ",url")]
        if spec.web:
            argv.append("--allow-all-urls")
        if spec.session_id:
            argv.append(f"--resume={spec.session_id}")
        return argv, spec.prompt.encode(), self.env(spec)
