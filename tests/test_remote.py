"""The page on a phone: the second listener, pairing, what a phone may do, `tailscale serve` (a fake), and notices."""
import http.client
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from stage import Stage, until

from openteam.engine import approvals
from openteam.projects import opening
from openteam.server import remote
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

def test_only_what_tailscale_passes_on_is_answered_and_no_other_token_crosses_over(site):
    phone = paired(site)
    assert phone.call("GET", "/api/state")[0] == 200
    for headers, code in (({"Host": f"127.0.0.1:{site.port}"}, "bad_host"), ({"Tailscale-Funnel-Request": "?1"}, "funnel"),
                          ({"Tailscale-User-Login": None}, "no_identity"), ({"Tailscale-User-Login": "other@example.com"}, "other_account"),
                          ({"Origin": "https://evil.example"}, "bad_origin")):
        assert code_of(phone.call("GET", "/api/state", **headers)) == code
        assert code_of(phone.call("GET", "/", **headers)) == code
    assert code_of(phone.call("POST", "/api/thread", {}, Origin=None)) == "bad_origin"
    assert code_of(phone.call("POST", "/mcp", {})) == "only_here"
    for client in (Client(site.port, Authorization=f"Bearer {site.owner}"), Client(site.port, f"openteam={site.core.session(site.core.login_code())}")):
        assert client.call("GET", "/api/state")[0] == 401
        assert client.call("POST", "/api/thread", {"origin_ref": "web:1", "text": "x"})[0] == 401
    token = phone.cookie.split("=", 1)[1]
    mac = Client(site.main_port, Host=f"127.0.0.1:{site.main_port}", Origin=None)       # and the phone's does not work on the computer
    for headers in ({"Cookie": phone.cookie}, {"Cookie": f"openteam={token}"}, {"Authorization": f"Bearer {token}"}):
        assert mac.call("GET", "/api/state", **headers)[0] == 401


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


def test_a_phone_ends_when_unused_removed_or_switched_off(site):
    phone = paired(site)
    site.core.db.run("UPDATE devices SET seen=seen-?", 31 * 86400)
    assert phone.call("GET", "/api/state")[0] == 401 and not remote.devices(site.core)
    phone = paired(site)
    stream = socket.create_connection(("127.0.0.1", site.port), timeout=3)       # a live stream ends at once
    stream.sendall(f"GET /api/events HTTP/1.1\r\nHost: {NAME}\r\nTailscale-User-Login: {ME}\r\nCookie: {phone.cookie}\r\n\r\n".encode())
    assert b"200" in stream.recv(100)
    remote.revoke(site.core, remote.devices(site.core)[0]["id"])
    while stream.recv(1000):
        pass
    stream.close()
    assert phone.call("GET", "/api/state")[0] == 401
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


def test_everything_else_is_refused_to_a_phone(site, monkeypatch):
    started = []
    monkeypatch.setattr(opening, "_run", lambda *args: started.append(args) or 0)      # never Apple's real installer
    phone = paired(site)
    core = site.core
    room = phone.call("POST", "/api/thread", {"origin_ref": "web:p2", "text": "hello"})[1]["room"]
    site.finish(room)
    assert code_of(phone.call("POST", f"/api/rooms/{room}/say", {"text": "go", "access": "write"})) == "only_here"
    assert code_of(phone.call("POST", "/api/thread", {"origin_ref": "web:p3", "text": "go", "access": "write"})) == "only_here"
    with pytest.raises(Refused):
        core.set_access(Principal("web", device=1), room, "write")
    for path in ("/api/projects", "/api/choose-folder", "/api/members", "/api/crew", f"/api/conversations/{room}/delete", "/api/session",
                 "/api/memory", "/api/pulls/1/ready", "/api/teams", "/api/remote", "/api/remote/code", "/api/remote/devices/1/revoke",
                 "/api/apple-tools", "/api/a-route-added-later"):
        assert code_of(phone.call("POST", path, {})) == "only_here", path
    assert code_of(phone.call("GET", "/api/remote")) == "only_here"
    changing = [(scopes, here) for _, pattern, scopes, here, _ in routes.TABLE if "/api/remote" in pattern.pattern]
    assert changing and all(scopes == ("web",) and here for scopes, here in changing)
    owner = Client(site.main_port, Host=f"127.0.0.1:{site.main_port}", Origin=None, Authorization=f"Bearer {site.owner}")
    assert owner.call("POST", "/api/remote", {"on": True})[0] == 403         # nor an agent's client on the computer
    assert owner.call("POST", "/api/apple-tools", {})[0] == 403 and not started
    assert routes.find("POST", "/api/apple-tools")[1:3] == (("web",), True)


def test_the_setup_names_the_first_step_that_does_not_hold(tailscale, monkeypatch):
    seen = lambda: remote.status()["step"]
    monkeypatch.setenv("OPENTEAM_TAILSCALE_BIN", str(tailscale.folder / "missing"))
    assert seen() == 0
    monkeypatch.setenv("OPENTEAM_TAILSCALE_BIN", str(tailscale.bin))
    tailscale.set(status={"BackendState": "NeedsLogin"})
    assert seen() == 1
    tailscale.set(status={"BackendState": "Running", "Self": {"DNSName": NAME + "."}})
    assert seen() == 2
    tailscale.set(status={"BackendState": "Running", "Self": {"DNSName": NAME + "."}, "CertDomains": [NAME]})
    assert seen() == 3


# ---- tailscale ---------------------------------------------------------------------------------------------------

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

def test_notices_go_only_to_the_push_services_and_say_that_something_waits(site, monkeypatch):
    for bad in ("http://web.push.apple.com/x", "https://push.apple.com.evil.example/x", "https://127.0.0.1/x", "https://fcm.googleapis.com:8443/x",
                "https://evil.example/?https://fcm.googleapis.com/", "https://fcm.googleapis.com@evil.example/x", "https://fcm.googleapis.com\\@evil.example/"):
        assert not remote.endpoint_ok(bad), bad
    phone = paired(site)
    core, woken = site.core, []
    monkeypatch.setattr(remote, "push", lambda endpoint: woken.append(endpoint) or 201)
    assert phone.call("POST", "/api/push", {"endpoint": "https://evil.example/x"})[0] == 400
    assert phone.call("POST", "/api/push", {"endpoint": "https://web.push.apple.com/abc"})[0] == 200
    site.act = lambda seat, spec, tools: core.approvals.ask(tools.p.turn, "command", "run it", {"command": "ls"}) and "done"
    room = core.start_task(WEB, text="the long one", origin_ref="web:l")["room"]
    core.db.run("UPDATE runs SET started=started-120")
    remote.notify(core, "waiting", room)
    until(lambda: woken)
    assert "the long one" in phone.call("GET", "/api/notice")[1]["body"]
    assert Path(remote.vapid_key()).stat().st_mode & 0o777 == 0o600
    core.approvals.decide(WEB, until(lambda: core.approvals.pending())[0]["id"], True)
    site.finish(room)
