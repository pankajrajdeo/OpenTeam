"""Signing in to a tool server (MCP) in the browser, once for every coding agent.

The way is the one of the MCP specification (OAuth 2.1): the server names who signs people in, OpenTeam registers itself there, the
person signs in on that service's own page, and the browser comes back to this computer with a code. What it gives is kept in
`signins.json`, readable by the owner only, belongs to one address, and is renewed before a turn that needs it.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from ..system import config

WAIT_S = 600              # how long a sign-in may take
NET_S = 20
MOST = 1_000_000
BACK = "/signed-in"

# What two services want beyond the specification, from their own documents: Google gives a sign-in that lasts longer than an hour only
# when it is asked for, and Slack takes a return address on this computer only by the name localhost.
EXTRA = {"accounts.google.com": {"access_type": "offline", "prompt": "consent"}}
BY_NAME = "mcp.slack.com"

_open: dict[str, dict] = {}   # sign-ins that wait for the browser, by their state
_lock = threading.Lock()      # a token may be renewed once only


class Trouble(Exception):
    """Told to the person as it is. With `own_client`, the person can go on after making a client at the service."""

    def __init__(self, message: str, own_client: bool = False):
        super().__init__(message)
        self.own_client = own_client


# ---- what is kept ------------------------------------------------------------------------------------

def _file():
    return config.home() / "signins.json"


def _all() -> dict:
    try:
        found = json.loads(_file().read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(name: str, record: dict | None) -> None:
    found = _all()
    if record is None:
        found.pop(name, None)
    else:
        found[name] = record
    config.write_private(_file(), json.dumps(found, indent=1))


def _record(name: str, entry: dict) -> dict | None:
    """A sign-in counts only for the address it was made for."""
    found = _all().get(name)
    return found if found and entry.get("url") and found.get("url") == entry["url"] else None


def state(name: str, entry: dict) -> str | None:
    """None: this server is not signed in to here. "in": it is. "again": it was, and the person must do it again."""
    found = _record(name, entry)
    return found and ("in" if found.get("access") else "again")


# ---- the web -----------------------------------------------------------------------------------------

class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):     # a code or a key goes only where it was meant to go
        return None


def _safe(url) -> str:
    """These addresses come from the tool server. Nothing but https, except on this computer."""
    url = str(url or "")
    if not re.fullmatch(r"https://[^\s\"'<>\\@]{1,2000}|http://(127\.0\.0\.1|localhost)(:\d+)?(/[^\s\"'<>\\]*)?", url):
        raise Trouble("The service gave an address that is not safe to use, so the sign-in was stopped.")
    return url


def _ask(url: str, body: dict | None = None, form: dict | None = None, headers: dict | None = None) -> tuple[int, dict, dict]:
    """(status, headers in small letters, JSON). An error of the service is an answer too."""
    data = json.dumps(body).encode() if body is not None else urllib.parse.urlencode(form).encode() if form is not None else None
    kind = {"Content-Type": "application/json"} if body is not None else {"Content-Type": "application/x-www-form-urlencoded"} if form is not None else {}
    request = urllib.request.Request(_safe(url), data, {"Accept": "application/json, text/event-stream", "User-Agent": "openteam", **kind, **(headers or {})})
    try:
        with urllib.request.build_opener(_Stay).open(request, timeout=NET_S) as reply:
            status, got, raw = reply.status, reply.headers, reply.read(MOST)
    except urllib.error.HTTPError as error:
        status, got, raw = error.code, error.headers, error.read(MOST)
    except OSError as error:
        raise Trouble(f"{urllib.parse.urlsplit(url).netloc} could not be reached: {getattr(error, 'reason', None) or error}") from None
    try:
        found = json.loads(raw)
    except ValueError:
        found = {}
    return status, {k.lower(): v for k, v in got.items()}, found if isinstance(found, dict) else {}


def _split(url: str) -> tuple[str, str]:
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")


def offered(name: str, entry: dict) -> bool:
    """Can one sign in to this server, although it answers without that? Some list their tools to everybody and refuse each call."""
    if "url" not in entry or entry.get("gh") or "Authorization" in entry["headers"] or state(name, entry):
        return False
    base, path = _split(entry["url"])
    try:
        return any(status == 200 and about.get("authorization_servers") for status, _, about in
                   (_ask(f"{base}/.well-known/oauth-protected-resource{end}") for end in dict.fromkeys([path, ""])))
    except Trouble:
        return False


def _discover(url: str) -> dict:
    """Who signs people in to this tool server, and how."""
    from .tools import HELLO
    _, headers, _ = _ask(url, body={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": HELLO})
    asked = headers.get("www-authenticate", "")
    named = re.search(r'resource_metadata="?([^",\s]+)', asked)
    base, path = _split(url)
    about = {}
    for place in dict.fromkeys(filter(None, [named and named[1], f"{base}/.well-known/oauth-protected-resource{path}", f"{base}/.well-known/oauth-protected-resource"])):
        status, _, about = _ask(place)
        if status == 200 and about.get("authorization_servers"):
            break
        about = {}
    resource = str(about.get("resource") or url)
    if _split(resource)[0] != _split(url)[0]:      # else a hostile server could collect the key of another one
        raise Trouble("This tool server asks for the key of another service, so the sign-in was stopped.")
    issuer = str((about.get("authorization_servers") or [base])[0])
    base, path = _split(_safe(issuer))
    for place in dict.fromkeys([f"{base}/.well-known/oauth-authorization-server{path}", f"{base}/.well-known/openid-configuration{path}",
                                f"{base}{path}/.well-known/openid-configuration"]):
        status, _, how = _ask(place)
        if status == 200 and how.get("authorization_endpoint") and how.get("token_endpoint"):
            break
    else:
        raise Trouble("This service does not say how to sign in. Make a key there, and add it under Keys.")
    if "S256" not in (how.get("code_challenge_methods_supported") or ["S256"]):
        raise Trouble("This service signs in only in a way that is not safe enough.")
    scope = re.search(r'scope="([^"]*)"', asked)
    return {"issuer": issuer, "how": how, "resource": resource,
            "scope": scope[1] if scope else " ".join(about.get("scopes_supported") or [])}


def _register(how: dict, back: str, scope: str) -> dict:
    if not how.get("registration_endpoint"):
        raise Trouble("This service wants to know OpenTeam before you can sign in. Register it there once, and enter what you get.", own_client=True)
    offered = how.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    method = next((m for m in ("none", "client_secret_post", "client_secret_basic") if m in offered), "none")
    status, _, made = _ask(how["registration_endpoint"], body={
        "client_name": "OpenTeam", "redirect_uris": [back], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": method, "application_type": "native", **({"scope": scope} if scope else {})})
    if status not in (200, 201) or not made.get("client_id"):
        raise Trouble("This service did not accept OpenTeam" + _why(made) + ". Register it there yourself, and enter what you get.", own_client=True)
    return {"client_id": made["client_id"], "client_secret": made.get("client_secret"), "method": made.get("token_endpoint_auth_method") or method}


def _given(client: dict, how: dict) -> dict:
    """The client that the person made at the service."""
    offered = how.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    method = "none" if not client.get("secret") else "client_secret_basic" if "client_secret_basic" in offered else "client_secret_post"
    return {"client_id": client["id"], "client_secret": client.get("secret"), "method": method, "own": True}


def _why(answer: dict) -> str:
    said = answer.get("error_description") or answer.get("error")
    return f" ({str(said)[:200]})" if said else ""


def _token(record: dict, **form) -> dict:
    """Ask for tokens and put them into the record."""
    client, headers = record["client"], {}
    form.update(client_id=client["client_id"], resource=record["resource"])
    if client.get("client_secret") and client["method"] == "client_secret_basic":
        pair = ":".join(urllib.parse.quote(client[k], safe="") for k in ("client_id", "client_secret"))
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    elif client.get("client_secret"):
        form["client_secret"] = client["client_secret"]
    status, _, got = _ask(record["token_at"], form=form, headers=headers)
    if status != 200 or not got.get("access_token"):
        raise Trouble("The service did not finish the sign-in" + _why(got) + ".")
    if str(got.get("token_type") or "bearer").lower() != "bearer" or re.search(r"[\s\x00-\x1f]", str(got["access_token"])):
        raise Trouble("The service gave a kind of key that cannot be used.")
    try:
        lasts = float(got["expires_in"])
    except (KeyError, TypeError, ValueError):
        lasts = None
    return {**record, "access": got["access_token"], "refresh": got.get("refresh_token") or record.get("refresh"), "ends": lasts and time.time() + lasts}


# ---- the sign-in ---------------------------------------------------------------------------------------

def begin(name: str, entry: dict) -> dict:
    """The address at which the person signs in, and whose page that is. It is opened by their browser, never by an agent."""
    found, back_to = _discover(entry["url"]), back(entry["url"])
    if (entry.get("client") or {}).get("scope"):
        found["scope"] = entry["client"]["scope"]       # else everything that the service has is asked for
    old = _record(name, entry) or {}
    known = not (old.get("client") or {}).get("own") and old.get("issuer") == found["issuer"] and old.get("back") == back_to and old.get("client")
    record = {"url": entry["url"], "issuer": found["issuer"], "resource": found["resource"], "back": back_to, "token_at": _safe(found["how"]["token_endpoint"]),
              "client": _given(entry["client"], found["how"]) if entry.get("client") else known or _register(found["how"], back_to, found["scope"])}
    proof, key = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    with _lock:
        for one in [k for k, v in _open.items() if v["until"] < time.time() or v["name"] == name]:
            del _open[one]
        _open[key] = {"name": name, "record": record, "proof": proof, "until": time.time() + WAIT_S,
                      "names_issuer": found["how"].get("authorization_response_iss_parameter_supported") is True, "says": found["how"].get("issuer")}
    query = {"response_type": "code", "client_id": record["client"]["client_id"], "redirect_uri": back_to, "state": key, "resource": record["resource"],
             "code_challenge_method": "S256", "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("="),
             **({"scope": found["scope"]} if found["scope"] else {})}
    page = _safe(found["how"]["authorization_endpoint"])
    query.update(EXTRA.get(urllib.parse.urlsplit(page).netloc, {}))
    return {"open": page + ("&" if "?" in page else "?") + urllib.parse.urlencode(query), "at": urllib.parse.urlsplit(page).netloc}


def back(url: str = "") -> str:
    """The return address that a service must know."""
    here = config.url()
    return (here.replace("//127.0.0.1:", "//localhost:") if urllib.parse.urlsplit(url).netloc == BY_NAME else here) + BACK


def finish(query: dict) -> str:
    """The browser is back. Returns the name of the tool server. Only a sign-in that was begun here, and only once."""
    with _lock:
        mine = _open.pop(query.get("state") or "", None)
    if not mine or mine["until"] < time.time():
        raise Trouble("This sign-in is not known here, or it took too long. Begin it again in Settings, Crew, Tools.")
    if query.get("iss") != mine["says"] and (query.get("iss") or mine["names_issuer"]):
        raise Trouble("The answer came from another service than the one that was asked.")
    if not query.get("code"):
        raise Trouble("The sign-in was not completed" + _why(query) + ".")
    record = _token(mine["record"], grant_type="authorization_code", code=query["code"], redirect_uri=mine["record"]["back"], code_verifier=mine["proof"])
    with _lock:
        _keep(mine["name"], record)
    return mine["name"]


def header(name: str, entry: dict, lasts: float = 0) -> dict | None:
    """The header for the next `lasts` seconds: {} when nobody signed in to this server here, None when it must be done again."""
    with _lock:
        record = _record(name, entry)
        if not record:
            return {}
        if record.get("access") and record.get("ends") and record["ends"] < time.time() + lasts + 60 and record.get("refresh"):
            try:
                record = _token(record, grant_type="refresh_token", refresh_token=record["refresh"])
            except Trouble:
                if record["ends"] < time.time() + 30:
                    record = {**record, "access": None}
            _keep(name, record)
        elif record.get("access") and record.get("ends") and record["ends"] < time.time() + 30:
            record = {**record, "access": None}
            _keep(name, record)
    return {"Authorization": f"Bearer {record['access']}"} if record.get("access") else None


def refused(name: str, entry: dict) -> None:
    """The service no longer takes the key."""
    with _lock:
        record = _record(name, entry)
        if record:
            _keep(name, {**record, "access": None, "refresh": None})


def forget(name: str) -> None:
    with _lock:
        _keep(name, None)


def page(title: str, text: str) -> bytes:
    """What the browser shows when it is back. It holds no script and nothing of the address."""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light dark">'
            f'<title>{html.escape(title)} · OpenTeam</title><link rel="icon" href="/assets/icon.svg"><link rel="stylesheet" href="/styles/tokens.css"><link rel="stylesheet" href="/styles/base.css"><link rel="stylesheet" href="/styles/pair.css">'
            f'<body><main class="pair-page"><img src="/assets/icon.svg" alt="" width="40" height="40"><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></main></body></html>').encode()
