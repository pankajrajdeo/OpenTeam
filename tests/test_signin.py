"""Signing in to a tool server in the browser, against a small service that does it as the MCP specification says."""
import base64
import hashlib
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from openteam.agents import signin, tools
from openteam.system import trust
from openteam.system.callers import Refused


class Service(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.at = f"http://127.0.0.1:{self.server_port}"
        self.meta, self.good, self.refresh, self.lasts, self.made, self.proof = {}, "key-1", "again-1", 3600, 0, None
        self.resource, self.client, self.open = f"{self.at}/mcp", b"me:s3cret", False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, **headers):
        data = json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(data)), **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        s = self.server
        if self.path == "/.well-known/oauth-protected-resource/mcp":
            return self.reply(200, {"resource": s.resource, "authorization_servers": [s.at + "/who"], "scopes_supported": ["read", "write"]})
        if self.path == "/.well-known/oauth-authorization-server/who":
            return self.reply(200, {"issuer": s.at + "/who", "authorization_endpoint": s.at + "/authorize", "token_endpoint": s.at + "/token",
                                    "registration_endpoint": s.at + "/register", "code_challenge_methods_supported": ["S256"],
                                    "token_endpoint_auth_methods_supported": ["client_secret_basic"], **s.meta})
        self.reply(404, {})

    def do_POST(self):
        s, raw = self.server, self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/register":
            s.made += 1
            s.back = json.loads(raw)["redirect_uris"][0]
            return self.reply(201, {"client_id": "me", "client_secret": "s3cret", "token_endpoint_auth_method": "client_secret_basic"})
        if self.path == "/token":
            form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            basic = self.headers.get("Authorization") == "Basic " + base64.b64encode(s.client).decode()
            proof = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).decode().rstrip("=")
            right = form.get("code") == "c0de" and proof == s.proof and form.get("redirect_uri") == s.back or form.get("refresh_token") == s.refresh
            if not (basic and right and form["resource"] == s.resource):
                return self.reply(400, {"error": "invalid_grant", "error_description": "No longer valid"})
            if "refresh_token" in form:
                s.good, s.refresh = s.good + "+", s.refresh + "+"
            return self.reply(200, {"access_token": s.good, "refresh_token": s.refresh, "token_type": "Bearer", "expires_in": s.lasts})
        if self.headers.get("Authorization") != f"Bearer {s.good}" and not s.open:
            return self.reply(401, {}, WWW_Authenticate=f'Bearer resource_metadata="{s.at}/.well-known/oauth-protected-resource/mcp"')
        message = json.loads(raw)
        self.reply(200, {"jsonrpc": "2.0", "id": message.get("id"), "result": {"tools": [{"name": "find", "description": "Finds"}]}})


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("NO_PROXY", "*")
    signin._open.clear()
    service = Service()
    threading.Thread(target=service.serve_forever, args=(0.05,), daemon=True).start()
    yield service
    service.shutdown()


class Call:
    def __init__(self, **args):
        self.args = args


def add(service, name="issues", **more):
    return tools._save(Call(name=name, url=service.at + "/mcp", free=True, **more))


def browser(service, name="issues", **answer):
    """The person signs in; returns what the browser brings back."""
    way = tools._act(Call(), name, "signin")
    asked = {k: v[0] for k, v in parse_qs(urlsplit(way["open"]).query).items()}
    assert way["at"] == urlsplit(service.at).netloc and asked["code_challenge_method"] == "S256" and asked["resource"] == service.resource
    service.proof = asked["code_challenge"]
    return {"state": asked["state"], "code": "c0de", **answer}


def test_the_person_signs_in_and_a_member_gets_the_key(service, tmp_path):
    made = add(service)
    assert made["tools"] == [] and made["state"] == "sign_in" and made["signed"] is None, "it is kept, and waits for the sign-in"
    assert signin.finish(browser(service)) == "issues"
    assert [t["name"] for t in tools._act(Call(), "issues", "try")["tools"]] == ["find"]
    given, withheld = tools.of_seat(["issues"], write=False, asks=False)
    assert given["issues"]["headers"] == {"Authorization": "Bearer key-1"} and not withheld
    [shown] = tools._list(Call())
    assert shown["signed"] == "in" and "key-1" not in json.dumps(shown) and "s3cret" not in json.dumps(shown)
    assert (tmp_path / "home" / "signins.json").stat().st_mode & 0o77 == 0
    tools._act(Call(), "issues", "delete")
    assert "key-1" not in (tmp_path / "home" / "signins.json").read_text()


def test_only_the_answer_that_was_asked_for_counts_and_only_once(service):
    add(service)
    back = browser(service)
    for wrong in ({**back, "state": "guess"}, {"code": "c0de"}):
        with pytest.raises(signin.Trouble, match="not known"):
            signin.finish(wrong)
    signin.finish(back)
    with pytest.raises(signin.Trouble, match="not known"):
        signin.finish(back)
    for bad, says in (({"iss": "https://evil.example"}, "another service"), ({"code": "", "error": "access_denied"}, "access_denied"), ({"code": "other"}, "No longer valid")):
        with pytest.raises(signin.Trouble, match=says):
            signin.finish(browser(service, **bad))
    assert b"<script>" not in signin.page("x", "<script>alert(1)</script>")


def test_only_certificates_that_macos_trusts_are_taken_over(monkeypatch):
    good, bad = (f"-----BEGIN CERTIFICATE-----\n{x}\n-----END CERTIFICATE-----" for x in ("good", "bad"))

    def ask(what, *args):
        return SimpleNamespace(stdout=f"{good}\n{bad}\n{good}\n", returncode=0 if what != "verify-cert" or "good" in Path(args[1]).read_text() else 1)
    monkeypatch.setattr(trust, "_ask", ask)
    monkeypatch.setattr(trust.sys, "platform", "darwin")
    trust.added.cache_clear()
    assert trust.added() == good
    monkeypatch.setattr(trust, "added", lambda: "")
    made = trust.context()
    assert made.check_hostname and made.verify_mode == ssl.CERT_REQUIRED


def test_a_hostile_tool_server_gets_no_key_of_another(service):
    add(service)
    service.resource = "https://mcp.other.example/mcp"
    with pytest.raises(Refused, match="another service"):
        tools._act(Call(), "issues", "signin")
    service.resource = f"{service.at}/mcp"
    for meta, says in (({"authorization_endpoint": "javascript:alert(1)"}, "not safe"), ({"token_endpoint": "http://192.168.1.1/x"}, "not safe"),
                       ({"registration_endpoint": None}, "Register it there"), ({"code_challenge_methods_supported": ["plain"]}, "safe enough")):
        service.meta = meta
        with pytest.raises(Refused, match=says):
            tools._act(Call(), "issues", "signin")
    service.meta = {}
    signin.finish(browser(service))
    entry = tools.known()["issues"]
    assert signin.header("issues", {**entry, "url": service.at + "/elsewhere"}) == {}, "a sign-in belongs to one address"
