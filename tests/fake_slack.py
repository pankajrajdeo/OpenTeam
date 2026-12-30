"""A stand-in for Slack on 127.0.0.1: the Web API methods the bot uses and one Socket Mode WebSocket.

The real slack_sdk talks to it, so requests, acknowledgements and reconnecting are exercised as they are.
"""
import base64
import hashlib
import json
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

TEAM, USER, CHANNEL, BOT = "T1", "U1", "D1", "UBOT"


class FakeSlack:
    def __init__(self):
        self.messages, self.calls, self.acks, self.fail = [], [], [], {}
        self.sockets, self.connections, self.clock = [], 0, time.time()
        self.private, self.uploads, self.shared, self.files, self.whispers = {}, {}, [], {}, []
        self.lock = threading.RLock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), type("Handler", (_Handler,), {"slack": self}))
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.drop()
        self.server.shutdown()
        self.server.server_close()

    # What a person does.
    def write(self, text, thread=None, user=USER, channel=CHANNEL, **more):
        """A person's message as the event Slack sends for it. It is not delivered yet."""
        event = {"type": "message", "user": user, "text": text, "ts": self.stamp(), "team": TEAM, **more}
        if thread:
            event["thread_ts"] = thread
        with self.lock:
            self.messages.append({**event, "channel": channel})
        return {"type": "event_callback", "team_id": TEAM, "event_id": f"Ev{event['ts']}",
                "event": {**event, "channel": channel, "channel_type": "im"}}

    def push(self, payload):
        """Send an event over every open socket, as one envelope."""
        envelope = {"type": "events_api", "envelope_id": f"env-{time.time_ns()}", "payload": payload}
        for sock in list(self.sockets):
            _send(sock, json.dumps(envelope))
        return envelope["envelope_id"]

    def attach(self, name, data, mimetype="text/plain"):
        """A file that a person attaches to a message: the entry of its `files`."""
        ident = f"F{len(self.files) + 1}"
        self.files[f"/files/{ident}"] = (mimetype, data)
        return {"id": ident, "name": name, "size": len(data), "mimetype": mimetype, "url_private_download": f"{self.url}/files/{ident}"}

    def press(self, message, value, user=USER):
        """A person presses a button of one of our messages, as the payload Slack sends for it."""
        return {"type": "block_actions", "user": {"id": user, "team_id": TEAM}, "team": {"id": TEAM},
                "channel": {"id": message["channel"]}, "actions": [{"value": value, "action_id": "a"}],
                "message": {"ts": message["ts"], **({"thread_ts": message["thread_ts"]} if "thread_ts" in message else {})}}

    def buttons(self, message):
        return {e["text"]["text"]: e["value"] for b in message.get("blocks") or [] if b["type"] == "actions" for e in b["elements"]}

    def drop(self):
        for sock in list(self.sockets):
            try:
                sock.shutdown(2)
            except OSError:
                pass

    def stamp(self):
        with self.lock:
            self.clock = max(self.clock + 0.001, time.time())
            return f"{self.clock:.6f}"

    def from_bot(self, thread=None):
        return [m["text"] for m in self.messages if m.get("bot_id") and (not thread or m.get("thread_ts") == thread)]

    # What Slack answers.
    def call(self, method, args):
        with self.lock:
            self.calls.append((method, args))
            failures = self.fail.get(method)
            failure = failures.pop(0) if failures else None
            if failure not in (None, "lost"):
                return {"ok": False, "error": failure}
            answer = getattr(self, "do_" + method.replace(".", "_"))(args)
            return failure or {"ok": True, **answer}       # "lost": done, but the answer never arrives

    def do_auth_test(self, args):
        return {"team_id": TEAM, "team": "Sample", "user": "openteam", "user_id": BOT, "bot_id": "B1"}

    def do_apps_connections_open(self, args):
        return {"url": self.url.replace("http", "ws") + "/socket?ticket=1"}

    def do_users_conversations(self, args):
        return {"channels": [{"id": i, "name": n} for i, n in self.private.items()]}

    def do_chat_postEphemeral(self, args):
        self.whispers.append((args["user"], args["text"]))
        return {}

    def do_files_getUploadURLExternal(self, args):
        ident = f"U{len(self.uploads) + 1}"
        self.uploads[ident] = {"name": args["filename"], "length": int(args["length"])}
        return {"upload_url": f"{self.url}/upload/{ident}", "file_id": ident}

    def do_files_completeUploadExternal(self, args):
        found = args["files"]
        for one in json.loads(found) if isinstance(found, str) else found:
            self.shared.append({**self.uploads[one["id"]], "channel": args.get("channel_id"), "thread": args.get("thread_ts")})
        return {"files": []}

    def do_chat_postMessage(self, args):
        row = {"type": "message", "user": BOT, "bot_id": "B1", "team": TEAM, "ts": self.stamp(), "text": args["text"],
               "channel": args["channel"], "args": args}
        if args.get("blocks"):
            row["blocks"] = self.blocks(args["blocks"])
        if args.get("thread_ts"):
            row["thread_ts"] = args["thread_ts"]
        if args.get("metadata"):
            meta = args["metadata"]
            row["metadata"] = json.loads(meta) if isinstance(meta, str) else meta
        self.messages.append(row)
        return {"ts": row["ts"], "channel": row["channel"]}

    def do_chat_update(self, args):
        row = next(m for m in self.messages if m["ts"] == args["ts"])
        row["text"] = args["text"]
        row["blocks"] = self.blocks(args.get("blocks"))
        row.setdefault("edits", []).append((time.time(), args["text"]))
        return {"ts": args["ts"]}

    @staticmethod
    def blocks(value):
        return json.loads(value) if isinstance(value, str) else value or []

    def do_reactions_add(self, args):
        return {}

    def do_conversations_history(self, args):
        rows = []
        for m in self.messages:
            if m["channel"] == args["channel"] and m.get("thread_ts", m["ts"]) == m["ts"]:
                replies = [r["ts"] for r in self.messages if r.get("thread_ts") == m["ts"]]
                rows.append({**self.shown(m, args), **({"latest_reply": replies[-1], "thread_ts": m["ts"]} if replies else {})})
        rows = [m for m in rows if float(m["ts"]) > float(args.get("oldest") or 0)]
        return {"messages": rows[::-1][:int(args["limit"])]}

    def do_conversations_replies(self, args):
        return {"messages": [self.shown(m, args) for m in self.messages
                             if m["ts"] == args["ts"] or m.get("thread_ts") == args["ts"]
                             and float(m["ts"]) > float(args.get("oldest") or 0)]}

    @staticmethod
    def shown(m, args):
        hidden = {"channel", "args", "edits"} | (set() if args.get("include_all_metadata") else {"metadata"})
        return {k: v for k, v in m.items() if k not in hidden}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    slack = None

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/upload/"):
            self.slack.uploads[self.path.rsplit("/", 1)[1]]["data"] = body
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"OK")
            return
        body = body.decode()
        args = json.loads(body) if "json" in self.headers.get("Content-Type", "") else dict(parse_qsl(body))
        answer = self.slack.call(self.path.rsplit("/", 1)[1], args)
        if answer == "lost":
            self.close_connection = True
            return
        data = json.dumps(answer).encode()
        self.send_response(429 if answer.get("error") == "ratelimited" else 200)
        if answer.get("error") == "ratelimited":
            self.send_header("Retry-After", "1")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/files/"):
            signed = self.headers.get("Authorization", "").startswith("Bearer xoxb-")
            kind, data = self.slack.files[urlparse(self.path).path] if signed else ("text/html", b"<html>Sign in")
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())
        self.end_headers()
        self.close_connection = True
        sock = self.connection
        time.sleep(0.05)
        _send(sock, json.dumps({"type": "hello", "num_connections": 1}))
        self.slack.sockets.append(sock)
        self.slack.connections += 1
        try:
            while True:
                opcode, data = self.frame()
                if opcode == 9:
                    _send(sock, data, 10)
                elif opcode == 1:
                    self.slack.acks.append(json.loads(data)["envelope_id"])
                elif opcode == 8:
                    break
        except (OSError, struct.error, IndexError):
            pass
        finally:
            self.slack.sockets.remove(sock)

    def frame(self):
        first, size = self.rfile.read(2)
        size &= 127
        if size == 126:
            size = struct.unpack(">H", self.rfile.read(2))[0]
        mask = self.rfile.read(4)
        return first & 15, bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size)))


def _send(sock, data, opcode=1):
    data = data.encode() if isinstance(data, str) else data
    head = bytes([128 | opcode]) + (bytes([len(data)]) if len(data) < 126 else b"\x7e" + struct.pack(">H", len(data)))
    try:
        sock.sendall(head + data)
    except OSError:
        pass
