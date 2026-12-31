"""One request to an agent on another computer, over A2A (https://a2a-protocol.org, version 1.0, and 0.3 where the agent has only that).

    python -I remote.py

It reads one JSON object on its input: the address, the key, the text and the session. It prints what comes back, one JSON object per
line, and ends. adapters/a2a.py starts it for each turn, so the runner can stop it like any other agent. Nothing but the standard library
is used. The key comes on the input, because other programs can read the environment and the arguments of a process.

    {"session": {"context", "task"}}      as soon as it is known. `task` only while the agent waits for an answer
    {"note": text}                        what it says while it works
    {"end": {"status": "done" | "failed" | "auth" | "quota" | "session_lost", "text", "error"}}"""
from __future__ import annotations

import ipaddress
import json
import re
import signal
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

MOST = 4_000_000            # bytes of one answer
TEXT = 200_000              # letters of what is kept of it
CARD_S = 20
HERE = ("localhost", "127.0.0.1", "::1")
CARDS = ("/.well-known/agent-card.json", "/.well-known/agent.json")     # the second is of versions before 0.3
OVER = ("completed", "failed", "canceled", "rejected", "input-required", "auth-required")


class Trouble(Exception):
    def __init__(self, words: str, status: str = "failed", code=None):
        super().__init__(words)
        self.status, self.code = status, code


def checked(url: str) -> str:
    """The address, if a request may go there: encrypted, or to this computer."""
    url = str(url or "").strip()
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise Trouble("This is not an address.") from None
    if parts.scheme not in ("https", "http") or not host or re.search(r"[\s\"'<>\\\x00-\x1f]", url) or len(url) > 2000:
        raise Trouble("The address begins with https://.")
    if parts.username is not None or parts.password is not None:
        raise Trouble("Leave the name and password out of the address. A key goes into its own field.")
    if parts.scheme == "http" and host not in HERE:
        raise Trouble("Without encryption only an address on this computer is taken. Use https://.")
    try:
        if ipaddress.ip_address(host).is_link_local:            # where the machines of a cloud give out their keys
            raise Trouble("This address is for the computer itself, not for an agent.")
    except ValueError:
        pass
    return urlunsplit(parts._replace(fragment=""))


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):          # the key and the text go only to the address that the person gave
        return None


class Remote:
    def __init__(self, url: str, header: str | None = None, secret: str | None = None, certs: str | None = None):
        self.url, self.key = checked(url), {header: secret} if header and secret else {}
        handlers = [Stay, urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certs or None))]
        if urlsplit(self.url).hostname in HERE:
            handlers.append(urllib.request.ProxyHandler({}))
        self.opener = urllib.request.build_opener(*handlers)
        self.endpoint, self.old, self.tenant, self.elsewhere = "", False, None, None

    def _open(self, url: str, body: dict | None, wait: float) -> dict:
        headers = {"Accept": "application/json", "User-Agent": "openteam", **self.key}
        if body is not None:
            headers["Content-Type"] = "application/json"
            if not self.old:
                headers["A2A-Version"] = "1.0"
        data = None if body is None else json.dumps(body).encode()
        try:
            with self.opener.open(urllib.request.Request(checked(url), data, headers), timeout=wait) as reply:
                raw = reply.read(MOST + 1)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise Trouble("It did not take the key." if self.key else "It asks for a key. Give the name of its header and the key.", "auth", error.code) from None
            if error.code == 429:
                raise Trouble("It says that there were too many requests.", "quota", 429) from None
            if 300 <= error.code < 400:
                raise Trouble(f"It sends us on to {urlsplit(str(error.headers.get('Location'))).netloc or 'another address'}. OpenTeam does not follow. Give that address if it is the right one.") from None
            try:                       # an error of the protocol can come with an HTTP error
                found = json.loads(error.read(MOST))
                if isinstance(found, dict) and isinstance(found.get("error"), dict):
                    return found
            except (ValueError, OSError):
                pass
            raise Trouble(f"It answered with the error {error.code}.", code=error.code) from None
        except (OSError, ValueError) as error:
            raise Trouble(f"It could not be reached: {str(getattr(error, 'reason', None) or error)[:300]}", code="away") from None
        if len(raw) > MOST:
            raise Trouble("Its answer is too long.")
        try:
            found = json.loads(raw)
        except ValueError:
            found = None
        if not isinstance(found, dict):
            raise Trouble("What it answered is not JSON.")
        return found

    def card(self) -> dict:
        """What the agent says of itself. Sets where and how to talk to it."""
        parts, tries = urlsplit(self.url), []
        base = urlunsplit(parts._replace(path="", query=""))
        path = parts.path.rstrip("/")
        if "/.well-known/" in parts.path or path.endswith(".json"):
            tries.append(self.url)
        else:
            assistant = re.fullmatch(r"(.*)/a2a/([^/]+)", path)       # LangGraph and LangSmith
            if assistant:
                tries.append(f"{base}{assistant[1]}{CARDS[0]}?assistant_id={quote(assistant[2], safe='')}")
            tries += [f"{base}{at}{card}" for at in dict.fromkeys((path, "")) for card in CARDS]
        first = None
        for url in tries:
            try:
                found = self._open(url, None, CARD_S)
            except Trouble as error:
                if error.status != "failed" or error.code == "away":
                    raise
                first = first or error
                continue
            if self._read(found, url):
                return found
            said = str((found.get("error") or {}).get("message") or "") if isinstance(found.get("error"), dict) else ""
            if "assistant_id" in said:
                raise Trouble("This server has several agents. Give the address of one: this address, then /a2a/ and the id of the assistant.")
            first = first or Trouble("Its card names no way that OpenTeam can use. It takes JSON-RPC, version 1.0 or 0.3.")
        raise Trouble(f"No agent card was found there. {first}" if first and first.code == 404 else str(first))

    def _read(self, card: dict, url: str) -> bool:
        listed = [i for i in card.get("supportedInterfaces") or [] if isinstance(i, dict)]
        ways = [(str(i.get("protocolVersion") or "1.0"), i.get("url"), i.get("tenant")) for i in listed if str(i.get("protocolBinding")).upper() == "JSONRPC"]
        if card.get("url") and str(card.get("preferredTransport") or "JSONRPC").upper() == "JSONRPC":
            ways.append((str(card.get("protocolVersion") or "0.3"), card["url"], None))
        ways += [("0.3", i.get("url"), None) for i in card.get("additionalInterfaces") or [] if isinstance(i, dict) and str(i.get("transport")).upper() == "JSONRPC"]
        ways = [w for w in ways if w[0].startswith(("1.", "0.3", "0.2")) and isinstance(w[1], str)]
        if not ways:
            return False
        version, at, self.tenant = next((w for w in ways if w[0].startswith("1.")), ways[0])
        self.old = not version.startswith("1.")
        named, ours = urlsplit(urljoin(url, at)), urlsplit(self.url)
        # The key was given for one address. A card can name another one, by mistake (a server that knows only its inner name) or not.
        self.elsewhere = named.netloc if named.netloc != ours.netloc else None
        self.endpoint = urlunsplit((ours.scheme, ours.netloc, named.path or "/", named.query, ""))
        return True

    def call(self, method: str, params: dict, wait: float) -> dict:
        if self.old:
            method = {"SendMessage": "message/send", "GetTask": "tasks/get", "CancelTask": "tasks/cancel"}[method]
        elif self.tenant:
            params = {**params, "tenant": self.tenant}
        try:
            found = self._open(self.endpoint, {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method, "params": params}, wait)
        except Trouble as error:
            if error.code in (404, 405) and self.elsewhere:
                raise Trouble(f"{error} Its card names the address {self.elsewhere}. Give that one if it is right.") from None
            raise
        error = found.get("error")
        if isinstance(error, dict):
            raise Trouble(str(error.get("message") or "the request failed")[:600], code=error.get("code"))
        if not isinstance(found.get("result"), dict):
            raise Trouble("Its answer has no result.")
        return found["result"]

    def send(self, text: str, context, task, wait: float) -> tuple[dict | None, dict | None]:
        """(the task, the message): one of them."""
        part = {"kind": "text", "text": text} if self.old else {"text": text}
        message = {**({"kind": "message", "role": "user"} if self.old else {"role": "ROLE_USER"}), "messageId": str(uuid.uuid4()), "parts": [part],
                   **({"contextId": context} if context else {}), **({"taskId": task} if task else {})}
        setup = {"acceptedOutputModes": ["text/plain", "application/json"], **({"blocking": False} if self.old else {"returnImmediately": True})}
        found = self.call("SendMessage", {"message": message, "configuration": setup}, wait)
        if self.old:
            return (None, found) if found.get("kind") == "message" else (found, None)
        return found.get("task"), found.get("message")


def state(task: dict) -> str:
    """The same words for both versions, such as "input-required"."""
    return str((task.get("status") or {}).get("state") or "").removeprefix("TASK_STATE_").lower().replace("_", "-")


def words(holder) -> str:
    """The text of a message or an artifact. A file is named, not fetched."""
    out = []
    for part in (holder or {}).get("parts") or []:
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("text"), str):
            out.append(part["text"])
        elif part.get("data") is not None:
            data = part["data"]
            data = data["value"] if isinstance(data, dict) and set(data) == {"id", "value"} else data      # a question of a LangGraph agent
            out.append(data if isinstance(data, str) else "```json\n" + json.dumps(data, ensure_ascii=False, indent=1) + "\n```")
        else:
            name = part.get("filename") or (part.get("file") or {}).get("name") if isinstance(part.get("file") or {}, dict) else None
            out.append(f"(It sent a file{f' named {name}' if name else ''}. OpenTeam does not fetch it.)")
    return "\n".join(out).strip()


def said(task: dict) -> str:
    """The answer of a task that is over: its results, else its last words."""
    told = words((task.get("status") or {}).get("message"))
    found = [t for t in map(words, (a for a in task.get("artifacts") or [] if isinstance(a, dict))) if t]
    asks = state(task) == "input-required"
    if asks:                       # the question, not what was done before it
        named = [words(a) for a in task.get("artifacts") or [] if isinstance(a, dict) and "interrupt" in str(a.get("name")).lower()]
        return (told or "\n\n".join(filter(None, named)) or "\n\n".join(found))[:TEXT]
    if found:
        return "\n\n".join(found)[:TEXT]
    history = [m for m in task.get("history") or [] if isinstance(m, dict) and str(m.get("role")).lower().endswith("agent")]
    return (told or (words(history[-1]) if history else ""))[:TEXT]


def turn(remote: Remote, given: dict, tell) -> dict:
    """One request until its task is over or needs the person."""
    context, task, wait = given.get("context"), given.get("task"), float(given.get("wait") or 900)
    remote.card()
    try:
        found, message = remote.send(given["prompt"], context, task, wait)
    except Trouble as error:
        if not task or error.code not in (-32001, -32004):
            if context and (error.code == -32001 or re.search(r"(context|thread|session)\b.{0,60}(not found|unknown|does not exist|expired)", str(error), re.I)):
                raise Trouble(str(error), "session_lost") from None
            raise
        found, message = remote.send(given["prompt"], context, None, wait)          # that task is over by now. This is a new one in the same talk
    if message:
        tell(session={"context": message.get("contextId") or context, "task": None})
        return {"status": "done", "text": words(message)[:TEXT]}
    if not found or not found.get("id"):
        raise Trouble("Its answer holds neither a message nor a task.")
    ident, pause, noted, failed = found["id"], 0.5, None, 0
    given["running"] = ident
    tell(session={"context": found.get("contextId") or context, "task": None})
    while state(found) not in OVER:
        note = words((found.get("status") or {}).get("message"))
        if note and note != noted:
            noted = note
            tell(note=note[:TEXT])
        time.sleep(pause)
        pause = min(pause * 1.3, 5)
        try:
            found, failed = remote.call("GetTask", {"id": ident}, 60), 0
        except Trouble as error:
            failed += 1
            if error.code not in ("away", 429, 500, 502, 503, 504) or failed > 6:
                raise
    given["running"] = None
    now, text = state(found), said(found)
    tell(session={"context": found.get("contextId") or context, "task": ident if now == "input-required" else None})
    if now in ("completed", "input-required"):
        return {"status": "done", "text": text or ("It asks for more, and does not say what." if now == "input-required" else "")}
    if now == "auth-required":
        return {"status": "auth", "error": f"It needs a sign-in of its own before it can go on: {text or 'it does not say which'}. Do that with the service, then ask again."}
    return {"status": "failed", "error": {"failed": "It could not do the task", "canceled": "The task was stopped on its side", "rejected": "It did not take the task"}[now]
            + (f": {text[:800]}" if text else ".")}


def main() -> None:
    given = json.loads(sys.stdin.read())

    def tell(**what):
        print(json.dumps(what), flush=True)

    def stop(*_):
        raise SystemExit(3)
    signal.signal(signal.SIGTERM, stop)
    remote = None
    try:
        remote = Remote(given["url"], given.get("header"), given.get("secret"), given.get("certs"))
        tell(end=turn(remote, given, tell))
    except Trouble as error:
        tell(end={"status": error.status, "error": str(error)})
    except SystemExit:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if remote and given.get("running"):
            try:
                remote.call("CancelTask", {"id": given["running"]}, 3)
            except Trouble:
                pass
        raise


if __name__ == "__main__":
    main()
