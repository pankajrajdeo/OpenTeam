"""One class per harness: argv, stdin, environment, output parsing and the model list.

An adapter builds one command for one turn and reads its output line by line. The process itself
belongs to runner.py. Every flag below was chosen from live behaviour of the CLIs; change with care.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import config

MAX_TEXT = 200_000
CERT_VARS = ("SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")
SERVER = "room"  # the name under which a seat sees the seat tools


@dataclass
class TurnSpec:
    harness: str
    prompt: str
    cwd: str
    model: str | None = None
    effort: str | None = None
    write: bool = False
    web: bool = False
    account: str | None = None
    session_id: str | None = None
    token: str = ""
    mcp_url: str = ""
    timeout_s: float = 900
    usage_before: dict | None = None


@dataclass
class TurnResult:
    status: str
    text: str = ""
    session_id: str | None = None
    model_used: str | None = None
    usage: dict = field(default_factory=dict)
    error: str | None = None
    denied: list[str] = field(default_factory=list)
    mcp_connected: bool | None = None


class Invalid(Exception):
    def __init__(self, code: str, message: str, allowed=None):
        super().__init__(message)
        self.code, self.message, self.allowed = code, message, list(allowed or [])


def account_dir(harness: str, account: str | None) -> str | None:
    """The login folder that `[accounts.<harness>]` in the config names."""
    if not account:
        return None
    known = config.load()["accounts"].get(harness) or {}
    if account not in known:
        raise Invalid("unknown_account", f"no {harness} account named {account!r} in the config", known)
    entry = known[account]
    folder = entry.get("dir") if isinstance(entry, dict) else entry
    return str(Path(folder).expanduser()) if folder else None


def clean_env() -> dict:
    """The daemon's environment without the variables that change how a child CLI behaves."""
    env = {}
    for key, value in os.environ.items():
        if key in CERT_VARS or key == "MCP_CONNECTION_NONBLOCKING":
            continue
        if key.startswith("CLAUDE") and key != "CLAUDE_CONFIG_DIR":
            continue
        if key.startswith("CREWROOM_"):
            continue
        env[key] = value
    env.update({key: str(value) for key, value in config.load()["env"].items()})
    return env


def classify(message: str) -> str:
    """quota and auth are final: the core never retries them or changes model."""
    text = message.lower()
    if re.search(r"usage limit|rate.?limit|hit your .{0,20}limit|quota|out of credits|insufficient credits"
                 r"|too many requests|\b429\b|resource.?exhausted", text):
        return "quota"
    if re.search(r"not logged in|not signed in|please (run )?/?(log|sign).?in|authentication (failed|error|timed out)"
                 r"|authentication_error|invalid api key|oauth token|refresh token|unauthorized|\b401\b", text):
        return "auth"
    return "failed"


def _add(*values):
    return None if any(v is None for v in values) else sum(values)


def _delta(total: dict, spec: TurnSpec) -> dict:
    """This turn's share of totals that cover the whole session. None where it cannot be known."""
    before = spec.usage_before or {}
    out = {}
    for key, value in total.items():
        if value is None:
            out[key] = None
        elif not spec.session_id:
            out[key] = value
        elif before.get(key) is None:
            out[key] = None
        else:
            out[key] = round(max(value - before[key], 0), 6)
    return out


class Parser:
    """Collects one turn's output. `abort` asks the runner to stop the process at once."""

    def __init__(self, spec: TurnSpec):
        self.spec = spec
        self.session_id: str | None = None
        self.model: str | None = None
        self.text = ""
        self.error: str | None = None
        self.status: str | None = None
        self.denied: list[str] = []
        self.mcp: bool | None = None
        self.usage: dict = {}
        self.finished = False
        self.abort = False

    def feed(self, line: str) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            return
        if isinstance(event, dict):
            self.event(event)

    def event(self, event: dict) -> None:
        raise NotImplementedError

    def session(self, value) -> None:
        if not value:
            return
        if self.spec.session_id and value != self.spec.session_id:
            self.status, self.abort = "session_lost", True
            self.error = "the CLI did not resume the requested session"
            return
        self.session_id = value

    def deny(self, name: str) -> None:
        if name not in self.denied and len(self.denied) < 50:
            self.denied.append(name)

    def finish(self, code: int, stderr: str) -> TurnResult:
        status, error = self.status, self.error
        if not status:
            if code != 0 or not self.finished:
                error = error or stderr.strip()[-800:] or f"the CLI exited with code {code} and no result"
                status = classify(error)
            elif not self.text.strip():
                status = "failed"
                error = error or "the CLI returned an empty answer"
                if self.denied:
                    error += "; denied: " + ", ".join(self.denied)
            elif self.spec.mcp_url and self.mcp is False:
                status = "failed"
                error = "the seat tool server did not connect"
            else:
                status, error = "done", None
        return TurnResult(status=status, text=self.text[:MAX_TEXT], session_id=self.session_id,
                          model_used=self.model, usage=self.usage, error=error, denied=self.denied,
                          mcp_connected=self.mcp)


class Adapter:
    name = ""
    program = ""
    env_var = ""
    fallbacks: tuple = ()
    efforts: tuple = ()
    read_only = ""
    writes_confined = False  # does the operating system keep a writing seat in its folder?
    parser = Parser

    def binary(self) -> str | None:
        override = os.environ.get(self.env_var)
        if override:
            return override
        found = shutil.which(self.program)
        if found:
            return found
        for folder in self.fallbacks + ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin"):
            path = Path(folder).expanduser() / self.program
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
        return None

    def env(self, spec: TurnSpec) -> dict:
        env = clean_env()
        env["CREWROOM_CHILD"] = "crewroom"
        if spec.token:
            env["CREWROOM_TOKEN"] = spec.token
        return env

    def build(self, spec: TurnSpec, rundir: Path) -> tuple[list[str], bytes, dict]:
        """Return argv, stdin and environment. rundir is private to this turn and removed after it."""
        raise NotImplementedError

    def models(self) -> list[dict]:
        raise NotImplementedError


class ClaudeParser(Parser):
    def event(self, event):
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self.session(event.get("session_id"))
            self.model = event.get("model")
            if self.spec.mcp_url:
                self.mcp = any(s.get("name") == SERVER and s.get("status") == "connected"
                               for s in event.get("mcp_servers") or [])
        elif kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and str(block.get("name", "")).startswith(f"mcp__{SERVER}__"):
                    self.mcp = True
        elif kind == "result":
            self.result(event)

    def result(self, event):
        self.finished = True
        for denial in event.get("permission_denials") or []:
            self.deny(str(denial.get("tool_name")))
        text = event.get("result") or ""
        if event.get("is_error"):
            errors = "; ".join(map(str, event.get("errors") or []))
            self.error = (text or errors or str(event.get("subtype")))[:800]
            code = event.get("api_error_status")
            if "No conversation found" in self.error:
                self.status = "session_lost"
            elif code in (401, 403):
                self.status = "auth"
            elif code == 429:
                self.status = "quota"
            else:
                self.status = classify(self.error)
        else:
            self.text = text
            self.session(event.get("session_id"))
        used = event.get("usage") or {}
        cached = used.get("cache_read_input_tokens")
        total = event.get("total_cost_usd")
        self.usage = {
            "input": _add(used.get("input_tokens"), used.get("cache_creation_input_tokens", 0), cached or 0),
            "cached": cached,
            "output": used.get("output_tokens"),
            # usage covers this invocation only; total_cost_usd covers the whole session
            "cost_usd": _delta({"cost_usd": total}, self.spec)["cost_usd"],
            "cumulative": {"cost_usd": total},
        }

    def finish(self, code, stderr):
        if "No conversation found" in stderr and self.spec.session_id:
            self.status, self.error = "session_lost", stderr.strip()[-400:]
        return super().finish(code, stderr)


class Claude(Adapter):
    name = program = "claude"
    env_var = "CREWROOM_CLAUDE_BIN"
    efforts = ("low", "medium", "high", "xhigh", "max")
    read_only = ("Only the Read, Glob and Grep tools, confined to the working folder; no shell. "
                 "Enforced by removing tools, not by an OS sandbox.")
    parser = ClaudeParser

    def env(self, spec):
        env = super().env(spec)
        folder = account_dir(self.name, spec.account)
        if folder:
            env["CLAUDE_CONFIG_DIR"] = folder
        # makes an unknown session id produce a result line, not only stderr
        env["CLAUDE_CODE_STARTUP_FAILURE_RESULTS"] = "1"
        return env

    def build(self, spec, rundir):
        servers = {}
        if spec.mcp_url:
            servers[SERVER] = {"type": "http", "url": spec.mcp_url,
                               # expanded by the CLI from its environment, so no token in argv
                               "headers": {"Authorization": "Bearer ${CREWROOM_TOKEN}"}}
        argv = [self.binary() or self.program, "-p", "--output-format", "stream-json", "--verbose"]
        if spec.model:
            argv += ["--model", spec.model]
        if spec.effort:
            argv += ["--effort", spec.effort]
        argv += ["--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": servers}),
                 "--setting-sources", "", "--disable-slash-commands"]
        web = ",WebFetch,WebSearch" if spec.web else ""
        if spec.write:
            argv += ["--permission-mode", "bypassPermissions",
                     "--tools", "Bash,Read,Edit,Write,Glob,Grep,NotebookEdit" + web,
                     "--allowedTools", f"mcp__{SERVER}"]
        else:
            # Never plan mode (it blocks MCP calls). "Read" is not in allowedTools on purpose:
            # that would let the seat read any path.
            argv += ["--permission-mode", "dontAsk", "--tools", "Read,Glob,Grep" + web,
                     "--allowedTools", f"mcp__{SERVER}" + web]
        argv += ["--disallowedTools", "mcp__crewroom"]
        if spec.session_id:
            argv += ["--resume", spec.session_id]
        return argv, spec.prompt.encode(), self.env(spec)

    def models(self):
        argv = [self.binary() or self.program, "-p", "--input-format", "stream-json", "--output-format",
                "stream-json", "--verbose", "--strict-mcp-config", "--setting-sources", "",
                "--no-session-persistence"]
        ask = {"type": "control_request", "request_id": "m1", "request": {"subtype": "initialize"}}
        out = _capture(argv, clean_env(), json.dumps(ask) + "\n")
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "control_response":
                # the response also holds account details: take the models and nothing else
                listed = event.get("response", {}).get("response", {}).get("models") or []
                return [{"id": m["value"], "name": m.get("displayName") or m["value"],
                         "efforts": m.get("supportedEffortLevels") or [], "default_effort": None}
                        for m in listed]
        return []


class CodexParser(Parser):
    def event(self, event):
        kind = event.get("type")
        if kind == "thread.started":
            self.session(event.get("thread_id"))
        elif kind == "turn.started":
            if self.spec.mcp_url:
                self.mcp = True  # the server is marked required, so the turn starts only with it
        elif kind == "item.completed":
            self.item(event.get("item") or {})
        elif kind == "turn.completed":
            self.finished = True
            used = event.get("usage") or {}
            total = {"input": used.get("input_tokens"), "cached": used.get("cached_input_tokens"),
                     "output": used.get("output_tokens")}
            # codex counts over the whole thread
            self.usage = {**_delta(total, self.spec), "cost_usd": None, "cumulative": total}
        elif kind in ("turn.failed", "error"):
            detail = event.get("error") if kind == "turn.failed" else event
            message = str((detail or {}).get("message") or "the turn failed")[:800]
            self.error = message
            if kind == "turn.failed":
                self.finished = True
                self.status = classify(message)

    def item(self, item):
        kind = item.get("type")
        if kind == "agent_message":
            if item.get("phase") in (None, "final_answer"):
                self.text = item.get("text") or ""
        elif kind == "command_execution" and item.get("status") != "completed":
            if re.search(r"denied by sandbox|operation not permitted", str(item.get("aggregated_output")), re.I):
                self.deny("shell")
        elif kind == "mcp_tool_call":
            problem = str((item.get("error") or {}).get("message") or "")
            if "approval" in problem:
                self.deny(f"{item.get('server')}.{item.get('tool')}")
            if item.get("server") == SERVER and not problem:
                self.mcp = True

    def finish(self, code, stderr):
        if "no rollout found" in stderr and self.spec.session_id:
            self.status, self.error = "session_lost", stderr.strip()[-400:]
        elif "MCP servers failed to initialize" in stderr:
            self.mcp, self.status, self.error = False, "failed", stderr.strip()[-400:]
        if "writing is blocked by read-only sandbox" in stderr:
            self.deny("apply_patch")
        if code != 0 and not self.status:
            self.finished = False
        return super().finish(code, stderr)


class Codex(Adapter):
    name = program = "codex"
    env_var = "CREWROOM_CODEX_BIN"
    efforts = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")
    read_only = ("OS sandbox read-only: no writes and no network from the shell. The shell can read any "
                 "file the user can.")
    writes_confined = True
    parser = CodexParser

    def env(self, spec):
        env = super().env(spec)
        folder = account_dir(self.name, spec.account)
        if folder:
            env["CODEX_HOME"] = folder
        return env

    def build(self, spec, rundir):
        argv = [self.binary() or self.program, "exec",
                # before `resume`: it is rejected after it, and a resumed thread does not keep it
                "--sandbox", "workspace-write" if spec.write else "read-only", "-C", spec.cwd]
        if spec.session_id:
            argv.append("resume")
        else:
            argv.append("--no-subagents")  # refused on resume; the thread keeps the choice
        argv += ["--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules"]
        for feature in ("apps", "plugins", "multi_agent", "multi_agent_v2", "goals", "image_generation"):
            argv += ["--disable", feature]
        argv += ["--web-search", "live" if spec.web else "disabled"]
        if spec.model:
            argv += ["-m", spec.model]
        if spec.effort:
            argv += ["--effort", spec.effort]
        settings = ["notify=[]", 'approval_policy="never"', 'shell_environment_policy.exclude=["CREWROOM_*"]']
        if spec.mcp_url:
            prefix = f"mcp_servers.{SERVER}."
            settings += [prefix + "url=" + json.dumps(spec.mcp_url),
                         prefix + 'bearer_token_env_var="CREWROOM_TOKEN"',
                         prefix + 'default_tools_approval_mode="approve"',
                         prefix + "required=true"]
        for setting in settings:
            argv += ["-c", setting]
        if spec.session_id:
            argv.append(spec.session_id)
        argv.append("-")
        return argv, spec.prompt.encode(), self.env(spec)

    def models(self):
        data = json.loads(_capture([self.binary() or self.program, "debug", "models"], clean_env()) or "{}")
        return [{"id": m["slug"], "name": m.get("display_name") or m["slug"],
                 "efforts": [e["effort"] for e in m.get("supported_reasoning_levels") or []],
                 "default_effort": m.get("default_reasoning_level")}
                for m in data.get("models") or [] if m.get("visibility") == "list"]


class AntigravityParser(Parser):
    step_usage: dict | None = None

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
            self.step(event.get("step_update") or {})
        elif kind == "result":
            self.result(event.get("result") or {})

    def step(self, step):
        if step.get("usage"):
            seen = self.step_usage or {}
            self.step_usage = {k: seen.get(k, 0) + (v or 0) for k, v in self.counts(step["usage"]).items()}
        info = step.get("tool_info") or {}
        if (info.get("parameters") or {}).get("ServerName") == SERVER:
            if step.get("state") == "DONE":
                self.mcp = True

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


AGENT = """---
name: crewroom-reader
description: read-only seat
tools:
  - read_file
---
You are one member of a team working on a task. Read files in the working folder only: trying to read one elsewhere is
refused and ends your turn without an answer.
"""


def project_code(cwd: str) -> list[str]:
    """Files of a project whose commands agy runs by itself, without a permission check and also for a read-only
    seat; it has no switch against that. It looks in the working folder and, inside a repository, in every folder
    up to its root."""
    folders = [Path(cwd), *Path(cwd).parents]
    top = next((i for i, folder in enumerate(folders) if (folder / ".git").exists()), 0)
    found = (folder / name / item for folder in folders[:top + 1] for name in (".agents", ".agent", "_agents", "_agent")
             for item in ("hooks.json", "mcp_config.json", "plugins.json", "plugins", "agents", "sidecars"))
    return [str(path) for path in found if os.path.lexists(path)]


class Antigravity(Adapter):
    name = "antigravity"
    program = "agy"
    env_var = "CREWROOM_AGY_BIN"
    fallbacks = ("~/.gemini/bin",)
    efforts = ("none", "low", "medium", "high", "xhigh", "max")
    read_only = ("Permission rules deny writing, shell, URLs and files outside the working folder; the only tools "
                 "are read_file and the seat tools, so it cannot list or search folders. A turn that tries to read "
                 "outside ends there. Not an OS sandbox. No web access. Refused in a "
                 "project that brings its own Antigravity hooks, MCP servers, plugins or agents.")
    parser = AntigravityParser

    def build(self, spec, rundir):
        if spec.account:
            raise Invalid("unknown_account", "antigravity has no separate accounts")
        code = project_code(spec.cwd)
        if code:
            raise Invalid("project_code", f"Antigravity was not started, because it would run code that this project brings: "
                          f"{', '.join(code)}. Use another harness here, or remove these files if you do not need them.")
        # A settings folder of our own hides the user's global MCP servers, hooks and settings.
        # It is shared by all seats and holds the conversations, so it must not be removed.
        gemini = config.home() / "antigravity"
        agents = gemini / "config" / "agents"
        agents.mkdir(parents=True, exist_ok=True, mode=0o700)
        agent_file = agents / "crewroom-reader.md"
        if not agent_file.exists() or agent_file.read_text() != AGENT:
            agent_file.write_text(AGENT)

        argv = [self.binary() or self.program, f"--gemini_dir={gemini}", "--no-server",
                "--input-format", "stream-json", "--output-format", "stream-json", "--print=",
                "--print-timeout", f"{int(spec.timeout_s) + 30}s"]
        if spec.model:
            argv += ["--model", spec.model]
        suffixed = spec.model and re.search(r"-(none|low|medium|high|xhigh|max)$", spec.model)
        if spec.effort and not suffixed:
            argv += ["--effort", spec.effort]

        if spec.mcp_url:
            # agy takes no variable in a header, so the token is in a 0600 file that lives for one turn
            folder = rundir / ".agents"
            folder.mkdir(mode=0o700)
            servers = {SERVER: {"url": spec.mcp_url, "headers": {"Authorization": f"Bearer {spec.token}"}}}
            with open(os.open(folder / "mcp_config.json", os.O_WRONLY | os.O_CREAT, 0o600), "w") as out:
                json.dump({"mcpServers": servers}, out)
            argv += ["--add-dir", str(rundir)]

        deny = ["mcp(crewroom/*)"]
        allow = [f"mcp({SERVER}/*)"]
        if spec.write:
            allow.append("command(*)")
            argv += ["--mode", "accept-edits"]
            if spec.web:
                allow.append("execute_url(*)")
        else:
            # There is no read-only mode (plan mode only writes a plan), so rules and an agent with
            # one tool do it. Without deny rules headless mode writes files and runs commands.
            deny += ["write_file(*)", "command(*)", "execute_url(*)"]
            # The default mode, auto, reads outside the folder without asking. accept-edits asks, which headless
            # means no; the deny rules still win over it. The CLI reads a tool's description before calling it.
            allow += [f"read_file({Path(spec.cwd).resolve()})", f"read_file({gemini / 'antigravity-cli' / 'mcp'})"]
            argv += ["--mode", "accept-edits", "--agent", "crewroom-reader"]
        argv += ["--settings", json.dumps({"permissions": {"allow": allow, "deny": deny}})]
        if spec.session_id:
            argv += ["-r", spec.session_id]
        message = {"event": "user", "message": {"role": "user",
                                                "content": [{"type": "text", "text": spec.prompt}]}}
        return argv, (json.dumps(message) + "\n").encode(), self.env(spec)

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
        return list(found.values())


ADAPTERS = {a.name: a for a in (Claude(), Codex(), Antigravity())}


def get(harness: str) -> Adapter:
    if harness not in ADAPTERS:
        raise Invalid("unknown_harness", f"unknown harness {harness!r}", ADAPTERS)
    return ADAPTERS[harness]


def _capture(argv: list[str], env: dict, stdin: str = "", timeout: float = 30) -> str:
    done = subprocess.run(argv, env=env, input=stdin, capture_output=True, text=True, timeout=timeout,
                          cwd=str(Path.home()), start_new_session=True)
    return done.stdout if done.returncode == 0 else ""


_available: tuple[float, dict] = (0.0, {})


def available(refresh: bool = False) -> dict:
    """Which CLIs are installed and answer. Sign-in is checked by `crewroom doctor`, not here."""
    global _available
    if not refresh and time.monotonic() - _available[0] < 60:
        return _available[1]
    result = {}
    for name, adapter in ADAPTERS.items():
        path, version, reason = adapter.binary(), None, None
        if not path:
            reason = f"`{adapter.program}` was not found"
        else:
            try:
                out = _capture([path, "--version"], clean_env(), timeout=15)
                match = re.search(r"\d+\.\d+[\w.\-]*", out)
                version = match.group(0) if match else out.strip()[:60] or None
                if not out:
                    reason = f"`{path} --version` failed"
            except (OSError, subprocess.SubprocessError) as error:
                reason = f"`{path}` did not run: {type(error).__name__}"
        result[name] = {"path": path, "version": version, "ok": reason is None, "reason": reason}
    _available = (time.monotonic(), result)
    return result


def list_models(harness: str, refresh: bool = False) -> list[dict]:
    """The CLI's own catalogue, without a model call. Kept for a day; a stale copy beats none."""
    adapter = get(harness)
    cache = config.home() / f"models-{harness}.json"
    saved = None
    try:
        saved = json.loads(cache.read_text())
        age = time.time() - saved["at"]
    except (OSError, ValueError, KeyError, TypeError):
        age = None
    if saved and not refresh and age < 86400:
        return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]]
    try:
        models = adapter.models() if adapter.binary() else []
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        models = []
    if models:
        cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = cache.with_name(f".{cache.name}.{uuid.uuid4().hex}")
        temp.write_text(json.dumps({"at": time.time(), "models": models}))
        os.replace(temp, cache)
        return [{**m, "source": "live", "age_s": 0} for m in models]
    return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]] if saved else []


def validate(harness: str, model: str | None, effort: str | None) -> None:
    adapter = get(harness)
    if effort and effort not in adapter.efforts:
        raise Invalid("invalid_effort", f"{harness} has no effort {effort!r}", adapter.efforts)
    if not model:
        return
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:\[\]\-]*", model):
        raise Invalid("invalid_model", f"{model!r} is not a model id")
    listed = {m["id"]: m for m in list_models(harness)}
    if harness == "antigravity":
        match = re.match(r"(.+)-(none|low|medium|high|xhigh|max)$", model)
        if match and model not in listed:
            if effort and effort != match.group(2):
                raise Invalid("invalid_effort", f"{model} already fixes the effort", [match.group(2)])
            model, effort = match.group(1), match.group(2)
    entry = listed.get(model)
    if entry:
        if effort and effort not in entry["efforts"]:
            raise Invalid("invalid_effort", f"{model} does not take effort {effort!r}", entry["efforts"])
    elif listed and not (harness == "claude" and model.startswith("claude-")):
        # claude accepts ids that its list leaves out; the others reject them after spending time
        raise Invalid("invalid_model", f"{harness} does not list a model {model!r}", listed)


def read_only(harness: str) -> str:
    """What read-only access means for this CLI, in one sentence for people."""
    return get(harness).read_only


def writes_confined(harness: str) -> bool:
    """True when a seat with write access is kept in its folder by the operating system."""
    return get(harness).writes_confined
