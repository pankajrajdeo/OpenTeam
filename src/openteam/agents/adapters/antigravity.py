"""Antigravity CLI (`agy`). Turns that wait for the person are in antigravity_asks.py."""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

from ... import __version__
from ...system import acts, config
from .. import tools as toolbox
from ..foreign import servers_in, settings_file
from . import releases
from .antigravity_asks import GUARD, SETTINGS, AntigravityAsks, plain
from .base import SERVER, Adapter, Invalid, NoCopy, Parser, Registration, _add, _ask, _capture, _delta, _status, _window, brought, classify, clean_env
from .past import AntigravitySessions


class AntigravityParser(Parser):
    step_usage: dict | None = None
    said = ""

    @staticmethod
    def counts(used: dict) -> dict:
        cached = used.get("cache_read_tokens")  # agy leaves it out of input_tokens; the others do not
        return {"input": _add(used.get("input_tokens"), cached or 0), "cached": cached, "output": used.get("output_tokens")}

    def event(self, event):
        kind = event.get("event")
        if kind == "init":
            self.session(event.get("conversation_id"))
            self.model = (event.get("init") or {}).get("model")
        elif kind == "step_update":
            self.update(event.get("step_update") or {})
        elif kind == "result":
            self.result(event.get("result") or {})

    def update(self, step):
        if step.get("usage"):
            seen = self.step_usage or {}
            self.step_usage = {k: seen.get(k, 0) + (v or 0) for k, v in self.counts(step["usage"]).items()}
        info, done = step.get("tool_info") or {}, step.get("state") == "DONE"
        given = info.get("parameters") or {}
        if step.get("step_type") == "agent_response":
            self.mark = f"step-{step['step_index']}" if step.get("step_index") is not None else self.mark
            self.said += step.get("text_delta") or ""
            self.write(self.said)
        elif given.get("ServerName") == SERVER:
            self.said = ""
            if done:
                self.mcp = True
        elif step.get("step_type") == "tool":
            self.say(self.said)
            self.said = ""
            name = str(step.get("tool_name") or info.get("name"))
            kind, title, detail = acts.describe(self.spec.cwd, *plain(name, given))
            output = info.get("output")
            state = "done" if done else "failed" if step.get("state") in ("ERROR", "FAILED") else "running"
            self.step(step.get("step_index"), kind, title, state, picture=given.get("Path") if kind == "image" and done else None,
                      **detail, **({"output": str(output)} if output else {}))

    def result(self, result):
        self.finished = True
        for action in result.get("denied_actions") or []:
            self.deny(str(action.get("action") or action.get("display_name")))
        reason = result.get("finished_reason")
        # both of these arrive with exit code 0 and status SUCCESS
        if result.get("status") != "SUCCESS" or reason in ("error", "print_timeout"):
            self.error = str(result.get("error") or reason or result.get("status"))[:800]
            if reason == "print_timeout":
                self.status = "timeout"
            elif re.search(r"conversation .* not found", self.error):
                self.status = "session_lost"
            else:
                self.status = classify(self.error)
        else:
            self.session(result.get("conversation_id"))
        self.text = result.get("response") or ""
        total = self.counts(result.get("usage") or {})  # whole conversation
        turn = _delta(total, self.spec) if self.step_usage is None else self.step_usage
        self.usage = {**turn, "cost_usd": None, "cumulative": total}


# A session keeps the tools of the agent that it was made with, so a member that begins by reading must have those for writing too.
# What it may do with them is decided anew in each turn: by the rules and by the hook.
AGENT = """---
name: openteam-member
description: a member of a team
commandExecutionPolicy: off
subagent: false
tools:
  - read_file
  - edit_file
  - write_file
  - run_command
  - search_web
  - read_url_content
---
You are one member of a team working on a task. Each turn tells you whether you may change files and run commands, or only read.
When you may only read, read files in the working folder only: trying to read one elsewhere is refused and ends your turn without an answer.
"""


class Antigravity(Adapter):
    past = AntigravitySessions()
    unconfined = "It cannot list or search folders, so it cannot look things up."
    name = "antigravity"
    label = "Antigravity"
    aliases = ("agy", "gemini")
    icon = ":large_blue_circle:"
    program = "agy"
    maker, plan = "Google", "Google AI"
    installer = ("https://antigravity.google/cli/install.sh", "/bin/bash", "https://antigravity.google/docs/getting-started?tab=cli")
    team, hosts = "EQHXZ8M8AV", ("storage.googleapis.com", "antigravity-cli-auto-updater-974169037036.us-central1.run.app")
    release, put = staticmethod(releases.antigravity), staticmethod(releases.put_antigravity)
    fallbacks = ("~/.gemini/bin",)
    tested = "1.6.7"
    own_rules = ("AGENTS.md",)
    efforts = ("none", "low", "medium", "high", "xhigh", "max")
    read_only_by = "rules"
    read_only = ("Permission rules deny writing, shell, URLs and files outside the working folder, and a hook refuses every tool "
                 "but read_file and the seat tools, so it cannot list or search folders. A turn that tries to read "
                 "outside ends there. Not an OS sandbox. No web access. Refused in a "
                 "project that brings its own Antigravity hooks, MCP servers, plugins or agents.")
    reads = "can only read files"
    lists_files = False
    web = "writing"
    tools = True
    paid_env = r"(GEMINI|GOOGLE)_API_KEY$|GOOGLE_GEMINI_BASE_URL$"   # 1.6.6 uses them only where its settings say so, and ours do not
    login, login_check = "agy login", ("models",)
    forks = "answer"
    asks = True
    modes = ("edits",)       # its "auto" reads outside the folder unasked; see SECURITY.md
    session_form = "2"       # older sessions of members that only read have no tool for writing

    def parser(self, spec):
        return AntigravityAsks(spec, self.folder()) if self.served(spec) else AntigravityParser(spec)

    @staticmethod
    def served(spec):
        return bool(spec.write and spec.ask)

    sign_in = ("login",)
    sign_in_ways = (("browser", "With your Google account", ()),)      # https://antigravity.google/docs/cli/install
    holds_login = ()
    by_hand = (("logout",), ("login",))
    no_limits = "Antigravity does not tell its limits."

    def limits(self, entry):
        out = _capture([self.binary() or self.program, "usage", "--json"], self.login_env(entry))
        try:
            groups = json.loads(out)["command"]["data"]["groups"]
            windows = []
            for group in groups:
                for bucket in group["buckets"]:
                    name = {"5h": "5 hours", "weekly": "Week", "daily": "Day"}.get(bucket["window"], bucket["window"])
                    windows.append(_window(f"{name}, {group['name'].removesuffix(' Models').removesuffix(' models')}",
                                           round((1 - bucket["remaining_fraction"]) * 100), bucket.get("reset_time")))
        except (ValueError, KeyError, TypeError):
            return None
        return {"plan": None, "windows": [w for w in windows if w]}

    def draws(self, window, model):
        """Every window is that of a group of models ("Week, Gemini"). One whose group is not known counts for all."""
        group, model = window.partition(", ")[2].lower(), (model or "gemini").lower()
        families = [f for f in ("gemini", "claude", "gpt") if f in group]
        return not families or any(f in model for f in families)

    def identity(self, entry):
        code, _ = _status([self.binary() or self.program, "login", "--status"], self.login_env(entry))
        return {"signed_in": None if code is None else code == 0, "how": "Google account" if code == 0 else None}

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("--env", pair)]
        return Registration(["mcp", "add", *flags, name, *bridge], ["mcp", "remove", name], ["mcp", "list"], listed=True)

    def refuses(self, cwd):
        # agy runs the commands in these files by itself, without a permission check and also for a read-only seat,
        # and has no switch against that
        code = brought(cwd, [f"{folder}/{item}" for folder in (".agents", ".agent", "_agents", "_agent") for item in
                             ("hooks.json", "mcp_config.json", "plugins.json", "plugins", "agents", "sidecars")])
        return code and (f"Antigravity was not started, because it would run code that this project brings: {', '.join(code)}. "
                         "Use another harness here, or remove these files if you do not need them.") or None

    def servers(self, folder=None):
        return [*servers_in(settings_file(Path.home() / ".gemini" / "config" / "mcp_config.json").get("mcpServers"), "you"),
                *(servers_in(settings_file(Path(folder) / ".agents" / "mcp_config.json").get("mcpServers"), "project") if folder else [])]

    def split_model(self, model, effort, listed):
        match = re.match(r"(.+)-(none|low|medium|high|xhigh|max)$", model)
        if not match or model in listed:
            return model, effort
        if effort and effort != match.group(2):
            raise Invalid("invalid_effort", f"{model} already fixes the effort", [match.group(2)])
        return match.group(1), match.group(2)

    def fork(self, spec):
        # The key is named after another product. Under any other one the mark is passed over, and the whole session is copied.
        where = {"jetbrains": {"air": {"fork": {"messageId": spec.copy_of["mark"]}}}}
        asks = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1, "clientCapabilities": {}}},
                {"jsonrpc": "2.0", "id": 2, "method": "session/fork",
                 "params": {"sessionId": spec.copy_of["session"], "cwd": spec.cwd, "mcpServers": [], "_meta": where}}]
        found = _ask([self.binary() or self.program, "acp", "--gemini-dir", str(self.folder())], self.env(spec), asks,
                     lambda e: None if "method" in e else e.get("id"), (2,)).get(2) or {}
        made = (found.get("result") or {}).get("sessionId")
        if not made:
            raise NoCopy(str((found.get("error") or {}).get("message") or "Antigravity did not answer")[:300])
        return made

    @staticmethod
    def folder() -> Path:
        """A settings folder of our own hides the user's global MCP servers, hooks and settings. It is shared by all seats and
        holds the conversations, so it must not be removed."""
        return config.home() / "antigravity"

    def furnish(self) -> Path:
        """The settings folder, with the files that every turn relies on as they must be."""
        gemini = self.folder()
        guard = gemini / "config" / "openteam_guard.py"
        hook = {"type": "command", "command": shlex.join([sys.executable, "-I", "-S", str(guard)]), "timeout": 20}
        for path, text in ((gemini / "config" / "agents" / "openteam-member.md", AGENT), (guard, GUARD),
                           (gemini / "config" / "hooks.json", json.dumps({"openteam": {"PreToolUse": [{"matcher": ".*", "hooks": [hook]}]}})),
                           (gemini / "antigravity-cli" / "asks" / "settings.json", json.dumps(SETTINGS))):
            if not path.exists() or path.read_text() != text:
                config.write_private(path, text)
        return gemini

    def build(self, spec, rundir):
        gemini, env = self.furnish(), self.env(spec)
        if self.served(spec):
            # --cli_dir_name: settings of their own for these turns (there is no --settings here), but the same sessions
            begin = {"jsonrpc": "2.0", "id": "begin", "method": "initialize", "params": {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name": "openteam", "version": __version__}}}
            return ([self.binary() or self.program, "acp", "--gemini-dir", str(gemini), "--cli_dir_name", "asks", "--agent", "openteam-member"],
                    (json.dumps(begin) + "\n").encode(), {**env, "OPENTEAM_TURN": "ask"})
        argv = [self.binary() or self.program, f"--gemini_dir={gemini}", "--no-server",
                "--input-format", "stream-json", "--output-format", "stream-json", "--print=",
                "--print-timeout", f"{int(spec.timeout_s) + 30}s"]
        if spec.model:
            argv += ["--model", spec.model]
        suffixed = spec.model and re.search(r"-(none|low|medium|high|xhigh|max)$", spec.model)
        if spec.effort and not suffixed:
            argv += ["--effort", spec.effort]

        if spec.mcp_url or spec.tools:
            # agy takes no variable in a header, so the token is in a 0600 file that lives for one turn
            folder = rundir / ".agents"
            folder.mkdir(mode=0o700)
            servers = {SERVER: {"url": spec.mcp_url, "headers": {"Authorization": f"Bearer {spec.token}"}}} if spec.mcp_url else {}
            servers.update({name: {**{k: v for k, v in toolbox.as_json(entry).items() if k != "type"}, **({"disabledTools": entry["off"]} if entry["off"] else {})}
                            for name, entry in spec.tools.items()})
            with open(os.open(folder / "mcp_config.json", os.O_WRONLY | os.O_CREAT, 0o600), "w") as out:
                json.dump({"mcpServers": servers}, out)
            argv += ["--add-dir", str(rundir)]

        deny = ["mcp(openteam/*)", *(f"mcp({name}/{tool})" for name, entry in spec.tools.items() for tool in entry["off"])]
        allow = [f"mcp({SERVER}/*)", *(f"mcp({name}/{tool})" for name, entry in spec.tools.items() for tool in
                                       (entry["allow"] if entry["ask"] or entry["only"] else "*"))]
        if spec.write:
            allow.append("command(*)")
            deny += [f"command({rule})" for rule in acts.REFUSED]      # a few starts of a command are refused in every mode
            argv += ["--mode", "accept-edits"]
            if spec.web:
                allow.append("execute_url(*)")
        else:
            # There is no read-only mode (plan mode only writes a plan), so rules do it, and the hook
            # beside them. Without deny rules headless mode writes files and runs commands.
            deny += ["write_file(*)", "command(*)", "execute_url(*)", "read_url(*)"]
            # The default mode, auto, reads outside the folder without asking. accept-edits asks, which headless
            # means no; the deny rules still win over it. The CLI reads a tool's description before calling it.
            allow += [*(f"read_file({Path(folder).resolve()})" for folder in spec.reads), f"read_file({Path(spec.cwd).resolve()})", f"read_file({gemini / 'antigravity-cli' / 'mcp'})"]
            argv += ["--mode", "accept-edits", "--agent", "openteam-member"]
            env["OPENTEAM_TURN"] = "read"
        argv += ["--settings", json.dumps({"permissions": {"allow": allow, "deny": deny}})]
        if spec.session_id:
            argv += ["-r", spec.session_id]
        message = {"event": "user", "message": {"role": "user",
                                                "content": [{"type": "text", "text": spec.prompt}]}}
        return argv, (json.dumps(message) + "\n").encode(), env

    def models(self):
        out = _capture([self.binary() or self.program, "models"], clean_env())
        found: dict[str, dict] = {}
        for line in out.splitlines():
            if "\t" not in line:
                continue
            ident, label = line.split("\t", 1)
            base, effort = ident.strip(), None
            match = re.match(r"(.+)-(none|low|medium|high|xhigh|max)$", base)
            if match:
                base, effort = match.groups()
            label = re.sub(r"\s*\((none|low|medium|high|xhigh|max)\)\s*$", "", label.strip(), flags=re.I)
            entry = found.setdefault(base, {"id": base, "name": label, "efforts": [], "default_effort": None})
            if effort:
                entry["efforts"].append(effort)
        for entry in found.values():
            entry["efforts"].sort(key=self.efforts.index)       # it lists them in no order
        return list(found.values())
