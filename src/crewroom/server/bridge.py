"""`crewroom stdio`: what an MCP client starts. Forwards JSON-RPC lines to the daemon and outlives its restarts."""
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


def _token() -> str:
    own = os.environ.get("CREWROOM_TOKEN")  # set for a seat
    if own:
        return own
    try:
        return (config.home() / "token").read_text().strip()
    except OSError:
        return ""


def _post(message: dict, timeout: float) -> dict | None:
    request = urllib.request.Request(config.url() + "/mcp", json.dumps(message).encode(), {
        "Content-Type": "application/json", "Authorization": f"Bearer {_token()}"})
    # no proxy: this never leaves the machine
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as answer:
        return json.loads(answer.read() or b"null")


def _problem(message: dict, code: str, text: str, next_step: str) -> dict:
    body = json.dumps({"error": {"code": code, "message": text, "next": next_step}})
    if message["method"] == "tools/call":
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"content": [{"type": "text", "text": body}], "isError": True}}
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": text}}


def _local(message: dict) -> dict | None:
    """What a client asks at its start, answered here so that it does not drop the server."""
    scope = "seat" if os.environ.get("CREWROOM_TOKEN") else "owner"
    result = {"initialize": lambda: mcp.initialize(scope, message["params"]), "ping": dict,
              "tools/list": lambda: {"tools": mcp.TOOLS[scope]}}.get(message["method"])
    return {"jsonrpc": "2.0", "id": message["id"], "result": result()} if result else None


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
        return local or _problem(message, "internal", f"{type(error).__name__}: {error}", "Run `crewroom doctor`.")


def _forward(message: dict, params: dict, local: dict | None) -> dict:
    if message["method"] == "tools/call":
        params["_meta"] = {**(params.get("_meta") or {}), "crewroom/cwd": os.getcwd(),
                           "crewroom/request_id": uuid.uuid4().hex}  # the same for every retry below
    end, pause = None, 0.2
    while True:
        try:
            return _post(message, QUICK_S if local else CALL_S)
        except urllib.error.HTTPError as error:
            if local:
                return local
            if error.code == 401:
                return _problem(message, "unauthorized", "The daemon does not accept this token.", "Run `crewroom doctor`.")
            try:
                text = json.loads(error.read())["error"]["message"]
            except (ValueError, KeyError, TypeError):
                text = f"HTTP {error.code}"
            return _problem(message, "http_error", text, "Run `crewroom doctor`.")
        except AWAY as error:
            if local:
                return local
            end = end or time.monotonic() + RETRY_S
            if time.monotonic() + pause > end:
                return _problem(message, "daemon_away", f"The Crewroom daemon does not answer: {error}",
                                "Run `crewroom doctor`. Rooms are saved; nothing is lost.")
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
    threads = []
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not valid JSON"}})
            continue
        for one in message if isinstance(message, list) else [message]:
            if not isinstance(one, dict) or not isinstance(one.get("method"), str) or one.get("id") is None:
                continue  # a notification, or an answer to something never asked
            # one thread each: a ping is answered while another call waits for a team
            thread = threading.Thread(target=lambda m=one: _write(answer(m)), daemon=True)
            thread.start()
            threads = [t for t in threads if t.is_alive()] + [thread]
    for thread in threads:
        thread.join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
