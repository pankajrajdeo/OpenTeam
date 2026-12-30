"""The MCP tools: their descriptions, and JSON-RPC over core.py. No policy here."""
from __future__ import annotations

import json
import logging

from . import __version__, prompts
from .core import MODES, WAIT_S, Core, Principal, Refused

log = logging.getLogger("crewroom")
MAX_WAIT_S = 300
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # tools are the same in all of them
KINDS = {"string": (str, "a text"), "boolean": (bool, "true or false, without quotes"), "integer": (int, "a whole number, without quotes"),
         "number": ((int, float), "a number, without quotes"), "array": (list, "a list"), "object": (dict, "an object")}


def _tool(name: str, description: str, required=(), /, **properties) -> dict:
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties, "required": list(required), "additionalProperties": False}}


def _s(description: str, **more) -> dict:
    return {"type": "string", "description": description, **more}


def _n(description: str) -> dict:
    return {"type": "integer", "description": description}


def _b(description: str) -> dict:
    return {"type": "boolean", "description": description}


ROOM = _s("Room id, such as r-1a2b3c4d.")
MODE = _s("parallel: independent answers, nobody sees the others. deliberation: an independent first round, then rounds "
          "in which each seat checks and challenges the others. Default parallel.", enum=list(MODES))
ROUNDS = _n("Only with deliberation: most rounds of a deliberation, the first included. Default 2, limit 3. It stops early when nobody changes.")
SYNTHESIZE = _b("Let the first seat write a digest at the end, with disagreements kept. One more turn. Default false: "
                "you compare the answers yourself.")
SHARE = _b("Show this room in the user's Slack too: its results and questions arrive there, and replies continue it. "
           "Only if the user wants that. Default false.")
WAIT = {"type": "number", "description": f"Seconds to wait for the end, at most {MAX_WAIT_S}. Many clients drop a call after 60."}
SEAT = {"type": "object", "required": ["harness"], "additionalProperties": False, "properties": {
    "harness": _s("Which CLI.", enum=["claude", "codex", "antigravity"]),
    "model": _s("Model id from list_models. Default: the CLI's own."),
    "effort": _s("Reasoning effort that the model takes."),
    "name": _s("Name in the room. Default: the harness."),
    "role": _s("What this seat should look at or argue. Different roles are worth more than copies."),
    "account": _s("A configured login. Default: the CLI's own."),
    "write": _b("May change files and run commands. One seat at most. Default false."),
    "web": _b("May read the web. Default false.")}}

LIST_MODELS = _tool("list_models", "Installed CLIs with their models and efforts. Read it before you name a model.",
                    harness=_s("Only this one."), refresh=_b("Ask the CLIs again. Default false."))
START_TEAM = _tool(
    "start_team",
    "Start a team on one task in a new saved room and return its room id at once. Worth it when independent views or a "
    "second check matter; not for what you can do or look up yourself. Teammates see NOTHING of your conversation: the "
    "task must hold the goal, the context, the constraints and what a finished answer looks like. Collect with team_result.",
    ["task"],
    task=_s("The complete, self-contained task."),
    seats={"type": "array", "items": SEAT, "description": "1 to 6 seats. Two different harnesses are a good default. Leave out with `like`."},
    like=_s("Room id: a new team with the same seats and no memory. To keep the memory use team_say instead."),
    name=_s("Short title."), mode=MODE, rounds=ROUNDS,
    cwd=_s("Absolute folder to work in. Default: your own working folder."),
    project=_s("Name of a configured project, instead of cwd."),
    synthesize=SYNTHESIZE, share=SHARE,
    dry_run=_b("Check and show the plan; start nothing."), wait_seconds=WAIT)
TEAM_SAY = _tool(
    "team_say",
    "Continue a saved team, also days later: every seat keeps its CLI session and the room its transcript. Use it for a "
    "follow-up, a correction, or the answer to a question a seat asked the user. During a run the message is added to it.",
    ["room", "text"], room=ROOM, text=_s("The message. The team knows the room's history, but not your conversation."),
    to={"type": "array", "items": {"type": "string"}, "description": "Seat names. Default: everyone, or the seat whose question has been open longest."},
    mode=MODE, rounds=ROUNDS, synthesize=SYNTHESIZE, share=SHARE, wait_seconds=WAIT)
TEAM_STATUS = _tool("team_status", "Who is working, done or stuck in a room, and open questions. Does not wait.", ["room"], room=ROOM)
TEAM_RESULT = _tool(
    "team_result",
    "The answers of a team, word for word and by name, with failures and notices. Waits until the run ends or needs an "
    "answer from the user. Agreement between seats is not evidence: check the references. Report disagreements.",
    ["room"], room=ROOM, run=_n("An earlier run. Default: the latest."),
    wait_seconds={**WAIT, "description": f"{WAIT['description']} Default {WAIT_S}; 0 returns at once."})
PAGING = dict(seq=_n("One entry in full."), after=_n("Entries after this number. Default 0."),
              offset=_n("With seq: start at this character."), limit=_n("Entries at most. Default 20."))
READ_TRANSCRIPT = _tool("read_transcript", "Read the transcript of a room, or one entry in full.", ["room"], room=ROOM, **PAGING)
TEAM_CANCEL = _tool("team_cancel", "Stop the active run of a room. The room stays and can be continued.", ["room"], room=ROOM)
LIST_TEAMS = _tool("list_teams", "Saved rooms, latest first. Look here before you start a new team on an old subject.",
                   limit=_n("Default 20."))
MESSAGE = _tool(
    "message_teammate", "Ask or tell one teammate something. You do not wait: the reply comes in a later turn of yours. "
    "One message per teammate and turn. Only for what the teammate can settle and you cannot.",
    ["to", "text"], to=_s("Exact seat name."), text=_s("Self-contained message."))
READ_ROOM = _tool("read_room", "Read earlier entries of your room, or one entry in full. Answers that others are still "
                  "giving independently are not shown.", **PAGING)
ASK_USER = _tool("ask_user", "Ask the person something only they can decide. Then end your turn; the answer comes in a later one.",
                 ["question"], question=_s("One clear question, with the choices if there are any."))
SUBMIT = _tool(
    "submit_result", "Hand in your complete answer and finish. Call it once, at the end of every turn.", ["answer"],
    answer=_s("The complete answer: result first, then evidence as file:line, then what is uncertain."),
    summary=_s("At most three sentences that can be read on a phone."),
    changed=_b("In a later round: did the substance of your answer change, or do you need another round?"))


def _without(tool: dict, *names: str) -> dict:
    schema = tool["inputSchema"]
    return {**tool, "inputSchema": {**schema, "properties": {k: v for k, v in schema["properties"].items() if k not in names}}}


COORDINATOR = [LIST_MODELS, START_TEAM, TEAM_SAY, TEAM_STATUS, TEAM_RESULT, READ_TRANSCRIPT, TEAM_CANCEL, LIST_TEAMS]
TOOLS = {
    "owner": COORDINATOR,
    # A lead never waits, and names projects instead of folders.
    "lead": [_without(t, "wait_seconds", "cwd", "share") for t in COORDINATOR] + [ASK_USER, SUBMIT],
    "seat": [MESSAGE, READ_ROOM, ASK_USER, SUBMIT],
}


def initialize(scope: str, params: dict) -> dict:
    wanted = params.get("protocolVersion")
    return {"protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
            "serverInfo": {"name": "crewroom", "version": __version__},
            "instructions": prompts.instructions("server" if scope == "owner" else "seat_server")}


def _check(schema: dict, value, name: str) -> None:
    """Types only; what a value may be is decided in core.py. The text "false" must never count as true."""
    kind, words = KINDS[schema["type"]]
    if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
        raise Refused("invalid", f"{name} must be {words}, not {json.dumps(value)[:80]}.", allowed=[True, False] if kind is bool else None)
    for key, part in schema.get("properties", {}).items():
        if value.get(key) is not None:
            _check(part, value[key], f"{name}.{key}" if name else key)
    for number, item in enumerate(value if "items" in schema else ()):
        _check(schema["items"], item, f"{name}[{number}]")


def _call(core: Core, p: Principal, name: str, args: dict, meta: dict):
    tool = next((t for t in TOOLS[p.scope] if t["name"] == name), None)
    if not tool:
        raise Refused("not_allowed", f"No tool {name!r} for a {p.scope} token.", 403, [t["name"] for t in TOOLS[p.scope]])
    schema = tool["inputSchema"]
    unknown, missing = set(args) - set(schema["properties"]), set(schema["required"]) - set(args)
    if unknown or missing:
        raise Refused("invalid", f"{name}: " + "; ".join(filter(None, [
            f"unknown argument {', '.join(sorted(unknown))}" if unknown else "",
            f"missing {', '.join(sorted(missing))}" if missing else ""])), allowed=schema["properties"])
    args = {k: v for k, v in args.items() if v is not None}
    if name == "team_say" and isinstance(args.get("to"), str):
        args["to"] = [args["to"]]
    _check(schema, args, "")
    wait = args.pop("wait_seconds", WAIT_S if name == "team_result" and p.scope == "owner" else 0)
    if not 0 <= wait <= MAX_WAIT_S:
        raise Refused("invalid", f"wait_seconds must be from 0 to {MAX_WAIT_S}.")
    room, request_id = args.pop("room", None), meta.get("crewroom/request_id")
    if name == "start_team":
        if p.scope == "owner" and not (args.get("cwd") or args.get("project") or args.get("like")):
            args["cwd"] = meta.get("crewroom/cwd")
        done = core.start_team(p, **args, request_id=request_id)
    elif name == "team_say":
        done = core.say(p, room, **args, request_id=request_id)
    elif name == "team_result":
        if wait:
            core.wait(p, room, wait)
        return core.result(p, room, args.get("run"))
    elif name == "team_status":
        return core.status(p, room)
    elif name == "team_cancel":
        return core.cancel(p, room, request_id)
    elif name == "read_transcript":
        return core.transcript(p, room, **args)
    elif name == "read_room":
        return core.transcript(p, p.room, **args)
    elif name == "list_teams":
        return core.rooms(p, args.get("limit", 20))
    elif name == "list_models":
        return core.models(p, **args)
    else:
        return getattr(core, name)(p, **args)  # the seat tools carry the names of the core operations
    if wait and done.get("room"):
        core.wait(p, done["room"], wait)
        return {**done, **core.result(p, done["room"], done["run"])}
    return done


def handle(core: Core, p: Principal, message) -> dict | None:
    """Answer one JSON-RPC message; None for a notification."""
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a JSON-RPC request"}}
    if message.get("id") is None:
        return None
    method, params = message["method"], message.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    if not isinstance(params, dict):
        return {**reply, "error": {"code": -32602, "message": "params must be an object"}}
    if method == "initialize":
        return {**reply, "result": initialize(p.scope, params)}
    if method == "ping":
        return {**reply, "result": {}}
    if method == "tools/list":
        return {**reply, "result": {"tools": TOOLS[p.scope]}}
    if method != "tools/call":
        return {**reply, "error": {"code": -32601, "message": f"unknown method {method}"}}
    failed = True
    try:
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            raise Refused("invalid", "`arguments` must be an object.")
        body, failed = _call(core, p, str(params.get("name")), args, params.get("_meta") or {}), False
    except Refused as error:
        core.record_refusal(p, error)
        body = {"error": error.body()}
    except Exception as error:
        log.exception("tool %s failed", params.get("name"))
        body = {"error": {"code": "internal", "message": f"{type(error).__name__}: {error}"}}
    return {**reply, "result": {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False, indent=1)}],
                                "isError": failed}}
