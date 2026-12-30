"""Tool servers (MCP) of the person, such as an issue tracker or a database, that a member of the crew may use.

They are added on the page, on the computer itself, or as [mcp.NAME] in config.toml. A member gets only those that were given to it:
  - one marked `free` ("it only looks things up") everywhere and without asking,
  - any other only where the member may change things: each call waits for the person's yes under "Ask me first".
The commands, addresses and keys are never shown to an agent, a chat app or a phone.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request

from .. import __version__
from ..system import config
from ..system.routes import route
from . import signin

PER_MEMBER = 12
TRY_S = 25
OURS = ("room", "crewroom")
# All that a program gets of the environment besides what the person gave it. The keys of a login are in the environment of a turn.
PASSED = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY",
          "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")
ONLY = "import os, sys; keep = sys.argv[1].split(','); os.execvpe(sys.argv[2], sys.argv[2:], {k: v for k, v in os.environ.items() if k in keep})"


def _refuse(code: str, message: str, status: int = 400, **more):
    from ..engine.core import Refused
    return Refused(code, message, status, **more)


def known() -> dict[str, dict]:
    """Every tool server by name, without those that cannot be read."""
    out = {}
    for name, entry in config.load()["mcp"].items():
        try:
            out[name] = checked(name, entry)
        except Exception:      # a slip in config.toml must not stop a turn
            continue
    return out


def _pairs(value, what: str, key: str) -> dict:
    if not isinstance(value or {}, dict) or len(value or {}) > 30:
        raise _refuse("invalid", f"`{what}` must be a table of names and values.")
    out = {str(k).strip(): str(v) for k, v in (value or {}).items()}
    for name, text in out.items():
        if not re.fullmatch(key, name) or re.search(r"[\r\n\x00]", text) or len(text) > 8000:
            raise _refuse("invalid", f"Check {name!r} in `{what}`.")
    return out


def checked(name, entry) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", str(name)) or name in OURS:
        raise _refuse("bad_name", "The name has up to 24 small letters, digits, - and _, begins with a letter, and is not `room`.")
    if not isinstance(entry, dict):
        raise _refuse("invalid", "A tool server has a `url` or a `command`.")
    out = {"free": entry.get("free") is True, "about": str(entry.get("about") or "").strip().replace("\n", " ")[:200]}
    if entry.get("url"):
        url = str(entry["url"]).strip()
        if not re.fullmatch(r"https?://[^\s\"'<>\\]{1,2000}", url):
            raise _refuse("invalid", "The address begins with https:// or http://.")
        if url.startswith("http://") and not re.match(r"http://(127\.0\.0\.1|localhost|\[::1\])[:/]", url + "/"):
            raise _refuse("invalid", "Without encryption only an address on this computer is taken. Use https://.")
        return {**out, "url": url, "headers": _pairs(entry.get("headers"), "headers", r"[A-Za-z0-9-]{1,80}")}
    command, args = str(entry.get("command") or "").strip(), entry.get("args") or []
    if not command or not isinstance(args, list) or len(args) > 60 or any(not isinstance(a, str) or "\x00" in a for a in args):
        raise _refuse("invalid", "Give the address of the tool server, or the command that starts it.")
    return {**out, "command": command, "args": args, "env": _pairs(entry.get("env"), "env", r"[A-Za-z_][A-Za-z0-9_]{0,80}")}


def check(names) -> list[str]:
    """The tool servers given to a member."""
    if not isinstance(names, list) or len(names) > PER_MEMBER:
        raise _refuse("invalid", f"`tools` must be a list of at most {PER_MEMBER} names.")
    here = known()
    for name in names:
        if name not in here:
            raise _refuse("unknown_tool", f"There is no tool server {name!r}.", allowed=list(here))
    return list(dict.fromkeys(names))


def of_seat(names, *, write: bool, asks: bool, lasts: float = 0) -> tuple[dict[str, dict], dict[str, str]]:
    """(those that a member gets in a turn of `lasts` seconds, each with `ask`; why it does not get the others)."""
    here, given, withheld = known(), {}, {}
    for name in (n for n in names or [] if n in here):
        entry = here[name]
        if not entry["free"] and not write:
            withheld[name] = "you may only read here"
            continue
        key = signin.header(name, entry, lasts)
        if key is None:
            withheld[name] = "the person must sign in to it again, in Settings, Tools"
            continue
        given[name] = {**entry, "ask": asks and not entry["free"], **({"headers": {**entry["headers"], **key}} if key else {})}
    return given, withheld


def start(entry: dict) -> list[str]:
    """The command line that starts a program with only those variables. Their names are in it, never what they hold."""
    return [sys.executable, "-I", "-S", "-c", ONLY, ",".join([*PASSED, *entry["env"]]), entry["command"], *entry["args"]]


def as_json(entry: dict) -> dict:
    """The entry as the CLIs write it in their own files."""
    if "url" in entry:
        return {"type": "http", "url": entry["url"], **({"headers": entry["headers"]} if entry["headers"] else {})}
    command, *args = start(entry)
    return {"command": command, "args": args, **({"env": entry["env"]} if entry["env"] else {})}


# ---- is it there, and what can it do ----------------------------------------------------------------

HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "crewroom", "version": __version__}}


def _over_http(entry: dict) -> list[dict]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "crewroom", **entry["headers"]}

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):     # a key goes only to the address that the person gave
            return None
    opener = urllib.request.build_opener(Stay)

    def call(method, params=None, ident=None):
        body = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {}), **({"id": ident} if ident else {})}
        with opener.open(urllib.request.Request(entry["url"], json.dumps(body).encode(), headers), timeout=TRY_S) as reply:
            if reply.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"] = reply.headers["Mcp-Session-Id"]
            if not ident:
                return None
            if "event-stream" in (reply.headers.get("Content-Type") or ""):
                for line in reply:
                    if line.startswith(b"data:"):
                        message = json.loads(line[5:])
                        if message.get("id") == ident:
                            return message
                return {}
            return json.loads(reply.read(4_000_000) or b"{}")
    call("initialize", HELLO, 1)
    call("notifications/initialized")
    return _listed(call("tools/list", {}, 2))


def _over_pipe(entry: dict) -> list[dict]:
    from .adapters import clean_env
    proc = subprocess.Popen([entry["command"], *entry["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={**{k: v for k, v in clean_env().items() if k in PASSED}, **entry["env"]}, cwd=config.home(), start_new_session=True)
    late = threading.Timer(TRY_S, lambda: _end(proc))
    late.start()
    try:
        def send(**message):
            proc.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
            proc.stdin.flush()
        send(id=1, method="initialize", params=HELLO)
        for line in proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("id") == 1:
                send(method="notifications/initialized")
                send(id=2, method="tools/list", params={})
            elif message.get("id") == 2:
                return _listed(message)
        _end(proc)
        said = proc.stderr.read(4000).decode("utf-8", "replace").strip().splitlines()
        raise OSError(said[-1][:200] if said else "it ended without an answer")
    finally:
        late.cancel()
        _end(proc)


def _end(proc) -> None:
    import signal
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _listed(message: dict) -> list[dict]:
    if not isinstance(message, dict) or "result" not in message:
        raise OSError(str(((message or {}).get("error") or {}).get("message") or "it did not list its tools")[:200])
    return [{"name": str(t.get("name")), "about": str(t.get("description") or "").strip().split("\n")[0][:160]}
            for t in message["result"].get("tools") or [] if isinstance(t, dict)]


def attempt(name: str, entry: dict) -> list[dict]:
    """Its tools, after really connecting to it."""
    key = signin.header(name, entry)
    if key:
        entry = {**entry, "headers": {**entry["headers"], **key}}
    try:
        return _over_http(entry) if "url" in entry else _over_pipe(entry)
    except urllib.error.HTTPError as error:
        if error.code == 401 and "Authorization" not in entry["headers"]:
            raise _refuse("sign_in", "It asks you to sign in.", 409) from None
        if error.code == 401 and key:
            signin.refused(name, entry)
            raise _refuse("sign_in", "It no longer takes the sign-in. Sign in again.", 409) from None
        raise _refuse("not_reached", "It did not take the key." if error.code in (401, 403) else f"It answered with the error {error.code}.", 502) from None
    except FileNotFoundError:
        raise _refuse("not_reached", f"The command {entry.get('command')!r} was not found.", 502) from None
    except (OSError, ValueError) as error:
        raise _refuse("not_reached", f"It could not be reached: {getattr(error, 'reason', None) or error}", 502) from None


# ---- the page ---------------------------------------------------------------------------------------

def shown(name: str, entry: dict, own: bool) -> dict:
    """What the page gets: which keys there are, never what they hold."""
    return {"name": name, "free": entry["free"], "about": entry["about"], "own": own, "url": entry.get("url"),
            "command": " ".join([entry["command"], *entry["args"]]) if "command" in entry else None,
            "keys": sorted(entry.get("headers") or entry.get("env") or {}), "signed": signin.state(name, entry)}


@route("GET", "/api/tools", "owner", "web", here=True)
def _list(call):
    own = config.saved_tools()
    return [shown(n, e, n in own) for n, e in sorted(known().items())]


@route("POST", "/api/tools", "web", here=True)
def _save(call):
    name, was, own = str(call.args.get("name") or "").strip(), call.args.get("was"), config.saved_tools()
    if name in config.load()["mcp"] and name != was:
        raise _refuse("bad_name", f"There is a tool server {name!r} already.")
    if was and (was not in own or was != name):
        raise _refuse("not_found", "Only a tool server that was added here can be changed, and it keeps its name.", 404)
    given = {k: call.args.get(k) for k in ("url", "command", "args", "headers", "env", "free", "about") if call.args.get(k) is not None}
    entry = checked(name, given)
    kept = own.get(name) or {}
    for part in ("headers", "env"):      # a value that is left empty stays as it was, for the same address or the same command with the same arguments only
        if part in entry:
            same = kept.get("url") == entry.get("url") and all(kept.get(k) == entry.get(k) for k in ("command", "args"))
            entry[part] = {k: v or (same and (kept.get(part) or {}).get(k)) or "" for k, v in entry[part].items()}
            if not all(entry[part].values()):
                raise _refuse("invalid", f"Give the value of {next(k for k, v in entry[part].items() if not v)}.")
    try:
        found = attempt(name, entry)
    except Exception as error:
        if getattr(error, "code", None) != "sign_in":
            raise
        found = None                     # it is kept, and the person signs in next
    config.write_private(config.home() / "tools.json", json.dumps({**own, name: entry}, indent=1))
    return {**shown(name, entry, True), "tools": found}


@route("POST", r"/api/tools/([\w-]+)/(try|signin|delete)", "web", here=True)
def _act(call, name, what):
    if what != "delete":
        entry = known().get(name)
        if not entry:
            raise _refuse("not_found", f"There is no tool server {name!r}.", 404)
        if what == "try":
            return {"tools": attempt(name, entry)}
        if "url" not in entry:
            raise _refuse("invalid", "A program on this computer has no sign-in here. Give its keys instead.")
        try:
            return signin.begin(name, entry)
        except signin.Trouble as error:
            raise _refuse("no_sign_in", str(error), 502) from None
    own = config.saved_tools()
    if name not in own:
        raise _refuse("not_found", "Only a tool server that was added here can be removed; the others stand in config.toml.", 404)
    own.pop(name)
    signin.forget(name)
    config.write_private(config.home() / "tools.json", json.dumps(own, indent=1))
    return {"deleted": name}
