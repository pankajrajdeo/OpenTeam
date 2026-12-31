"""Scriptable stand-in for the claude, codex, agy and copilot binaries. Behaves like them on the wire; copilot only as
its documentation describes it, because its real output was never captured.

Directives are written anywhere in the prompt, or in the variable FAKE_CLI (every harness):

    [[fake answer=some text]]     the final answer (default: "fake <harness> answer")
    [[fake sleep=2]]              wait before answering
    [[fake hang]]                 never answer
    [[fake crash]]                exit 1 after naming the session, with no result
    [[fake quota]] [[fake auth]]  the CLI's quota or sign-in error
    [[fake lost]]                 on a resume: the session is unknown
    [[fake archived]]             codex app-server, on a resume: the thread is in the archive (only in FAKE_CLI)
    [[fake box=TYPE]]             codex app-server: the sandbox that it says it took (only in FAKE_CLI)
    [[fake forgot]]               copilot, on a resume: a new session under the old id
    [[fake same]]                 on a copy of a session: work on in the old one
    [[fake empty]]                an empty answer
    [[fake deny=Bash]]            report a denied tool
    [[fake nomcp]]                the seat tool server does not connect
    [[fake child]]                leave a subprocess running that holds stdout open
    [[fake steps]]                show a command, a changed file, a plan, a picture and some live text on the way
    [[fake call=SERVER]]          codex: ask to use a tool server of the person
    [[fake elicit={json}]]        a question of the tool server "tracker"; the answer is what it got back, and what the agent was told (claude and codex)
    [[fake subs]]                 start a sub-agent that starts one itself, if the turn may (claude and codex)
    [[fake do=COMMAND]]           run a command, after asking when the turn asks (may repeat; not copilot)
    [[fake edit=PATH]]            the same for writing "new" into a file
    [[fake use=NAME {json}]]      agy acp: ask to use this tool; the answer is what it was told after a no
    [[fake unasked]]              agy acp: do them without asking
    [[fake tool=NAME {json}]]     call a tool on the seat MCP server over HTTP (may repeat)
    [[fake:codex answer=x]]       only for that harness (claude, codex, agy, copilot)
    [[fake error=text]]           end with this error

Logins and limits (accounts.py). A login folder may hold `fake-used` (percent, else FAKE_USED or 41) and `fake-account`
(an email). `auth login` of claude waits for the code "good"; `codex login` ends after FAKE_LOGIN_S seconds, or waits
for ever with FAKE_LOGIN_S=hang.

With FAKE_LOG set, every start appends one JSON line {harness, argv, env, stdin, cwd}.
With FAKE_STATE set to a folder, session totals grow from turn to turn.
"""
import json
import os
import re
import select
import subprocess
import sys
import time
import urllib.request
import uuid

MODELS = {
    "claude": [("haiku", []), ("opus", ["low", "medium", "high"])],
    "codex": [("gpt-6-luna", ["low", "medium", "high"])],
    "agy": [("gemini-4-hydrogen", ["low", "high"])],
    "copilot": [],
}


def emit(**event):
    print(json.dumps(event), flush=True)


def log(harness, stdin):
    if os.environ.get("FAKE_LOG"):
        with open(os.environ["FAKE_LOG"], "a") as out:
            out.write(json.dumps({"harness": harness, "argv": sys.argv[1:], "env": dict(os.environ),
                                  "stdin": stdin, "cwd": os.getcwd()}) + "\n")


def after(flag):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else None


def directives(harness, prompt):
    found, tools = {}, []
    text = os.environ.get("FAKE_CLI", "") + "\n" + prompt
    for target, key, value in re.findall(r"\[\[fake(?::(\w+))? (\w+)(?:[= ](.*?))?\]\]", text, re.S):
        if target and target != harness:
            continue
        if key in ("do", "edit"):
            found.setdefault("asks", []).append((key, value))
        elif key == "tool":
            name, _, args = value.partition(" ")
            tools.append((name, json.loads(args or "{}")))
        else:
            found[key] = value
    return found, tools


def rpc(url, token, method, params, number):
    body = {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return reply.read().decode()


def call_tools(url, token, tools):
    if not (url and tools):
        return
    rpc(url, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "fake", "version": "0"}}, 1)
    for number, (name, args) in enumerate(tools, 2):
        print(f"tool {name}: {rpc(url, token, 'tools/call', {'name': name, 'arguments': args}, number)}",
              file=sys.stderr, flush=True)


def turns(session):
    folder = os.environ.get("FAKE_STATE")
    if not folder:
        return 1
    path = os.path.join(folder, session)
    count = (int(open(path).read()) if os.path.exists(path) else 0) + 1
    with open(path, "w") as out:
        out.write(str(count))
    return count


def copied(old, mark):
    """A copy of a session at a place that it has: a new id, whose totals go on from the old ones."""
    kept = os.path.join(os.environ.get("FAKE_STATE", ""), f"{old}-{mark}")
    if not os.path.exists(kept):
        return None
    new = old if "[[fake same]]" in os.environ.get("FAKE_CLI", "") else str(uuid.uuid4())
    with open(os.path.join(os.environ["FAKE_STATE"], new), "w") as out:
        out.write(open(kept).read())
    return new


def marked(session, mark, count):
    if os.environ.get("FAKE_STATE"):
        with open(os.path.join(os.environ["FAKE_STATE"], f"{session}-{mark}"), "w") as out:
            out.write(str(count))
    return mark


def act(harness, prompt, resumed, url, token):
    """Common behaviour. Returns (session, directives, answer)."""
    found, tools = directives(harness, prompt)
    session = resumed or str(uuid.uuid4())
    if "child" in found:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        if os.environ.get("FAKE_STATE"):
            with open(os.path.join(os.environ["FAKE_STATE"], "child.pid"), "w") as out:
                out.write(str(child.pid))

    def work():
        time.sleep(float(found.get("sleep") or 0))
        if "hang" in found:
            time.sleep(3600)
        if "crash" in found:
            sys.stderr.write("fake crash\n")
            sys.exit(1)
        call_tools(url, token, tools)

    answer = "" if "empty" in found else found.get("answer") or f"fake {harness} answer"
    return session, found, answer, work


PNG = ("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGP4z8DAwMAAAAcAAQFmnQHkAAAAAElFTkSuQmCC")


def perform(what, value):
    """Do what was allowed; returns what a CLI would print."""
    if what == "edit":
        with open(value, "w") as out:
            out.write("new\n")
        return ""
    done = subprocess.run(value, shell=True, capture_output=True, text=True)
    return done.stdout + done.stderr


def read_event():
    line = sys.stdin.readline()
    if not line:
        sys.exit(1)
    return json.loads(line)


def claude_steps(session, number, name, given, asks, picture=None):
    ident = f"toolu_{number}"
    emit(type="assistant", session_id=session, parent_tool_use_id=None,
         message={"content": [{"type": "tool_use", "id": ident, "name": name, "input": given}]})
    decision, output = "accept", ""
    if asks:
        emit(type="control_request", request_id=f"r{number}", request={
            "subtype": "can_use_tool", "tool_name": name, "input": given, "tool_use_id": ident,
            "permission_suggestions": [{"type": "setMode", "mode": "acceptEdits", "destination": "session"}]})
        reply = read_event()["response"]
        assert reply["request_id"] == f"r{number}", reply
        body = reply["response"]
        assert "updatedPermissions" not in body
        if body["behavior"] == "deny":
            decision, output = "reject", body["message"]
        else:
            given = body["updatedInput"]
    if decision == "accept" and name in ("Bash", "Write"):
        output = perform(*(("do", given["command"]) if name == "Bash" else ("edit", given["file_path"])))
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}] if picture else output
    emit(type="user", session_id=session, parent_tool_use_id=None, tool_use_result={},
         tool_result_meta=[{"id": ident, "permission_decision": {"decision": decision}}],
         message={"content": [{"type": "tool_result", "tool_use_id": ident, "is_error": decision == "reject", "content": content}]})


def claude_subs(session):
    """As claude 2.1.311 tells about them with --forward-subagent-text."""
    def told(parent, model, *content):
        emit(type="assistant", session_id=session, parent_tool_use_id=parent, message={"model": model, "content": list(content)})

    def start(parent, ident, title, depth):
        told(parent, "fake-claude", {"type": "tool_use", "id": ident, "name": "Agent",
                                     "input": {"description": title, "subagent_type": "helper", "prompt": f"Do: {title}"}})
        emit(type="system", subtype="task_started", task_id=f"t-{ident}", tool_use_id=ident, description=title, spawn_depth=depth)

    def end(parent, ident, report, tokens):
        told(ident, "fake-small", {"type": "text", "text": report})
        emit(type="system", subtype="task_notification", task_id=f"t-{ident}", tool_use_id=ident, status="completed", summary=report,
             usage={"total_tokens": tokens})
        emit(type="user", session_id=session, parent_tool_use_id=parent, message={"content": [
            {"type": "tool_result", "tool_use_id": ident, "content": [{"type": "text", "text": f"[hand-back] {report}"}]}]})

    start(None, "a1", "Look at both files", 1)
    told("a1", "fake-small", {"type": "text", "text": "I ask another one."})
    start("a1", "a2", "Read b.py", 2)
    told("a2", "fake-small", {"type": "tool_use", "id": "a2r", "name": "Read", "input": {"file_path": os.path.join(os.getcwd(), "b.py")}})
    emit(type="user", session_id=session, parent_tool_use_id="a2", message={"content": [{"type": "tool_result", "tool_use_id": "a2r", "content": "print(2)"}]})
    emit(type="system", subtype="task_progress", task_id="t-a2", tool_use_id="a2", description="Reading b.py", usage={"total_tokens": 50})
    end("a1", "a2", "b.py prints 2", 60)
    end(None, "a1", "a prints 1, b prints 2", 100)


def reply_to(ident, told):
    """The answer to a question. What the agent is told before it goes to told."""
    while True:
        said = read_event()
        if said.get("method") == "turn/steer":
            told.append(said["params"]["input"][0]["text"])
        elif said.get("type") == "user":
            told.append(said["message"]["content"])
        else:
            assert ident in (said.get("id"), (said.get("response") or {}).get("request_id")), said
            return (said.get("result") or said["response"].get("response"))


def codex_subs(main, deepest):
    """As `codex app-server` 0.180.0 tells about them. The deepest ones are only seen to start and to be interrupted."""
    above, threads = main, []
    for depth in range(1, 4):
        thread, call = f"thread-{depth}", f"call-{depth}"
        for method in ("item/started", "item/completed"):
            emit(method=method, params={"threadId": above, "item": {"type": "subAgentActivity", "id": call, "kind": "started", "agentThreadId": thread,
                                                                    "agentPath": "/root" + "".join(f"/reader_{n}" for n in range(1, depth + 1)),
                                                                    "model": "fake-small", "reasoningEffort": "low"}})
        emit(method="turn/started", params={"threadId": thread, "turn": {"id": f"turn-of-{depth}"}})
        if depth > deepest:
            stop = read_event()
            assert stop["method"] == "turn/interrupt" and stop["params"] == {"threadId": thread, "turnId": f"turn-of-{depth}"}, stop
            emit(method="turn/completed", params={"threadId": thread, "turn": {"status": "interrupted", "error": None}})
            break
        threads.append(thread)
        emit(method="item/completed", params={"threadId": thread, "item": {"type": "commandExecution", "id": f"look-{depth}", "command": "cat a.py",
                                                                          "status": "completed", "aggregatedOutput": "print(1)", "exitCode": 0}})
        emit(id=f"may-{depth}", method="item/commandExecution/requestApproval", params={"threadId": thread, "itemId": f"look-{depth}", "command": "rm a.py"})
        said = read_event()
        assert said["id"] == f"may-{depth}" and said["result"]["decision"] == "decline", said
        emit(method="item/agentMessage/delta", params={"threadId": thread, "itemId": "x", "delta": "not the answer of the member"})
        above = thread
    for thread in reversed(threads):
        emit(method="item/completed", params={"threadId": thread, "item": {"type": "agentMessage", "id": "x", "phase": "final_answer", "text": f"report of {thread}"}})
        emit(method="thread/tokenUsage/updated", params={"threadId": thread, "tokenUsage": {"total": {"totalTokens": 70, "inputTokens": 1, "outputTokens": 1}}})
        emit(method="turn/completed", params={"threadId": thread, "turn": {"status": "completed", "error": None}})


def codex_app(argv):
    """`codex app-server`: JSON-RPC over stdin and stdout, for one turn."""
    def reply(message, **result):
        emit(id=message["id"], result=result)
    switched_off = {argv[i + 1] for i, f in enumerate(argv) if f == "--disable"}
    assert "plugins" in switched_off, argv
    reply(read_event())
    assert read_event()["method"] == "initialized"
    foreign = os.environ.get("FAKE_FOREIGN", "node_repl,openteam").split(",")
    first = read_event()
    if first["method"] == "thread/turns/list":
        return reply(first, data=[{"id": "turn-1", "startedAt": int(time.time())}, {"id": "turn-0", "startedAt": 1}], nextCursor=None)
    if first["method"] == "thread/fork":
        log("codex", json.dumps(first))
        asked = first["params"]
        assert all(asked["config"][f"mcp_servers.{n}.enabled"] is False for n in foreign) and asked["excludeTurns"], asked
        new = copied(asked["threadId"], asked["lastTurnId"])
        return reply(first, thread={"id": new}) if new else emit(id=first["id"], error={"code": -32600, "message": "turn not found"})
    reply(first, config={"mcp_servers": {n: {} for n in foreign}})
    start = read_event()
    params, resumed = start["params"], start["params"].get("threadId")
    room = params.get("config", {}).get("mcp_servers.room") or {}
    off = [n for n in foreign if params["config"].get(f"mcp_servers.{n}.enabled") is not False]
    thread = resumed or str(uuid.uuid4())
    prompt_later = os.environ.get("FAKE_CLI", "")
    if resumed and "[[fake lost]]" in prompt_later:
        emit(id=start["id"], error={"code": -32600, "message": f"no rollout found for thread id {resumed}"})
        read_event()
    if resumed and "[[fake archived]]" in prompt_later:
        emit(id=start["id"], error={"code": -32600, "message": f"session {resumed} is archived. Run `codex unarchive {resumed}` to unarchive it first."})
        again = read_event()
        assert (again["method"], again["params"]) == ("thread/unarchive", {"threadId": resumed}), again
        reply(again, thread={"id": resumed})
        start = read_event()
        assert start["method"] == "thread/resume" and start["params"] == params
    tools = [k.split(".")[1] for k in params["config"] if k.startswith("mcp_servers.") and k.count(".") == 1]
    subs = params["config"].get("features.multi_agent") is True
    assert subs == ("--enable" in argv and "multi_agent" not in switched_off)
    assert params["approvalsReviewer"] == "user" and params["config"].get("agents.enabled") is (None if subs else False)
    granular = {"granular": {"sandbox_approval": False, "rules": False, "skill_approval": False, "request_permissions": False, "mcp_elicitations": True}}
    unasked = granular if [t for t in tools if t != "room"] else "never"
    assert (params["approvalPolicy"], params["sandbox"]) in ([("on-request", "read-only")] + (subs or len(tools) > 1) * [(unasked, "read-only"), (unasked, "workspace-write")])
    box = re.search(r"\[\[fake box=(\w+)\]\]", prompt_later)
    reply(start, thread={"id": thread}, model=params.get("model") or "fake-codex",
          sandbox={"type": box[1] if box else {"read-only": "readOnly", "workspace-write": "workspaceWrite"}[params["sandbox"]], "networkAccess": False})
    assert box or not [t for t in tools if t != "room"] or not select.select([sys.stdin], [], [], 0.3)[0], "the turn waits for the tool servers"
    for name in tools:
        emit(method="mcpServer/startupStatus/updated", params={"name": name, "status": "ready"}) if name != "room" else None
    for name in off:
        emit(method="mcpServer/startupStatus/updated", params={"name": name, "status": "starting"})
    turn = read_event()
    prompt = turn["params"]["input"][0]["text"]
    log("codex", prompt)
    session, found, answer, work = act("codex", prompt, thread, room.get("url"), os.environ.get("OPENTEAM_TOKEN"))
    emit(method="mcpServer/startupStatus/updated", params={"name": "room", "status": "failed" if "nomcp" in found else "ready"})
    reply(turn, turn={"id": "turn-1"})
    work()
    here = os.getcwd()
    for number, (what, value) in enumerate(found.get("asks", [])):
        item = ({"type": "commandExecution", "id": f"call_{number}", "command": f"/bin/zsh -lc '{value}'", "status": "inProgress"} if what == "do" else
                {"type": "fileChange", "id": f"call_{number}", "status": "inProgress",
                 "changes": [{"path": os.path.join(here, value), "kind": {"type": "add"}, "diff": "new\n"}]})
        emit(method="item/started", params={"item": item})
        kind = "commandExecution" if what == "do" else "fileChange"
        emit(id=number, method=f"item/{kind}/requestApproval", params={
            "itemId": item["id"], "cwd": here, "reason": "May I?", **({"command": item["command"]} if what == "do" else {"grantRoot": None})})
        while "method" in (decision := read_event()):  # the reason of an earlier no
            assert decision["method"] == "turn/steer" and decision["params"]["expectedTurnId"] == "turn-1", decision
            reply(decision, turnId="turn-1")
        assert decision["id"] == number, decision
        said = decision["result"]["decision"]
        output = perform(what, value) if said == "accept" else None
        emit(method="item/completed", params={"item": {**item, "status": "completed" if said == "accept" else "declined",
                                                       **({"aggregatedOutput": output, "exitCode": 0} if output is not None and what == "do" else {})}})
    if "call" in found:
        emit(id="tool-1", method="mcpServer/elicitation/request", params={"serverName": found["call"], "threadId": session, "mode": "form", "_meta": {
            "codex_approval_kind": "mcp_tool_call", "tool_name": "add_issue", "tool_params": {"title": "x"}}, "message": "Allow it?"})
        assert params["config"][f"mcp_servers.{found['call']}"]["default_tools_approval_mode"] == "prompt"
        assert read_event() == {"id": "tool-1", "result": {"action": "decline"}}
    if "elicit" in found:
        asked, told = json.loads(found["elicit"]), []
        assert params["approvalPolicy"] != "never", "it would be refused unseen"
        emit(id="ask-1", method="mcpServer/elicitation/request", params={"mode": "form", **asked, "serverName": "tracker", "threadId": session})
        answer = json.dumps([reply_to("ask-1", told), *told])
    if "subs" in found and subs:
        codex_subs(session, int(found["subs"] or 2))
    if "steps" in found:
        emit(method="turn/plan/updated", params={"plan": [{"step": "Look", "status": "completed"}, {"step": "Tell", "status": "inProgress"}]})
        for part in ("Half ", "of it"):
            emit(method="item/agentMessage/delta", params={"itemId": "m", "delta": part})
            time.sleep(0.15)
    count = turns(session)
    if fail(found):
        emit(method="turn/completed", params={"turn": {"status": "failed", "error": {"message": fail(found)}}})
    else:
        emit(method="item/completed", params={"item": {"type": "agentMessage", "id": "m", "text": answer, "phase": "final_answer"}})
        emit(method="thread/tokenUsage/updated", params={"tokenUsage": {"total": {
            "inputTokens": 100 * count, "cachedInputTokens": 40 * count, "outputTokens": 5 * count}}})
        marked(session, "turn-1", count)
        emit(method="turn/completed", params={"turn": {"status": "completed", "error": None}})
    while sys.stdin.readline():
        pass


def held(variable, name, otherwise=""):
    try:
        with open(os.path.join(os.environ.get(variable) or "/nowhere", name)) as handle:
            return handle.read().strip()
    except OSError:
        return otherwise


def used(variable):
    return int(held(variable, "fake-used", os.environ.get("FAKE_USED") or "41"))


def keep(variable, name, text):
    with open(os.path.join(os.environ[variable], name), "w") as out:
        out.write(text)


def fail(found):
    if "error" in found:
        return found["error"]
    if "quota" in found:
        return "You've hit your usage limit. Try again later."
    if "auth" in found:
        return "Not logged in. Please run /login."
    return None


def claude(argv):
    if argv[:2] == ["auth", "status"]:
        email = held("CLAUDE_CONFIG_DIR", "fake-account")
        emit(loggedIn=True, **({"authMethod": "claude.ai", "email": email, "orgName": "Example Lab", "subscriptionType": "team"}
                               if email else {}))
        return
    if argv[:2] == ["auth", "login"]:
        print("Opening browser to sign in\u2026\nIf the browser didn't open, visit: https://claude.example/oauth?state=abc", flush=True)
        print("Paste code here if prompted > ", end="", flush=True)
        if sys.stdin.readline().strip() != "good":
            sys.exit("\nThat code was not accepted.")
        keep("CLAUDE_CONFIG_DIR", ".claude.json", "{}")
        keep("CLAUDE_CONFIG_DIR", "fake-account", after("--email") or "someone@example.com")
        return
    asks, served = "--permission-prompt-tool" in argv, "--input-format" in argv
    if served and "--permission-mode" not in argv:
        for line in sys.stdin:
            asked = json.loads(line)
            if asked["request"]["subtype"] == "get_usage":
                week = {"utilization": used("CLAUDE_CONFIG_DIR") // 2, "resets_at": "2099-01-02T09:00:00+00:00"}
                answer = {"subscription_type": "team", "rate_limits": {
                    "five_hour": {"utilization": used("CLAUDE_CONFIG_DIR"), "resets_at": "2099-01-01T16:00:00+00:00"}, "seven_day": week,
                    "model_scoped": []}}
            else:
                answer = {"models": [{"value": m, "displayName": m, "supportedEffortLevels": e} for m, e in MODELS["claude"]]}
            emit(type="control_response", response={"subtype": "success", "request_id": asked.get("request_id"), "response": answer})
        return
    if served:
        assert (after("--permission-mode") == "default") == asks and read_event()["request"]["subtype"] == "initialize"
        emit(type="control_response", response={"subtype": "success", "request_id": "begin", "response": {"account": {"email": "nobody"}}})
        prompt = read_event()["message"]["content"]
    else:
        prompt = sys.stdin.read()
    log("claude", prompt)
    given = after("--mcp-config") or "{}"
    servers = json.loads(given if given.startswith("{") else open(given).read()).get("mcpServers", {})
    url = servers.get("room", {}).get("url")
    resumed = after("--resume")
    if "--fork-session" in argv:
        old, mark = resumed, after("--resume-session-at")
        resumed = copied(old, mark)
        if not resumed:
            emit(type="result", subtype="error_during_execution", is_error=True, errors=[f"No message found with message.uuid of: {mark}"])
            sys.exit(1)
    session, found, answer, work = act("claude", prompt, resumed, url, os.environ.get("OPENTEAM_TOKEN"))
    if resumed and "lost" in found:
        message = f"No conversation found with session ID: {resumed}"
        print(message, file=sys.stderr)
        emit(type="result", subtype="error_during_execution", is_error=True, errors=[message])
        sys.exit(1)
    state = "failed" if "nomcp" in found else "connected"
    emit(type="system", subtype="init", session_id=session, model=after("--model") or "fake-claude",
         mcp_servers=[{"name": n, "status": state} for n in servers])
    work()
    here = os.getcwd()
    for number, (what, value) in enumerate(found.get("asks", [])):
        claude_steps(session, number, *(("Bash", {"command": value, "description": "Do it"}) if what == "do" else
                                        ("Write", {"file_path": os.path.join(here, value), "content": "new\n"})), asks)
    if "elicit" in found:
        asked, told = json.loads(found["elicit"]), []
        asked["requested_schema"] = asked.pop("requestedSchema", None)
        emit(type="control_request", request_id="ask-1", request={"subtype": "elicitation", "mode": "form", **asked, "mcp_server_name": "tracker"})
        answer = json.dumps([reply_to("ask-1", told), *told])
    if "subs" in found and "--forward-subagent-text" in argv:
        claude_subs(session)
    if "steps" in found:
        emit(type="assistant", message={"content": [{"type": "thinking", "thinking": "I look first."}]})
        emit(type="assistant", message={"content": [{"type": "text", "text": "I will look at the files."}]})
        claude_steps(session, 90, "Bash", {"command": "echo hello", "description": "Say hello"}, False)
        claude_steps(session, 91, "Read", {"file_path": os.path.join(here, "shot.png")}, False, picture=True)
        claude_steps(session, 92, "TodoWrite", {"todos": [{"content": "Look", "status": "completed"}, {"content": "Tell", "status": "in_progress"}]}, False)
        emit(type="stream_event", parent_tool_use_id=None, event={"type": "content_block_start", "content_block": {"type": "text"}})
        for part in ("Half ", "of it"):
            emit(type="stream_event", parent_tool_use_id=None, event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": part}})
            time.sleep(0.15)
        emit(type="rate_limit_event", rate_limit_info={"unifiedWindows": {"five_hour": {"utilization": 0.5, "resetsAt": 1}}})
    count = turns(session)
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 90,
             "output_tokens": 5}
    error = fail(found)
    emit(type="assistant", uuid=marked(session, str(uuid.uuid4()), count), message={"content": [{"type": "text", "text": answer}]})
    emit(type="result", subtype="success", session_id=session, is_error=bool(error),
         result=error or answer, usage=usage, total_cost_usd=round(0.01 * count, 4),
         permission_denials=[{"tool_name": found["deny"]}] if "deny" in found else [])
    if served:
        assert not sys.stdin.readline(), "the input must be closed after the answer"
    sys.exit(1 if error else 0)


def codex(argv):
    if argv[:2] == ["debug", "models"]:
        emit(models=[{"slug": m, "visibility": "list", "default_reasoning_level": "medium",
                      "supported_reasoning_levels": [{"effort": x} for x in e]} for m, e in MODELS["codex"]])
        return
    if argv[:2] == ["login", "status"]:
        print("Logged in using ChatGPT", file=sys.stderr)
        return
    if argv[:1] == ["app-server"] and "plugins" in argv:
        return codex_app(argv)
    if argv[:1] == ["login"]:
        if "--device-auth" in argv:
            print("Open this link and sign in\n   https://auth.example/device\nEnter this one-time code\n   \x1b[94mABCD-12345\x1b[0m", flush=True)
        else:
            print("If your browser did not open, navigate to this URL to authenticate:\n\nhttps://auth.example/oauth?x=1\n", flush=True)
        wait = os.environ.get("FAKE_LOGIN_S") or "0.2"
        time.sleep(3600 if wait == "hang" else float(wait))
        keep("CODEX_HOME", "auth.json", "{}")
        print("Successfully logged in")
        return
    if argv[:1] == ["app-server"]:
        for line in sys.stdin:
            asked = json.loads(line)
            if asked.get("method") == "account/rateLimits/read":
                window = lambda percent, minutes, at: {"usedPercent": percent, "windowDurationMins": minutes, "resetsAt": at}
                emit(id=asked["id"], result={"rateLimits": {"limitId": "codex", "planType": "plus",
                     "primary": window(used("CODEX_HOME"), 300, 4070000000), "secondary": window(used("CODEX_HOME") // 4, 10080, 4070500000)}})
            elif asked.get("method") == "account/read":
                emit(id=asked["id"], result={"account": {"email": held("CODEX_HOME", "fake-account", "someone@example.com"),
                                                        "planType": "plus"}})
            elif "id" in asked:
                emit(id=asked["id"], result={})
        return
    prompt = sys.stdin.read()
    log("codex", prompt)
    url = next((json.loads(a.split("=", 1)[1]) for a in argv if a.startswith("mcp_servers.room.url=")), None)
    resumed = argv[-2] if "resume" in argv else None
    session, found, answer, work = act("codex", prompt, resumed, url, os.environ.get("OPENTEAM_TOKEN"))
    if resumed and "lost" in found:
        sys.exit(f"Error: thread/resume failed: no rollout found for thread id {resumed} (code -32600)")
    if "nomcp" in found:
        sys.exit("Error: required MCP servers failed to initialize: room")
    emit(type="thread.started", thread_id=session)
    emit(type="turn.started")
    work()
    if fail(found):
        emit(type="turn.failed", error={"message": fail(found)})
        sys.exit(1)
    if "deny" in found:
        emit(type="item.completed", item={"type": "command_execution", "status": "failed",
                                          "aggregated_output": "Command denied by sandbox"})
    emit(type="item.completed", item={"type": "agent_message", "text": answer, "phase": "final_answer"})
    if "steps" in found:
        emit(type="item.started", item={"id": "i1", "type": "command_execution", "command": "/bin/zsh -lc 'echo hello'", "status": "in_progress"})
        emit(type="item.completed", item={"id": "i1", "type": "command_execution", "command": "/bin/zsh -lc 'echo hello'", "status": "completed",
                                          "aggregated_output": "hello\n", "exit_code": 0})
    count = turns(session)
    marked(session, "turn-1", count)
    emit(type="turn.completed", usage={"input_tokens": 100 * count, "cached_input_tokens": 40 * count,
                                       "output_tokens": 5 * count})


def agy_asks(line):
    """`agy acp`: one turn of the Agent Client Protocol, as 1.6.7 speaks it."""
    def reply(message, **result):
        emit(jsonrpc="2.0", id=message["id"], result=result)

    def tell(**update):
        emit(jsonrpc="2.0", method="session/update", params={"sessionId": session, "update": update})
    with open(os.path.join(after("--gemini-dir"), "antigravity-cli", after("--cli_dir_name"), "settings.json")) as handle:
        settings = json.load(handle)
    assert settings["toolPermission"] == "strict" and not settings["permissions"]["allow"] and os.environ["OPENTEAM_TURN"] == "ask"
    resumed, always = line["params"].get("sessionId"), os.environ.get("FAKE_CLI", "")
    if resumed and "[[fake lost]]" in always:
        emit(jsonrpc="2.0", id=line["id"], error={"code": -32603, "message": f"Failed to read session {resumed}; retry, or load it with session/load"})
        line = read_event()
        assert line["method"] == "session/load", line
        emit(jsonrpc="2.0", id=line["id"], error={"code": -32002, "message": f"Session not found: {resumed}"})
        read_event()
    session = resumed or str(uuid.uuid4())
    room = next((s for s in line["params"]["mcpServers"] if s["name"] == "room"), None)
    reply(line, sessionId=session)
    options = {"mode": "auto", "model": "gemini-4-neon", "thought_level": "high"}
    while (line := read_event())["method"] == "session/set_config_option":
        options[line["params"]["configId"]] = line["params"]["value"]
        reply(line, configOptions=[{"id": k, "currentValue": v} for k, v in options.items()])
    assert options["mode"] == "default", options
    prompt = line["params"]["prompt"][0]["text"]
    log("agy", prompt)
    token = room and room["headers"][0]["value"].split(" ", 1)[1]
    session, found, answer, work = act("agy", prompt, session, room and room["url"], token)
    work()

    def use(number, name, given, asks=True, status="completed", **more):
        """One call of a tool: told, asked for, done. Returns whether it was allowed."""
        call = {"toolCallId": f"call_{number}", "name": name, "kind": "other", "title": name, "rawInput": given}
        tell(sessionUpdate="tool_call", status="in_progress", **call)
        if asks:
            emit(jsonrpc="2.0", id=str(number), method="session/request_permission", params={"sessionId": session, "toolCall": {**call, "status": "pending"}, "options": [
                {"optionId": "allow", "name": "Allow", "kind": "allow_once"}, {"optionId": "deny", "name": "Deny", "kind": "reject_once"}]})
            said = read_event()
            assert said["id"] == str(number) and said["result"]["outcome"]["outcome"] == "selected", said
            if said["result"]["outcome"]["optionId"] != "allow":
                tell(sessionUpdate="tool_call_update", status="failed", rawOutput="user denied permission", **call)
                return False
        tell(sessionUpdate="tool_call_update", status=status, **call, **{k: v() for k, v in more.items()})
        return True

    if "nomcp" in found:
        answer = ""
    elif room:
        use("room", "call_mcp_tool", {"ServerName": "room", "ToolName": "read_room", "Arguments": {}})
    for number, (what, value) in enumerate(found.get("asks", [])):
        given = {"CommandLine": value} if what == "do" else {"Path": os.path.join(os.getcwd(), value), "Content": "new\n"}
        if not use(number, "run_command" if what == "do" else "write_file", given, asks="unasked" not in found,
                   rawOutput=lambda: {"output": perform(what, value), "exit_code": 0}):
            reply(line, stopReason="end_turn", usage={"inputTokens": 0, "outputTokens": 0})      # a no ends its turn
            line = read_event()
            assert line["method"] == "session/prompt" and "not done" in line["params"]["prompt"][0]["text"], line
    if "use" in found:
        name, _, given = found["use"].partition(" ")
        if not use("use", name, json.loads(given)):
            reply(line, stopReason="end_turn")
            line = read_event()
            answer = line["params"]["prompt"][0]["text"]
    count = turns(session)
    if fail(found):
        emit(jsonrpc="2.0", id=line["id"], error={"code": -32603, "message": fail(found)})
    else:
        tell(sessionUpdate="agent_message_chunk", content={"type": "text", "text": answer}, messageId=f"step-{count}")
        marked(session, f"step-{count}", count)
        reply(line, stopReason="end_turn", usage={"inputTokens": 100, "cachedReadTokens": 40, "outputTokens": 5})
    while sys.stdin.readline():
        pass


def agy(argv):
    if argv[:2] == ["login", "--status"]:
        return
    if argv[:1] == ["usage"]:
        bucket = {"window": "5h", "remaining_fraction": 1 - used("GEMINI_DIR") / 100, "reset_time": "2099-01-01T16:00:00Z"}
        emit(command={"name": "usage", "data": {"groups": [{"name": "Gemini Models", "buckets": [bucket]}]}})
        return
    if argv[:1] == ["models"]:
        for model, efforts in MODELS["agy"]:
            for effort in efforts:
                print(f"{model}-{effort}\tFake ({effort})")
        return
    if argv[:1] == ["acp"]:
        assert after("--gemini-dir"), argv
        emit(jsonrpc="2.0", id=read_event()["id"], result={"protocolVersion": 1})
        line = read_event()
        if line["method"] != "session/fork":
            return agy_asks(line)
        log("agy", json.dumps(line))
        new = copied(line["params"]["sessionId"], line["params"]["_meta"]["jetbrains"]["air"]["fork"]["messageId"])
        return emit(jsonrpc="2.0", id=line["id"], **({"result": {"sessionId": new}} if new else {"error": {"code": -32602, "message": "message not found"}}))
    line = sys.stdin.read()
    prompt = json.loads(line)["message"]["content"][0]["text"]
    log("agy", line)
    url = token = None
    folder = after("--add-dir")
    if folder:
        with open(os.path.join(folder, ".agents", "mcp_config.json")) as handle:
            server = json.load(handle)["mcpServers"]["room"]
        url, token = server["url"], server["headers"]["Authorization"].split(" ", 1)[1]
    resumed = after("-r")
    session, found, answer, work = act("agy", prompt, resumed, url, token)
    if resumed and "lost" in found:
        emit(event="result", result={"conversation_id": resumed, "status": "ERROR", "response": "",
                                     "error": f'conversation "{resumed}" not found'})
        sys.exit(1)
    emit(event="init", conversation_id=session, init={"model": after("--model") or "fake-gemini"})
    work()
    if fail(found):
        emit(event="result", result={"conversation_id": session, "status": "ERROR", "response": "",
                                     "error": fail(found)})
        sys.exit(1)
    if url and "nomcp" not in found:
        emit(event="step_update", step_update={"step_type": "tool", "state": "DONE",
                                               "tool_info": {"parameters": {"ServerName": "room"}}})
    count = turns(session)
    marked(session, f"step-{count}", count)
    emit(event="step_update", step_update={"step_type": "agent_response", "step_index": count, "usage": {
        "input_tokens": 100, "cache_read_tokens": 40, "output_tokens": 5}})
    emit(event="result", result={
        "conversation_id": session, "status": "SUCCESS", "response": answer,
        "denied_actions": [{"action": found["deny"]}] if "deny" in found else [],
        "usage": {"input_tokens": 100 * count, "cache_read_tokens": 40 * count, "output_tokens": 5 * count}})


def copilot(argv):
    if "-p" in argv or "--prompt" in argv:
        sys.exit("the prompt belongs on stdin")
    given = dict(a.split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    prompt = sys.stdin.read()
    log("copilot", prompt)
    server = json.loads(given.get("--additional-mcp-config", "{}")).get("mcpServers", {}).get("room", {})
    token = os.path.expandvars(server.get("headers", {}).get("Authorization", "")).removeprefix("Bearer ")
    resumed = given.get("--resume")
    session, found, answer, work = act("copilot", prompt, resumed, server.get("url"), token)

    def event(kind, **data):
        emit(type=kind, id=str(uuid.uuid4()), timestamp="2026-01-01T00:00:00Z", parentId=None, data=data)

    def end(code):
        emit(type="result", timestamp="2026-01-01T00:00:00Z", sessionId=session, exitCode=code)
        sys.exit(code)
    if resumed and "lost" in found:
        sys.exit(f"Error: No session found matching '{resumed}'")
    if resumed and "forgot" not in found:
        event("session.resume", resumeTime="2026-01-01T00:00:00Z", eventCount=4)
    else:
        event("session.start", sessionId=session, version=1, producer="copilot-agent", copilotVersion="9.9.9")
    if server:
        event("session.mcp_servers_loaded", servers=[{"name": "room", "status": "failed" if "nomcp" in found else "connected"}])
    event("assistant.turn_start", turnId="0")
    work()
    if fail(found):
        event("session.error", errorType="quota" if "quota" in found else "authentication" if "auth" in found else "query", message=fail(found))
        end(1)
    if "deny" in found:
        event("permission.requested", requestId="p1", permissionRequest={"kind": found["deny"]})
        event("permission.completed", requestId="p1", result={"kind": "denied-by-rules"})
    event("assistant.message", messageId="m0", content="Let me look.", toolRequests=[{"toolCallId": "t", "name": "view"}])
    event("assistant.usage", model="fake-copilot", inputTokens=60, cacheReadTokens=30, outputTokens=2)
    event("assistant.message", messageId="m1", content=answer)
    event("assistant.usage", model="fake-copilot", inputTokens=40, cacheReadTokens=10, outputTokens=3)
    end(0)


def main(harness):
    argv = sys.argv[1:]
    if argv == ["--version"]:
        print(f"9.9.9 (fake {harness})")
    elif argv[:1] == ["mcp"]:
        log(harness, "")
    else:
        {"claude": claude, "codex": codex, "agy": agy, "copilot": copilot}[harness](argv)
