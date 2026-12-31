"""Tool servers (MCP) of the person, such as an issue tracker or a database, that a member of the team may use.

They are added on the page, on the computer itself, or as [mcp.NAME] in config.toml. A member gets only those that were given to it. For each
tool the person decides (`tools`):
  - "free" ("only looks things up"): used everywhere and without asking,
  - "ask": only where the member may change things, and each call waits for the person's yes under "Ask me first",
  - "off": never offered to a member.
A server without such a list is all "free" or all "ask", by its `free`. With a list, a tool that comes later is "ask".
The commands, addresses and keys are never shown to an agent, a chat app or a phone.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import __version__
from ..system import config
from ..system import keys as vault
from ..system.callers import refuse
from ..system.processes import end_group
from ..system.redact import know_named, redact
from ..system.routes import route
from . import foreign, signin

PER_MEMBER = 12
USES = ("free", "ask", "off")
MOST_TOOLS = 500
TRY_S = 25
OURS = ("room", "openteam")
# The one address that may be used with the sign-in of `gh` (and, for the tests, a stand-in on this computer).
GH_AT = r"(https://api\.githubcopilot\.com/|http://127\.0\.0\.1:\d+/)\S*"
GH_PLACES = ("OPENTEAM_GH_BIN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME")      # where `gh` and its settings are; none of them is a key
# All that a program gets of the environment besides what the person gave it. The keys of a login are in the environment of a turn.
PASSED = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY",
          "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")
ONLY = "import os, sys; keep = sys.argv[1].split(','); os.execvpe(sys.argv[2], sys.argv[2:], {k: v for k, v in os.environ.items() if k in keep})"


def known() -> dict[str, dict]:
    """Every tool server by name, without those that cannot be read."""
    out = {}
    for name, entry in config.load()["mcp"].items():
        try:
            out[name] = checked(name, entry)
        except Exception:      # a slip in config.toml must not stop a turn
            continue
    know_named("tools", [pair for entry in out.values() for part in ("headers", "env", "client") for pair in (entry.get(part) or {}).items()])
    return out


def _pairs(value, what: str, key: str) -> dict:
    if not isinstance(value or {}, dict) or len(value or {}) > 30:
        raise refuse("invalid", f"`{what}` must be a table of names and values.")
    out = {str(k).strip(): str(v) for k, v in (value or {}).items()}
    for name, text in out.items():
        if not re.fullmatch(key, name) or re.search(r"[\r\n\x00]", text) or len(text) > 8000:
            raise refuse("invalid", f"Check {name!r} in `{what}`.")
    return out


def checked(name, entry) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", str(name)) or name in OURS:
        raise refuse("bad_name", "The name has up to 24 small letters, digits, - and _, begins with a letter, and is not `room`.", field="name")
    if not isinstance(entry, dict):
        raise refuse("invalid", "A tool server has a `url` or a `command`.")
    out = {"free": entry.get("free") is True, "about": str(entry.get("about") or "").strip().replace("\n", " ")[:200]}
    uses = entry.get("tools") or {}
    if not isinstance(uses, dict) or len(uses) > MOST_TOOLS or any(use not in USES or not 0 < len(str(tool)) <= 200 for tool, use in uses.items()):
        raise refuse("invalid", f"`tools` names each tool with one of: {', '.join(USES)}.")
    out["tools"] = {str(tool): use for tool, use in uses.items()}
    if entry.get("url"):
        url = str(entry["url"]).strip()
        if not re.fullmatch(r"https?://[^\s\"'<>\\]{1,2000}", url):
            raise refuse("invalid", "The address begins with https:// or http://.", field="url")
        if url.startswith("http://") and not re.match(r"http://(127\.0\.0\.1|localhost|\[::1\])[:/]", url + "/"):
            raise refuse("invalid", "Without encryption only an address on this computer is taken. Use https://.", field="url")
        if entry.get("gh") is True:      # the token of `gh` is asked for when it is needed; nothing of it is kept here
            if not re.fullmatch(GH_AT, url):
                raise refuse("invalid", "The sign-in of gh is for GitHub’s own tool server only.", field="url")
            return {**out, "free": False, "url": url, "headers": {}, "gh": True}
        client = _pairs(entry.get("client"), "client", r"id|secret|scope")
        if client and not client.get("id"):
            raise refuse("invalid", "The client secret goes with a client ID. Give both, or neither.")
        return {**out, "url": url, "headers": _pairs(entry.get("headers"), "headers", r"[A-Za-z0-9-]{1,80}"), **({"client": client} if client else {})}
    command, args = str(entry.get("command") or "").strip(), entry.get("args") or []
    if not command or not isinstance(args, list) or len(args) > 60 or any(not isinstance(a, str) or "\x00" in a for a in args):
        raise refuse("invalid", "Give the address of the tool server, or the command that starts it.")
    return {**out, "command": command, "args": args, "env": _pairs(entry.get("env"), "env", r"[A-Za-z_][A-Za-z0-9_]{0,80}")}


def check(names) -> list[str]:
    """The tool servers given to a member."""
    if not isinstance(names, list) or len(names) > PER_MEMBER:
        raise refuse("invalid", f"`tools` must be a list of at most {PER_MEMBER} names.")
    here = known()
    for name in names:
        if name not in here:
            raise refuse("unknown_tool", f"There is no tool server {name!r}.", allowed=list(here))
    return list(dict.fromkeys(names))


def _gh_token() -> str:
    """The token of `gh`, for one call from here. It is never stored, shown or logged."""
    from ..projects import github
    return github.run("auth", "token", "--hostname", "github.com").strip()


def _with_gh(entry: dict) -> dict | None:
    """The entry as a member gets it: a program that asks `gh` itself (ghbridge.py), so the token is in no file of a turn."""
    try:
        if not _gh_token():
            return None
    except Exception:
        return None
    rest = {k: v for k, v in entry.items() if k not in ("url", "headers", "gh")}
    return {**rest, "command": sys.executable, "args": ["-I", str(Path(__file__).with_name("ghbridge.py")), entry["url"]],
            "env": {name: os.environ[name] for name in GH_PLACES if os.environ.get(name)}}


def of_seat(names, *, write: bool, asks: bool, lasts: float = 0) -> tuple[dict[str, dict], dict[str, str]]:
    """(those that a member gets in a turn of `lasts` seconds; why it does not get the others). Each says for the adapter: `ask`: a call
    waits for the person, except for the tools in `allow`; `off`: tools that are not offered; `only`: nothing but `allow` is there."""
    here, given, withheld = known(), {}, {}
    for name in (n for n in names or [] if n in here):
        entry = here[name]
        sorts = {use: [tool for tool, now in entry["tools"].items() if now == use] for use in USES}
        if not write and not (sorts["free"] if entry["tools"] else entry["free"]):
            withheld[name] = "you may only read here"
            continue
        if entry.get("gh"):
            entry, key = _with_gh(entry) or entry, {}
            if "command" not in entry:
                withheld[name] = "gh is not signed in on this computer"
                continue
        else:
            key = signin.header(name, entry, lasts)
            know_named(f"signin:{name}", key)
        if key is None:
            withheld[name] = "the person must sign in to it again, under Tools > Services"
            continue
        try:
            entry = _live(entry)
        except vault.Trouble as error:
            withheld[name] = f"its key could not be read: {error}"[:200]
            continue
        if not entry["tools"]:
            how = {"ask": asks and not entry["free"], "allow": [], "off": [], "only": False}
        else:
            how = {"ask": write and asks, "allow": sorts["free"], "off": sorts["off"] + ([] if write else sorts["ask"]), "only": not write}
        given[name] = {**entry, **how, **({"headers": {**entry["headers"], **key}} if key else {})}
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

HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "openteam", "version": __version__}}


def _over_http(entry: dict) -> list[dict]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "openteam", **entry["headers"]}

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
    found, page = [], None
    for number in range(2, 40):            # a long list comes in pages
        message = call("tools/list", {"cursor": page} if page else {}, number)
        found += _listed(message)
        page = message["result"].get("nextCursor")
        if not page or len(found) >= MOST_TOOLS:
            break
    return found[:MOST_TOOLS]


def _over_pipe(entry: dict) -> list[dict]:
    from .adapters import clean_env
    proc = subprocess.Popen([entry["command"], *entry["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={**{k: v for k, v in clean_env().items() if k in PASSED}, **entry["env"]}, cwd=config.home(), start_new_session=True)
    late = threading.Timer(TRY_S, lambda: end_group(proc))
    late.start()
    try:
        def send(**message):
            with contextlib.suppress(BrokenPipeError):       # it has ended already; what it said about that comes below
                proc.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
                proc.stdin.flush()
        send(id=1, method="initialize", params=HELLO)
        found, number = [], 2
        for line in proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("id") == 1:
                send(method="notifications/initialized")
                send(id=2, method="tools/list", params={})
            elif message.get("id") == number:
                found += _listed(message)
                page = message["result"].get("nextCursor")
                if not page or len(found) >= MOST_TOOLS or number > 40:
                    return found[:MOST_TOOLS]
                number += 1
                send(id=number, method="tools/list", params={"cursor": page})
        end_group(proc)
        said = proc.stderr.read(4000).decode("utf-8", "replace").strip().splitlines()
        raise OSError(said[-1][:200] if said else "it ended without an answer")
    finally:
        late.cancel()
        end_group(proc)


def _listed(message: dict) -> list[dict]:
    """`reads`: what the server says of the tool itself, True, False or None. A hint for the person, never a decision."""
    if not isinstance(message, dict) or not isinstance(message.get("result"), dict):
        raise OSError(str(((message or {}).get("error") or {}).get("message") or "it did not list its tools")[:200])
    return [{"name": str(t.get("name"))[:200], "about": str(t.get("description") or "").strip().split("\n")[0][:300], "reads": (t.get("annotations") or {}).get("readOnlyHint")}
            for t in message["result"].get("tools") or [] if isinstance(t, dict) and t.get("name")]


# ---- how it is, as far as known -----------------------------------------------------------------------

_lock = threading.Lock()


def _states() -> dict:
    try:
        found = json.loads((config.home() / "tool-states.json").read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def noted(name: str, state: str | None, why: str = "", tools: list | None = None, offers: bool | None = None) -> None:
    """Keep what was seen of it: "works", "sign_in" or "silent"; None forgets it. Told by a try on the page and by the turns of members."""
    with _lock:
        found = _states()
        old = found.pop(name, None) or {}
        if state and state == old.get("state") == "works" and tools is None:
            return
        if state:
            found[name] = {"state": state, "since": old.get("since") if state == old.get("state") else time.time(), "why": redact(why)[:300],
                           "tools": old.get("tools") if tools is None else tools, "offers": old.get("offers") if offers is None else offers}
        config.write_private(config.home() / "tool-states.json", json.dumps(found))


def _live(entry: dict) -> dict:
    """The entry with the keys that its values point to or refer to read now, at the moment a program is started or called."""
    return {**entry, **{part: {k: vault.live(v, strict=True) for k, v in entry[part].items()} for part in ("headers", "env") if entry.get(part)}}


def attempt(name: str, entry: dict) -> list[dict]:
    """Its tools, after really connecting to it."""
    try:
        entry = _live(entry)
    except vault.Trouble as error:
        raise refuse("not_reached", str(error), 502) from None
    if entry.get("gh"):
        try:
            key = {"Authorization": f"Bearer {_gh_token()}"}
        except Exception as error:
            raise refuse("not_reached", str(getattr(error, "message", "gh is not signed in on this computer.")), 502) from None
    else:
        key = signin.header(name, entry)
        know_named(f"signin:{name}", key)
    if key:
        entry = {**entry, "headers": {**entry["headers"], **key}}
    try:
        found = _over_http(entry) if "url" in entry else _over_pipe(entry)
        if entry.get("client") and not key and signin.offered(name, entry):
            raise refuse("sign_in", "It asks you to sign in.", 409)      # it lists its tools to everybody, and uses them only for who signed in
        return found
    except urllib.error.HTTPError as error:
        if error.code == 401 and "Authorization" not in entry["headers"]:
            raise refuse("sign_in", "It asks you to sign in.", 409) from None
        if error.code == 401 and key and not entry.get("gh"):
            signin.refused(name, entry)
            raise refuse("sign_in", "It no longer takes the sign-in. Sign in again.", 409) from None
        raise refuse("not_reached", "It did not take the key. Check it with the service, and write it again under Change." if error.code in (401, 403)
                     else f"It answered with the error {error.code}. Check the address." if error.code < 500 else "The service has a problem of its own. Try again later.", 502) from None
    except FileNotFoundError:
        raise refuse("not_reached", f"The command {entry.get('command')!r} was not found. Check that the program is installed.", 502) from None
    except (OSError, ValueError, AttributeError) as error:
        raise refuse("not_reached", f"It could not be reached: {redact(str(getattr(error, 'reason', None) or error))[:300]}", 502) from None


def looked(name: str, entry: dict) -> list[dict]:
    """The same for one that is kept: what comes of it is remembered."""
    try:
        found = attempt(name, entry)
    except Exception as error:
        noted(name, "sign_in" if getattr(error, "code", None) == "sign_in" else "silent", str(getattr(error, "message", error)))
        raise
    noted(name, "works", tools=found, offers=signin.offered(name, entry))
    return found


# ---- the page ---------------------------------------------------------------------------------------

def use_of(entry: dict, tool: str) -> str:
    return entry["tools"].get(tool, "ask") if entry["tools"] else "free" if entry["free"] else "ask"


def shown(name: str, entry: dict, own: bool, states: dict | None = None) -> dict:
    """What the page gets: which keys there are, never what they hold."""
    state = (_states() if states is None else states).get(name) or {}
    text, veiled = foreign.veiled(entry)
    signed = "gh" if entry.get("gh") else signin.state(name, entry)
    return {"name": name, "free": entry["free"], "about": entry["about"], "own": own, "url": text if "url" in entry else None,
            "command": text if "command" in entry else None, "veiled": veiled, "keys": sorted(entry.get("headers") or entry.get("env") or {}),
            "client": entry["client"]["id"] if entry.get("client") else None, "signed": signed, "gh": bool(entry.get("gh")), "offers": bool(state.get("offers")) and not signed, "scope": (entry.get("client") or {}).get("scope"),
            "state": "sign_in" if signed == "again" else state.get("state"), "since": state.get("since"), "why": state.get("why"),
            "tools": [{**tool, "use": use_of(entry, tool["name"])} for tool in state.get("tools") or []]}


def _write(own: dict) -> None:
    """Where there is a keychain, the keys of a server stand in the file as pointers to it."""
    own = {name: {**entry, **{part: vault.protect_in(f"tool.{name}.{part}", entry[part]) for part in ("headers", "env") if entry.get(part)}} for name, entry in own.items()}
    config.write_private(config.home() / "tools.json", json.dumps(own, indent=1))


def place(entry: dict) -> tuple:
    """What a key belongs to: the address, or the command with exactly its arguments."""
    return entry.get("url"), entry.get("command"), tuple(entry.get("args") or ())


def save(args: dict, lent: dict | None = None) -> dict:
    """Add one or change one. `lent` is the entry it is taken from, when it comes from another program or from what was pasted."""
    name, was, own = str(args.get("name") or "").strip(), args.get("was"), config.saved_tools()
    if name in config.load()["mcp"] and name != was:
        raise refuse("bad_name", f"There is a tool server {name!r} already. Choose another name.", field="name")
    if was and (was not in own or was != name):
        raise refuse("not_found", "Only a tool server that was added here can be changed, and it keeps its name.", 404)
    given = {k: args.get(k) for k in ("url", "command", "args", "headers", "env", "client", "free", "about", "gh") if args.get(k) is not None}
    if args.get("line"):
        try:
            given["command"], *given["args"] = shlex.split(str(args["line"]))
        except ValueError:
            raise refuse("invalid", "A quotation mark is missing in the command.", field="command") from None
    kept = lent or own.get(name) or {}
    if not given.get("url") and not given.get("command"):      # the page does not know an address with a key in it, and leaves it out
        given.update({k: kept[k] for k in ("url", "command", "args") if k in kept})
    same = place(kept) == place(given)
    if lent and "headers" not in given and "env" not in given:
        given.update({k: kept[k] for k in ("headers", "env", "client") if k in kept})
    entry = checked(name, {**given, "tools": kept.get("tools") if same else None})
    for part in ("headers", "env", "client"):      # a value that is left empty stays as it was, for the same address or the same command with the same arguments only
        if entry.get(part):
            entry[part] = {k: v or (k != "scope" and same and (kept.get(part) or {}).get(k)) or "" for k, v in entry[part].items()}
            if part == "client":
                entry[part] = {k: v for k, v in entry[part].items() if v}
            elif not all(entry[part].values()):
                raise refuse("invalid", f"Give the value of {next(k for k, v in entry[part].items() if not v)}.")
    try:
        found = attempt(name, entry)
    except Exception as error:
        if getattr(error, "code", None) != "sign_in":
            raise
        found = None                     # it is kept, and the person signs in next
    if entry.get("client") != kept.get("client") and not lent:
        signin.forget(name)              # the sign-in belonged to the other app, or to other scopes
    _write({**config.saved_tools(), name: entry})
    noted(name, None)
    noted(name, "works" if found is not None else "sign_in", tools=found, offers=found is not None and signin.offered(name, entry))
    return shown(name, entry, True)


@route("GET", "/api/tools", "owner", "web", here=True)
def _list(call):
    own, states = config.saved_tools(), _states()
    return [shown(n, e, n in own, states) for n, e in sorted(known().items())]


@route("POST", "/api/tools", "web", here=True)
def _save(call):
    return save(call.args)


@route("POST", r"/api/tools/([\w-]+)/use", "web", here=True)
def _use(call, name):
    """What each tool may do. All that are known are written down, so that one which comes later asks first."""
    own, uses = config.saved_tools(), call.args.get("tools")
    if name not in own:
        raise refuse("not_found", "This tool server stands in config.toml. Change it there.", 404)
    entry = checked(name, own[name])
    listed = [t["name"] for t in (_states().get(name) or {}).get("tools") or []]
    if not isinstance(uses, dict) or set(uses) - set(listed):
        raise refuse("invalid", "The list of its tools has changed. Try the tool server again, then choose.")
    entry = checked(name, {**entry, "free": False, "tools": {**{t: use_of(entry, t) for t in listed}, **uses}})
    _write({**own, name: entry})
    return shown(name, entry, True)


@route("POST", r"/api/tools/([\w-]+)/(try|signin|delete)", "web", here=True)
def _act(call, name, what):
    if what != "delete":
        entry = known().get(name)
        if not entry:
            raise refuse("not_found", f"There is no tool server {name!r}.", 404)
        if what == "try":
            looked(name, entry)
            return shown(name, entry, name in config.saved_tools())
        if "url" not in entry:
            raise refuse("invalid", "A program on this computer has no sign-in here. Give its keys instead.")
        try:
            return signin.begin(name, entry)
        except signin.Trouble as error:
            raise refuse("own_client" if error.own_client else "no_sign_in", str(error), 502) from None
    own = config.saved_tools()
    if name not in own:
        raise refuse("not_found", "Only a tool server that was added here can be removed; the others stand in config.toml.", 404)
    vault.drop_in(own.pop(name))
    signin.forget(name)
    noted(name, None)
    _write(own)
    return {"deleted": name}
