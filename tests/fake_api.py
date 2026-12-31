"""A stand-in for the daemon's /api, for the tests of the chat apps."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class FakeApi:
    """Rooms, runs and deliveries as docs/INTERNALS.md describes them. The test plays the agents."""

    def __init__(self, door="slack"):
        self.door = door
        self.rooms, self.deliveries, self.posts, self.done, self.refuse, self.down = {}, [], [], {}, None, False
        self.waiting = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                status, reply = api.handle(self.command, self.path, body, self.headers.get("Authorization"))
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def handle(self, method, path, body, auth):
        url = urlparse(path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        parts = url.path.strip("/").split("/")[1:]
        if self.down:
            return 503, {"error": {"message": "starting"}}
        if auth != f"Bearer {self.door}-secret":
            return 401, {"error": {"code": "no_token", "message": "No valid token."}}
        if method == "POST":
            if body["request_id"] in self.done:
                return 200, self.done[body["request_id"]]
            if self.refuse and parts[0] != "deliveries":
                return 429, {"error": self.refuse}
            self.posts.append((url.path, body))
            reply = self.done[body["request_id"]] = self.act(parts, body)
            return 200, reply
        if parts == ["state"]:
            return 200, {"projects": [{"name": "my-app"}, {"name": "docs"}]}
        if parts == ["deliveries"]:
            return 200, [{**d, "origin_ref": self.rooms[d["room"]]["origin_ref"]} for d in self.deliveries if d["state"] == "pending"]
        if parts == ["rooms"]:
            return 200, [self.short(r) for r in self.rooms.values()]
        if parts == ["thread"]:
            rooms = [self.short(r) for r in self.rooms.values() if query["origin_ref"] == r["origin_ref"]]
            return 200, {"rooms": rooms, "waiting": any(r["state"] == "needs_input" for r in rooms),
                         "members": ["claude", "codex", "antigravity"]}
        if parts == ["waiting"]:
            return 200, list(self.waiting)
        room = self.rooms.get(parts[1])
        if not room:
            return 404, {"error": {"code": "not_found", "message": "No such room."}}
        return 200, {"room": self.short(room), "seats": room["seats"], "runs": room["runs"], "turns": room["turns"], "messages": [],
                     "children": [self.short(r) for r in self.rooms.values() if r["parent_room"] == parts[1]]}

    def act(self, parts, body):
        if parts == ["waiting"]:            # a colleague's message is kept for the person
            item = {"id": len(self.waiting) + 1, "kind": "colleague", "state": "waiting", "who": body["who"], "text": body["text"],
                    "channel": body["channel"], "names": body.get("names") or []}
            self.waiting.append(item)
            return item
        if parts == ["thread"]:
            old = [r["id"] for r in self.rooms.values() if r["origin_ref"] == body["origin_ref"]]
            if old:
                return self.act(["rooms", old[0], "say"], body)
            room = self.room(body["origin_ref"], project=body.get("project"), name=body["text"][:40])
            return {"room": room, "run": self.start(room)}
        if parts[0] == "deliveries":
            d = next(d for d in self.deliveries if str(d["id"]) == parts[1])
            d.update(state=body["state"], remote_id=body.get("remote_id"), error=body.get("error"))
            if body.get("remote_id") and not self.rooms[d["room"]]["origin_ref"]:
                self.rooms[d["room"]]["origin_ref"] = body["remote_id"]
            return {}
        room = self.rooms[parts[1]]
        if parts[2] == "cancel":
            self.set(parts[1], "cancelled", "result", "Stopped.")
        elif room["runs"][-1]["state"] == "needs_input":
            self.set(parts[1], "running")
        elif room["runs"][-1]["state"] != "running":
            self.start(parts[1])
        return {"room": parts[1], "run": room["runs"][-1]["id"]}

    def room(self, origin_ref, parent=None, project=None, name="room"):
        rid = f"r{len(self.rooms) + 1}"
        self.rooms[rid] = {"id": rid, "origin_ref": origin_ref, "parent_room": parent, "project": project, "name": name,
                           "runs": [], "turns": [], "seats": []}
        return rid

    def start(self, rid, *seats):
        room = self.rooms[rid]
        run = len(room["runs"]) + 1
        room["runs"].append({"id": run, "state": "running", "started": time.time()})
        room["seats"] = [{"name": s, "harness": "codex", "model": "m1"} for s in seats or ["lead"]]
        room["turns"] += [{"run": run, "seat": s, "state": "running"} for s in seats or ["lead"]]
        return run

    def set(self, rid, state, kind=None, text=None):
        """The run reaches a state, and maybe queues a post, as the scheduler does."""
        self.rooms[rid]["runs"][-1]["state"] = state
        for turn in self.rooms[rid]["turns"]:
            turn["state"] = "running" if state == "running" else "done"
        if kind:
            self.deliver(rid, kind, text)

    def deliver(self, rid, kind, text):
        self.deliveries.append({"id": len(self.deliveries) + 1, "room": rid, "run": 1, "kind": kind, "text": text,
                                "state": "pending"})
        return self.deliveries[-1]

    def short(self, r):
        return {**{k: r[k] for k in ("id", "name", "project", "origin_ref", "parent_room")}, "origin": self.door,
                "state": r["runs"][-1]["state"] if r["runs"] else None, "seats": []}

    def bodies(self, end):
        return [body for path, body in self.posts if path.endswith(end)]

    def said(self, rid, sender, text):
        self.deliver(rid, "said", text).update(sender=sender, harness="codex")
