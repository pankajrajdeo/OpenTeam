"""Claude Code."""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from ...system import acts, config
from ...system.acts import RUNS_LATER, STEERS, guarded
from .. import fence
from .. import tools as toolbox
from ..foreign import servers_in, settings_file
from . import releases
from .base import HELPER, SERVER, Adapter, Parser, Registration, _add, _ask, _capture, _delta, _secrets, _status, _window, account_entry, classify
from .past import ClaudeSessions


class ClaudeParser(Parser):
    OURS = f"mcp__{SERVER}__"
    ENDS = {"completed": "done", "failed": "failed", "killed": "stopped", "stopped": "stopped"}

    def __init__(self, spec):
        super().__init__(spec)
        self.asks = spec.write and spec.ask
        self.duplex = bool(self.asks or spec.tools)      # a tool server may have a question
        self.calls: dict[str, str] = {}   # the kind of each call to a tool
        self.refused: set[str] = set()
        self.block: dict = {}
        self.said = self.held = ""        # the text now being written; the last whole one, which may be the answer
        self.handed_in = False
        self.helpers: dict[str, dict] = {}   # per call that started a sub-agent: its title, model, last words and tokens

    def event(self, event):
        kind = event.get("type")
        if kind == "system" and str(event.get("subtype")).startswith("task_"):
            self.helper(event["subtype"], event)
        elif kind == "system" and event.get("subtype") == "init":
            self.session(event.get("session_id"))
            self.model = event.get("model")
            if self.spec.mcp_url:
                self.mcp = any(s.get("name") == SERVER and s.get("status") == "connected"
                               for s in event.get("mcp_servers") or [])
            for server in event.get("mcp_servers") or []:
                if server.get("name") in self.spec.tools and server.get("status") in ("failed", "needs-auth"):
                    self.missing(server["name"], "It asks for a sign-in." if server["status"] == "needs-auth" else "", server["status"] == "needs-auth")
                elif server.get("name") in self.spec.tools and server.get("status") == "connected":
                    toolbox.noted(server["name"], "works")
        elif kind == "stream_event" and not event.get("parent_tool_use_id"):
            self.stream(event.get("event") or {})
        if kind in ("assistant", "user") and not event.get("parent_tool_use_id"):
            self.mark = event.get("uuid") or self.mark
        if kind == "assistant":
            helper, model = self.helpers.get(event.get("parent_tool_use_id")), (event.get("message") or {}).get("model")
            if helper is not None and model and helper.get("model") != model:
                helper["model"] = model
                self.step(event["parent_tool_use_id"], model=model)
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict):
                    self.said_or_done(block, event.get("parent_tool_use_id"))
        elif kind == "user":
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    self.outcome(block, event)
        elif kind == "control_request":
            self.permission(str(event.get("request_id")), event.get("request") or {})
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info") or {}
            self.limited = info.get("status") == "rejected" and not info.get("isUsingOverage")
            self.on_limits(event)
        elif kind == "result" and (event.get("origin") or {}).get("kind") != "task-notification":    # that one answers a notice, not the prompt
            self.result(event)

    def helper(self, what, event):
        """News about a sub-agent, of any depth. What it does comes as ordinary events that name the call as their parent."""
        call, used = str(event.get("tool_use_id") or ""), event.get("usage") or {}
        if call not in self.helpers:
            return
        mine, tokens = self.helpers[call], used.get("total_tokens")
        if tokens:
            mine["tokens"] = tokens
        if what == "task_started":
            mine["task"] = event.get("task_id")
        elif what == "task_progress":
            self.step(call, tokens=tokens, now=str(event.get("description") or "")[:200])
        elif what == "task_notification":
            mine["told"], mine["words"] = True, ""     # its last words are the report
            self.step(call, state=self.ENDS.get(str(event.get("status")), "done"), tokens=tokens, report=str(event.get("summary") or ""), now="")

    def stream(self, event):
        """The parts of an answer while it is written: plain text, or the text that is handed in with submit_result."""
        kind, delta = event.get("type"), event.get("delta") or {}
        if kind == "content_block_start":
            self.block, self.said = {**(event.get("content_block") or {}), "json": ""}, ""
        elif delta.get("type") == "text_delta" and not self.handed_in:
            self.said += delta.get("text") or ""
            self.write(self.said)
        elif delta.get("type") == "input_json_delta" and self.block.get("name") == self.OURS + "submit_result":
            self.block["json"] += delta.get("partial_json") or ""
            self.write(acts.so_far(self.block["json"], "answer"))

    def said_or_done(self, block, parent):
        kind = block.get("type")
        if parent in self.helpers and kind in ("text", "tool_use"):   # what it said before was not its report
            self.say(self.helpers[parent].get("words", ""), parent=parent)
            self.helpers[parent]["words"] = block.get("text") or ""
        elif kind == "text" and parent:
            self.say(block.get("text") or "", parent=parent)
        elif kind == "text":
            self.say(self.held)
            self.held = "" if self.handed_in else block.get("text") or ""
        elif kind == "thinking":
            self.say(block.get("thinking") or "", "think", parent)
        if kind == "tool_use":
            name, given = str(block.get("name")), block.get("input") or {}
            if not parent:  # so what was said before was not the answer
                self.say(self.held)
                self.held = ""
            if name.startswith(self.OURS):
                self.mcp = True
                self.handed_in = self.handed_in or name.endswith("__submit_result")
                return
            if not parent:
                self.write("", now=True)
            kind, title, detail = acts.describe(self.spec.cwd, name, given)
            self.calls[str(block.get("id"))] = kind
            if kind == "agent":
                self.helpers[str(block.get("id"))] = {"title": title}
            self.step(block.get("id"), kind, title, "running", parent=parent, **detail)

    def outcome(self, block, event):
        ident = str(block.get("tool_use_id"))
        kind = self.calls.get(ident)
        if not kind:
            return
        content = block.get("content")
        parts = [p for p in content if isinstance(p, dict)] if isinstance(content, list) else [{"type": "text", "text": str(content or "")}]
        text = "\n".join(str(p.get("text") or "") for p in parts if p.get("type") == "text")
        detail, picture = {}, None
        for part in parts:
            data = (part.get("source") or {}).get("data") if part.get("type") == "image" else None
            if data:
                try:
                    picture = base64.b64decode(data)
                except ValueError:
                    pass
        meta = next((m for m in event.get("tool_result_meta") or [] if m.get("id") == ident), {})
        denied = ident in self.refused or (meta.get("permission_decision") or {}).get("decision") == "reject"
        failed = bool(block.get("is_error"))
        code = re.match(r"Exit code (\d+)\n?", text) if kind == "command" else None
        if code:
            detail["exit"], text = int(code[1]), text[code.end():]
        diff = acts.patched(event.get("tool_use_result")) if kind == "edit" else ""
        if diff:
            detail.update(diff=diff, **acts.counts(diff))
        elif kind == "agent":
            if not self.helpers[ident].get("told"):   # it never ran
                detail["report"] = text
        elif text and kind != "plan" and (kind != "edit" or failed):
            detail["output"] = text
        self.step(ident, state="denied" if denied else "failed" if failed else "done", picture=picture, **detail)

    def permission(self, ident, request):
        def answer(body):
            self.send({"type": "control_response", "response": {"subtype": "success", "request_id": ident, "response": body}})
        if request.get("subtype") == "elicitation":
            server = str(request.get("mcp_server_name"))
            self.asked_by(server, {"message": request.get("message"), "mode": request.get("mode"), "schema": request.get("requested_schema")},
                          lambda content: answer({"action": "decline"} if content is None else {"action": "accept", "content": content}), self.tell)
            return
        if request.get("subtype") != "can_use_tool":
            self.send({"type": "control_response", "response": {"subtype": "error", "request_id": ident, "error": "not supported"}})
            return
        if not self.asks:
            answer({"behavior": "deny", "message": "This is not allowed here."})
            return
        name, given, call = str(request.get("tool_name")), request.get("input") or {}, str(request.get("tool_use_id"))
        kind, title, detail = acts.describe(self.spec.cwd, name, given)
        path = given.get("file_path") or given.get("notebook_path")
        if kind == "agent":   # of another type than the one that only reads
            self.refused.add(call)
            answer({"behavior": "deny", "message": "Only sub-agents of the type `helper` may be started here."})
            return
        by = next((h["title"] for h in self.helpers.values() if h.get("task") and h["task"] == request.get("agent_id")), None)
        if by:
            detail["by"] = by
        if kind == "command":
            if acts.only_looks(self.spec.cwd, str(given.get("command") or "")):
                answer({"behavior": "allow", "updatedInput": given})
                return
            detail["why"], title = given.get("description") or "", detail["command"]
        elif path:
            detail["outside"] = guarded(self.spec.cwd, str(path))
            if self.spec.edits and kind == "edit" and not detail["outside"]:
                answer({"behavior": "allow", "updatedInput": given})
                return

        def reply(decision):
            if decision["allow"]:
                answer({"behavior": "allow", "updatedInput": {**given, **({"command": decision["edited"]} if decision.get("edited") else {})}})
            else:
                self.refused.add(call)
                self.deny(name)
                answer({"behavior": "deny", "message": decision["message"] or "The person said no to this."})
        self.ask(reply, kind, title, detail, key=call, wide=kind != "edit" or not detail.get("outside"), edit=kind == "command")

    def tell(self, words):
        """Something for the agent while it works. It reads it with the result of its call."""
        self.send({"type": "user", "session_id": "", "parent_tool_use_id": None, "message": {"role": "user", "content": f"From OpenTeam: {words}"}})

    def result(self, event):
        self.finished = True
        for denial in event.get("permission_denials") or []:
            self.deny(str(denial.get("tool_name")))
        text = event.get("result") or ""
        if event.get("is_error"):
            errors = "; ".join(map(str, event.get("errors") or []))
            self.error = (text or errors or str(event.get("subtype")))[:800]
            code = event.get("api_error_status")
            if "No conversation found" in self.error or (self.spec.copy_of and "No message found" in self.error):      # that is not in the memory it kept
                self.status = "session_lost"
            elif code in (401, 403):
                self.status = "auth"
            elif code == 429 and "not your usage limit" not in self.error:
                self.status = "quota"
            else:
                self.status = classify(self.error)
        else:
            self.text = text
            self.session(event.get("session_id"))
        used = event.get("usage") or {}
        cached = used.get("cache_read_input_tokens")
        total = event.get("total_cost_usd")
        last, models = (used.get("iterations") or [None])[-1], event.get("modelUsage") or {}
        self.usage = {
            "input": _add(used.get("input_tokens"), used.get("cache_creation_input_tokens", 0), cached or 0),
            "cached": cached,
            "output": used.get("output_tokens"),
            # usage covers this invocation only; total_cost_usd covers the whole session
            "cost_usd": _delta({"cost_usd": total}, self.spec)["cost_usd"],
            "cumulative": {"cost_usd": total},
            **self.helped(h.get("tokens") for h in self.helpers.values()),
            **self.room(_add(*(last.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))) if last else None,
                        (models.get(self.model) or (next(iter(models.values())) if len(models) == 1 else {})).get("contextWindow")),
        }

    def finish(self, code, stderr):
        if "No conversation found" in stderr and (self.spec.session_id or self.spec.copy_of):
            self.status, self.error = "session_lost", stderr.strip()[-400:]
        return super().finish(code, stderr)


@lru_cache(8)
def _version(path: str, changed: float) -> tuple[int, ...]:
    """Of the program at this place; `changed` makes an update count."""
    try:
        said = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
    return tuple(map(int, found.groups())) if found else ()


class Claude(Adapter):
    past = ClaudeSessions()
    name = program = "claude"
    label = "Claude Code"
    icon = ":large_orange_circle:"
    maker, plan = "Anthropic", "Claude"
    installer = ("https://claude.ai/install.sh", "/bin/bash", "https://code.claude.com/docs/en/setup")
    team, hosts = "Q6L2SF6YDW", ("downloads.claude.ai",)
    release, put = staticmethod(releases.claude), staticmethod(releases.put_claude)
    tested = "2.1.311"
    forks = "step"
    efforts = ("low", "medium", "high", "xhigh", "max")
    read_only_by = "tools removed"
    read_only = ("The Read, Glob and Grep tools, confined to the working folder, enforced by removing the others. On macOS, in a project, also "
                 "commands in Claude Code's own sandbox: they change nothing, have no network and do not reach your logins and other folders.")
    reads = "can read and search files, and on macOS run commands that change nothing"
    STARTS = (".github", ".husky", ".idea", ".vscode", ".envrc", ".pre-commit-config.yaml")       # beside those that Claude Code keeps itself
    BOX_FROM = (2, 1, 311)       # what the sandbox holds was tried with this version, on macOS only
    web = "always"
    account_var, account_option = "CLAUDE_CONFIG_DIR", "claude-profile"
    private_env = r"CLAUDE(?!_CONFIG_DIR$)"
    login, login_check = "claude auth login", ("auth", "status")
    parser = ClaudeParser
    asks = subs = tools = True

    @property
    def modes(self):
        return ("edits", "auto") if self.boxed else ("edits",)      # "auto" only where its sandbox holds the commands
    subs_note = ""
    sub_type = "helper"
    confines_reads = True

    kinds = ("bedrock", "api", "vertex")
    sign_in = ("auth", "login")
    sign_in_ways = (("claudeai", "With your claude.ai account", ("--claudeai",)), ("sso", "Company single sign-on", ("--claudeai", "--sso")),
                    ("console", "Anthropic Console", ("--console",)))
    sign_in_paste = True
    organizations = True
    holds_login = (".claude.json", ".credentials.json")
    found_folders = ".claude-*"
    no_limits = "Claude Code gives no limits for this login."
    # What decides who is asked and who pays. A login gets these only from its own settings.
    PROVIDER = r"(ANTHROPIC_|AWS_|CLOUD_ML_REGION$|VERTEX_|GOOGLE_APPLICATION_CREDENTIALS$|GOOGLE_CLOUD_|GCLOUD_|CLOUDSDK_)"
    WINDOWS = {"five_hour": "5 hours", "seven_day": "Week", "seven_day_opus": "Week, Opus", "seven_day_sonnet": "Week, Sonnet"}

    def login_env(self, entry):
        env = super().login_env(entry)
        kind, stored = entry.get("kind"), _secrets(entry)
        given = config.load()["env"]
        # A cloud login without a profile or a saved key of its own takes what the computer has.
        keep = {"bedrock": "" if entry.get("profile") or stored else "AWS_",
                "vertex": "(GOOGLE_|GCLOUD_|CLOUDSDK_)"}.get(kind)
        for key in list(env):
            if re.match(self.PROVIDER, key) and key not in given and not (keep and re.match(keep, key)) \
                    and not (kind == "bedrock" and key in ("AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CA_BUNDLE")):
                del env[key]
        pinned = entry.get("models") or {}
        if kind in ("bedrock", "vertex"):
            for family in ("opus", "sonnet", "haiku"):
                if pinned.get(family):
                    env[f"ANTHROPIC_DEFAULT_{family.upper()}_MODEL"] = str(pinned[family])
        if kind == "bedrock":
            env["CLAUDE_CODE_USE_BEDROCK"] = "1"
            for key, name in (("region", "AWS_REGION"), ("profile", "AWS_PROFILE"), ("base_url", "ANTHROPIC_BEDROCK_BASE_URL")):
                if entry.get(key):
                    env[name] = str(entry[key])
            if entry.get("mantle"):
                env["CLAUDE_CODE_USE_MANTLE"] = "1"
        elif kind == "vertex":
            env["CLAUDE_CODE_USE_VERTEX"] = "1"
            for key, name in (("region", "CLOUD_ML_REGION"), ("project", "ANTHROPIC_VERTEX_PROJECT_ID")):
                if entry.get(key):
                    env[name] = str(entry[key])
        env.update(stored)
        return env

    @property
    def boxed(self) -> bool:
        path = self.binary()
        try:
            return sys.platform == "darwin" and bool(path) and _version(path, os.stat(path).st_mtime) >= self.BOX_FROM
        except OSError:
            return False

    def box(self, spec) -> dict:
        """The sandbox around the commands of a seat. In it they need no yes: they have no network and reach no login. A seat that only reads can
        change nothing with them and not leave. One that edits can change the folder, except for what steers agents or runs later, and asks for the rest."""
        folder = os.path.realpath(spec.cwd)
        closed, open_ = fence.places(folder, folder, *spec.reads)
        kept = [os.path.join(folder, name) for name in (*RUNS_LATER, *STEERS, *(n[:-3].upper() + ".md" for n in STEERS), *self.STARTS)]
        return {"enabled": True, "autoAllowBashIfSandboxed": True, "failIfUnavailable": True, "allowUnsandboxedCommands": spec.write,
                "network": {"strictAllowlist": True}, "filesystem": {"denyRead": closed, "allowRead": open_, "denyWrite": kept if spec.write else [folder]}}

    @staticmethod
    def settings(entry, asks=False, box=None, hook="") -> list[str]:
        """The sign-in commands of a cloud login. Turns read no settings file, so they go on the command line; no secret is in them.

        With `asks` every command needs a yes, except inside the sandbox (`box`). By itself the CLI runs what it takes for reading, `xargs head` too, and that reads any file."""
        wanted = {"bedrock": (("refresh", "awsAuthRefresh"), ("export", "awsCredentialExport")),
                  "vertex": (("refresh", "gcpAuthRefresh"),)}.get(entry.get("kind"), ())
        found = {name: entry[key] for key, name in wanted if entry.get(key)} | ({"sandbox": box} if box else {"permissions": {"ask": ["Bash"]}} if asks else {})
        if hook:     # no mode lets the worst commands run: this one runs before each, and a CLI that decides for itself cannot overrule it. "outside": also no file of its own outside the folder
            found["hooks"] = {"PreToolUse": [{"matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit" if hook == "outside" else "Bash", "hooks": [{
                "type": "command", "timeout": 10, "command": shlex.join([sys.executable, "-I", "-S", acts.__file__, *([hook] if hook == "outside" else [])])}]}]}
        return ["--settings", json.dumps(found)] if found else []

    def limits(self, entry):
        argv = [self.binary() or self.program, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
        asks = [{"type": "control_request", "request_id": i, "request": {"subtype": s}}
                for i, s in (("init", "initialize"), ("usage", "get_usage"))]
        replies = _ask(argv, self.login_env(entry), asks,
                       lambda e: (e.get("response") or {}).get("request_id") if e.get("type") == "control_response" else None,
                       ("usage",))
        data = ((replies.get("usage") or {}).get("response") or {}).get("response") or {}
        found = data.get("rate_limits") or {}
        windows = [_window(name, (found.get(key) or {}).get("utilization"), (found.get(key) or {}).get("resets_at"))
                   for key, name in self.WINDOWS.items() if found.get(key)]
        windows += [_window(f"Week, {m.get('display_name')}", m.get("utilization"), m.get("resets_at"))
                    for m in found.get("model_scoped") or []]
        if not replies.get("usage"):
            return None
        return {"plan": data.get("subscription_type"), "windows": [w for w in windows if w]}

    def limits_in(self, event):
        if event.get("type") != "rate_limit_event":
            return None
        info = event.get("rate_limit_info") or {}
        windows = [_window(self.WINDOWS[key], round(float(w.get("utilization") or 0) * 100), w.get("resetsAt"))
                   for key, w in (info.get("unifiedWindows") or {}).items() if key in self.WINDOWS]
        hit = None
        if info.get("status") == "rejected":
            hit = {"window": self.WINDOWS.get(info.get("rateLimitType")), "until": info.get("resetsAt")}
        return {"windows": windows, "hit": hit}

    def identity(self, entry):
        code, out = _status([self.binary() or self.program, "auth", "status", "--json"], self.login_env(entry))
        try:
            data = json.loads(out[out.index("{"):out.rindex("}") + 1])
        except ValueError:
            return {"signed_in": False if code else None}
        how = {"claude.ai": "Claude subscription", "console": "Anthropic Console", "api_key": "API key"}.get(data.get("authMethod"))
        return {"signed_in": bool(data.get("loggedIn")), "how": how or data.get("authMethod"), "email": data.get("email"),
                "org": data.get("orgName"), "plan": data.get("subscriptionType")}

    def check(self, entry) -> dict:
        """One tiny turn with the cheapest pinned model, to see that a login that is paid by use works."""
        pinned = entry.get("models") or {}
        model = pinned.get("haiku") or pinned.get("sonnet") or pinned.get("opus") or "haiku"
        argv = [self.binary() or self.program, "-p", "--output-format", "stream-json", "--verbose", "--model", str(model), "--tools", "",
                "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", *self.settings(entry)]
        try:
            done = subprocess.run(argv, env=self.login_env(entry), input="Reply with OK.", capture_output=True, text=True,
                                  timeout=90, cwd=str(Path.home()), start_new_session=True)
            found = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
            result = next((e for e in reversed(found) if e.get("type") == "result"), None)
        except subprocess.TimeoutExpired:
            return {"ok": False, "problem": "slow", "words": "No answer within 90 seconds. Check the region and your network."}
        except (OSError, ValueError):
            result, done = None, None
        if result and not result.get("is_error"):
            return {"ok": True, "model": str(model), "cost_usd": result.get("total_cost_usd")}
        said = str((result or {}).get("result") or (result or {}).get("errors") or (done.stderr if done else "") or "no answer")[:600]
        problem, words = self.explain(said)
        return {"ok": False, "problem": problem, "words": words, "said": said}

    @staticmethod
    def explain(message: str) -> tuple[str, str]:
        """An error of a company cloud in plain words."""
        for problem, pattern, words in (
                ("expired", r"expired|security token .{0,40}invalid|sso session|could not (load|resolve) .{0,20}credential|unrecognizedclient|reauthentication|invalid_grant",
                 "The sign-in has expired or no credentials were found. Sign in again."),
                ("model", r"on-demand throughput|model identifier is invalid|model.{0,60}(not found|not available|does not exist)|resourcenotfound|\b404\b",
                 "This model id does not work here. Use an inference profile id or ARN of this region."),
                ("access", r"accessdenied|not authorized|don.t have access|do not have access|\b403\b|forbidden|requires data sharing",
                 "Your account may not use this model. Ask your administrator for model access."),
                ("region", r"enotfound|getaddrinfo|eai_again|region|endpoint|connection error",
                 "The service could not be reached. Check the region."),
                ("throttled", r"throttl|too many requests|\b429\b|rate.?limit", "The cloud is slowing requests down. This passes: try again in a minute.")):
            if re.search(pattern, message, re.I):
                return problem, words
        return "other", "The check did not work."

    def signed_in(self, code, output):
        return code == 0 and '"loggedIn": false' not in output

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("-e", pair)]  # after the name: -e takes several values
        return Registration(["mcp", "add", "--scope", "user", name, *flags, "--", *bridge],
                            ["mcp", "remove", "--scope", "user", name], ["mcp", "get", name])

    def remembered(self, folder):
        # one file for each thing, with a head of `name` and `description`; MEMORY.md only lists them
        place = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", folder) / "memory"
        found = []
        for file in sorted(place.glob("*.md"))[:200]:
            with contextlib.suppress(OSError):
                text = file.read_text(errors="replace")
                head = re.match(r"---\s*\n(.*?)\n---\s*\n?", text, re.S)
                body = [line.strip().removeprefix("- ") for line in text[head.end() if head else 0:].splitlines() if line.strip() and not line.startswith("#")]
                if file.name == "MEMORY.md":
                    body = [line for line in body if not re.search(r"\]\([^)]*\.md\)", line)]
                    found += [{"text": line[:400], "from": file.name} for line in body]
                elif body:
                    found.append({"text": " ".join(" ".join(body).split())[:400], "from": file.name})
        return found

    def takes_unlisted(self, model):
        return model.startswith(("claude-", "arn:")) or "anthropic." in model   # also the ids of Bedrock and Vertex

    def env(self, spec):
        env = super().env(spec)
        # makes an unknown session id produce a result line, not only stderr
        env["CLAUDE_CODE_STARTUP_FAILURE_RESULTS"] = "1"
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"      # it is the person's own, and is written unseen
        env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] = "1"  # a command or sub-agent that runs on would end with the turn, and its news with it
        env["CLAUDE_CODE_NO_MODEL_FALLBACK"] = "1"        # another model than the chosen one is never taken unasked
        if spec.write and spec.ask:
            env["CLAUDE_BASH_MAINTAIN_PROJECT_WORKING_DIR"] = "1"   # each command starts in the folder: acts.only_looks counts on it
        if spec.sub:
            env.update(CLAUDE_CODE_MAX_SUBAGENTS_PER_SESSION="40", CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=str(spec.sub["depth"]), CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=str(spec.sub["at_once"]))
            if spec.sub["model"] != "any":   # goes before what a call or a type names
                env.update(CLAUDE_CODE_SUBAGENT_MODEL=self.helper_model(spec), CLAUDE_CODE_SUBAGENT_MODEL_FORCE="1")
        return env

    @staticmethod
    def helper_model(spec):
        chosen = spec.sub["model"]
        return (spec.model or "inherit") if chosen == "same" else "inherit" if chosen == "any" else chosen

    @staticmethod
    def tool_names(server, tools):
        return [f"mcp__{server}__" + re.sub(r"[^A-Za-z0-9_-]", "_", tool) for tool in tools]

    # Their tools come from their type. The CLI's own types may do whatever the member may, so only ours is left.
    OTHER_TYPES = ("general-purpose", "claude", "Explore", "Plan", "claude-code-guide", "statusline-setup", "web-fetch", "fork")

    def build(self, spec, rundir):
        # Its documentation says that `--bare`, which does not use the subscription's sign-in, will become the default for `-p`.
        # There is no option against it (2.1.311). When one appears it goes here; until then accounts.py says what happened.
        servers = {}
        if spec.mcp_url:
            servers[SERVER] = {"type": "http", "url": spec.mcp_url,
                               # expanded by the CLI from its environment, so no token in argv
                               "headers": {"Authorization": "Bearer ${OPENTEAM_TOKEN}"}}
        argv = [self.binary() or self.program, "-p", "--output-format", "stream-json", "--verbose",
                "--include-partial-messages", "--thinking-display", "summarized"]
        asks = spec.write and spec.ask
        if spec.model:
            argv += ["--model", spec.model]
        if spec.effort:
            argv += ["--effort", spec.effort]
        given, allowed = json.dumps({"mcpServers": servers}), ""
        if spec.tools:    # with keys, so not in argv, which every program can read
            servers.update({name: toolbox.as_json(entry) for name, entry in spec.tools.items()})
            given = str(rundir / "mcp.json")
            config.write_private(rundir / "mcp.json", json.dumps({"mcpServers": servers}))
            allowed = "".join(f",{rule}" for name, entry in spec.tools.items() for rule in
                              (self.tool_names(name, entry["allow"]) if entry["ask"] or entry["only"] else [f"mcp__{name}"]))
        argv += ["--strict-mcp-config", "--mcp-config", given,
                 "--setting-sources", "", "--disable-slash-commands"]
        entry = account_entry(self.name, spec.account)
        box = self.box(spec) if (spec.edits if spec.write else spec.commands) and self.boxed and not spec.mode else None
        if spec.mode == "auto":       # its commands run in the sandbox and cannot leave it, whatever the classifier thinks; the hook closes its file tools to the folder
            box = {**self.box(spec), "allowUnsandboxedCommands": False}
        argv += self.settings(entry, asks and spec.mode != "auto", box, hook=("outside" if spec.mode == "auto" else "any") if spec.write and (not asks or spec.mode == "auto") else "")
        # Bedrock has no web search; a page that is named can still be opened.
        web = (",WebFetch" if entry.get("kind") == "bedrock" else ",WebFetch,WebSearch") if spec.web else ""
        agent, shut = "", ["mcp__openteam", *(rule for name, entry in spec.tools.items() for rule in self.tool_names(name, entry["off"]))]
        if spec.sub:
            agent, allowed = ",Agent", allowed + ",Agent(helper)"
            tools = ("Read,Glob,Grep" + web + (",Agent" if spec.sub["depth"] > 1 else "")).split(",")
            kind = {"description": "Looks into one self-contained question and reports what it found. It can read and search, and changes nothing.",
                    "prompt": HELPER, "tools": tools, "model": self.helper_model(spec), **({"effort": spec.sub["effort"]} if spec.sub.get("effort") else {})}
            argv += ["--forward-subagent-text", "--agents", json.dumps({"helper": kind})]
            shut += [f"Agent({name})" for name in self.OTHER_TYPES]
        if spec.write:
            # Asked for: a change, a command (see permission() for those that only look), and anything outside the folder.
            if not asks or spec.mode == "auto":     # a CLI that judges by itself: a few starts of a command are refused whatever it thinks
                shut += [f"Bash({rule})" for rule in acts.REFUSED]
            argv += [*(["--permission-prompt-tool", "stdio", "--permission-mode", "auto" if spec.mode == "auto" else "default"] if asks else ["--permission-mode", "bypassPermissions"]),
                     "--tools", "Bash,Read,Edit,Write,Glob,Grep,NotebookEdit" + web + agent,
                     "--allowedTools", f"mcp__{SERVER}" + allowed]
        else:
            # Never plan mode (it blocks MCP calls). "Read" is not in allowedTools on purpose:
            # that would let the seat read any path.
            argv += ["--permission-mode", "dontAsk", "--tools", "Read,Glob,Grep" + (",Bash" if box else "") + web + agent,
                     "--allowedTools", f"mcp__{SERVER}" + web + allowed]
        for folder in spec.reads:
            argv += ["--add-dir", folder]
        argv += ["--disallowedTools", ",".join(shut)]
        if spec.session_id:
            argv += ["--resume", spec.session_id]
        elif spec.copy_of:         # --resume-session-at is not in its help
            argv += ["--resume", spec.copy_of["session"], "--resume-session-at", spec.copy_of["mark"], "--fork-session"]
        if not (asks or spec.tools):
            return argv, spec.prompt.encode(), self.env(spec)
        argv += ["--input-format", "stream-json"]
        begin = {"type": "control_request", "request_id": "begin", "request": {"subtype": "initialize", "hooks": None}}
        message = {"type": "user", "session_id": "", "parent_tool_use_id": None, "message": {"role": "user", "content": spec.prompt}}
        return argv, f"{json.dumps(begin)}\n{json.dumps(message)}\n".encode(), self.env(spec)

    def continues(self, session):
        return ["--resume", session]

    def servers(self, folder=None):
        own = os.environ.get(self.account_var)
        settings = settings_file((Path(own) if own else Path.home()) / ".claude.json")
        projects = settings.get("projects") if folder and isinstance(settings.get("projects"), dict) else {}
        mine = {}
        for path in dict.fromkeys([folder, str(Path(folder).resolve())]) if folder else ():
            mine.update((projects.get(path) or {}).get("mcpServers") or {})
        return [*servers_in({**(settings.get("mcpServers") or {}), **mine}, "you"),
                *(servers_in(settings_file(Path(folder) / ".mcp.json").get("mcpServers"), "project") if folder else [])]

    def models(self):
        argv = [self.binary() or self.program, "-p", "--input-format", "stream-json", "--output-format",
                "stream-json", "--verbose", "--strict-mcp-config", "--setting-sources", "",
                "--no-session-persistence"]
        ask = {"type": "control_request", "request_id": "m1", "request": {"subtype": "initialize"}}
        out = _capture(argv, self.login_env({}), json.dumps(ask) + "\n")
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
