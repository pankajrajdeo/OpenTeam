"""Turns of Antigravity that wait for the person: `agy acp`, the Agent Client Protocol over stdin and stdout.

`agy -p` cannot wait for anybody. This way can, and three things together see to it that nothing runs without a question where one is due:

1. The settings of these turns (SETTINGS) let agy ask before every use of every tool, also for reading. A rule to ask wins over every rule
   that allows, so an allow of the person's own cannot get past it.
2. A hook (GUARD) asks for the tools that have no permission rule. Without it, agy wrote into the input of a running command unasked.
3. The parser answers what needs no person, refuses what it does not know, and ends the turn when a tool ran without its yes."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ...engine import acts
from ...engine.approvals import guarded
from .. import tools as toolbox
from .base import SERVER, Parser, classify

SETTINGS = {"toolPermission": "strict", "agentMode": "default", "enableTerminalSandbox": False, "permissions": {"allow": [], "deny": [], "ask": [
    f"{what}(*)" for what in ("command", "unsandboxed", "read_file", "write_file", "mcp", "read_url", "execute_url", "download_url")]}}

READING = ("read_file", "call_mcp_tool", "list_resources", "read_resource", "update_steps")
ASKING = (*READING, "edit_file", "write_file", "run_command", "manage_task", "search_web", "read_url_content")
# A session keeps the tools it was made with. One that began in a turn on this computer has all of them, sub-agents and a browser too.
GUARD = f"""# Written by OpenTeam. Antigravity runs it before each use of a tool, see antigravity_asks.py.
import json, os, sys
known = {json.dumps({"read": READING, "ask": ASKING})}
turn, answer = os.environ.get("OPENTEAM_TURN"), {{}}
if turn:
    try:
        name = json.load(sys.stdin)["toolCall"]["name"]
    except Exception:
        name = "this"
    if name not in known.get(turn, ()):
        answer = {{"decision": "deny", "reason": f"OpenTeam does not offer {{name}} in this turn. Go on without it."}}
    elif turn == "ask":
        answer = {{"decision": "force_ask", "reason": "OpenTeam asks"}}
print(json.dumps(answer))
"""

YES = True
UNCLEAR = "OpenTeam did not understand what was asked."
STRAYS = 5          # so often it may ask for what is not offered, before the turn is ended


def plain(name: str, given: dict) -> tuple[str, dict]:
    """A call in the words that `acts` knows."""
    if name == "call_mcp_tool":
        return f"mcp__{given.get('ServerName')}__{given.get('ToolName')}", given.get("Arguments") or {}
    words = {"Path": "path", "Content": "content", "Target": "old_string", "Replacement": "new_string", "CommandLine": "command", "Url": "url", "Query": "query"}
    return name, {words.get(key, key): value for key, value in given.items()}


def change(cwd: str, given: dict) -> str:
    """The change that write_file or edit_file is about to make. Empty when it cannot be told."""
    path = given.get("Path")
    if "Content" in given:
        return acts.as_new(str(given["Content"])) if given.get("Append") else acts.edited(cwd, {"path": path, "content": str(given["Content"])})
    edits = given.get("Edits") or [given]
    return "\n".join(acts.edited(cwd, {"path": path, "old_string": e["Target"], "new_string": e["Replacement"]}) for e in edits)


class AntigravityAsks(Parser):
    duplex = True
    HOW = ("## How it works here\nWhen the person says no, your turn stops at that place and you are told. Leave no command running in the background: "
           "end it with `manage_task` before you give your answer.")

    def __init__(self, spec, home: Path):
        super().__init__(spec)
        self.home = home                      # its settings folder, which also holds what it wrote down for itself
        self.settings: list = []              # what is still to be set before the prompt
        self.begun = False
        self.seen: set[str] = set()           # calls of tools
        self.allowed: set[str] = set()
        self.refused: set[str] = set()
        self.nos: list[str] = []              # what was refused since the last prompt: agy ends its turn there
        self.prompts = 0
        self.running: set[str] = set()        # commands that have not ended
        self.strays = 0
        self.said = self.thought = ""
        self.over = self.now = {"input": 0, "cached": 0, "output": 0}      # the tokens of the prompts before this one, and with it
        self.held: dict = {}                  # how full the model is

    # ---- the way to the prompt

    def call(self, ident, method, **params):
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})

    def fail(self, message, status=None):
        self.error, self.status, self.finished = str(message)[:800], status or classify(str(message)), True

    def event(self, event):
        method, ident, params = event.get("method"), event.get("id"), event.get("params") or {}
        if method and ident is not None:
            self.request(ident, method, params)
        elif method == "session/update":
            self.update(params.get("update") or {}, params.get("sessionId") == self.session_id)
        elif ident is not None and not self.finished:
            self.reply(ident, event.get("result") or {}, event.get("error"))

    def reply(self, ident, result, error):
        if error and ident == "resume":       # it says only that it could not read it; the other way tells whether it is there
            self.open("load")
        elif error and str(ident).startswith("prompt-") and ident != f"prompt-{self.prompts}":
            return                            # of a prompt that another one has replaced
        elif error:
            message, code = str(error.get("message") or "the request failed"), error.get("code")
            lost = ident == "load" and (code == -32002 or "not found" in message)
            self.fail(message, "session_lost" if lost else "auth" if code == -32000 else None)
        elif ident == "begin":
            if result.get("protocolVersion") == 1:
                self.open("resume" if self.spec.session_id else "new")
            else:
                self.fail(f"Antigravity speaks another version of its protocol: {result.get('protocolVersion')}", "failed")
        elif ident in ("new", "resume", "load"):
            self.session(result.get("sessionId") or self.spec.session_id)
            self.settings = [(name, value) for name, value in (("mode", "default"), ("model", self.spec.model), ("thought_level", self.spec.effort)) if value]
            if not self.abort:
                self.setting()
        elif ident == "setting":
            name, value = self.settings.pop(0)
            options = {o.get("id"): o.get("currentValue") for o in result.get("configOptions") or []}
            self.model = options.get("model") or self.model
            if options.get(name) != value:
                self.fail(f"Antigravity did not take the {name.replace('_', ' ')} {value!r}, it says {options.get(name)!r}. The turn was not begun.", "failed")
            elif self.settings:
                self.setting()
            else:
                self.begun = True
                self.prompt(f"{self.spec.prompt}\n\n{self.HOW}")
        elif ident == f"prompt-{self.prompts}":
            self.ended(result)

    def open(self, how):
        servers = [{"type": "http", "name": SERVER, "url": self.spec.mcp_url, "headers": [{"name": "Authorization", "value": f"Bearer {self.spec.token}"}]}] if self.spec.mcp_url else []
        for name, entry in self.spec.tools.items():
            told = toolbox.as_json(entry)
            servers.append({**told, "name": name, **{key: [{"name": k, "value": v} for k, v in (told.get(key) or {}).items()] for key in (["headers"] if "url" in told else ["env"])}})
        self.call(how, f"session/{how}", cwd=self.spec.cwd, mcpServers=servers, **({"sessionId": self.spec.session_id} if how != "new" else {}))

    def setting(self):
        name, value = self.settings[0]
        self.call("setting", "session/set_config_option", sessionId=self.session_id, configId=name, value=value)

    def prompt(self, text):
        self.prompts += 1
        self.over = self.now
        self.call(f"prompt-{self.prompts}", "session/prompt", sessionId=self.session_id, prompt=[{"type": "text", "text": text}])

    def ended(self, result):
        self.count(result.get("usage"))
        self.think()
        if result.get("stopReason") != "end_turn":
            self.fail(f"Antigravity ended the turn: {result.get('stopReason')}", "failed")
        elif self.nos:
            self.go_on()
        else:
            self.text, self.finished = self.said, True

    def go_on(self):
        """After a no: agy has stopped, and the agent is told why."""
        self.say(self.said)
        nos, self.nos, self.said = self.nos, [], ""
        self.prompt("From OpenTeam: this was not done.\n" + "\n".join(f"- {no}" for no in nos) + "\nDo not try it another way. Do what is left "
                    "without it, or give your answer and say what is still open."
                    + (" A command still runs in the background: end it with `manage_task` before you answer." if self.running else ""))

    def count(self, used):
        if used:
            cached = used.get("cachedReadTokens") or 0
            now = {"input": (used.get("inputTokens") or 0) + (used.get("cachedWriteTokens") or 0) + cached, "cached": cached, "output": used.get("outputTokens") or 0}
            self.now = {key: self.over[key] + now[key] for key in now}
            self.usage = {**self.now, "cost_usd": None, "cumulative": {}}
        self.usage.update(self.held)

    # ---- what it tells

    def update(self, update, mine):
        kind, text = update.get("sessionUpdate"), str((update.get("content") or {}).get("text") or "") if isinstance(update.get("content"), dict) else ""
        if not self.begun or self.finished:       # what it repeats of an older session
            return
        if kind in ("tool_call", "tool_call_update"):
            self.tool(update, mine)
        elif not mine:
            return
        elif kind == "agent_message_chunk":
            self.think()
            self.mark = update.get("messageId") or self.mark
            self.said += text
            self.write(self.said)
        elif kind == "agent_thought_chunk":
            self.thought += text
        elif kind == "usage_update":
            self.held = self.room(update.get("used"), update.get("size"))
            self.count(((update.get("_meta") or {}).get("antigravity") or {}).get("turnUsage"))
        elif kind == "plan" and update.get("entries"):
            items = [{"text": str(e.get("content")), "state": acts.state(e.get("status"))} for e in update["entries"]]
            self.step("plan", "plan", "Plan", "running" if any(i["state"] != "done" for i in items) else "done", items=items)

    def think(self):
        self.say(self.thought, "think")
        self.thought = ""

    def tool(self, update, mine):
        ident, name, given, output = str(update.get("toolCallId")), str(update.get("name")), update.get("rawInput"), update.get("rawOutput")
        given = given if isinstance(given, dict) else {}
        ran = update.get("status") == "completed" or isinstance(output, dict)      # a refused one has only words
        if ran and ident not in self.allowed and self.judged(name, given) is not YES:
            self.step(ident, "tool", name, "failed")
            self.fail(f"Antigravity used {name} without asking, although this turn asks before each change. The turn was ended. Look at what it did.", "failed")
            self.abort = True
            return
        ours = name == "call_mcp_tool" and given.get("ServerName") == SERVER
        # its plan, its own commands that go on and the list of our tools: none of them brings text from elsewhere
        quiet = name == "update_steps" or name == "manage_task" or name in ("list_resources", "read_resource") and given.get("ServerName") == SERVER
        if ident not in self.seen and mine:
            self.think()
            self.say("" if ours else self.said)
            self.said = ""
        first, ended = ident not in self.seen, update.get("status") in ("completed", "failed")
        self.seen.add(ident)
        if name == "run_command":
            (self.running.discard if ended else self.running.add)(ident)
        if ours:
            self.mcp = True if update.get("status") == "completed" else self.mcp
        elif not quiet and (first or ended):
            kind, title, detail = acts.describe(self.spec.cwd, *plain(name, given))
            state = "running" if not ended else "denied" if ident in self.refused else "done" if update["status"] == "completed" else "failed"
            detail = {} if ended and kind != "image" else detail
            self.step(ident, kind, title, state, picture=given.get("Path") if kind == "image" and state == "done" else None, **detail, **(self.outcome(update) if ended else {}))

        if ended and ident in self.refused and self.running and self.nos:
            self.go_on()            # while a command runs in the background, agy would not end its turn

    @staticmethod
    def outcome(update) -> dict:
        output = update.get("rawOutput")
        diffs = [d for d in update.get("content") or [] if isinstance(d, dict) and d.get("type") == "diff"]
        if update.get("status") == "completed" and diffs:
            diff = "\n".join(acts.compare(str(d.get("oldText") or ""), str(d.get("newText") or "")) for d in diffs)
            return {"diff": diff, **acts.counts(diff)}
        if isinstance(output, dict) and "exit_code" in output:
            text = re.sub(r"^(Duration: .*\n)?Command exited with code -?\d+\.\n\n(Command output:\n|No output from the command\.)", "", str(output.get("output") or ""))
            return {**({"output": text} if text else {}), **({"exit": output["exit_code"]} if output["exit_code"] else {})}
        return {"output": output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)} if output else {}

    # ---- what it asks

    def request(self, ident, method, params):
        if method != "session/request_permission":
            self.send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "OpenTeam does not offer this."}})
            return
        call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        key, name, given = str(call.get("toolCallId")), str(call.get("name")), call.get("rawInput")
        options = {o.get("kind"): o.get("optionId") for o in params.get("options") or [] if isinstance(o, dict)}

        def answer(allow):
            chosen = options.get("allow_once" if allow else "reject_once")
            if allow:
                self.allowed.add(key)
            self.send({"jsonrpc": "2.0", "id": ident, "result": {"outcome": {"outcome": "selected", "optionId": chosen} if chosen else {"outcome": "cancelled"}}})

        def refuse(title, why):
            self.refused.add(key)
            self.deny(name)
            self.nos.append(f"{title[:300]}: {why}")
            answer(False)

        found = self.judged(name, given) if params.get("sessionId") == self.session_id and options.get("allow_once") else UNCLEAR
        if found is YES:
            answer(True)
        elif isinstance(found, str):
            self.strays += 1
            refuse(name, found)
            if self.strays > STRAYS:
                self.fail(f"Antigravity went on asking for what is not offered here, at last for {name}.", "failed")
        else:
            kind, title, detail, wide = found
            self.ask(lambda said: answer(True) if said["allow"] else refuse(title, said["message"] or "The person said no to this."), kind, title, detail, key=key, wide=wide)

    def judged(self, name: str, given):
        """YES: it needs no question. A text: why it is refused. Else the question: (kind, title, detail, wide)."""
        try:
            return self.judge(name, given)
        except (TypeError, ValueError, KeyError, AttributeError, OSError):
            return UNCLEAR

    def judge(self, name, given):
        cwd, path = self.spec.cwd, given.get("Path")
        if name == "call_mcp_tool":
            return self.of_server(given)
        if name == "update_steps" or name in ("list_resources", "read_resource") and given.get("ServerName") == SERVER:
            return YES
        if name == "manage_task":
            if given.get("Action") in ("list", "status", "kill"):
                return YES
            if given.get("Action") == "send_input" and given.get("Input"):
                return "command", str(given["Input"]), {"command": str(given["Input"]), "typed": f"This is typed into a command that runs already ({given.get('TaskId')})."}, False
        elif name == "run_command" and isinstance(given.get("CommandLine"), str) and given["CommandLine"].strip():
            command = given["CommandLine"]
            if given.get("IsDaemon"):
                return "Nothing may run on when your turn is over. Start it without IsDaemon, and end it before you answer."
            return YES if acts.only_looks(cwd, command) else ("command", command, {"command": command, "why": str(given.get("toolSummary") or "")}, True)
        elif name == "read_file" and isinstance(path, str) and path:
            full, own = (Path(cwd) / path).resolve(), self.home / "antigravity-cli"
            if Path(path).is_absolute() and any(full.is_relative_to(Path(folder).resolve()) for folder in (cwd, *self.spec.reads, own / "mcp", own / "brain" / str(self.session_id))):
                return YES
            return "read", acts.short(cwd, path), {"path": acts.short(cwd, path), "outside": True}, True
        elif name in ("edit_file", "write_file") and isinstance(path, str) and path:
            outside = not Path(path).is_absolute() or guarded(cwd, path)
            if self.spec.edits and not outside:
                return YES
            diff = change(cwd, given)
            return "edit", acts.short(cwd, path), {"path": acts.short(cwd, path), "diff": diff, **acts.counts(diff), "outside": outside}, not outside
        elif name in ("search_web", "read_url_content"):
            kind, title, detail = acts.describe(cwd, *plain(name, given))
            return ("web", title, detail, True) if self.spec.web else "This turn may not read the web."
        return f"OpenTeam does not offer {name} here in this form."

    def of_server(self, given):
        server, tool = given.get("ServerName"), given.get("ToolName")
        if server == SERVER:
            return YES
        entry = self.spec.tools.get(server)
        if not entry or tool in entry["off"] or (entry["only"] and tool not in entry["allow"]):
            return f"The tool {tool} of {server} is not offered here."
        if tool in entry["allow"] or not entry["ask"]:
            return YES
        return "tool", f"{server}: {tool}".replace("_", " "), {"input": json.dumps(given.get("Arguments") or {}, ensure_ascii=False, indent=1)}, True
