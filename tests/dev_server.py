"""Stand-in for the /api routes with sample rooms, for working on the web page.

    python tests/dev_server.py [--port 8791] [--empty] [--auth]

Nothing is saved. With --auth, open the printed link to sign in.
"""
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

WEB = Path(__file__).resolve().parent.parent / "src" / "crewroom" / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
CODE = "dev"
COOKIE = "crewroom=dev-cookie"

changed = threading.Condition()
rooms, events, requests = {}, [], {}
seq = [0]


def emit(room, kind, data, run=None):
    with changed:
        events.append({"id": len(events) + 1, "room": room, "run": run, "type": kind, "data": data, "at": time.time()})
        rooms[room]["updated_at"] = time.time()
        changed.notify_all()


def message(room, run, sender, kind, text, to=(), summary=None, age=0.0):
    seq[0] += 1
    row = {"seq": seq[0], "room": room, "run": run, "turn": None, "sender": sender, "recipients": list(to),
           "kind": kind, "reply_to": None, "text": text, "at": time.time() - age}
    if summary:
        row["summary"] = summary
    rooms[room]["messages"].append(row)
    emit(room, "message", row, run)


def room(rid, name, origin, project, seats, parent=None, age=0.0):
    rooms[rid] = {"id": rid, "name": name, "origin": origin, "project": project, "parent_room": parent,
                  "updated_at": time.time() - age, "cwd": f"/srv/projects/{project}" if project else None,
                  "seats": seats, "runs": [], "turns": [], "messages": [], "age": age}


def seat(name, harness, model, effort, role="member", write=False, account=None):
    return {"name": name, "harness": harness, "model": model, "effort": effort, "role": role,
            "write": write, "account": account}


def run(rid, state, mode="parallel", ask="", age=60.0, error=None):
    run_id = sum(len(r["runs"]) for r in rooms.values()) + 1
    ended = None if state in ("queued", "running", "needs_input") else time.time() - rooms[rid]["age"]
    rooms[rid]["runs"].append({"id": run_id, "room": rid, "ask": ask, "mode": mode, "state": state,
                               "started": (ended or time.time()) - age, "ended": ended, "error": error})
    return run_id


def turn(rid, run_id, name, state, usage=(0, 0, 0), cost=None, error=None, attempt=1):
    rooms[rid]["turns"].append({
        "id": len(rooms[rid]["turns"]) + 1, "run": run_id, "seat": name, "state": state, "attempt": attempt,
        "usage": {"input": usage[0], "cached": usage[1], "output": usage[2], "cost_usd": cost}, "error": error})


LEAD = seat("lead", "claude", "sonnet", "medium", "lead")
ROOT_CAUSE = """The flaky test is caused by the cache being shared between workers.

Evidence:
- `tests/test_orders.py:41` writes to a fixed key
- `app/cache.py:18` creates one client for the whole process

```python
def key_for(order_id, worker=os.environ.get("WORKER", "0")):
    return f"order:{worker}:{order_id}"
```

Uncertainty: I could not run the suite, so this comes from reading the code only."""

LONG = "\n".join(f"{i}. checked module_{i}.py: no shared state found" for i in range(1, 41))


def sample():
    # A team still working.
    room("r-review", "Review the retry logic in the upload worker", "web", "sample-api",
         [seat("claude", "claude", "opus", "high", "reviewer"), seat("codex", "codex", "gpt-6-luna", "low", "skeptic"),
          seat("gemini", "antigravity", "gemini-4-hydrogen-low", None, "tester")])
    r = run("r-review", "running", "deliberation", age=95)
    message("r-review", r, "human", "ask", "Review the retry logic in the upload worker. Can it send the same file twice?", age=95)
    message("r-review", r, "claude", "answer", "Yes, in one case. `upload.py:88` retries after a timeout without checking whether the first request reached the server.", age=60)
    message("r-review", r, "codex", "note", "Please check whether the server side deduplicates by checksum. If it does, the double send is harmless.", to=["claude"], age=40)
    message("r-review", r, "crewroom", "notice", "gemini: shell access was denied (read-only seat).", age=30)
    turn("r-review", r, "claude", "done", (42100, 30500, 1800), 0.21)
    turn("r-review", r, "codex", "running")
    turn("r-review", r, "gemini", "queued", attempt=2)

    # The lead is waiting for the person.
    room("r-dates", "Add date filtering to the report export", "slack", "sample-web", [LEAD], age=420)
    r = run("r-dates", "needs_input", "parallel", age=80)
    message("r-dates", r, "human", "ask", "Add date filtering to the report export", age=500)
    message("r-dates", r, "lead", "question", "Should the end date be included in the range?\n\nThe current list view excludes it, but the label says \"Up to and including\".", to=["human"], age=420)
    turn("r-dates", r, "lead", "done", (8200, 6000, 210), 0.02)

    # A finished lead conversation with a child team.
    room("r-flaky", "Find out why the order tests are flaky", "web", "sample-api", [LEAD], age=3600)
    r = run("r-flaky", "done", age=240)
    message("r-flaky", r, "human", "ask", "Find out why the order tests are flaky and tell me how to fix it.", age=3900)
    message("r-flaky", r, "lead", "note", "Started a two-seat team to look at this independently.", to=["human"], age=3880)
    message("r-flaky", r, "lead", "answer", ROOT_CAUSE, to=["human"],
            summary="Workers share one cache key. Add the worker number to the key.", age=3600)
    turn("r-flaky", r, "lead", "done", (15400, 11000, 900), 0.06)

    room("r-team", "Order test investigation", "lead", "sample-api",
         [seat("claude", "claude", "haiku", "low"), seat("codex", "codex", "gpt-6-luna", "low", write=True, account="second")],
         parent="r-flaky", age=3700)
    r = run("r-team", "done", "deliberation", age=130)
    message("r-team", r, "lead", "ask", "Why are the order tests flaky? Give file and line evidence.", age=3850)
    message("r-team", r, "claude", "answer", "First guess: test ordering. I have not confirmed it.\nLooking at fixtures next.", age=3820)
    message("r-team", r, "codex", "answer", "Modules checked so far:\n" + LONG, age=3800)
    message("r-team", r, "claude", "answer", "Revised after reading codex: the shared cache key is the cause (`app/cache.py:18`).", age=3720)
    message("r-team", r, "claude", "digest", "Digest: the cause is a shared cache key; the fix is a per-worker prefix.", age=3700)
    turn("r-team", r, "claude", "done", (30000, 21000, 700), 0.04)
    turn("r-team", r, "codex", "done", (51000, 0, 2400))

    # A run that failed.
    room("r-limit", "Summarize the open TODO comments", "mcp", None,
         [seat("codex", "codex", "gpt-6-luna", "low"), seat("claude", "claude", "haiku", "low")], age=90000)
    r = run("r-limit", "failed", age=12, error="codex: usage limit reached. It was not retried.")
    message("r-limit", r, "human", "ask", "Summarize the open TODO comments.", age=90020)
    message("r-limit", r, "claude", "refused", "I cannot summarize them: no working folder was given.", age=90005)
    turn("r-limit", r, "codex", "failed", error="quota: usage limit reached")
    turn("r-limit", r, "claude", "done", (900, 0, 40), 0.001)


def reply(rid, run_id):
    """Pretend the lead answers a moment later."""
    time.sleep(4)
    with changed:
        current = rooms[rid]["runs"][-1]
        if current["id"] != run_id or current["state"] != "running":
            return
        who = rooms[rid]["seats"][0]["name"]
        current.update(state="done", ended=time.time())
        rooms[rid]["turns"][-1].update(state="done", usage={"input": 1200, "output": 80, "cost_usd": 0.003})
    message(rid, run_id, who, "answer", "Sample reply from the stand-in server.\n```\nok\n```", to=["human"])
    emit(rid, "run", {"run": run_id, "state": "done"}, run_id)


def start(rid, text):
    who = rooms[rid]["seats"][0]["name"]
    last = rooms[rid]["runs"][-1] if rooms[rid]["runs"] else None
    if last and last["state"] == "needs_input":
        run_id = last["id"]
        last["state"] = "running"
    else:
        run_id = run(rid, "running", age=0)
    message(rid, run_id, "human", "ask", text)
    turn(rid, run_id, who, "running")
    emit(rid, "run", {"run": run_id, "state": "running"}, run_id)
    threading.Thread(target=reply, args=(rid, run_id), daemon=True).start()
    return {"room": rid, "run": run_id}


def summary(r):
    last = r["runs"][-1] if r["runs"] else {}
    return {"id": r["id"], "name": r["name"], "origin": r["origin"], "project": r["project"],
            "state": last.get("state"), "ask": last.get("ask"), "seats": [s["name"] for s in r["seats"]],
            "parent_room": r["parent_room"], "updated_at": r["updated_at"]}


class Handler(BaseHTTPRequestHandler):
    auth = False

    def log_message(self, *args):
        pass

    def send(self, status, body, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'self'")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", f"{cookie}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(data)

    def error(self, status, code, text, **extra):
        self.send(status, {"error": {"code": code, "message": text, **extra}})

    def allowed(self):
        if not self.auth or COOKIE in self.headers.get("Cookie", ""):
            return True
        self.error(401, "unauthorized", "Not signed in.", next="Run crewroom open.")
        return False

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if not url.path.startswith("/api/"):
            file = WEB / ("index.html" if url.path == "/" else url.path.lstrip("/"))
            if file.parent != WEB or not file.is_file():
                return self.error(404, "not_found", "No such file.")
            return self.send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))
        if not self.allowed():
            return
        if url.path == "/api/events":
            return self.stream(query)
        if url.path == "/api/state":
            return self.send(200, {
                "version": "dev", "me": {"scope": "web"},
                "projects": [{"name": "sample-api"}, {"name": "sample-web"}],
                "harnesses": {"claude": {"ok": True, "version": "2.0"}, "codex": {"ok": True, "version": "1.0"},
                              "antigravity": {"ok": False, "version": None, "reason": "not signed in"}},
                "limits": {}, "usage_today": {"runs": len(rooms), "input": 148800, "output": 6130, "cost_usd": 0.33}})
        if url.path == "/api/models":
            return self.send(200, {})
        if url.path == "/api/rooms":
            return self.send(200, [summary(r) for r in rooms.values()])
        r = rooms.get(unquote(url.path.removeprefix("/api/rooms/")))
        if not r:
            return self.error(404, "not_found", "No such room.")
        with changed:
            body = {"room": {**summary(r), "cwd": r["cwd"]}, "seats": r["seats"], "runs": r["runs"],
                    "turns": r["turns"], "messages": r["messages"],
                    "children": [summary(c) for c in rooms.values() if c["parent_room"] == r["id"]],
                    "last_event": len(events)}
        self.send(200, body)

    def stream(self, query):
        last = self.headers.get("Last-Event-ID") or query.get("after")
        last = int(last) if last and last.isdigit() else len(events)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            while True:
                with changed:
                    if last >= len(events):
                        changed.wait(15)
                    batch = events[last:]
                for e in batch:
                    if not query.get("room") or query["room"] == e["room"]:
                        self.wfile.write(f"id: {e['id']}\nevent: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())
                    last = e["id"]
                if not batch:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except OSError:
            pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self.error(400, "bad_json", "The request is not JSON.")
        path = urlparse(self.path).path
        if path == "/api/session":
            if body.get("code") != CODE:
                return self.error(401, "bad_code", "That link has expired.")
            return self.send(200, {"ok": True}, cookie=COOKIE)
        if not self.allowed():
            return
        key = body.get("request_id")
        if not key:
            return self.error(400, "invalid", "request_id is required.")
        if key in requests:
            return self.send(200, requests[key])
        parts = path.strip("/").split("/")
        if path == "/api/tasks":
            rid = f"r-new{len(rooms)}"
            room(rid, body["text"].split("\n")[0][:80], "web", body.get("project"), [dict(LEAD)])
            result = start(rid, body["text"])
        elif len(parts) == 4 and parts[:2] == ["api", "rooms"] and unquote(parts[2]) in rooms:
            rid = unquote(parts[2])
            last = rooms[rid]["runs"][-1]
            if parts[3] == "say":
                if last["state"] in ("queued", "running"):  # joins the active run
                    message(rid, last["id"], "human", "ask", body["text"])
                    result = {"room": rid, "run": last["id"]}
                else:
                    result = start(rid, body["text"])
            else:
                if last["state"] not in ("queued", "running", "needs_input"):
                    return self.error(409, "idle", "Nothing is running in this room.")
                last.update(state="cancelled", ended=time.time())
                for t in rooms[rid]["turns"]:
                    if t["state"] in ("queued", "running"):
                        t["state"] = "cancelled"
                emit(rid, "run", {"run": last["id"], "state": "cancelled"}, last["id"])
                result = {"room": rid, "run": last["id"]}
        else:
            return self.error(404, "not_found", "No such route.")
        requests[key] = result
        self.send(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--empty", action="store_true", help="start with no rooms")
    parser.add_argument("--auth", action="store_true", help="require the sign-in link")
    args = parser.parse_args()
    if not args.empty:
        sample()
    Handler.auth = args.auth
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    link = f"http://127.0.0.1:{args.port}/" + (f"#code={CODE}" if args.auth else "")
    print(link, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
