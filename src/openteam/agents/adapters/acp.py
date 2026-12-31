"""Agents that speak the Agent Client Protocol (https://agentclientprotocol.com, version 1): JSON-RPC over stdin and stdout.

One class for all of them; what differs stands in known.py. Three things decide how they are treated:

1. The protocol does not make an agent ask before it does something, and says so. OpenCode 1.19.6 wrote files and ran commands without a
   question. So what holds is the fence (agents/fence.py), in every turn, and never a mode, a setting or an answer of ours.
2. What an agent says of a step is a hint for the person. A title can be anything, the input can be missing or have any shape. Where the
   person has to say yes, a step whose command or path is not told is refused.
3. We choose only `allow_once` and `reject_once`. What we do not know gets an error or a no, never silence."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from ... import __version__
from ...system import acts, config, keys, shellenv
from ...system.acts import guarded
from ...system.redact import redact
from .. import fence
from .base import SERVER, Adapter, Invalid, Parser, TurnSpec, _delta, classify

HELLO = {"protocolVersion": 1, "clientInfo": {"name": "openteam", "title": "OpenTeam", "version": __version__},
         # Files and commands on our side of the fence are not offered: the agent has its own, inside it.
         "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}
# All that it gets of the environment, besides [env] of config.toml and what the person gave to it. A key that stands there for another program is not for it.
PASSED = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy",
          "no_proxy", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")
KINDS = {"read": "read", "edit": "edit", "delete": "edit", "move": "edit", "search": "search", "execute": "command", "fetch": "web"}
LOOKING = ("read", "search", "think")
YES = True
UNCLEAR = "OpenTeam did not understand what was asked."
AGAIN = 5               # so often it is told after a no that stopped it, before the turn is over
LOOK_S = 45             # for a session without a prompt, which shows the models
MANY = 30               # so many models are asked one by one for their efforts


def here(texts) -> set[int]:
    """The ports of the servers on this computer that these texts name."""
    return {int(port) for text in texts for port in re.findall(r"//(?:[^/@\s]*@)?(?:localhost|127\.0\.0\.1|\[::1\]):(\d+)", str(text))}


def options(result: dict) -> dict[str, dict]:
    """What can be set in a session: {category: {"id", "now", "values": [(value, name)], "how"}}. `how` is the method that sets it."""
    found = {}
    for option in result.get("configOptions") or []:
        if not isinstance(option, dict) or option.get("type", "select") != "select":
            continue
        listed = []
        for value in option.get("options") or []:
            listed += value.get("options") or [] if "group" in value else [value]
        name = option.get("category") or option.get("id")
        found.setdefault(name, {"id": option.get("id"), "now": option.get("currentValue"), "how": "session/set_config_option",
                                "values": [(str(v.get("value")), str(v.get("name") or v.get("value"))) for v in listed]})
    for name, key, many, one, how in (("mode", "modes", "availableModes", "currentModeId", "session/set_mode"),           # older agents
                                      ("model", "models", "availableModels", "currentModelId", "session/set_model")):
        old = result.get(key)
        if name not in found and isinstance(old, dict) and old.get(many):
            found[name] = {"id": None, "now": old.get(one), "how": how, "values": [(str(v.get("id") or v.get("modelId")), str(v.get("name") or v.get("id") or v.get("modelId"))) for v in old[many]]}
    return found


def setting(session: str, option: dict, value: str) -> dict:
    """The parameters that set it."""
    if option["how"] == "session/set_config_option":
        return {"sessionId": session, "configId": option["id"], "value": value}
    return {"sessionId": session, "modeId" if option["how"] == "session/set_mode" else "modelId": value}


def said_by(error: dict) -> str:
    data = error.get("data")
    more = data if isinstance(data, str) else (data or {}).get("message") or (data or {}).get("details") if isinstance(data, dict) else None
    return ": ".join(str(x) for x in (error.get("message") or "the request failed", more) if x)[:800]


class AcpParser(Parser):
    duplex = True

    def __init__(self, spec, adapter):
        super().__init__(spec)
        self.adapter = adapter
        self.can: dict = {}
        self.setups: list = []                # what is still to be set before the prompt
        self.options: dict = {}
        self.begun = False
        self.calls: dict[str, dict] = {}      # what was told of each call of a tool, put together
        self.shown: set[str] = set()
        self.allowed: set[str] = set()
        self.refused: set[str] = set()
        self.nos: list[str] = []              # what was refused since it last said something
        self.prompts = 0
        self.said = self.thought = self.last = ""
        self.over = self.now = None           # the tokens of the prompts before this one, and with it
        self.held: dict = {}                  # how full the model is
        self.cost = None
        self.before = fence.guarded_in(spec.cwd) if spec.write else None

    # ---- the way to the prompt

    def call(self, ident, method, **params):
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})

    def fail(self, message, status=None):
        if not self.finished:
            self.error, self.status, self.finished = str(message)[:800], status or classify(str(message)), True

    def farewell(self):
        """What the agent is told before it is stopped: it can then keep its session in order."""
        return {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session_id}} if self.session_id and self.begun else None

    def event(self, event):
        method, ident = event.get("method"), event.get("id")
        params = event.get("params") if isinstance(event.get("params"), dict) else {}
        if method and ident is not None:
            self.request(ident, method, params)
        elif method == "session/update" and isinstance(params.get("update"), dict):
            self.update(params["update"], params.get("sessionId") == self.session_id)
        elif not method and ident is not None and not self.finished:
            self.reply(ident, event.get("result") if isinstance(event.get("result"), dict) else {}, event.get("error"))

    def reply(self, ident, result, error):
        label = self.adapter.label
        if str(ident).startswith("prompt-") and ident != f"prompt-{self.prompts}":
            return                            # of a prompt that another one has replaced
        if error and ident == "resume" and self.can.get("loadSession"):       # what it says there can be unclear; the other way tells whether it is there
            return self.open("load")
        if error:
            error = error if isinstance(error, dict) else {"message": str(error)}
            words, code = said_by(error), error.get("code")
            if code == -32000:
                return self.fail(f"{label} says: {words}. {self.adapter.how_to_sign_in()}", "auth")
            lost = ident in ("load", "resume") and (code == -32002 or re.search(r"not found|unknown session|no such|does not exist", words, re.I))
            return self.fail(words, "session_lost" if lost or ident in ("load", "resume") and classify(words) == "failed" else None)
        if ident == "begin":
            if result.get("protocolVersion") != 1:
                return self.fail(f"{label} speaks another version of the protocol: {result.get('protocolVersion')}. Update it.", "failed")
            self.can = result.get("agentCapabilities") or {}
            self.adapter.seen(result)
            offers = (self.can.get("sessionCapabilities") or {}).get("resume") is not None
            if self.spec.session_id and not offers and not self.can.get("loadSession"):
                return self.fail(f"{label} cannot go on in an earlier session", "session_lost")
            self.open("new" if not self.spec.session_id else "resume" if offers else "load")
        elif ident in ("new", "resume", "load"):
            named = result.get("sessionId") or self.spec.session_id
            if ident == "new" and not (isinstance(named, str) and re.fullmatch(self.adapter.session_ids, named)):
                return self.fail(f"{label} gave its session no usable name", "failed")
            self.session(named)
            self.options = options(result)
            self.setups = [(name, value) for name, value in (("mode", self.adapter.mode(self.spec, self.options)), ("model", self.spec.model),
                                                            ("thought_level", self.spec.effort)) if value]
            if not self.abort:
                self.set_next()
        elif ident == "setting":
            name, value = self.setups.pop(0)
            now = options(result)
            self.options.update(now)
            if name in now and now[name]["now"] != value:
                return self.fail(f"{label} did not take the {name.replace('_', ' ')} {value!r}, it says {now[name]['now']!r}. The turn was not begun.", "failed")
            self.set_next()
        elif ident == f"prompt-{self.prompts}":
            self.ended(result)

    def open(self, how):
        self.call(how, f"session/{how}", cwd=os.path.realpath(self.spec.cwd), mcpServers=self.servers(), **({"sessionId": self.spec.session_id} if how != "new" else {}))

    def servers(self) -> list:
        """The tools of the room: over HTTP where the agent can, else through a small program of ours."""
        if not self.spec.mcp_url:
            return []
        if (self.can.get("mcpCapabilities") or {}).get("http"):
            return [{"type": "http", "name": SERVER, "url": self.spec.mcp_url, "headers": [{"name": "Authorization", "value": f"Bearer {self.spec.token}"}]}]
        env = {"OPENTEAM_TOKEN": self.spec.token, "OPENTEAM_URL": self.spec.mcp_url.removesuffix("/mcp"), "PYTHONPATH": str(Path(__file__).parents[3])}
        return [{"name": SERVER, "command": sys.executable, "args": ["-m", "openteam.server.bridge"], "env": [{"name": k, "value": v} for k, v in env.items()]}]

    def set_next(self):
        self.model = (self.options.get("model") or {}).get("now") or self.model
        if not self.setups:
            self.begun = True
            return self.prompt(f"{self.spec.prompt}\n\n{self.adapter.how(self.spec)}")
        name, value = self.setups[0]
        option = self.options.get(name)
        if not option or value not in [v for v, _ in option["values"]]:
            words = {"model": "model", "thought_level": "effort", "mode": "mode"}[name]
            return self.fail(f"{self.adapter.label} does not offer the {words} {value!r} here. The turn was not begun.", "failed")
        self.call("setting", option["how"], **setting(self.session_id, option, value))
        if option["how"] != "session/set_config_option":      # its answer is empty
            option["now"] = value

    def prompt(self, text):
        self.prompts += 1
        self.over = self.now
        self.call(f"prompt-{self.prompts}", "session/prompt", sessionId=self.session_id, prompt=[{"type": "text", "text": text}])

    def ended(self, result):
        self.count(result.get("usage"))
        self.think()
        why = result.get("stopReason")
        if self.nos and not self.said.strip() and why in ("end_turn", "cancelled", "refusal") and self.prompts <= AGAIN:
            self.go_on()                      # it stopped at the no, and was not told what for
        elif why != "end_turn":
            words = {"max_tokens": "it reached the most that the model may write", "max_turn_requests": "it asked its model too often in one turn",
                     "refusal": "it refused to go on", "cancelled": "it stopped by itself"}.get(why, str(why))
            self.fail(f"{self.adapter.label} ended the turn: {words}", "failed")
        else:
            self.text, self.finished = self.said.strip() and self.said or self.last, True

    def go_on(self):
        nos, self.nos = self.nos, []
        self.prompt("From OpenTeam: this was not done.\n" + "\n".join(f"- {no}" for no in nos) + "\nDo not try it another way. Do what is left "
                    "without it, or give your answer and say what is still open.")

    def count(self, used):
        """Agents fill this field in different ways: some count the cached part in the input, some beside it. The total tells."""
        if isinstance(used, dict) and used.get("inputTokens") is not None:
            cached, given, wrote = used.get("cachedReadTokens") or 0, used["inputTokens"], used.get("outputTokens") or 0
            beside = (used.get("totalTokens") or 0) >= given + cached + wrote
            now, over = {"input": given + (cached if beside else 0), "cached": cached, "output": wrote}, self.over or {}
            self.now = {key: over.get(key, 0) + value for key, value in now.items()}

    # ---- what it tells

    def update(self, update, mine):
        kind, content = update.get("sessionUpdate"), update.get("content")
        text = str(content.get("text") or "") if isinstance(content, dict) else ""
        if not self.begun or self.finished:       # what it repeats of an older session
            return
        if kind in ("tool_call", "tool_call_update"):
            self.tool(update, mine)
        elif not mine:
            return
        elif kind == "agent_message_chunk":
            self.think()
            if text.strip():
                self.nos = []
            self.said += text
            self.write(self.said)
        elif kind == "agent_thought_chunk":
            self.thought += text
        elif kind == "usage_update":
            self.held = self.room(update.get("used"), update.get("size"))
            cost = update.get("cost")
            if isinstance(cost, dict) and cost.get("currency") == "USD":
                self.cost = cost.get("amount")
        elif kind == "config_option_update":
            self.options.update(options(update))
            self.model = (self.options.get("model") or {}).get("now") or self.model
        elif kind == "plan" and update.get("entries"):
            items = [{"text": str(e.get("content")), "state": acts.state(e.get("status"))} for e in update["entries"] if isinstance(e, dict)]
            self.step("plan", "plan", "Plan", "running" if any(i["state"] != "done" for i in items) else "done", items=items)

    def think(self):
        self.say(self.thought, "think")
        self.thought = ""

    def known(self, given: dict) -> dict:
        """All that was told of a call so far. What comes later adds to it, and an empty field takes nothing away."""
        call = self.calls.setdefault(str(given.get("toolCallId")), {})
        call.update({k: v for k, v in given.items() if v not in (None, "", {}, [])})
        return call

    def tool(self, update, mine):
        ident, call = str(update.get("toolCallId")), self.known(update)
        status, ended = call.get("status"), call.get("status") in ("completed", "failed")
        if self.spec.ask and status == "completed" and ident not in self.allowed and self.judged(call) is not YES:
            title = self.described(call)[1]
            self.step(ident, "tool", title, "failed")
            self.fail(f"{self.adapter.label} did this without asking, although this turn asks before each change: {title[:200]}. The turn was ended. Look at what it did.", "failed")
            self.abort = True
            return
        ours = self.ours(call)
        if ident not in self.shown and mine:
            self.think()
            self.say("" if ours else self.said)
            self.last, self.said = self.said if self.said.strip() else self.last, ""
        self.shown.add(ident)
        if ours:
            self.mcp = True if status == "completed" else self.mcp
            return
        if call.get("kind") == "think":
            return
        kind, title, detail = self.described(call)
        state = "running" if not ended else "denied" if ident in self.refused else "done" if status == "completed" else "failed"
        end = self.outcome(call) if ended else {}
        self.step(ident, kind, title, "failed" if end.get("exit") and state == "done" else state, **detail, **end)

    @staticmethod
    def ours(call) -> bool:
        """Is it a tool of the room? The whole name must fit, and it must not be a file or a command."""
        from ...server import mcp
        names = "|".join({tool["name"] for scope in ("seat", "lead") for tool in mcp.TOOLS[scope]})
        return call.get("kind") in (None, "other") and bool(re.fullmatch(rf"(mcp[_\-.:/]+)?{SERVER}[_\-.:/ ]+({names})|({names}) \({SERVER}( MCP Server)?\)", str(call.get("name") or call.get("title") or "")))

    @staticmethod
    def given(call) -> dict:
        return call["rawInput"] if isinstance(call.get("rawInput"), dict) else {}

    def command(self, call) -> str:
        given = self.given(call)
        found = next((given[k] for k in ("command", "cmd", "commandLine", "script") if given.get(k)), "")
        return shlex.join(map(str, found)) if isinstance(found, list) else str(found)

    def paths(self, call) -> list[str]:
        given = self.given(call)
        found = [str(given[k]) for k in ("path", "filePath", "file_path", "filepath", "absolute_path", "target", "newPath", "destination") if isinstance(given.get(k), str) and given[k]]
        found += [str(p["path"]) for p in (*(call.get("locations") or []), *(call.get("content") or [])) if isinstance(p, dict) and p.get("path")]
        return list(dict.fromkeys(found))

    def diff(self, call) -> str:
        diffs = [d for d in call.get("content") or [] if isinstance(d, dict) and d.get("type") == "diff"]
        if diffs:
            return "\n".join(acts.compare(str(d.get("oldText") or ""), str(d.get("newText") or "")) if d.get("oldText") else acts.as_new(str(d.get("newText") or "")) for d in diffs)
        given, paths = self.given(call), self.paths(call)
        then = {new: given[old] for old, new in (("content", "content"), ("oldString", "old_string"), ("newString", "new_string"), ("old_string", "old_string"),
                                                 ("new_string", "new_string"), ("replaceAll", "replace_all")) if isinstance(given.get(old), (str, bool))}
        if isinstance(given.get("diff") or given.get("patch"), str):
            return given.get("diff") or given["patch"]
        return acts.edited(self.spec.cwd, {**then, "path": paths[0]}) if paths and {"content", "new_string"} & set(then) else ""

    def described(self, call) -> tuple[str, str, dict]:
        """(kind, title, details) for the person, from the input where it is told, else from the title."""
        kind, cwd, title = KINDS.get(call.get("kind"), "tool"), self.spec.cwd, redact(str(call.get("title") or call.get("name") or "a tool"))
        paths = list(dict.fromkeys(acts.short(cwd, p) for p in self.paths(call)))
        if kind == "command":
            command = self.command(call)
            return kind, command or title, {"command": command} if command else {}
        if kind in ("read", "edit") and paths:
            diff = self.diff(call) if kind == "edit" else ""
            return kind, " and ".join(paths[:3]), {"path": paths[0], **({"diff": diff, **acts.counts(diff)} if diff else {})}
        if kind in ("search", "web"):
            what = str(next((self.given(call)[k] for k in ("url", "query", "pattern") if self.given(call).get(k)), title))
            return kind, what, {"url": what} if re.match(r"https?:", what) else {"query": what}
        return kind, title, {"input": json.dumps(call["rawInput"], ensure_ascii=False, indent=1)} if call.get("rawInput") else {}

    def outcome(self, call) -> dict:
        texts = [str(c["content"].get("text") or "") for c in call.get("content") or [] if isinstance(c, dict) and isinstance(c.get("content"), dict)]
        raw = call.get("rawOutput")
        extra = raw.get("metadata") if isinstance(raw, dict) and isinstance(raw.get("metadata"), dict) else {}
        code = next((v for v in (extra.get("exit"), (raw or {}).get("exit_code") if isinstance(raw, dict) else None) if isinstance(v, int)), None)
        text = "\n".join(filter(None, texts)) or (raw if isinstance(raw, str) else str(raw.get("output") or raw.get("error") or "") if isinstance(raw, dict) else "")
        return {**({"output": text} if text else {}), **({"exit": code} if code else {})}

    # ---- what it asks

    def request(self, ident, method, params):
        if method != "session/request_permission":
            self.send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "OpenTeam does not offer this."}})
            return
        told = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        call = self.known({k: v for k, v in told.items() if k != "status"})
        key = str(told.get("toolCallId"))
        offered = {o.get("kind"): o.get("optionId") for o in params.get("options") or [] if isinstance(o, dict)}

        def answer(allow):
            chosen = offered.get("allow_once" if allow else "reject_once")
            if allow:
                self.allowed.add(key)
            self.send({"jsonrpc": "2.0", "id": ident, "result": {"outcome": {"outcome": "selected", "optionId": chosen} if chosen else {"outcome": "cancelled"}}})

        def refuse(title, why):
            self.refused.add(key)
            self.deny(title.splitlines()[0][:80] if title else "a tool")
            self.nos.append(f"{title[:300]}: {why}")
            answer(False)

        found = self.judged(call) if self.begun and offered.get("allow_once") and params.get("sessionId") == self.session_id else UNCLEAR
        if call.get("status") in ("completed", "failed"):      # it is over already: another no has ended it
            answer(False)
        elif found is YES:
            answer(True)
        elif isinstance(found, str):
            refuse(self.described(call)[1], found)
        else:
            kind, title, detail, wide = found
            self.ask(lambda said: answer(True) if said["allow"] else refuse(title, said["message"] or "The person said no to this."), kind, title, detail, key=key, wide=wide)

    def judged(self, call):
        """YES: it needs no question. A text: why it is refused. Else the question: (kind, title, detail, wide)."""
        try:
            return self.judge(call)
        except (TypeError, ValueError, KeyError, AttributeError, OSError):
            return UNCLEAR

    def judge(self, call):
        cwd, kind, spec = os.path.realpath(self.spec.cwd), call.get("kind") or "other", self.spec
        what, title, detail = self.described(call)
        if self.ours(call):
            return YES
        if kind == "fetch":
            return "This turn may not read the web." if not spec.web else ("web", title, detail, True) if spec.ask else YES
        if kind == "switch_mode":
            return "OpenTeam keeps the mode that the turn began with."
        if spec.write and not spec.ask:
            return YES                        # the fence decides what it can reach
        if kind == "execute":
            command = self.command(call)
            if command and acts.only_looks(cwd, command):
                return YES
            if not spec.write:
                return "In this turn you only read. Use your tools for reading and searching."
            return ("command", command, {"command": command, "why": "" if title == command else title}, True) if command else UNCLEAR
        full = [os.path.realpath(os.path.join(cwd, p)) for p in self.paths(call)]
        inside = all(any(Path(p).is_relative_to(os.path.realpath(f)) for f in (cwd, *spec.reads)) for p in full)
        if kind == "think" or kind in LOOKING and (inside and (full or kind == "search") or not spec.write):
            return YES
        if kind in LOOKING:
            return ("read", title, {**detail, "outside": True}, True) if full else UNCLEAR
        if not spec.write:
            return "In this turn you only read. Describe the change instead."
        if kind in ("edit", "delete", "move"):
            outside = not inside or any(guarded(cwd, p) for p in full)
            if not full or outside:           # the fence would stop it anyway, so a yes would promise what cannot be
                return "OpenTeam keeps this file closed to you. Say in your answer what should be changed there." if full else UNCLEAR
            if spec.edits:
                return YES
            return "edit", title, {"path": detail.get("path", title), "diff": self.diff(call), **acts.counts(self.diff(call)), "outside": False,
                                   **({"does": kind} if kind != "edit" else {})}, True
        return ("tool", title, detail, True) if detail.get("input") else UNCLEAR

    def finish(self, code, stderr):
        cost = {"cost_usd": self.cost}
        self.usage = {**(self.now or {"input": None, "cached": None, "output": None}), "cost_usd": _delta(cost, self.spec)["cost_usd"], "cumulative": cost, **self.held}
        can = self.can.get("sessionCapabilities") or {}
        if self.session_id and can.get("resume") is None and not self.can.get("loadSession"):
            self.session_id = None            # it forgets, so the member is told the conversation again each time
        result = super().finish(code, stderr)
        if self.before is not None:
            now = fence.guarded_in(self.spec.cwd)
            changed = sorted(p for p in {*now, *self.before} if now.get(p) != self.before.get(p))
            if changed:
                result.status = "failed"
                result.error = ("It changed files that are kept closed to it, because they steer agents or are run by other programs later: "
                                f"{', '.join(changed[:8])}{' and more' if len(changed) > 8 else ''}. Look at them before you run anything in this folder.")
        return result


class Acp(Adapter):
    icon = ":white_circle:"
    kind = "acp"
    registers = False
    read_only_by = "sandbox"
    read_only = ("The operating system lets it write only into its own folders and a temporary one. It reads the project and the programs and settings on this "
                 "computer, but not your other documents and projects and not the logins of other programs. It can run commands. Its network is open, because it needs "
                 "its model: it can reach the web also where you did not allow it, and could send there what it reads.")
    reads = "can read files and run commands, and the operating system keeps it from writing"
    web = "always"
    writes_confined = sys.platform == "darwin"   # what holds on Linux was not tried
    model_ids = r"\w[\w.:@/+,()\[\] \-]{0,199}"
    session_ids = r"[A-Za-z0-9][\w.:\-]{0,199}"
    marks = False
    fallbacks = ("~/.opencode/bin", "~/.npm-global/bin", "~/.bun/bin", "~/.volta/bin", "~/.cargo/bin", "~/.kimi-code/bin", "~/.grok/bin", "~/.factory/bin")
    no_limits = "It does not tell its limits."

    def __init__(self, name: str, known, given: dict | None = None):
        """`given` are the variables that the person set for it."""
        self.name, self.known, self.label, self.given = name, known, known.label, {str(k): str(v) for k, v in (given or {}).items()}
        self.program = known.command[0]
        self.tested = known.tested
        self.experimental = "" if known.tested else (f"only its start was tried (version {known.started}), without an account" if known.started
                                                    else "it was not tried by the makers of OpenTeam")
        self.asks = known.asking is not None
        self.login = known.sign_in
        self.parser = lambda spec: AcpParser(spec, self)

    @property
    def env_var(self):
        return f"OPENTEAM_{re.sub(r'[^A-Z0-9]', '_', self.name.upper())}_BIN"

    @property
    def efforts(self):
        """Those of its models, as far as they were seen."""
        try:
            models = json.loads((config.home() / f"models-{self.name}.json").read_text())["models"]
            return tuple(dict.fromkeys(effort for model in models for effort in model["efforts"]))
        except (OSError, ValueError, KeyError, TypeError):
            return ()

    def binary(self):
        override = os.environ.get(self.env_var)
        if override:
            return override
        if "/" in self.program:
            path = Path(self.program).expanduser()
            return str(path) if path.is_absolute() and path.is_file() and os.access(path, os.X_OK) else None
        return super().binary()

    def present(self):
        """Nothing is started for this: what it said of itself when it was last used is its version."""
        path = self.binary()
        reason = self.refuses("") if path else f"`{self.program}` was not found"
        return path, seen(self.name).get("version"), reason

    def folders(self) -> list[str]:
        """Its own folders, which it may write."""
        home, out = Path.home(), []
        for name in self.known.own:
            if not name.startswith("data:"):
                out.append(home / name)
                continue
            for variable, usual in (("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state"), ("XDG_CACHE_HOME", ".cache")):
                out.append(Path(os.environ.get(variable) or home / usual) / name[5:])
            if sys.platform == "darwin":
                out += [home / "Library/Application Support" / name[5:], home / "Library/Caches" / name[5:]]
        return [str(p) for p in out]

    def env(self, spec):
        if spec.account and spec.account != "main":
            raise Invalid("unknown_account", f"{self.label} has no separate accounts")
        real = shellenv.merged(os.environ)
        env = {key: real[key] for key in PASSED if real.get(key)}
        env.update({key: keys.live(str(value)) for key, value in config.load()["env"].items()})
        env.update({**self.known.env, **(self.known.asking or {} if spec.ask else {}), **keys.live_in(self.given), "OPENTEAM_CHILD": "openteam"})
        found = self.binary()
        if found:
            env["PATH"] = os.pathsep.join(dict.fromkeys([str(Path(found).parent), *filter(None, env.get("PATH", "").split(os.pathsep)), "/usr/local/bin", "/usr/bin", "/bin"]))
        return env

    def fenced(self, spec, rundir: Path) -> tuple[list[str], dict]:
        temp = rundir / "t"
        temp.mkdir(exist_ok=True, mode=0o700)
        for folder in self.folders():
            if Path(folder).parent.is_dir() and self.known.site:       # it could not make its own folder: the one above it is closed
                Path(folder).mkdir(exist_ok=True, mode=0o700)
        env = {**self.env(spec), "TMPDIR": str(temp), "TMPPREFIX": str(temp / "zsh")}
        argv = [self.binary() or self.program, *self.known.command[1:]]
        return fence.around(argv, cwd=spec.cwd, write=spec.write, own=self.folders(), temp=str(temp), reads=[*spec.reads, *self.code()], ports=here([spec.mcp_url, *env.values()])), env

    def code(self) -> list[str]:
        """Where the program itself lies, in case that is a closed place."""
        found = self.binary()
        return [str(Path(found).resolve().parent)] if found and Path(found).resolve().parent != Path.home() else []

    def refuses(self, cwd):
        return fence.missing() or (f"{self.label} does not start inside the sandbox of a Mac: {self.known.mac}." if self.known.mac and sys.platform == "darwin" else None)

    def build(self, spec, rundir):
        argv, env = self.fenced(spec, rundir)
        return argv, (json.dumps({"jsonrpc": "2.0", "id": "begin", "method": "initialize", "params": HELLO}) + "\n").encode(), env

    def mode(self, spec, offered) -> str | None:
        return None

    @staticmethod
    def how(spec) -> str:
        if not spec.write:
            return ("## How it works here\nThe operating system refuses every change of a file outside your own folders. That is no error to work around. Look at files with your reading "
                    "tools. Leave nothing running in the background when you answer.")
        return ("## How it works here\nYou can change files in the working folder only. Hidden files and folders in it, such as .git and .github, and files such as AGENTS.md, conftest.py and "
                "setup.py are closed: say in your answer what should be changed there. The operating system refuses it, and that is no error to work around. Do not commit. Leave nothing "
                "running in the background when you answer." + (" When the person says no to a step, you are told; go on without it." if spec.ask else ""))

    def how_to_sign_in(self) -> str:
        return f"To sign in, {self.login}." if self.login else "Sign in with the program itself, in a terminal."

    def login_help(self, folder):
        return self.login

    def seen(self, hello: dict) -> None:
        """Keep what it says of itself."""
        info = hello.get("agentInfo") or {}
        keep(self.name, version=str(info.get("version") or "")[:60] or None)

    # ---- a session without a prompt

    def look(self) -> dict:
        """Start it once and ask nothing of a model: {"ok", "reason", "models", "can", "signed_in"}."""
        path, _, reason = self.present()
        blank = {"ok": False, "reason": reason, "models": [], "can": {"asks": self.asks, "resumes": False, "images": False}, "signed_in": None}
        if reason:
            return blank
        base = config.home() / "run"
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        rundir = Path(tempfile.mkdtemp(dir=base))
        try:
            (rundir / "empty").mkdir()
            argv, env = self.fenced(TurnSpec(self.name, "", str(rundir / "empty")), rundir)
            found = Look(argv, env, str((rundir / "empty").resolve())).run()
        except OSError as error:
            return {**blank, "reason": f"it could not be started: {error}"}
        finally:
            shutil.rmtree(rundir, ignore_errors=True)
        hello, can = found["hello"], found["hello"].get("agentCapabilities") or {}
        if hello:
            self.seen(hello)
        return {**blank, "ok": found["ok"], "reason": found["reason"], "models": found["models"], "signed_in": found["signed_in"],
                "can": {"asks": self.asks, "images": bool((can.get("promptCapabilities") or {}).get("image")),
                        "resumes": bool(can.get("loadSession") or (can.get("sessionCapabilities") or {}).get("resume") is not None)}}

    def models(self):
        return self.look()["models"]


class Look:
    """One talk with an agent: hello, a session, what can be set in it. Bounded in time, and always ended."""

    def __init__(self, argv, env, cwd):
        self.cwd, self.number = cwd, 0
        self.proc = subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        self.errors = b""
        threading.Thread(target=self._read_errors, daemon=True).start()

    def _read_errors(self):
        for line in iter(lambda: self.proc.stderr.readline(4096), b""):
            self.errors = (self.errors + line)[-4000:]

    def ask(self, method, **params):
        self.number += 1
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params}) + "\n").encode())
        self.proc.stdin.flush()
        while line := self.proc.stdout.readline(8_000_000):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("id") == self.number and "method" not in event:
                return event.get("result") or {}, event.get("error")
            if event.get("method") and event.get("id") is not None:
                self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": event["id"], "error": {"code": -32601, "message": "OpenTeam does not offer this."}}) + "\n").encode())
                self.proc.stdin.flush()
        raise EOFError

    def run(self) -> dict:
        from ...system.processes import kill_group
        late = threading.Timer(LOOK_S, kill_group, (self.proc.pid,))
        late.start()
        found, began = {"hello": {}, "ok": False, "reason": None, "signed_in": None, "models": []}, time.monotonic()
        try:
            hello, error = self.ask("initialize", **HELLO)
            if error or hello.get("protocolVersion") != 1:
                return {**found, "reason": said_by(error) if error else f"it speaks another version of the protocol: {hello.get('protocolVersion')}"}
            found["hello"] = hello
            session, error = self.ask("session/new", cwd=self.cwd, mcpServers=[])
            if error:
                signed = False if error.get("code") == -32000 or classify(said_by(error)) == "auth" else None
                return {**found, "signed_in": signed, "reason": said_by(error)}
            found.update(ok=True, signed_in=True)
            found["models"] = self.listed(session, began)
            if ((hello.get("agentCapabilities") or {}).get("sessionCapabilities") or {}).get("delete") is not None:
                self.ask("session/delete", sessionId=session.get("sessionId"))       # nobody said anything in it
            return found
        except (EOFError, OSError, ValueError, AttributeError, TypeError):
            if found["ok"]:
                return found
            late_now = time.monotonic() - began >= LOOK_S - 1
            said = self.errors.decode("utf-8", "replace").strip().splitlines()
            return {**found, "reason": f"it did not answer within {LOOK_S} seconds" if late_now else "it ended before it answered" + (f": {redact(said[-1])[:300]}" if said else "")}
        finally:
            late.cancel()
            kill_group(self.proc.pid, self.proc)
            for pipe in (self.proc.stdin, self.proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass

    def listed(self, session, began) -> list[dict]:
        """The models and the efforts of each. The efforts can depend on the model, so each is chosen once; without a prompt that costs nothing."""
        offered = options(session)
        model, efforts = offered.get("model"), [v for v, _ in (offered.get("thought_level") or {}).get("values", [])]
        out, some = [], 1 < len((model or {}).get("values", [])) <= MANY
        for value, name in (model or {}).get("values", []):
            if some and time.monotonic() - began < LOOK_S / 2:
                answer, error = self.ask(model["how"], **setting(session.get("sessionId"), model, value))
                now = options(answer)
                efforts = efforts if error or "model" not in now else [v for v, _ in (now.get("thought_level") or {}).get("values", [])]
            out.append({"id": value, "name": name, "efforts": list(efforts), "default_effort": None})
        if some and model["now"]:
            self.ask(model["how"], **setting(session.get("sessionId"), model, model["now"]))      # it could keep the last one for the person's own use
        return out


# ---- what was seen of each, for the page ----------------------------------------------------------------------------

_noting = threading.Lock()


def seen(name: str) -> dict:
    try:
        found = json.loads((config.home() / "agents-seen.json").read_text())
        return found.get(name) or {} if isinstance(found, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def forget(name: str) -> None:
    keep(name, version=None)
    (config.home() / f"models-{name}.json").unlink(missing_ok=True)


def keep(name: str, **what) -> None:
    with _noting:
        path = config.home() / "agents-seen.json"
        try:
            found = json.loads(path.read_text())
        except (OSError, ValueError):
            found = {}
        new = {**(found.get(name) or {}), **what}
        if new != found.get(name):
            config.write_private(path, json.dumps({**found, name: new}))
