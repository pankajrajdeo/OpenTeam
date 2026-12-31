"""`openteam stdio`: what an MCP client starts. Forwards JSON-RPC lines to the daemon and outlives its restarts."""
from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

from ..system import config
from . import mcp

RETRY_S = 40      # how long a call is retried while the daemon is away
CALL_S = 330      # longer than the longest wait a tool allows
QUICK_S = 5       # for what can be answered here as well
AWAY = (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError)

_out = threading.Lock()
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open      # no proxy: this never leaves the machine


def _token() -> str:
    own = os.environ.get("OPENTEAM_TOKEN")  # set for a seat
    if own:
        return own
    try:
        return (config.home() / "token").read_text().strip()
    except OSError:
        return ""


def _post(message: dict, timeout: float, token: str) -> dict | None:
    request = urllib.request.Request(config.url() + "/mcp", json.dumps(message).encode(), {
        "Content-Type": "application/json", "Authorization": f"Bearer {token}",
        **(mcp.mirrored(message) if mcp.modern(message) else {})})
    with _open(request, timeout=timeout) as answer:
        return json.loads(answer.read() or b"null")


def _problem(message: dict, code: str, text: str, next_step: str) -> dict:
    body = json.dumps({"error": {"code": code, "message": text, "next": next_step}})
    if message["method"] == "tools/call":
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"content": [{"type": "text", "text": body}], "isError": True, "resultType": "complete"}}
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": text}}


def _local(message: dict) -> dict | None:
    """What a client asks at its start, answered here so that it does not drop the server."""
    scope = "seat" if os.environ.get("OPENTEAM_TOKEN") else "owner"
    if mcp.modern(message):
        known = {"server/discover": lambda: mcp.discover(scope), "tools/list": lambda: {"tools": mcp.TOOLS[scope], **mcp.CACHE}}
    else:
        known = {"initialize": lambda: mcp.initialize(scope, message["params"]), "ping": dict, "tools/list": lambda: {"tools": mcp.TOOLS[scope]}}
    result = known.get(message["method"])
    if not result:
        return None
    return {"jsonrpc": "2.0", "id": message["id"], "result": mcp.stamped(result()) if mcp.modern(message) else result()}


def answer(message: dict) -> dict:
    """Always an answer: a client that gets none hangs or drops the server."""
    params = message["params"] = message.get("params") or {}
    if not isinstance(params, dict):
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32602, "message": "params must be an object"}}
    local = _local(message)
    try:
        return _forward(message, params, local)
    except config.ConfigError as error:
        return local or _problem(message, "bad_config", str(error), f"Correct {config.path()}, then try again.")
    except Exception as error:
        return local or _problem(message, "internal", f"{type(error).__name__}: {error}", "Run `openteam doctor`.")


def _forward(message: dict, params: dict, local: dict | None) -> dict:
    if message["method"] == "tools/call":
        params["_meta"] = {**(params.get("_meta") or {}), "openteam/cwd": os.getcwd(),
                           "openteam/request_id": uuid.uuid4().hex}  # the same for every retry below
    end, pause = None, 0.2
    while True:
        token = _token()
        try:
            return _post(message, QUICK_S if local else CALL_S, token)
        except urllib.error.HTTPError as error:
            try:
                said = json.loads(error.read())
            except ValueError:
                said = None
            if isinstance(said, dict) and said.get("jsonrpc"):   # the daemon's own answer to a request it refuses
                return said
            if local:
                return local
            if error.code == 401 and _token() != token:   # the daemon's first start wrote it a moment ago
                continue
            if error.code == 401:
                return _problem(message, "unauthorized", "The daemon does not accept this token.", "Run `openteam doctor`.")
            try:
                text = said["error"]["message"]
            except (KeyError, TypeError):
                text = f"HTTP {error.code}"
            return _problem(message, "http_error", text, "Run `openteam doctor`.")
        except AWAY as error:
            if local:
                return local
            end = end or time.monotonic() + RETRY_S
            if time.monotonic() + pause > end:
                return _problem(message, "daemon_away", f"The OpenTeam daemon does not answer: {error}",
                                "Run `openteam doctor`. Conversations are saved; nothing is lost.")
            time.sleep(pause)
            pause = min(pause * 1.6, 3)


def _write(reply) -> None:
    with _out:
        try:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
        except (OSError, ValueError):
            os._exit(0)  # the client is gone


def main() -> int:
    threads, cancelled = [], set()

    def serve(message: dict) -> None:
        reply = answer(message)
        if not (mcp.modern(message) and str(message["id"]) in cancelled):   # nothing more is sent for a cancelled request
            _write(reply)

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not valid JSON"}})
            continue
        for one in message if isinstance(message, list) else [message]:
            if isinstance(one, dict) and one.get("method") == "notifications/cancelled" and isinstance(one.get("params"), dict):
                cancelled.add(str(one["params"].get("requestId")))
            if not isinstance(one, dict) or not isinstance(one.get("method"), str) or one.get("id") is None:
                continue  # a notification, or an answer to something never asked
            # one thread each: a ping is answered while another call waits for a team
            thread = threading.Thread(target=serve, args=(one,), daemon=True)
            thread.start()
            threads = [t for t in threads if t.is_alive()] + [thread]
    for thread in threads:
        thread.join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
