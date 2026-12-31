"""The page on a phone: the second listener, pairing, what a phone may do, `tailscale serve` (a fake), and notices."""
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from stage import Stage, until

from openteam.engine import approvals
from openteam.server import qr, remote
from openteam.server.http import Server
from openteam.system import routes
from openteam.system.callers import Principal, Refused

NAME = "mac.tail0000.ts.net"
ME = "person@example.com"
WEB = Principal("web")

FAKE = '''#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).parent
state = json.loads((here / "tailscale.json").read_text())
args = sys.argv[1:]
with open(here / "calls", "a") as log:
    log.write(" ".join(args) + "\\n")
if args == ["status", "--json"]:
    print(json.dumps(state["status"]))
elif args == ["serve", "status", "--json"]:
    web = {{"{name}:443": {{"Handlers": state["handlers"]}}}} if state["handlers"] else {{}}
    print(json.dumps({{"Web": web, "AllowFunnel": {{"{name}:443": state["funnel"]}}}}))
elif args[:2] == ["serve", "--bg"]:
    state["handlers"]["/"] = {{"Proxy": args[-1]}}
elif args[-1] == "off":
    if "--set-path=/" in args:
        del state["handlers"]["/"]
    else:
        state["handlers"] = {{}}
(here / "tailscale.json").write_text(json.dumps(state))
'''


class Tailscale:
    def __init__(self, folder):
        self.folder = folder
        self.bin = folder / "tailscale"
        self.bin.write_text(FAKE.format(python=sys.executable, name=NAME))
        self.bin.chmod(0o755)
        self.set(status={"BackendState": "Running", "Self": {"DNSName": NAME + "."}, "CertDomains": [NAME]}, handlers={}, funnel=False)

    def set(self, **values):
        file = self.folder / "tailscale.json"
        now = json.loads(file.read_text()) if file.exists() else {}
        file.write_text(json.dumps({**now, **values}))

    def handlers(self):
        return json.loads((self.folder / "tailscale.json").read_text())["handlers"]

    def calls(self):
        return (self.folder / "calls").read_text().splitlines()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def tailscale(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("OPENTEAM_HOME", str(home))
    monkeypatch.delenv("OPENTEAM_PORT", raising=False)
    (home / "config.toml").write_text(f"[remote]\nport = {free_port()}\n")
    fake = Tailscale(tmp_path)
    monkeypatch.setenv("OPENTEAM_TAILSCALE_BIN", str(fake.bin))
    return fake


class Client:
    """A request as `tailscale serve` passes it on; every header can be changed."""

    def __init__(self, port, cookie=None, **headers):
        self.port, self.cookie = port, cookie
        self.headers = {"Host": NAME, "Tailscale-User-Login": ME, "Origin": f"https://{NAME}", **headers}

    def call(self, method, path, body=None, raw=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        sent = {**self.headers, **({"Cookie": self.cookie} if self.cookie else {}), **headers}
        if body is not None:
            sent.setdefault("Content-Type", "application/json")
        connection.request(method, path, raw if raw is not None else json.dumps(body) if body is not None else None,
                           {k: v for k, v in sent.items() if v is not None})
        reply = connection.getresponse()
        data = reply.read()
        connection.close()
        kind = reply.getheader("Content-Type") or ""
        return reply.status, json.loads(data) if "json" in kind and data else data, reply


@pytest.fixture
def site(tailscale, tmp_path):
    home = Path(os.environ["OPENTEAM_HOME"])
    stage = Stage(home)
    stage.core.ensure_token_files()
    main = Server(stage.core, 0)
    stage.start()
    main.scheduler = stage.scheduler
    threading.Thread(target=main.serve_forever, daemon=True).start()
    remote.turn_on()
    stage.door = remote.start(main)
    stage.main_port, stage.port, stage.home, stage.tailscale = main.server_port, remote.port(), home, tailscale
    stage.owner = (home / "token").read_text().strip()
    yield stage
    stage.door.stop()
    remote._save(on=False)
    stage.door.sync()
    stage.stop()
    main.shutdown()
    main.server_close()


def paired(site, agent="Mozilla/5.0 (iPhone) Safari/1"):
    code = remote.pairing(site.core).new()
    status, _, reply = Client(site.port).call("POST", "/api/pair", {"code": code}, **{"User-Agent": agent})
    assert status == 200
    cookie = reply.getheader("Set-Cookie")
    assert cookie.startswith("__Host-openteam=") and all(part in cookie for part in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"))
    return Client(site.port, cookie.split(";")[0])


def code_of(reply):
    return reply[1]["error"]["code"]


# ---- the second listener ----------------------------------------------------------------------------------------

def test_only_what_tailscale_passes_on_is_answered(site):
    phone = paired(site)
    assert phone.call("GET", "/api/state")[0] == 200
    for headers, code in (({"Host": f"127.0.0.1:{site.port}"}, "bad_host"), ({"Host": "other.tail0000.ts.net"}, "bad_host"),
                          ({"Tailscale-Funnel-Request": "?1"}, "funnel"), ({"Tailscale-User-Login": None}, "no_identity"),
                          ({"Tailscale-User-Login": "other@example.com"}, "other_account"), ({"Origin": "https://evil.example"}, "bad_origin")):
        assert code_of(phone.call("GET", "/api/state", **headers)) == code
        assert code_of(phone.call("GET", "/", **headers)) == code
    assert code_of(phone.call("POST", "/api/thread", {}, Origin=None)) == "bad_origin"
    assert phone.call("GET", "/health")[0] == 404
    assert code_of(phone.call("POST", "/mcp", {})) == "only_here"


def test_no_other_token_or_cookie_crosses_over(site):
    phone = paired(site)
    for client in (Client(site.port, Authorization=f"Bearer {site.owner}"), Client(site.port, f"openteam={site.core.session(site.core.login_code())}")):
        assert client.call("GET", "/api/state")[0] == 401
        assert client.call("POST", "/api/thread", {"origin_ref": "web:1", "text": "x"})[0] == 401
        assert client.call("POST", "/mcp", {})[0] != 200
    token = phone.cookie.split("=", 1)[1]
    mac = Client(site.main_port, Host=f"127.0.0.1:{site.main_port}", Origin=None)
    assert mac.call("GET", "/api/state", Cookie=f"openteam={token}")[0] == 401
    assert mac.call("GET", "/api/state", Cookie=phone.cookie)[0] == 401
    assert mac.call("GET", "/api/state", Authorization=f"Bearer {token}")[0] == 401


def test_an_unpaired_phone_sees_only_the_page_for_the_code(site):
    stranger = Client(site.port)
    status, page, _ = stranger.call("GET", "/")
    assert status == 200 and b"Pair this phone" in page
    for path in ("/views/pair.js", "/styles/tokens.css", "/styles/pair.css", "/manifest.webmanifest", "/sw.js", "/assets/icon-180.png"):
        assert stranger.call("GET", path)[0] == 200, path
    for path in ("/app/start.js", "/index.html", "/api/state", "/api/events", "/api/notice"):
        assert stranger.call("GET", path)[0] == 401, path
    assert b'id="composer"' in paired(site).call("GET", "/")[1]


def test_a_code_works_once_ten_minutes_and_five_tries(site, monkeypatch):
    stranger, codes = Client(site.port), remote.pairing(site.core)
    code = codes.new()
    assert len(code) == 8 and not set(code) & set("0O1IL")
    for _ in range(4):
        assert code_of(stranger.call("POST", "/api/pair", {"code": "22222222"})) == "bad_code"
    assert code_of(stranger.call("POST", "/api/pair", {"code": "22222222"})) == "code_over"
    assert code_of(stranger.call("POST", "/api/pair", {"code": code})) == "code_over"
    code = codes.new()
    assert stranger.call("POST", "/api/pair", {"code": f"{code[:4]}-{code[4:]}".lower()})[0] == 200
    assert code_of(stranger.call("POST", "/api/pair", {"code": code})) == "code_over"
    code = codes.new()
    later = time.time() + 601
    monkeypatch.setattr(remote.time, "time", lambda: later)
    assert code_of(stranger.call("POST", "/api/pair", {"code": code})) == "code_over"


def test_a_phone_ends_after_thirty_days_without_use(site):
    phone = paired(site)
    assert remote.devices(site.core)[0]["name"] == "iPhone, Safari"
    site.core.db.run("UPDATE devices SET seen=seen-?", 29 * 86400)
    status, _, reply = phone.call("GET", "/api/state")
    assert status == 200 and "Max-Age=2592000" in reply.getheader("Set-Cookie")
    site.core.db.run("UPDATE devices SET seen=seen-?", 31 * 86400)
    assert phone.call("GET", "/api/state")[0] == 401 and not remote.devices(site.core)


def test_removing_a_phone_ends_its_live_stream_at_once(site):
    phone = paired(site)
    stream = socket.create_connection(("127.0.0.1", site.port), timeout=10)
    stream.sendall(f"GET /api/events HTTP/1.1\r\nHost: {NAME}\r\nTailscale-User-Login: {ME}\r\nCookie: {phone.cookie}\r\n\r\n".encode())
    assert b"200" in stream.recv(100)
    ident = remote.devices(site.core)[0]["id"]
    began = time.monotonic()
    remote.revoke(site.core, ident)
    while stream.recv(1000):
        pass
    assert time.monotonic() - began < 3
    stream.close()
    assert phone.call("GET", "/api/state")[0] == 401


def test_switching_off_closes_the_listener(site):
    remote.turn_off()
    site.door.sync()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", site.port), timeout=2)


# ---- what a phone may do ----------------------------------------------------------------------------------------

def test_a_phone_talks_answers_stops_uploads_and_allows_once(site, tmp_path):
    phone = paired(site)
    core = site.core
    seen = {}

    def act(seat, spec, tools):
        if "ask me" in spec.prompt and "answer" not in seen:
            seen["answer"] = core.approvals.ask(tools.p.turn, "command", "run the tests", {"command": "make test"}, wide=True, edit=True)
        return "done"
    site.act = act
    status, out, _ = phone.call("POST", "/api/thread", {"origin_ref": "web:p1", "text": "ask me"})
    assert status == 200, out
    approval = until(lambda: core.approvals.pending())[0]
    for body in ({"allow": True, "scope": "run"}, {"allow": True, "edited": "rm -rf ."}):
        assert code_of(phone.call("POST", f"/api/approvals/{approval['id']}", body)) == "only_here"
    assert phone.call("POST", f"/api/approvals/{approval['id']}", {"allow": True})[0] == 200
    assert until(lambda: seen.get("answer"))["allow"]
    site.finish(out["room"])
    # So is a command that sends a file with keys away, and never for a whole task.
    seen.clear()
    site.act = lambda seat, spec, tools: seen.setdefault("answer", core.approvals.ask(tools.p.turn, "command", "x", {"command": "scp .env a:b"}, wide=True)) and "done"
    out = phone.call("POST", "/api/thread", {"origin_ref": "web:p1", "text": "send"})[1]
    keys = until(lambda: core.approvals.pending())[0]
    assert keys["scopes"] == ["once"] and code_of(phone.call("POST", f"/api/approvals/{keys['id']}", {"allow": True})) == "only_here"
    assert phone.call("POST", f"/api/approvals/{keys['id']}", {"allow": False})[0] == 200
    site.finish(out["room"])
    # What was cut or looks like a secret is shown whole, and allowed, only on the computer.
    seen.clear()
    command = 'password="$(rm -rf /tmp/x)" ; ' + "true ; " * 4_000
    site.act = lambda seat, spec, tools: seen.setdefault("answer", core.approvals.ask(tools.p.turn, "command", command, {"command": command}, edit=True)) and "done"
    out = phone.call("POST", "/api/thread", {"origin_ref": "web:p1", "text": "again"})[1]
    hidden = until(lambda: core.approvals.pending())[0]
    assert hidden["detail"]["hidden"] and hidden["scopes"] == ["once"] and "rm -rf" not in core.db.value("SELECT group_concat(key || detail) FROM approvals")
    assert code_of(phone.call("POST", f"/api/approvals/{hidden['id']}", {"allow": True})) == "only_here"
    assert code_of(phone.call("GET", f"/api/approvals/{hidden['id']}/original")) == "only_here"
    whole = approvals._original(routes.Call(None, core, WEB, {}), hidden["id"])["command"]
    assert "".join(text for text, _ in whole) == command and [text for text, secret in whole if secret] == ['"$(rm -rf /tmp/x)"']
    assert core.approvals.decide(WEB, hidden["id"], True)["state"] == "allowed" and until(lambda: seen.get("answer"))["edited"] is None
    site.finish(out["room"])
    assert phone.call("POST", f"/api/rooms/{out['room']}/say", {"text": "thanks"})[0] == 200
    assert phone.call("POST", f"/api/rooms/{out['room']}/cancel", {})[0] in (200, 409)
    status, file, _ = phone.call("POST", "/api/files", raw=b"notes", **{"X-File-Name": "notes.txt"})
    assert status == 200 and file["name"] == "notes.txt"


def test_everything_else_is_refused_to_a_phone(site):
    phone = paired(site)
    core = site.core
    status, out, _ = phone.call("POST", "/api/thread", {"origin_ref": "web:p2", "text": "hello"})
    room = out["room"]
    site.finish(room)
    for access in ("write",):          # "ask" is allowed: the phone says yes to each action
        assert code_of(phone.call("POST", f"/api/rooms/{room}/say", {"text": "go", "access": access})) == "only_here"
        assert code_of(phone.call("POST", "/api/thread", {"origin_ref": "web:p3", "text": "go", "access": access})) == "only_here"
    with pytest.raises(Refused):
        core.set_access(Principal("web", device=1), room, "write")
    assert core.set_access(Principal("web", device=1), room, "read")
    for path in ("/api/projects", "/api/choose-folder", "/api/members", "/api/crew", "/api/members/ada/delete", f"/api/conversations/{room}/delete",
                 "/api/voice", "/api/session", "/api/memory",
                 f"/api/rooms/{room}/pull", "/api/pulls/1/ready", "/api/pulls/1/auto", "/api/pulls/1/review", "/api/teams", "/api/teams/build/delete", "/api/remote", "/api/remote/code", "/api/remote/devices/1/revoke", "/api/a-route-added-later"):
        assert code_of(phone.call("POST", path, {})) == "only_here", path
    for path in (f"/api/conversations/{room}/rename", "/api/link/start", "/api/pulls/1/look", "/api/pulls/1/seen", "/api/pulls/1/ask"):
        assert code_of(phone.call("POST", path, {})) != "only_here", path
    assert phone.call("POST", f"/api/conversations/{room}/shelf", {"pinned": True})[0] == 200
    assert code_of(phone.call("GET", "/api/remote")) == "only_here"
    assert phone.call("GET", "/api/state")[1]["device"]


def test_the_computer_manages_phones(site):
    paired(site)
    mac = Client(site.main_port, f"openteam={site.core.session(site.core.login_code())}",
                 Host=f"127.0.0.1:{site.main_port}", Origin=f"http://127.0.0.1:{site.main_port}")
    mac.headers.pop("Tailscale-User-Login")
    now = mac.call("GET", "/api/remote")[1]
    assert now["on"] and now["url"] == f"https://{NAME}/" and now["command"] == f"tailscale serve --bg --https=443 http://127.0.0.1:{site.port}"
    made = mac.call("POST", "/api/remote/code", {})[1]
    assert made["link"] == f"https://{NAME}/#pair={made['code']}" and len(made["qr"]) == len(made["qr"][0]) >= 21
    ident = now["devices"][0]["id"]
    assert mac.call("POST", f"/api/remote/devices/{ident}", {"name": "My phone"})[0] == 200
    assert mac.call("GET", "/api/remote")[1]["devices"][0]["name"] == "My phone"
    assert mac.call("POST", f"/api/remote/devices/{ident}/revoke", {})[0] == 200
    assert mac.call("POST", "/api/remote", {"on": False})[1]["on"] is False
    owner = Client(site.main_port, Host=f"127.0.0.1:{site.main_port}", Origin=None, Authorization=f"Bearer {site.owner}")
    assert owner.call("POST", "/api/remote", {"on": True})[0] == 403


# ---- tailscale ---------------------------------------------------------------------------------------------------

def test_on_says_what_is_missing(tailscale, monkeypatch):
    for values, code in (({"status": {"BackendState": "NeedsLogin"}}, "tailscale_off"),
                         ({"status": {"BackendState": "Running", "Self": {"DNSName": NAME}}}, "no_https"),
                         ({"status": {"BackendState": "Running", "Self": {"DNSName": ""}}}, "no_name")):
        tailscale.set(**values)
        with pytest.raises(Refused) as refused:
            remote.turn_on()
        assert refused.value.code == code and refused.value.next
    monkeypatch.setenv("OPENTEAM_TAILSCALE_BIN", "/nowhere/tailscale")
    with pytest.raises(Refused) as refused:
        remote.turn_on()
    assert refused.value.code == "no_tailscale" and "Install" in refused.value.next
    assert not remote.saved()


def test_serve_entry_is_only_ever_its_own(tailscale):
    for values, code in (({"funnel": True}, "funnel"), ({"funnel": False, "handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}, "port_taken")):
        tailscale.set(**values)
        with pytest.raises(Refused) as refused:
            remote.turn_on()
        assert refused.value.code == code
    other = {"/files": {"Path": "/tmp"}}
    tailscale.set(handlers=other)
    assert remote.turn_on()["url"] == f"https://{NAME}/"
    assert remote.turn_off()["command"] == "tailscale serve --https=443 --set-path=/ off"
    assert tailscale.handlers() == other and not remote.saved()["on"]
    tailscale.set(handlers={"/": {"Proxy": "http://127.0.0.1:3000"}})
    assert "command" not in remote.turn_off() and tailscale.handlers()
    tailscale.set(handlers={})
    remote.turn_on()
    assert remote.turn_off()["command"] == "tailscale serve --https=443 off" and not tailscale.handlers()


# ---- notices ------------------------------------------------------------------------------------------------------

def test_notices_go_only_to_the_push_services(tailscale):
    good = ("https://web.push.apple.com/QABC", "https://fcm.googleapis.com/fcm/send/a:b_c-d", "https://updates.push.services.mozilla.com/wpush/v2/x")
    assert all(map(remote.endpoint_ok, good))
    for bad in ("http://web.push.apple.com/x", "https://push.apple.com.evil.example/x", "https://127.0.0.1/x", "https://fcm.googleapis.com:8443/x",
                "https://evil.example/?https://fcm.googleapis.com/", "https://fcm.googleapis.com@evil.example/x", "https://fcm.googleapis.com\\@evil.example/", None):
        assert not remote.endpoint_ok(bad), bad


def test_a_push_is_empty_and_signed(tailscale, monkeypatch, tmp_path):
    sent = []

    class Service:
        def __init__(self, host, port, timeout):
            self.host = host

        def request(self, method, path, headers):
            sent.append((self.host, method, path, headers))

        def getresponse(self):
            return type("Reply", (), {"status": 201})()

        def close(self):
            pass
    monkeypatch.setattr(remote, "HTTPSConnection", Service)
    assert remote.push("https://fcm.googleapis.com/fcm/send/abc") == 201
    host, method, path, headers = sent[0]
    assert (host, method, path, headers["Content-Length"]) == ("fcm.googleapis.com", "POST", "/fcm/send/abc", "0")
    key = Path(remote.vapid_key())
    assert key.stat().st_mode & 0o777 == 0o600
    token = headers["Authorization"].split("t=")[1].split(",")[0]
    signed, _, signature = token.rpartition(".")
    raw = remote.base64.urlsafe_b64decode(signature + "==")
    assert len(raw) == 64

    def number(data):
        data = data.lstrip(b"\0")
        data = b"\0" + data if data[0] & 0x80 else data
        return bytes([2, len(data)]) + data
    body = number(raw[:32]) + number(raw[32:])
    (tmp_path / "sig").write_bytes(bytes([0x30, len(body)]) + body)
    subprocess.run(["openssl", "ec", "-in", str(key), "-pubout", "-out", str(tmp_path / "pub")], check=True, capture_output=True)
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(tmp_path / "pub"), "-signature", str(tmp_path / "sig")],
                   input=signed.encode(), check=True, capture_output=True)


def test_what_waits_and_what_took_long_is_told(site, monkeypatch):
    phone = paired(site)
    core, woken = site.core, []
    monkeypatch.setattr(remote, "push", lambda endpoint: woken.append(endpoint) or (410 if "gone" in endpoint else 201))
    assert phone.call("GET", "/api/push")[1]["on"] is False
    assert phone.call("POST", "/api/push", {"endpoint": "https://evil.example/x"})[0] == 400
    assert phone.call("POST", "/api/push", {"endpoint": "https://web.push.apple.com/abc"})[0] == 200

    site.act = lambda seat, spec, tools: "quick"
    quick = core.start_task(WEB, text="quick one", origin_ref="web:q")["room"]
    site.finish(quick)
    time.sleep(0.3)
    assert not woken and not phone.call("GET", "/api/notice")[1]

    def ask(seat, spec, tools):
        core.db.run("UPDATE runs SET started=started-120")
        core.approvals.ask(tools.p.turn, "command", "run it", {"command": "ls"})
        return "done"
    site.act = ask
    long = core.start_task(WEB, text="the long one", origin_ref="web:l")["room"]
    until(lambda: woken)
    notice = phone.call("GET", "/api/notice")[1]
    assert notice["title"] == "OpenTeam needs you" and "waits" in notice["body"] and "the long one" in notice["body"] and notice["room"] == long
    core.approvals.decide(WEB, core.approvals.pending()[0]["id"], True)
    site.finish(long)
    until(lambda: len(woken) == 2)
    assert "has ended" in phone.call("GET", "/api/notice")[1]["body"]

    phone.call("POST", "/api/push", {"endpoint": "https://fcm.googleapis.com/gone"})
    remote.notify(core, "waiting", long)
    until(lambda: not remote.devices(core)[0]["notices"])


# ---- the QR code -----------------------------------------------------------------------------------------------------

def read_qr(rows):
    """A decoder of its own, from the standard: format bits, unmasking, the zigzag, the blocks and their check bytes."""
    side = len(rows)
    version = (side - 17) // 4
    at = lambda x, y: int(rows[y][x])
    bits = 0
    for i, (x, y) in enumerate([(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]):
        bits |= at(x, y) << i
    bits ^= 0x5412
    assert bits >> 13 == 0, "level M"
    mask = [lambda i, j: (i + j) % 2, lambda i, j: i % 2, lambda i, j: j % 3, lambda i, j: (i + j) % 3, lambda i, j: (i // 2 + j // 3) % 2,
            lambda i, j: i * j % 2 + i * j % 3, lambda i, j: (i * j % 2 + i * j % 3) % 2, lambda i, j: (i * j % 3 + (i + j) % 2) % 2][bits >> 10 & 7]
    centres = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}[version]

    def function(x, y):
        if x == 6 or y == 6 or (x < 9 and y < 9) or (x >= side - 8 and y < 9) or (x < 9 and y >= side - 8):
            return True
        if version >= 7 and ((x >= side - 11 and y < 6) or (y >= side - 11 and x < 6)):
            return True
        return any(abs(x - cx) <= 2 and abs(y - cy) <= 2 and not (cx == 6 and cy in (6, centres[-1])) and not (cy == 6 and cx == centres[-1])
                   for cx in centres for cy in centres)
    data, columns = [], [c for c in range(side - 1, -1, -1) if c != 6]
    for pair in range(len(columns) // 2):
        order = range(side) if pair % 2 else range(side - 1, -1, -1)
        data += [at(x, y) ^ (mask(y, x) == 0) for y in order for x in columns[2 * pair:2 * pair + 2] if not function(x, y)]
    words = [int("".join(map(str, data[i:i + 8])), 2) for i in range(0, len(data) - 7, 8)]
    extra, sizes = {1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32] * 2), 5: (24, [43] * 2), 6: (16, [27] * 4), 7: (18, [31] * 4),
                    8: (22, [38] * 2 + [39] * 2), 9: (22, [36] * 3 + [37] * 2), 10: (26, [43] * 4 + [44])}[version]
    assert len(words) == sum(sizes) + extra * len(sizes)
    blocks, it = [[] for _ in sizes], iter(words)
    for i in range(max(sizes)):
        for block, size in zip(blocks, sizes):
            if i < size:
                block.append(next(it))
    checks = [[] for _ in sizes]
    for i in range(extra):
        for check in checks:
            check.append(next(it))
    power = [1]
    for _ in range(254):
        power.append((power[-1] << 1) ^ (0x11D if power[-1] & 0x80 else 0))
    for block, check in zip(blocks, checks):
        for root in range(extra):          # a right block is zero at every root of the generator
            value = 0
            for word in block + check:
                value = (power[(power.index(value) + root) % 255] if value else 0) ^ word
            assert value == 0, "a check byte is wrong"
    stream = "".join(format(w, "08b") for block in blocks for w in block)
    assert stream[:4] == "0100"
    wide = 16 if version > 9 else 8
    length = int(stream[4:4 + wide], 2)
    return bytes(int(stream[4 + wide + 8 * i:12 + wide + 8 * i], 2) for i in range(length)).decode()


@pytest.mark.parametrize("length", [1, 14, 15, 27, 43, 63, 85, 107, 123, 153, 181, 213])
def test_qr_codes_of_every_size_can_be_read(length):
    text = (f"https://{NAME}/#pair=ABCD2345 " * 8)[:length]
    assert read_qr(qr.encode(text)) == text


def test_qr_refuses_what_does_not_fit():
    with pytest.raises(ValueError):
        qr.encode("x" * 214)


def test_every_route_of_remote_that_changes_phones_is_for_the_computer():
    changing = [(pattern.pattern, scopes, here) for method, pattern, scopes, here, _ in routes.TABLE if "/api/remote" in pattern.pattern]
    assert changing and all(scopes == ("web",) and here for _, scopes, here in changing)
