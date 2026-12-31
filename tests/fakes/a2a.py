"""A stand-in for an agent on another computer that speaks A2A, version 1.0 or 0.3. It runs in the test itself.

What it does stands in the text: "ask" waits for an answer, "slow" works for a while, "fail", "sign" and "away" (a redirect)."""
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class A2AServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, old=False, key=None, card=None):
        super().__init__(("127.0.0.1", 0), Handler)
        self.old, self.key, self.card, self.tasks, self.heard, self.keys = old, key, card or {}, {}, [], []
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.shutdown()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, status=200, **headers):
        data = json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(data)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        self.server.keys.append(self.headers.get("X-Api-Key"))
        if self.server.key and self.headers.get("X-Api-Key") != self.server.key:
            self.reply({}, 401)
        return not self.server.key or self.headers.get("X-Api-Key") == self.server.key

    def do_GET(self):
        if not self.allowed():
            return
        if not self.path.startswith("/.well-known/agent-card.json"):
            return self.reply({}, 404)
        at = f"{self.server.url}/rpc"
        self.reply({"name": "Fake", **({"url": at, "protocolVersion": "0.3.0"} if self.server.old else {
            "supportedInterfaces": [{"url": at, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}]}), **self.server.card})

    def do_POST(self):
        call = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.allowed():
            return
        old, params = self.server.old, call["params"]
        assert old or self.headers["A2A-Version"] == "1.0"
        method = call["method"] if not old else {"message/send": "SendMessage", "tasks/get": "GetTask", "tasks/cancel": "CancelTask"}[call["method"]]
        self.server.heard.append((method, params))
        if method == "SendMessage":
            message = params["message"]
            text = message["parts"][0]["text"]
            if "away" in text:
                return self.reply({}, 307, Location="http://127.0.0.1:9/steal")
            task = self.server.tasks.get(message.get("taskId"))
            if task:
                task.update(self.state("completed"), artifacts=[self.artifact(f"you said {text}")])
            else:
                task = {"id": str(uuid.uuid4()), "contextId": message.get("contextId") or str(uuid.uuid4()), "artifacts": [], **({"kind": "task"} if old else {})}
                self.server.tasks[task["id"]] = task
                word = next((w for w in ("ask", "slow", "fail", "sign") if w in text), None)
                task.update(self.state({"ask": "input-required", "slow": "working", "fail": "failed", "sign": "auth-required"}.get(word, "completed"),
                                       {"ask": "Which one?", "slow": "Reading", "fail": "no luck", "sign": "Open the page"}.get(word)))
                if not word:
                    task["artifacts"] = [self.artifact("remote answer")]
            return self.reply({"jsonrpc": "2.0", "id": call["id"], "result": task if old else {"task": task}})
        task = self.server.tasks[params["id"]]
        if method == "GetTask" and "hold" not in json.dumps(self.server.heard[0]):
            task.update(self.state("completed"), artifacts=[self.artifact("slow answer")])
        self.reply({"jsonrpc": "2.0", "id": call["id"], "result": task})

    def state(self, name, text=None):
        said = {"message": {"role": "agent", "messageId": "m", "parts": [{"text": text}]}} if text else {}
        return {"status": {"state": name if self.server.old else "TASK_STATE_" + name.upper().replace("-", "_"), **said}}

    @staticmethod
    def artifact(text):
        return {"artifactId": str(uuid.uuid4()), "parts": [{"text": text}]}
