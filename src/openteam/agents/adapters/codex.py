"""Codex CLI."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from ... import __version__
from ...system import acts, config
from ...system.acts import guarded
from .. import tools as toolbox
from ..foreign import servers_in, settings_file
from . import releases
from .base import SERVER, Adapter, NoCopy, Parser, Registration, _ask, _capture, _delta, _status, _window, classify, clean_env
from .past import CodexSessions


class CodexParser(Parser):
    def event(self, event):
        kind = event.get("type")
        if kind == "thread.started":
            self.session(event.get("thread_id"))
        elif kind == "turn.started":
            if self.spec.mcp_url:
                self.mcp = True  # the server is marked required, so the turn starts only with it
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item") or {}
            self.show(item, kind == "item.completed")
            if kind == "item.completed":
                self.item(item)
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

    # what the words of a finished item mean
    ENDS = {"failed": "failed", "declined": "denied"}

    def show(self, item, ended):
        """An item as a step. `exec` writes the names with underscores, the app server without."""
        kind = re.sub(r"[A-Z]", lambda m: "_" + m[0].lower(), str(item.get("type")))
        key, status = item.get("id"), str(item.get("status"))
        state = self.ENDS.get(status, "done") if ended else "running"
        if kind == "command_execution":
            command = acts.unwrap(str(item.get("command") or ""))
            output = item.get("aggregated_output") or item.get("aggregatedOutput")
            code = item.get("exit_code", item.get("exitCode"))
            self.step(key, "command", command, "failed" if ended and code and state == "done" else state, command=command,
                      **({"output": output} if output else {}), **({"exit": code} if code else {}))
        elif kind == "file_change":
            changes = [c for c in item.get("changes") or [] if isinstance(c, dict)]
            names = [acts.short(self.spec.cwd, c.get("path")) for c in changes]
            diff = self.diff(changes)
            self.step(key, "edit", ", ".join(names) or "Files", state, path=names[0] if len(names) == 1 else "",
                      **({"diff": diff, **acts.counts(diff)} if diff else {}))
        elif kind == "mcp_tool_call" and item.get("server") != SERVER:
            given = item.get("arguments")
            problem = (item.get("error") or {}).get("message")
            self.step(key, "tool", f"{item.get('server')}: {item.get('tool')}", state, **({"input": json.dumps(given, ensure_ascii=False, indent=1)}
                      if given else {}), **({"output": str(problem)} if problem else {}))
        elif kind == "web_search":
            query = str(item.get("query") or (item.get("action") or {}).get("url") or "Web")
            self.step(key, "web", query, state, query=query)
        elif kind == "todo_list":
            self.plan([{"text": str(i.get("text")), "state": "done" if i.get("completed") else "open"} for i in item.get("items") or []])
        elif kind == "image_view" or (kind == "tool_call" and item.get("tool") == "view_image"):
            path = item.get("path")
            self.step(key, "image", acts.short(self.spec.cwd, path) if path else "Looks at a picture", state, picture=path)
        elif kind == "reasoning" and ended:
            self.say("\n\n".join(item.get("summary") or []) if isinstance(item.get("summary"), list) else str(item.get("text") or ""), "think")
        elif kind == "agent_message" and ended and item.get("phase") == "commentary":
            self.say(str(item.get("text") or ""))

    def plan(self, items):
        if items:
            self.step("plan", "plan", "Plan", "running" if any(i["state"] != "done" for i in items) else "done", items=items)

    def diff(self, changes):
        """The changes of all files; the app server tells them, `exec` does not."""
        parts = []
        for change in changes:
            text, what = str(change.get("diff") or ""), change.get("kind")
            what = what.get("type") if isinstance(what, dict) else what
            if text:
                body = text if what == "update" or text.startswith("@@") else "\n".join(("-" if what == "delete" else "+") + r for r in text.splitlines())
                parts.append((f"=== {acts.short(self.spec.cwd, change.get('path'))}\n" if len(changes) > 1 else "") + body)
        return "\n".join(parts)

    # Newer models tell or ask the person something without waiting. It comes as a "final answer", which it is not.
    ASIDE = ("request_user_input_async", "send_message_to_user_async", "send_user_message_async")
    before = ""     # the answer before the last "final answer"

    def aside(self, text, questions):
        for title, options in questions:
            self.put(title, options, lambda said: None, later=True)
        if not questions:
            self.say(text)

    def item(self, item):
        kind = item.get("type")
        if kind == "agent_message" and item.get("delivery") == "async":
            self.aside(str(item.get("text") or ""), [(str(q.get("title")), q.get("options") or []) for q in item.get("questions") or []])
        elif kind == "agent_message":
            if item.get("phase") in (None, "final_answer"):
                self.before, self.text = self.text, item.get("text") or ""
        elif kind == "tool_call" and item.get("tool") in self.ASIDE:       # only `exec` tells it so, after the words themselves
            text, self.text = self.text, self.before
            title, *options = [text] if "\n\n" in text else text.split("\n- ")      # several questions stay one text
            self.aside(text, [(title, options)] if item["tool"] == self.ASIDE[0] else [])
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
        if re.search(r"no rollout found|is archived\. Run", stderr) and self.spec.session_id:
            self.status, self.error = "session_lost", stderr.strip()[-400:]
        elif "MCP servers failed to initialize" in stderr:
            self.mcp, self.status, self.error = False, "failed", stderr.strip()[-400:]
        if "writing is blocked by read-only sandbox" in stderr:
            self.deny("apply_patch")
        if code != 0 and not self.status:
            self.finished = False
        return super().finish(code, stderr)


class CodexAsks(CodexParser):
    """A turn over `codex app-server`, which can wait for the person and shows what sub-agents do. `exec` can neither.

    The server reads the person's own settings and would start their MCP servers, whose tools nobody is asked about. So
    each of them is switched off for this thread, and a turn in which another one starts is ended."""

    duplex = True
    # Without this it tries a command in the sandbox, is refused, and gives up without asking.
    HOW = ("## How to ask here\nYour sandbox is read-only, and the person is there to approve what must leave it. For every command that changes "
           "something or needs the network, call the shell with `sandbox_permissions` set to `require_escalated` and a short `justification`; "
           "do not try it in the sandbox first. Commands that only read need no approval. Change files with `apply_patch`; it asks by itself. "
           "If a command is refused by the sandbox, ask for it in this way once.")

    def __init__(self, spec):
        super().__init__(spec)
        self.turn = None
        self.asked: dict = {}      # item id: what it is about to change
        self.live: dict[str, str] = {}
        self.reminded = False
        # "Auto": no reviewer of Codex may let anything out of the sandbox, which also holds outside writes against a reviewer that is wrong. So it works
        # in its workspace-write sandbox as a seat that is not asked, and nothing escalates.
        self.asks = spec.write and spec.ask and spec.mode != "auto"
        self.box = "workspace-write" if spec.write and not self.asks else "read-only"
        self.opened = False                  # was the thread taken out of the archive?
        self.helpers: dict[str, dict] = {}   # per thread of a sub-agent: its step, depth, turn and tokens
        self.under = None                    # the step of the sub-agent whose news is being handled
        self.settled: set[str] = set()       # tool servers that have started, or could not
        self.begun = False
        self.tells = 0

    def call(self, ident, method, **params):
        self.send({"id": ident, "method": method, "params": {k: v for k, v in params.items() if v is not None}})

    def fail(self, message, status=None):
        self.error, self.status, self.finished = message[:800], status or classify(message), True

    def event(self, event):
        method, ident, params = event.get("method"), event.get("id"), event.get("params") or {}
        if method and ident is not None:
            self.request(ident, method, params)
        elif method:
            self.notice(method, params)
        elif event.get("error"):
            message = str(event["error"].get("message") or "the request failed")
            if ident == "thread" and "is archived" in message and not self.opened:
                self.opened = True
                self.call("unarchive", "thread/unarchive", threadId=self.spec.session_id)
                return
            lost = ident in ("thread", "unarchive") and self.spec.session_id and re.search(r"no rollout|not found|unknown thread|is archived", message, re.I)
            self.fail(message, "session_lost" if lost else None) if ident in ("begin", "config", "unarchive", "thread", "turn") else None
        elif ident == "begin":
            self.send({"method": "initialized"})
            self.call("config", "config/read", cwd=self.spec.cwd, includeLayers=False)
        elif ident == "config":
            self.found = (event.get("result") or {}).get("config") or {}
            self.open(self.found)
        elif ident == "unarchive":
            self.open(self.found)
        elif ident == "thread":
            result = event.get("result") or {}
            self.session((result.get("thread") or {}).get("id"))
            self.model = result.get("model")
            self.guard(result.get("sandbox") or {})
            self.start()
        elif ident == "turn":
            self.turn = self.mark = ((event.get("result") or {}).get("turn") or {}).get("id")

    def guard(self, given):
        """Codex says in which sandbox it really works. A looser one than the asked for ends the turn before it begins."""
        fits = ("readOnly", "workspaceWrite") if self.box == "workspace-write" else ("readOnly",)
        if not self.abort and (given.get("type") not in fits or given.get("networkAccess") or given.get("writableRoots")):
            self.fail(f"Codex did not take the sandbox that OpenTeam asked for ({self.box}), so the turn was not begun. A setting of Codex on this computer may "
                      f"forbid it. It says: {json.dumps(given)}", "failed")
            self.abort = True

    def start(self):
        """Begin the turn once every tool server has started or failed: what is missing then, the model never sees. Codex waits by itself
        only for ours, which is `required`, and gives up on each after `startup_timeout_sec`."""
        if self.session_id and not self.begun and not self.abort and self.settled >= set(self.spec.tools):
            self.begun = True
            self.call("turn", "turn/start", threadId=self.session_id, input=[{"type": "text", "text": self.spec.prompt + (f"\n\n{self.HOW}" if self.asks else "")}],
                      model=self.spec.model, effort=self.spec.effort, summary="concise")

    def open(self, found):
        settings = {f"mcp_servers.{name}": {
            **({"url": e["url"], "http_headers": e["headers"]} if "url" in e else {"command": toolbox.start(e)[0], "args": toolbox.start(e)[1:], "env": e["env"]}),
            "enabled": True, "required": False, "startup_timeout_sec": 20, "default_tools_approval_mode": "prompt" if e["ask"] else "approve", "disabled_tools": e["off"],
            **({"enabled_tools": e["allow"]} if e["only"] else {}), **({"tools": {tool: {"approval_mode": "approve"} for tool in e["allow"]}} if e["ask"] else {})}
            for name, e in self.spec.tools.items()}
        settings |= {f"mcp_servers.{name if re.fullmatch('[A-Za-z0-9_-]+', name) else json.dumps(name)}.enabled": False
                    for name in found.get("mcp_servers") or {} if name != SERVER and name not in self.spec.tools}
        if self.spec.mcp_url:
            settings[f"mcp_servers.{SERVER}"] = {"url": self.spec.mcp_url, "bearer_token_env_var": "OPENTEAM_TOKEN",
                                                 "default_tools_approval_mode": "approve", "required": True}
        settings |= {"sandbox_workspace_write.network_access": False, "sandbox_workspace_write.writable_roots": []}   # what the person opened for own work
        if self.spec.sub:
            own = self.spec.sub["model"] not in ("any", "same")
            settings.update({"features.multi_agent": True, "agents.max_concurrent_threads_per_session": self.spec.sub["at_once"],
                             "features.multi_agent_v2.expose_spawn_agent_model_overrides": self.spec.sub["model"] == "any",
                             **({"agents.default_subagent_model": self.spec.sub["model"]} if own else {}),
                             **({"agents.default_subagent_reasoning_effort": self.spec.sub["effort"]} if self.spec.sub.get("effort") else {})})
        else:            # newer models bring sub-agents of their own, whatever the features say
            settings["agents.enabled"] = False
        self.call("thread", "thread/resume" if self.spec.session_id else "thread/start", threadId=self.spec.session_id, cwd=self.spec.cwd,
                  model=self.spec.model, approvalPolicy=self.policy(), approvalsReviewer="user",
                  sandbox=self.box, config=settings)

    def policy(self):
        """Without "Ask me first" nothing is approved; only a question of a tool server gets through, which "never" would refuse."""
        if self.asks or not self.spec.tools:
            return "on-request" if self.asks else "never"
        return {"granular": {"sandbox_approval": False, "rules": False, "skill_approval": False, "request_permissions": False, "mcp_elicitations": True}}

    def step(self, key, *args, parent=None, **more):
        super().step(key, *args, parent=parent or self.under, **more)

    def helper(self, thread, method, params):
        """News from the thread of a sub-agent. Nothing of it is the member's own answer, plan or count."""
        mine, item, turn = self.helpers[thread], params.get("item") or {}, params.get("turn") or {}
        self.under = mine["key"]
        if method == "turn/started":
            mine["turn"] = turn.get("id")
            if mine["depth"] > self.spec.sub["depth"]:   # Codex has no limit of its own that holds
                self.call(f"stop-{mine['turn']}", "turn/interrupt", threadId=thread, turnId=mine["turn"])
        elif method in ("item/started", "item/completed"):
            ended, kind = method == "item/completed", item.get("type")
            if kind == "subAgentActivity":
                self.started(item)
            elif kind == "agentMessage" and item.get("phase") != "commentary":
                mine["report"] = item.get("text") or "" if ended else ""
            elif kind == "userMessage" and ended and not mine.get("task"):
                mine["task"] = "\n".join(str(p.get("text") or "") for p in item.get("content") or [] if isinstance(p, dict))
                super().step(mine["key"], task=mine["task"])
            else:
                self.show(item, ended)
        elif method == "thread/tokenUsage/updated":
            mine["tokens"] = ((params.get("tokenUsage") or {}).get("total") or {}).get("totalTokens")
            super().step(mine["key"], tokens=mine["tokens"])
        elif method == "turn/completed":
            deep = mine["depth"] > self.spec.sub["depth"]
            state = "denied" if deep else {"completed": "done", "interrupted": "stopped"}.get(turn.get("status"), "failed")
            problem = "It was stopped: sub-agents may not go this deep here." if deep else str((turn.get("error") or {}).get("message") or "")
            super().step(mine["key"], state=state, report=mine.get("report") or problem)
        self.under = None

    def started(self, item):
        """A sub-agent was started, by the member or by a sub-agent."""
        thread, above = str(item.get("agentThreadId")), next((h for h in self.helpers.values() if h["key"] == self.under), None)
        if item.get("kind") == "started" and thread not in self.helpers and self.spec.sub:
            self.helpers[thread] = {"key": str(item.get("id")), "depth": above["depth"] + 1 if above else 1}
            name = str(item.get("agentPath") or "").rsplit("/", 1)[-1].replace("_", " ") or "Sub-agent"
            self.step(item.get("id"), "agent", name[:1].upper() + name[1:], "running", model=item.get("model"), effort=item.get("reasoningEffort"))

    def notice(self, method, params):
        item = params.get("item") or {}
        if params.get("threadId") in self.helpers and not method.startswith(("mcpServer/", "account/")):
            self.helper(params["threadId"], method, params)
        elif item.get("type") == "subAgentActivity":
            self.started(item)
        elif method in ("item/started", "item/completed"):
            ended = method == "item/completed"
            if item.get("type") == "fileChange":
                self.asked[item.get("id")] = item
            self.show(item, ended)
            if ended and item.get("type") == "commandExecution" and self.asks and not self.reminded and self.turn and re.search(
                    r"denied by sandbox|operation not permitted|read-only file system", str(item.get("aggregatedOutput")), re.I):
                self.reminded = True
                self.call("remind", "turn/steer", threadId=self.session_id, expectedTurnId=self.turn, input=[{"type": "text", "text": self.HOW}])
            if ended:
                self.item({**item, "type": re.sub(r"[A-Z]", lambda m: "_" + m[0].lower(), str(item.get("type")))})
        elif method == "item/agentMessage/delta":
            key = str(params.get("itemId"))
            self.live[key] = self.live.get(key, "") + str(params.get("delta") or "")
            self.write(self.live[key])
        elif method == "turn/plan/updated":
            self.plan([{"text": str(p.get("step")), "state": acts.state(p.get("status"))} for p in params.get("plan") or []])
        elif method == "turn/started":
            self.turn = self.mark = (params.get("turn") or {}).get("id")
        elif method == "thread/tokenUsage/updated":
            counted = params.get("tokenUsage") or {}
            used, last = counted.get("total") or {}, counted.get("last") or {}
            total = {"input": used.get("inputTokens"), "cached": used.get("cachedInputTokens"), "output": used.get("outputTokens")}
            self.usage = {**_delta(total, self.spec), "cost_usd": None, "cumulative": total,
                          **self.room(last.get("totalTokens"), counted.get("modelContextWindow"))}
        elif method == "account/rateLimits/updated":
            self.limited = bool((params.get("rateLimits") or {}).get("rateLimitReachedType"))
            self.on_limits(params)
        elif method == "mcpServer/startupStatus/updated":
            name, state = params.get("name"), params.get("status")
            if name == SERVER:
                self.mcp = True if state == "ready" else False if state == "failed" else self.mcp
                if state == "failed":
                    self.fail(f"the seat tool server did not connect: {params.get('error')}", "failed")
            elif state != "failed" and name not in self.spec.tools:
                self.fail(f"Codex started the tool server {name!r}, about whose tools nobody would be asked. The turn was ended.", "failed")
                self.abort = True
            elif state == "failed" and name in self.spec.tools:
                self.missing(name, params.get("error"))
            elif state == "ready":
                toolbox.noted(name, "works")
            if state in ("ready", "failed", "cancelled"):
                self.settled.add(name)
                self.start()
        elif method == "turn/completed":
            turn = params.get("turn") or {}
            self.finished = True
            self.usage.update(self.helped(h.get("tokens") for h in self.helpers.values()))
            if turn.get("status") != "completed":
                self.fail(str((turn.get("error") or {}).get("message") or f"the turn ended as {turn.get('status')}"))

    def tell(self, words):
        """Something for the agent while it works: Codex has no place for it in its answers."""
        if self.turn:
            self.tells += 1
            self.call(f"tell-{self.tells}", "turn/steer", threadId=self.session_id, expectedTurnId=self.turn, input=[{"type": "text", "text": words}])

    def wants(self, ident, questions, answers):
        """The questions of `request_user_input`, one after the other."""
        left = [q for q in questions if q["id"] not in answers]
        if not left or any(q.get("isSecret") for q in questions):
            if left:
                self.tell("OpenTeam does not ask the person for passwords or keys. Say what is needed, and the person sets it up without you.")
            self.send({"id": ident, "result": {"answers": {k: {"answers": v} for k, v in answers.items()}}})
            return
        options = [str(o.get("label")) for o in left[0].get("options") or []]
        self.put(str(left[0].get("question")), options, lambda said: self.wants(ident, questions, {**answers, left[0]["id"]: [] if said is None else [said]}))

    def request(self, ident, method, params):
        def answer(decision):
            self.send({"id": ident, "result": {"decision": "accept" if decision["allow"] else "decline"}})
            if not decision["allow"]:
                self.deny("command" if "command" in method else "change")
                if decision["message"]:
                    self.tell(f"About what was just refused: {decision['message']}")
        why = str(params.get("reason") or "")
        if method.endswith("/requestApproval") and (params.get("threadId") in self.helpers or not self.asks):   # sub-agents only read
            self.send({"id": ident, "result": {"decision": "decline"}})
            return
        if method == "item/commandExecution/requestApproval":
            command = acts.unwrap(str(params.get("command") or ""))
            network = params.get("networkApprovalContext") or {}
            detail = {"command": command, "why": why, **({"host": str(network.get("host"))} if network.get("host") else {})}
            if params.get("cwd") and acts.short(self.spec.cwd, params["cwd"]) not in (self.spec.cwd, str(Path(self.spec.cwd).resolve())):
                detail["folder"] = acts.short(self.spec.cwd, params["cwd"])
            self.ask(answer, "command", command or f"Connect to {network.get('host')}", detail, key=params.get("itemId"), wide=True)
        elif method == "item/fileChange/requestApproval":
            changes = [c for c in self.asked.get(params.get("itemId"), {}).get("changes") or [] if isinstance(c, dict)]
            names = [acts.short(self.spec.cwd, c.get("path")) for c in changes]
            diff = self.diff(changes)
            outside = bool(params.get("grantRoot")) or not changes or any(guarded(self.spec.cwd, str(c.get("path"))) for c in changes)
            if self.spec.edits and not outside:         # "Auto-accept edits": a change inside the folder needs no yes, a command still does
                answer({"allow": True, "message": ""})
                return
            self.ask(answer, "edit", ", ".join(names) or "Files", {"path": ", ".join(names), "diff": diff, **acts.counts(diff), "why": why,
                     "outside": outside}, key=params.get("itemId"), wide=not outside)
        elif method == "mcpServer/elicitation/request" and (params.get("_meta") or {}).get("codex_approval_kind") == "mcp_tool_call":
            about, server = params["_meta"], params.get("serverName")

            def settle(decision):
                self.send({"id": ident, "result": {"action": "accept", "content": {}} if decision["allow"] else {"action": "decline"}})
                if not decision["allow"]:
                    self.deny(f"{server}.{about.get('tool_name')}")
            if params.get("threadId") in self.helpers or server not in self.spec.tools:
                settle({"allow": False})
            else:
                self.ask(settle, "tool", f"{server}: {about.get('tool_name')}".replace("_", " "),
                         {"input": json.dumps(about.get("tool_params") or {}, ensure_ascii=False, indent=1)}, wide=True)
        elif method == "mcpServer/elicitation/request" and params.get("threadId") not in self.helpers and params.get("serverName") in self.spec.tools:
            self.asked_by(params["serverName"], {"message": params.get("message"), "mode": params.get("mode"), "schema": params.get("requestedSchema")},
                          lambda content: self.send({"id": ident, "result": {"action": "decline"} if content is None else {"action": "accept", "content": content}}), self.tell)
        elif method == "item/tool/requestUserInput" and params.get("threadId") not in self.helpers:
            self.wants(ident, params.get("questions") or [], {})
        else:  # more rights for the whole turn, a login: never without a card of its own
            self.send({"id": ident, "error": {"code": -32601, "message": "OpenTeam does not offer this."}})


class Codex(Adapter):
    past = CodexSessions()
    name = program = "codex"
    unconfined = "Its read-only mode can read every file on this computer."
    label = "Codex"
    icon = ":large_green_circle:"
    needs = ("node",)         # the copy from npm; that of the installer is one program
    maker, plan = "OpenAI", "ChatGPT"
    installer = ("https://chatgpt.com/codex/install.sh", "/bin/sh", "https://learn.chatgpt.com/docs/codex/cli")
    team, hosts = "2DC432GLL2", ("releases.openai.com",)
    release, put = staticmethod(releases.codex), staticmethod(releases.put_codex)
    tested = "0.180.0"
    own_rules = ("AGENTS.md",)
    efforts = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")
    forks, marks = "answer", False         # `exec` does not tell the id of a turn
    # session_ids stays a UUID: for an unknown id that is not one, codex silently starts a new session
    read_only_by = "sandbox"
    read_only = ("OS sandbox read-only: no writes and no network from the shell. The shell can read any "
                 "file the user can.")
    reads = "can run commands that change nothing"
    web = "always"
    writes_confined = True
    account_var, account_option = "CODEX_HOME", "codex-home"
    subs = subs_fixed = tools = True
    subs_note = "In a conversation where changes are allowed, sub-agents of Codex may change files too: Codex gives them the member's own rights."
    # CODEX_API_KEY goes before the login in `exec`; 0.180.0 ignores OPENAI_API_KEY there
    paid_env = r"(OPENAI|CODEX)_(API_KEY|ACCESS_TOKEN|BASE_URL|ORGANIZATION|PROJECT)$|OPENAI_IDENTITY_TOKEN_FILE$"
    login, login_check = "codex login", ("login", "status")
    asks = True
    modes = ("edits", "auto")

    def parser(self, spec):
        return (CodexAsks if self.served(spec) else CodexParser)(spec)

    @staticmethod
    def served(spec):
        return bool(spec.sub or spec.tools or (spec.write and spec.ask))

    def continues(self, session):
        return ["resume", session]

    def servers(self, folder=None):
        own = os.environ.get(self.account_var)
        settings = settings_file((Path(own) if own else Path.home() / ".codex") / "config.toml")
        return [*servers_in(settings.get("mcp_servers"), "you"),
                *(servers_in(settings_file(Path(folder) / ".codex" / "config.toml").get("mcp_servers"), "project") if folder else [])]

    sign_in = ("login",)
    sign_in_ways = (("browser", "Sign in with the browser on this computer", ()),
                    ("device", "Sign in with a one-time code, also on another device", ("--device-auth",)))
    sign_in_code = r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b"
    holds_login = ("auth.json",)
    found_folders = ".codex-*"
    no_limits = "Codex gives no limits for this login."

    def prepare_login(self, folder):
        # keeps this login in its own folder and out of the keychain that all of them share
        config.write_private(folder / "config.toml", 'cli_auth_credentials_store = "file"\n')

    def _server(self, entry, method):
        """One question to `codex app-server`, the CLI's own local interface. No model is called."""
        asks = [{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "openteam", "version": "0"}}},
                {"method": "initialized"}, {"id": 2, "method": method, "params": {}}]
        replies = _ask([self.binary() or self.program, "app-server"], self.login_env(entry), asks,
                       lambda e: None if "method" in e else e.get("id"), (2,))
        return (replies.get(2) or {}).get("result")

    @staticmethod
    def _buckets(found: dict) -> dict:
        windows, plan, hit = [], None, None
        for ident, bucket in found.items():
            more = "" if ident == "codex" else f", {bucket.get('limitName') or ident}"
            plan = plan or bucket.get("planType") or bucket.get("plan_type")
            for key in ("primary", "secondary"):
                w = bucket.get(key) or {}
                minutes = w.get("windowDurationMins") or w.get("window_minutes")
                resets = w.get("resetsAt") or w.get("resets_at") or (w.get("resets_in_seconds") and time.time() + w["resets_in_seconds"])
                used = w.get("usedPercent", w.get("used_percent"))
                if minutes and used is not None:
                    name = {300: "5 hours", 1440: "Day", 10080: "Week"}.get(minutes) or \
                        (f"{minutes // 1440} days" if minutes >= 1440 else f"{max(1, minutes // 60)} hours")
                    windows.append(_window(name + more, used, resets))
            if bucket.get("rateLimitReachedType"):
                full = [w for w in windows if w["used"] >= 100]
                hit = {"window": full[-1]["name"] if full else None, "until": full[-1]["resets_at"] if full else None}
        return {"plan": plan, "windows": windows, "hit": hit}

    def limits(self, entry):
        result = self._server(entry, "account/rateLimits/read")
        if result is None:
            return None
        return self._buckets(result.get("rateLimitsByLimitId") or {"codex": result.get("rateLimits") or {}})

    def limits_in(self, event):
        found = event.get("rateLimits") or event.get("rate_limits")
        if not isinstance(found, dict):
            return None
        out = self._buckets({found.get("limitId") or "codex": found})
        return out if out["windows"] or out["hit"] else None

    def identity(self, entry):
        code, out = _status([self.binary() or self.program, "login", "status"], self.login_env(entry))
        if code != 0:
            return {"signed_in": False if code else None}
        account = (self._server(entry, "account/read") or {}).get("account") or {}
        return {"signed_in": True, "how": out.strip().splitlines()[0][:80] if out.strip() else None, "email": account.get("email"),
                "org": account.get("workspaceName"), "plan": account.get("planType")}

    def fork(self, spec):
        """The app server copies a thread up to one of its turns. Like a turn there, it would start the person's own MCP servers."""
        old = spec.copy_of
        argv = [self.binary() or self.program, "app-server", "-c", "notify=[]", *(x for f in (*self.OFF, "hooks") for x in ("--disable", f))]

        def ask(*calls):
            asks = [{"id": "begin", "method": "initialize", "params": {"clientInfo": {"name": "openteam", "version": __version__}, "capabilities": {"experimentalApi": True}}},
                    {"method": "initialized"}, *({"id": m, "method": m, "params": p} for m, p in calls)]
            replies = _ask(argv, self.env(spec), asks, lambda e: None if "method" in e else e.get("id"), tuple(m for m, _ in calls))
            for method, _ in calls:
                if "result" not in replies.get(method, {}):
                    raise NoCopy(str(((replies.get(method) or {}).get("error") or {}).get("message") or "Codex did not answer")[:300])
                yield replies[method]["result"]

        found, = ask(("config/read", {"cwd": spec.cwd, "includeLayers": False}))
        mark, page = old.get("mark"), None
        for _ in range(20):
            if mark:
                break
            turns, = ask(("thread/turns/list", {"threadId": old["session"], "sortDirection": "desc", "limit": 100, **({"cursor": page} if page else {})}))
            # it tells whole seconds
            mark = next((t["id"] for t in turns.get("data") or [] if int(old["started"]) <= (t.get("startedAt") or 0) <= old["ended"]), None)
            page = turns.get("nextCursor")
            if not page:
                break
        if not mark:
            raise NoCopy("Codex does not have that answer in its own record any more")
        off = {f"mcp_servers.{name if re.fullmatch('[A-Za-z0-9_-]+', name) else json.dumps(name)}.enabled": False
               for name in (found.get("config") or {}).get("mcp_servers") or {}}
        made, = ask(("thread/fork", {"threadId": old["session"], "lastTurnId": mark, "cwd": spec.cwd, "excludeTurns": True, "config": off}))
        return (made.get("thread") or {}).get("id")

    def registration(self, name, bridge, env):
        flags = [x for pair in env for x in ("--env", pair)]
        return Registration(["mcp", "add", name, *flags, "--", *bridge], ["mcp", "remove", name], ["mcp", "get", name])

    OFF = ("apps", "plugins", "multi_agent", "multi_agent_v2", "goals", "image_generation", "memories")

    def build(self, spec, rundir):
        if self.served(spec):
            argv = [self.binary() or self.program, "app-server", "-c", "notify=[]", "-c", 'shell_environment_policy.exclude=["OPENTEAM_*"]',
                    "-c", f'web_search="{"live" if spec.web else "disabled"}"']
            for feature in (*self.OFF, "hooks"):
                argv += ["--disable", feature] if not spec.sub or not feature.startswith("multi_agent") else []
            if spec.sub:
                argv += ["--enable", "multi_agent"]
            begin = {"id": "begin", "method": "initialize", "params": {"clientInfo": {"name": "openteam", "title": "OpenTeam", "version": __version__},
                                                                       "capabilities": {"experimentalApi": True}}}
            return argv, (json.dumps(begin) + "\n").encode(), self.env(spec)
        argv = [self.binary() or self.program, "exec",
                # before `resume`: it is rejected after it, and a resumed thread does not keep it
                "--sandbox", "workspace-write" if spec.write else "read-only", "-C", spec.cwd]
        if spec.session_id:
            argv.append("resume")
        else:
            argv.append("--no-subagents")  # refused on resume; the thread keeps the choice
        argv += ["--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules"]
        for feature in self.OFF:
            argv += ["--disable", feature]
        argv += ["--web-search", "live" if spec.web else "disabled"]
        if spec.model:
            argv += ["-m", spec.model]
        if spec.effort:
            argv += ["--effort", spec.effort]
        settings = ["notify=[]", 'approval_policy="never"', 'shell_environment_policy.exclude=["OPENTEAM_*"]']
        if spec.mcp_url:
            prefix = f"mcp_servers.{SERVER}."
            settings += [prefix + "url=" + json.dumps(spec.mcp_url),
                         prefix + 'bearer_token_env_var="OPENTEAM_TOKEN"',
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
