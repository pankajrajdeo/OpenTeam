"""A stand-in for an agent that speaks the Agent Client Protocol: written after what OpenCode 1.19.6 does on the wire.

It knows these directives of fake.py: answer, sleep, hang, crash, quota, auth, lost, empty, child, nomcp, error, tool, do and edit. Besides:

    [[fake unasked]]          do them without asking
    [[fake odd]]              ask for things that the protocol does not have, and with fields of an odd shape
    [[fake keeps={json}]]     what its sessions can: {} for neither resume nor load
    [[fake told]]             the answer is what it was told after a no
"""
import json
import os
import subprocess
import sys
import time
import uuid

import fake
from fake import call_tools, directives, perform, turns

MODELS = {"open/small": [], "open/big": ["low", "high"]}


def send(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    return json.loads(line)


class Agent:
    def __init__(self, name):
        self.name, self.model, self.effort, self.session, self.server, self.asked = name, "open/small", "low", None, None, 0

    def options(self):
        many = [{"id": "m", "category": "model", "type": "select", "currentValue": self.model,
                 "options": [{"group": "all", "name": "All", "options": [{"value": m, "name": m.title()} for m in MODELS]}]}]
        if MODELS[self.model]:
            many.append({"id": "e", "category": "thought_level", "type": "select", "currentValue": self.effort, "options": [{"value": e, "name": e} for e in MODELS[self.model]]})
        return many

    def update(self, **update):
        send(method="session/update", params={"sessionId": self.session, "update": update})

    def say(self, text):
        self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": text})

    def act(self, what, value, found):
        """One step, asked for unless the turn says otherwise. Returns what it was told after a no."""
        self.asked += 1
        ident = f"call-{self.asked}"
        kind, given = ("execute", {"command": value}) if what == "do" else ("edit", {"filePath": value, "content": "new\n"})
        self.update(sessionUpdate="tool_call", toolCallId=ident, title=what, kind=kind, status="pending", rawInput={})
        self.update(sessionUpdate="tool_call_update", toolCallId=ident, status="in_progress", rawInput=given)
        if "unasked" not in found:
            # the ids of its own requests are its own, and can be those that a client uses
            send(id=self.asked, method="session/request_permission", params={
                "sessionId": self.session, "toolCall": {"toolCallId": ident, "title": what, "rawInput": {}},
                "options": [{"optionId": "all", "kind": "allow_always", "name": "Always"}, {"optionId": "yes", "kind": "allow_once", "name": "Once"}, {"optionId": "no", "kind": "reject_once", "name": "No"}]})
            reply = read()
            assert reply["id"] == self.asked and reply["result"]["outcome"]["optionId"] in ("yes", "no"), reply
            if reply["result"]["outcome"]["optionId"] == "no":
                self.update(sessionUpdate="tool_call_update", toolCallId=ident, status="failed")
                return False
        try:
            out, status = perform(what, value), "completed"
        except OSError as error:
            out, status = str(error), "failed"
        self.update(sessionUpdate="tool_call_update", toolCallId=ident, status=status, content=[{"type": "content", "content": {"type": "text", "text": out}}])
        return True

    def prompt(self, ident, text):
        found, tools = directives(self.name, text)
        if "child" in found:
            child = subprocess.Popen([sys.executable, "-c", fake.BEAT, os.path.join(os.environ.get("FAKE_STATE") or "", "child.beat")])
            with open(os.path.join(os.environ["FAKE_STATE"], "child.pid"), "w") as out:
                out.write(str(child.pid))
        time.sleep(float(found.get("sleep") or 0))
        if "hang" in found:
            while True:
                if read().get("method") == "session/cancel":
                    with open(os.path.join(os.environ["FAKE_STATE"], "cancelled"), "w") as out:
                        out.write(self.session)
                    time.sleep(3600)
        if "crash" in found:
            sys.exit("fake crash")
        for word, code, message in (("quota", -32603, "You have hit your usage limit"), ("auth", -32000, "Authentication required"), ("error", -32603, found.get("error"))):
            if word in found:
                return send(id=ident, error={"code": code, "message": "Internal error", "data": {"message": message}})
        if "odd" in found:
            send(id="odd", method="fs/read_text_file", params={"path": "/etc/hosts"})
            assert read()["error"]["code"] == -32601
            send(id="odd-2", method="session/request_permission", params={"sessionId": self.session, "toolCall": {"toolCallId": "x", "kind": "execute", "rawInput": ["rm"]},
                                                                          "options": [{"optionId": "all", "kind": "allow_always"}]})
            assert read()["result"] == {"outcome": {"outcome": "cancelled"}}
            self.update(sessionUpdate="something_new", content=[1])
        if self.server and "nomcp" not in found and tools:
            call_tools(self.server["url"], self.server["headers"][0]["value"].split()[1], tools)
        self.update(sessionUpdate="agent_thought_chunk", content={"type": "text", "text": "Let me think."})
        if not all([self.act(what, value, found) for what, value in found.get("asks", ())]):
            return send(id=ident, result={"stopReason": "cancelled"})
        if "empty" not in found:
            self.say(text if text.startswith("From OpenTeam:") and "told" in os.environ.get("FAKE_CLI", "") else found.get("answer") or f"fake {self.name} answer")
        self.update(sessionUpdate="usage_update", used=1200 * turns(self.session), size=200_000, cost={"amount": 0.01, "currency": "USD"})
        send(id=ident, result={"stopReason": "end_turn", "usage": {"inputTokens": 10, "cachedReadTokens": 5, "outputTokens": 2, "totalTokens": 17}})

    def run(self):
        keeps = json.loads(directives(self.name, "")[0].get("keeps") or '{"resume": {}}')
        while True:
            message = read()
            method, ident, params = message.get("method"), message.get("id"), message.get("params") or {}
            if method == "initialize":
                send(id=ident, result={"protocolVersion": 1, "agentInfo": {"name": self.name, "version": "1.2.3"}, "authMethods": [],
                                       "agentCapabilities": {"loadSession": False, "sessionCapabilities": keeps, "mcpCapabilities": {"http": True}}})
            elif method in ("session/new", "session/resume"):
                if method == "session/resume" and "[[fake lost]]" in os.environ.get("FAKE_CLI", ""):
                    send(id=ident, error={"code": -32002, "message": "Resource not found"})
                    continue
                self.session, self.server = params.get("sessionId") or str(uuid.uuid4()), next(iter(params["mcpServers"]), None)
                send(id=ident, result={"sessionId": self.session, "configOptions": self.options()} if method == "session/new" else {"configOptions": self.options()})
            elif method == "session/set_config_option":
                setattr(self, {"m": "model", "e": "effort"}[params["configId"]], params["value"])
                send(id=ident, result={"configOptions": self.options()})
            elif method == "session/prompt":
                self.prompt(ident, params["prompt"][0]["text"])
