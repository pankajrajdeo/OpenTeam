"""HTTP, MCP, and the real daemon and bridge as processes, with the fake CLIs."""
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from stage import Stage, git, until

from openteam.agents import fence
from openteam.server.http import Server
from openteam.system.callers import OWNER
from openteam.system.redact import redact

ROOT = Path(__file__).resolve().parent.parent


class Client:
    def __init__(self, port, token=None):
        self.port, self.token = port, token

    def call(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        if self.token:
            headers.setdefault("Authorization", f"Bearer {self.token}")
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        reply = connection.getresponse()
        data = reply.read()
        connection.close()
        kind = reply.getheader("Content-Type") or ""
        return reply.status, json.loads(data) if "json" in kind and data else data, reply

    def tool(self, name, _meta=None, **args):
        _, body, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                "params": {"name": name, "arguments": args, "_meta": _meta or {}}})
        return json.loads(body["result"]["content"][0]["text"])


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The server inside the test, over a stage."""
    home = tmp_path / "home"
    monkeypatch.setenv("OPENTEAM_HOME", str(home))
    monkeypatch.delenv("OPENTEAM_PORT", raising=False)
    (tmp_path / "repo").mkdir()
    stage = Stage(home)
    stage.repo = str((tmp_path / "repo").resolve())
    stage.core.ensure_token_files()
    server = Server(stage.core, 0)
    stage.start()
    server.scheduler = stage.scheduler
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stage.port = server.server_port
    stage.owner = Client(stage.port, (home / "token").read_text().strip())
    stage.slack = Client(stage.port, (home / "slack-token").read_text().strip())
    stage.teams = Client(stage.port, (home / "teams-token").read_text().strip())
    yield stage
    stage.stop()
    server.shutdown()
    server.server_close()


SEATS = [{"harness": "claude", "name": "a"}]


def test_host_origin_and_token(site):
    port = site.port
    assert site.owner.call("GET", "/api/state")[0] == 200
    for host in ("evil.example", f"evil.example:{port}", "127.0.0.1", f"127.0.0.1:{port + 1}"):
        for path in ("/", "/health", "/api/state", "/api/events"):
            assert site.owner.call("GET", path, Host=host)[1]["error"]["code"] == "bad_host"
    for origin in ("http://evil.example", f"http://127.0.0.1:{port + 1}", "null", f"https://127.0.0.1:{port}"):
        for method, path in (("GET", "/api/state"), ("POST", "/mcp"), ("POST", "/api/tasks"), ("POST", "/api/session")):
            assert site.owner.call(method, path, {} if method == "POST" else None, Origin=origin)[1]["error"]["code"] == "bad_origin"
    assert site.owner.call("GET", "/api/state", Origin=f"http://localhost:{port}")[0] == 200
    assert Client(port).call("GET", "/api/state")[0] == 401
    assert Client(port, "wrong").call("POST", "/mcp", {})[0] == 401
    assert site.owner.call("POST", "/api/tasks", {}, **{"Content-Type": "text/plain"})[0] == 415
    assert oct((Path(os.environ["OPENTEAM_HOME"]) / "token").stat().st_mode)[-3:] == "600"


def test_web_session_is_the_persons_and_the_page_serves_only_itself(site):
    guest = Client(site.port)
    code = site.core.login_code()
    assert site.core.principal(code) is None
    status, _, reply = guest.call("POST", "/api/session", {"code": code})
    cookie = reply.getheader("Set-Cookie")
    assert status == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert guest.call("POST", "/api/session", {"code": code})[1]["error"]["code"] == "bad_code"       # works once
    crumb = {"Cookie": cookie.split(";")[0], "Origin": f"http://127.0.0.1:{site.port}"}
    assert guest.call("POST", "/api/tasks", {"text": "x"}, Cookie=crumb["Cookie"])[1]["error"]["code"] == "bad_origin"
    odd = {**crumb, "Cookie": 'other={"x":1}; ' + crumb["Cookie"]}  # set by another site on this computer
    assert guest.call("GET", "/api/state", **odd)[1]["me"] == {"scope": "web"}
    assert guest.call("POST", "/mcp", {}, **crumb)[0] == 401  # the page has no agent tools
    assert guest.call("GET", "/api/state", Cookie=f"openteam={site.owner.token}")[0] == 401
    status, first, _ = guest.call("POST", "/api/tasks", {"text": "hello", "request_id": "2"}, **crumb)
    assert status == 200 and guest.call("POST", "/api/tasks", {"text": "hello", "request_id": "2"}, **crumb)[1] == first
    site.finish(first["room"])
    state, ends = lambda: guest.call("GET", "/api/state", **crumb), lambda: site.core.db.value("SELECT expires FROM tokens WHERE scope='web'")
    site.core.db.run("UPDATE tokens SET expires=? WHERE scope='web'", time.time() + 3600)
    assert state()[2].getheader("Set-Cookie") and ends() > time.time() + 29 * 86400      # renewed while it is used
    site.core.db.run("UPDATE tokens SET expires=? WHERE scope='web'", time.time() - 1)
    assert state()[0] == 401                                                              # an ended one does not come back

    status, body, reply = Client(site.port).call("GET", "/")
    policy = reply.getheader("Content-Security-Policy")
    assert status == 200 and "default-src 'none'" in policy and "script-src 'self'" in policy and "'unsafe-" not in policy
    for path in ("/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "/instructions/seat.md"):
        assert Client(site.port).call("GET", path)[0] == 404


def test_mcp_takes_only_arguments_of_the_right_type(site):
    def start(**more):
        return site.owner.tool("start_team", **{"task": "x", "seats": SEATS, "cwd": site.repo, "dry_run": True, **more})
    for wrong in ({"seats": [{"harness": "claude", "write": "false"}]}, {"share": "false"}, {"dry_run": 0}, {"tsak": "x"},
                  {"wait_seconds": "30"}, {"seats": "claude"}, {"seats": [{"harness": ["claude"]}]}):
        assert start(**wrong)["error"]["code"] == "invalid", wrong
    assert site.core.rooms(OWNER) == [] and start()["seats"][0]["write"] is False
    # the bridge supplies the folder and the request id
    meta = {"openteam/cwd": site.repo, "openteam/request_id": "abc"}
    first = site.owner.tool("start_team", meta, task="x", seats=SEATS)
    assert first["cwd"] == site.repo and site.owner.tool("start_team", meta, task="x", seats=SEATS) == first
    result = site.owner.tool("team_result", room=first["room"], wait_seconds=10)
    assert result["answers"][0]["answer"] == "answer of a" and "untrusted" in result["warning"]


def test_token_scopes_over_http(site):
    other = site.owner.tool("start_team", task="private", seats=SEATS, cwd=site.repo, wait_seconds=10)["room"]
    seen = {}

    def act(seat, spec, tools):
        mine = Client(site.port, spec.token)
        listed = mine.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]
        seen["tools"] = [t["name"] for t in listed["result"]["tools"]]
        seen["start"] = mine.tool("start_team", task="x", seats=SEATS)["error"]["code"]
        seen["read"] = mine.tool("read_transcript", room=other)["error"]["code"]
        seen["room"] = mine.tool("read_room", room=other)["error"]["code"]
        seen["api"] = [mine.call(*c)[0] for c in (("GET", f"/api/rooms/{other}"), ("GET", "/api/rooms"), ("GET", "/api/events"),
                                                  ("POST", "/api/tasks", {"text": "x"}), ("POST", f"/api/rooms/{other}/say", {"text": "x"}))]
        assert mine.tool("submit_result", answer="handed in", summary="s")["accepted"]
        seen["token"] = spec.token
        return "bye"
    site.act = act
    result = site.owner.tool("start_team", task="x", seats=SEATS, cwd=site.repo, wait_seconds=10)
    assert result["answers"][0]["answer"] == "handed in"
    assert seen["tools"] == ["read_room", "recall", "ask_user", "ask_for_tool", "share_file", "remember", "propose_check", "propose_routine", "propose_skill",
                             "check_back", "submit_result"]  # message_teammate only when there is one to ask
    assert (seen["start"], seen["read"], seen["room"]) == ("not_allowed", "not_allowed", "invalid")
    assert seen["api"] == [403] * 5
    assert Client(site.port, seen["token"]).call("POST", "/mcp", {})[0] == 401  # over with the turn

    assert site.slack.call("POST", "/mcp", {})[0] == 403
    assert site.slack.call("GET", f"/api/rooms/{other}")[0] == 404
    assert site.slack.call("GET", "/api/rooms")[1] == []
    assert site.slack.call("POST", "/api/tasks", {"text": "x", "project": site.repo})[1]["error"]["code"] == "unknown_project"
    room = site.slack.call("POST", "/api/thread", {"text": "x", "origin_ref": "D1:1"})[1]["room"]
    assert site.slack.call("GET", f"/api/rooms/{room}")[0] == 200 and site.teams.call("GET", f"/api/rooms/{room}")[0] == 404
    assert site.teams.call("GET", "/api/rooms")[1] == site.teams.call("GET", "/api/deliveries")[1] == []
    assert site.teams.call("POST", "/mcp", {})[0] == 403


def test_redaction():
    head = "-----BEGIN RSA PRIVATE " + "KEY-----"
    for text, secret in (
            ("sk-proj-" + "Ab1" * 10, "Ab1"), ("ghp_" + "a1" * 18, "a1a1"), ("xox" + "b-123456789012-abcdefABCDEF", "abcdef"), ("xap" + "p-1-A0-123-abcdef", "abcdef"),
            ("AKIA" + "A1" * 8, "A1A1"), ("eyJ" + "hbGciOiJI.eyJ" + "zdWIiOiIx.abcdefghijkl", "abcdefgh"), ("crw_" + "a1-_" * 10, "a1-_"), ("gsk_" + "a1B2" * 8, "a1B2"),
            (f"{head}\nabc\n{head.replace('BEGIN', 'END')}", "abc"), (f"{head}\nMIIabc+/=\nMIIdef", "MIIdef"), ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCY1234", "wJalr"),
            ('"password": "correct-horse-1"', "horse"), (r'{\"api_key\":\"0123456789abcdef0123\"}', "abcdef"), ("postgres://me:hunter22@db/x", "hunter"),
            ("DB_PASSWORD=Fake!2026pass", "2026"), ("Authorization: Bearer fake1234567", "fake1234567"), ("Authorization: Basic YWxpY2U6cGFz", "YWxp"),
            ("curl -s -u alice:Fake!2026pass https://x", "2026"), ("X-API-Key: 0123456789abcdef0123456789abcdef", "abcdef"), ("Cookie: session=0123456789abcdef", "0123"),
            ("redis://:FakePassword123@cache", "Fake"), ("AccountKey=AbCdEfGhIjKlMnOp0123+/==", "AbCd"), ("https://x/y?sig=AbCdEf1234567890abcd%3D&a=1", "AbCd")):
        assert secret not in redact(text) and redact(redact(text)) == redact(text), redact(text)
    started = time.monotonic()
    redact("token_" * 20_000 + "!")
    assert time.monotonic() - started < 2
    for plain in ("token = get_token()", "max_tokens: 4096", "the password field is empty", "secret_name = config.secret_name", "see src/auth/token_store.py:120",
                  "commit 0123456789abcdef0123456789abcdef01234567", "sk-learn is a library", 'token_url = "https://oauth2.example.com/token"', "Authorization: Bearer ${TOKEN}"):
        assert redact(plain) == plain


# ---- processes --------------------------------------------------------------------------------------

class Daemon:
    def __init__(self, home, port):
        self.home, self.port, self.process = home, port, None

    def env(self, **more):
        return {**os.environ, "OPENTEAM_HOME": str(self.home), "OPENTEAM_PORT": str(self.port), "PYTHONPATH": str(ROOT / "src"),
                "FAKE_LOG": str(self.home / "fake.log"), **more}

    def start(self, **more):
        self.process = subprocess.Popen([sys.executable, "-m", "openteam.server.http"], env=self.env(**more))
        until(self.up)
        self.client = Client(self.port, (self.home / "token").read_text().strip())
        return self

    def up(self):
        try:
            return Client(self.port).call("GET", "/health")[1]["pid"] == self.process.pid
        except OSError:
            return False

    def end(self, number):
        self.process.send_signal(number)
        self.process.wait(20)

    def starts(self):
        """Every start of a fake CLI so far."""
        log = self.home / "fake.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def daemon(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "home").mkdir()
    (tmp_path / "repo").mkdir()
    made = Daemon(tmp_path / "home", port)
    made.repo = str((tmp_path / "repo").resolve())
    yield made
    if made.process and made.process.poll() is None:
        made.end(signal.SIGTERM)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def running_pids(daemon):
    import sqlite3
    with sqlite3.connect(daemon.home / "openteam.db") as db:
        return [pid for pid, session in db.execute("SELECT pid, session_id FROM turns WHERE state='running'") if pid and session]


def test_a_team_at_work_ends_by_itself_after_a_kill_and_nothing_is_done_twice(daemon):
    """One member has finished before OpenTeam is killed, the other one is in the middle of a command."""
    home, call = daemon.home, lambda path, **body: daemon.client.call("POST" if body else "GET", path, body or None)[1]
    repo = Path(daemon.repo)
    (repo / "a.txt").write_text("a\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "first"]):
        git(repo, *args)
    (home / "config.toml").write_text(f'[projects]\none = "{repo}"\n')
    daemon.start()
    quick, slow = "[[fake:claude do=echo quick >> quick.txt]]", "[[fake:claude do=test -e half || (touch half; sleep 300)]] [[fake:claude do=echo slow >> slow.txt]]"
    room = call("/api/thread", origin_ref="web:1", text="Keep two files.", project="one", access="write")["room"]
    tasks = lambda: {t["title"]: t["state"] for t in call(f"/api/todo?room={room}")["tasks"]}
    assert daemon.client.tool("team_result", room=room, wait_seconds=20)["state"] == "done"
    for title, text in (("Quick", quick), ("Slow", slow)):
        call("/api/todo", room=room, title=title, text=text, **{"for": "claude"})
    until(lambda: list((home / "copies").rglob("half")) and tasks()["Quick"] == "done", 40)
    [orphan] = until(lambda: running_pids(daemon))
    daemon.end(signal.SIGKILL)
    assert alive(orphan)
    daemon.start()
    until(lambda: call(f"/api/rooms/{room}")["runs"][-1]["state"] == "done", 40)
    assert tasks() == {"Quick": "done", "Slow": "done"} and not alive(orphan)
    copy = Path(call(f"/api/rooms/{room}")["room"]["cwd"])
    assert (copy / "quick.txt").read_text() == "quick\n" and (copy / "slow.txt").read_text() == "slow\n"
    assert git(copy, "log", "--merges", "--format=%s").count("Task") == 2
    asked = [s["stdin"] for s in daemon.starts()]
    assert [sum(f"is number {n}:" in p for p in asked) for n in (1, 2)] == [1, 2] and sum("You were interrupted" in p for p in asked) == 1


@pytest.mark.parametrize("number", [signal.SIGKILL, signal.SIGTERM])
def test_daemon_stopped_mid_turn_finishes_after_a_restart(daemon, number):
    daemon.start(FAKE_CLI="[[fake:claude hang]]")
    seats = [{"harness": "claude"}, {"harness": "codex"}, {"harness": "antigravity"}]
    room = daemon.client.tool("start_team", task="look", seats=seats, cwd=daemon.repo)["room"]
    until(lambda: [s["state"] for s in daemon.client.tool("team_status", room=room)["seats"]] == ["running", "done", "done"])
    orphan = until(lambda: running_pids(daemon))[0]
    daemon.end(number)
    assert alive(orphan) == (number == signal.SIGKILL)
    daemon.start()
    result = daemon.client.tool("team_result", room=room, wait_seconds=20)
    assert not alive(orphan)
    assert result["state"] == "done" and {a["seat"]: a["answer"] for a in result["answers"]} == {
        "claude": "fake claude answer", "codex": "fake codex answer", "antigravity": "fake agy answer"}
    entries = daemon.client.tool("read_transcript", room=room)["entries"]
    assert [e["kind"] for e in entries] == ["ask"] + ["answer"] * 3
    first, second = [s for s in daemon.starts() if s["harness"] == "claude"]
    assert "--resume" in second["argv"] and "outcome is unknown" in second["stdin"] and "--resume" not in first["argv"]


def test_one_daemon_and_a_write_turn_in_the_own_folder_waits_for_the_person_after_a_kill(daemon):
    daemon.start(FAKE_CLI="[[fake hang]]")
    room = daemon.client.tool("start_team", task="x", seats=[{"harness": "codex", "write": True}], cwd=daemon.repo)["room"]
    until(lambda: running_pids(daemon))
    daemon.end(signal.SIGKILL)
    daemon.start()
    until(lambda: daemon.client.tool("team_result", room=room)["state"] == "needs_input")
    assert len(daemon.starts()) == 1
    second = subprocess.run([sys.executable, "-m", "openteam.server.http"], env=daemon.env(OPENTEAM_PORT=str(daemon.port + 1)),
                            capture_output=True, text=True, timeout=20)
    assert second.returncode == 1 and "running already" in second.stderr


@pytest.mark.skipif(bool(fence.missing()), reason="no sandbox here")
def test_seats_use_their_tools_through_the_real_cli_path(daemon):
    (daemon.home / "agents.json").write_text('{"copilot": {"kind": "known"}}')
    (daemon.home.parent / "person").mkdir()
    daemon.start(HOME=str(daemon.home.parent / "person"))
    task = ('Use your tools.\n[[fake:claude tool=submit_result {"answer": "by tool", "summary": "s"}]]'
            '[[fake:codex tool=start_team {"task": "x"}]][[fake:agy tool=submit_result {"answer": "by agy"}]]'
            '[[fake:copilot tool=submit_result {"answer": "by copilot"}]]')      # it speaks ACP, inside the sandbox
    seats = [{"harness": "claude"}, {"harness": "codex"}, {"harness": "antigravity"}, {"harness": "copilot"}]
    result = daemon.client.tool("start_team", task=task, seats=seats, cwd=daemon.repo, wait_seconds=20)
    assert [a["answer"] for a in result["answers"]] == ["by tool", "fake codex answer", "by agy", "by copilot"]
    assert any("codex: No tool 'start_team'" in n for n in result["notices"])


class Bridge:
    def __init__(self, daemon, **more):
        code = "import sys; from openteam.server.bridge import main; sys.exit(main())"
        self.process = subprocess.Popen([sys.executable, "-c", code], env=daemon.env(**more), cwd=daemon.repo, text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.number = 0

    def send(self, method, **params):
        self.number += 1
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params}) + "\n")
        self.process.stdin.flush()
        return self.number

    def read(self):
        return json.loads(self.process.stdout.readline())

    def ask(self, method, **params):
        self.send(method, **params)
        return self.read()

    def close(self):
        self.process.stdin.close()
        self.process.wait(10)


def tool_body(reply):
    return json.loads(reply["result"]["content"][0]["text"])


def test_bridge_outlives_the_daemon(daemon):
    bridge = Bridge(daemon)
    try:  # nothing runs yet
        assert bridge.ask("initialize", protocolVersion="2025-06-18")["result"]["serverInfo"]["name"] == "openteam"
        assert bridge.ask("ping")["result"] == {}
        assert len(bridge.ask("tools/list")["result"]["tools"]) == 13
        call = bridge.send("tools/call", name="start_team", arguments={"task": "x", "seats": [{"harness": "claude"}]})
        daemon.start(FAKE_CLI="[[fake hang]]")
        reply = bridge.read()
        started = tool_body(reply)
        assert reply["id"] == call and started["cwd"] == daemon.repo  # the client's folder is the default

        call = bridge.send("tools/call", name="team_result", arguments={"room": started["room"], "wait_seconds": 60})
        until(lambda: running_pids(daemon))
        daemon.end(signal.SIGKILL)  # while the bridge waits for an answer
        assert bridge.ask("ping")["result"] == {}
        daemon.start()
        reply = bridge.read()
        assert reply["id"] == call and tool_body(reply)["state"] == "done"
        assert len(daemon.client.tool("list_teams")) == 1
    finally:
        bridge.close()
