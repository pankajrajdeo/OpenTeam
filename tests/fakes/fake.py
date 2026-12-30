"""Scriptable stand-in for the claude, codex, agy and copilot binaries. Behaves like them on the wire; copilot only as
its documentation describes it, because its real output was never captured.

Directives are written anywhere in the prompt, or in the variable FAKE_CLI (every harness):

    [[fake answer=some text]]     the final answer (default: "fake <harness> answer")
    [[fake sleep=2]]              wait before answering
    [[fake hang]]                 never answer
    [[fake crash]]                exit 1 after naming the session, with no result
    [[fake quota]] [[fake auth]]  the CLI's quota or sign-in error
    [[fake lost]]                 on a resume: the session is unknown
    [[fake forgot]]               copilot, on a resume: a new session under the old id
    [[fake empty]]                an empty answer
    [[fake deny=Bash]]            report a denied tool
    [[fake nomcp]]                the seat tool server does not connect
    [[fake child]]                leave a subprocess running that holds stdout open
    [[fake tool=NAME {json}]]     call a tool on the seat MCP server over HTTP (may repeat)
    [[fake:codex answer=x]]       only for that harness (claude, codex, agy, copilot)

With FAKE_LOG set, every start appends one JSON line {harness, argv, env, stdin, cwd}.
With FAKE_STATE set to a folder, session totals grow from turn to turn.
"""
import json
import os
import re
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
        if key == "tool":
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


def fail(found):
    if "quota" in found:
        return "You've hit your usage limit. Try again later."
    if "auth" in found:
        return "Not logged in. Please run /login."
    return None


def claude(argv):
    if argv[:2] == ["auth", "status"]:
        emit(loggedIn=True)
        return
    if "--input-format" in argv:
        sys.stdin.readline()
        models = [{"value": m, "displayName": m, "supportedEffortLevels": e} for m, e in MODELS["claude"]]
        emit(type="control_response", response={"subtype": "success", "response": {"models": models}})
        return
    prompt = sys.stdin.read()
    log("claude", prompt)
    servers = json.loads(after("--mcp-config") or "{}").get("mcpServers", {})
    url = servers.get("room", {}).get("url")
    resumed = after("--resume")
    session, found, answer, work = act("claude", prompt, resumed, url, os.environ.get("CREWROOM_TOKEN"))
    if resumed and "lost" in found:
        message = f"No conversation found with session ID: {resumed}"
        print(message, file=sys.stderr)
        emit(type="result", subtype="error_during_execution", is_error=True, errors=[message])
        sys.exit(1)
    state = "failed" if "nomcp" in found else "connected"
    emit(type="system", subtype="init", session_id=session, model=after("--model") or "fake-claude",
         mcp_servers=[{"name": n, "status": state} for n in servers])
    work()
    count = turns(session)
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 90,
             "output_tokens": 5}
    error = fail(found)
    emit(type="result", subtype="success", session_id=session, is_error=bool(error),
         result=error or answer, usage=usage, total_cost_usd=round(0.01 * count, 4),
         permission_denials=[{"tool_name": found["deny"]}] if "deny" in found else [])
    sys.exit(1 if error else 0)


def codex(argv):
    if argv[:2] == ["debug", "models"]:
        emit(models=[{"slug": m, "visibility": "list", "default_reasoning_level": "medium",
                      "supported_reasoning_levels": [{"effort": x} for x in e]} for m, e in MODELS["codex"]])
        return
    if argv[:2] == ["login", "status"]:
        print("Logged in using ChatGPT", file=sys.stderr)
        return
    prompt = sys.stdin.read()
    log("codex", prompt)
    url = next((json.loads(a.split("=", 1)[1]) for a in argv if a.startswith("mcp_servers.room.url=")), None)
    resumed = argv[-2] if "resume" in argv else None
    session, found, answer, work = act("codex", prompt, resumed, url, os.environ.get("CREWROOM_TOKEN"))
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
    count = turns(session)
    emit(type="turn.completed", usage={"input_tokens": 100 * count, "cached_input_tokens": 40 * count,
                                       "output_tokens": 5 * count})


def agy(argv):
    if argv[:1] == ["models"]:
        for model, efforts in MODELS["agy"]:
            for effort in efforts:
                print(f"{model}-{effort}\tFake ({effort})")
        return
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
    emit(event="step_update", step_update={"step_type": "agent_response", "usage": {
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
        event("session.error", errorType="quota" if "quota" in found else "authentication", message=fail(found))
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
