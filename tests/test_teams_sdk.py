"""teams.py with Microsoft's real SDK against a stand-in for its service on this computer: the socket is a real one, and
the HTTP requests and the sign-in stop at their last step. Runs where `microsoft-teams-apps` is installed."""
import inspect
import json
import os
import queue
import socket
import sys
import threading
import time

import pytest

pytest.importorskip("microsoft_teams.apps")
import fake_teams
import httpx2
import jwt
from fake_api import FakeApi
from fake_teams import APP, CHAT, SERVICE, TENANT, USER
from microsoft_teams.apps import App
from microsoft_teams.apps.socket_mode.negotiate import NegotiateError
from stage import until
from test_teams import link_up
from websockets.sync.server import serve

from crewroom.channels import teams

END = "\x1e"


class Service:
    """Microsoft's side: where a socket is, the socket, and the messages posted."""

    def __init__(self):
        self.negotiated, self.posts, self.sockets, self.answers, self.number = [], [], [], queue.Queue(), 1000
        self.refuse = self.no_threads = None
        self.server = serve(self.talk, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def talk(self, ws):
        assert json.loads(ws.recv().rstrip(END)) == {"protocol": "json", "version": 1}
        ws.send("{}" + END)
        ws.send(json.dumps({"type": 1, "target": "SocketReady", "arguments": [
            {"protocolVersion": 1, "botKey": APP, "connectionId": str(len(self.sockets))}]}) + END)
        self.sockets.append(ws)
        for raw in ws:
            for frame in filter(None, raw.split(END)):
                frame = json.loads(frame)
                if frame["type"] == 3:
                    self.answers.put(frame)

    def push(self, text, thread=None, entities=(), attachments=(), raw=None):
        self.number += 1
        seq = str(self.number)
        activity = {"type": "message", "id": seq, "text": text, "channelId": "msteams", "serviceUrl": SERVICE,
                    "timestamp": "2026-01-01T00:00:00Z", "textFormat": "plain", "entities": list(entities),
                    "from": {"id": "29:u", "aadObjectId": USER, "name": "A"}, "recipient": {"id": f"28:{APP}", "name": "Crewroom"},
                    "conversation": {"id": "a:opaque", "conversationType": "personal", "tenantId": TENANT},
                    "channelData": {"tenant": {"id": TENANT}, "chat": {"id": CHAT}, "replyChain": {"id": thread or seq}},
                    "attachments": [{"contentType": "text/html", "content": f"<p>{text}</p>"}, *attachments], **(raw or {})}
        self.sockets[-1].send(json.dumps({"type": 1, "invocationId": seq, "target": "Activity", "arguments": [
            {"protocolVersion": 1, "type": "activity", "envelopeId": seq, "botKey": APP, "deadlineMs": 25000,
             "payload": activity}]}) + END)
        return seq

    async def http(self, transport, request):
        body = json.loads(request.content or b"null")
        assert request.headers["authorization"].startswith("Bearer ")
        if request.url.host.endswith(".botapi.skype.com"):
            assert request.url.path == "/v3/websockets/connect"
            self.negotiated.append(request.url.host.partition(".")[0])
            if self.refuse:
                return httpx2.Response(self.refuse, request=request)
            return httpx2.Response(200, request=request, json={"url": f"ws://127.0.0.1:{self.port}/", "accessToken": "t", "expiresIn": 3600})
        assert request.url.host == "smba.example"
        self.posts.append((request.method, request.url.path, body))
        if self.no_threads and "replyChains" in request.url.path:
            return httpx2.Response(400, request=request, json={"error": {"code": "BadSyntax", "message": self.no_threads}})
        self.number += 1
        return httpx2.Response(201, request=request, json={"id": str(self.number)})


@pytest.fixture
def service(tmp_path, monkeypatch):
    service = Service()
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path))
    look = socket.getaddrinfo

    def only_here(host, *args, **kwargs):
        assert host in ("127.0.0.1", "localhost", None), f"a test asked for {host}"
        return look(host, *args, **kwargs)
    monkeypatch.setattr(socket, "getaddrinfo", only_here)

    async def http(transport, request):
        return await service.http(transport, request)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", http)

    class SignIn:
        def __init__(self, client_id, **options):
            self.secret = options["client_credential"]

        def acquire_token_for_client(self, scopes, **more):
            if self.secret == "wrong":
                return {"error": "invalid_client", "error_description": "AADSTS7000215: ..."}
            return {"access_token": jwt.encode({"appid": APP, "exp": int(time.time()) + 3600}, "k" * 32), "expires_in": 3600}
    monkeypatch.setattr("microsoft_teams.apps.token_manager.ConfidentialClientApplication", SignIn)
    yield service
    service.server.shutdown()


def connect(heard=print, secret="s"):
    return teams.Connection(teams._sdk(), APP, TENANT, secret, heard)


def test_the_stand_in_has_the_same_signatures():
    for name in ("send", "reply", "start", "stop", "on_message", "on_conversation_update"):
        mine, real = inspect.signature(getattr(fake_teams._App, name)).parameters, inspect.signature(getattr(App, name)).parameters
        if name == "reply":                # overloaded; the form with three values is used, and tested below
            assert {"service_url"} <= set(real)
        else:
            assert set(mine) - {"self", "handler"} <= set(real)
    assert inspect.signature(NegotiateError).parameters["status_code"]


def test_a_conversation(service, monkeypatch):
    api = FakeApi("teams")
    monkeypatch.setenv("CREWROOM_URL", api.url)
    monkeypatch.setenv("CREWROOM_TOKEN", "teams-secret")
    monkeypatch.setattr(teams, "EDIT_EVERY", 0)
    link_up()
    bot = teams.Bot()
    bot.connection = connect(bot.inbox.put)
    try:
        assert bot.connection.up.wait(20), bot.connection.problem
        assert sorted(service.negotiated) == ["amer", "apac", "emea"]
        me = {"type": "mention", "text": "<at>Crewroom</at>", "mentioned": {"id": f"28:{APP}", "name": "Crewroom"}}
        first = service.push("<at>Crewroom</at> why does the login test fail?", entities=[me])
        answer = service.answers.get(timeout=5)
        assert answer.get("result", {}).get("status") == 200, answer
        bot.step(5)
        assert api.bodies("/thread")[0]["text"] == "@crew why does the login test fail?"
        at = f"/amer/tenant/v3/conversations/{CHAT}"
        method, path, body = service.posts[0]
        assert (method, path) == ("POST", f"{at}/replyChains/{first}")
        assert body["textFormat"] == "extendedmarkdown" and body["text"].startswith("Working") and body["type"] == "message"
        progress = str(int(first) + 1)
        api.set("r1", "done", "result", "**Expired** fixture.")
        bot.step(0)
        (edited, path, last), (posted, _, answer) = service.posts[-2:]
        assert (edited, path) == ("PUT", f"{at}/activities/{progress}") and "Finished" in last["text"]
        assert (posted, answer["text"]) == ("POST", "**Expired** fixture.  ") and api.deliveries[-1]["state"] == "sent"

        service.no_threads = "Reply chains is not allowed in this thread type."
        service.push("and now without threads")
        bot.step(5)
        assert [p for m, p, _ in service.posts if m == "POST"][-1] == f"{at}/activities" and teams._load()["flat"] == "refused"
        service.push("a quote", entities=[{"type": "quotedReply", "quotedReply": {"messageId": progress}}])
        bot.step(5)
        assert api.bodies("/thread")[-1]["origin_ref"].endswith(first)      # the quoted message belongs to the first one
        before = len(api.posts)
        service.push("a file", attachments=[{"contentType": "application/vnd.microsoft.teams.file.download.info", "name": "a.txt"}])
        bot.step(5)
        assert any("not kept by Microsoft 365" in body.get("text", "") for _, _, body in service.posts) and len(api.posts) == before
    finally:
        bot.connection.stop()
        api.close()
    assert bot.connection.over.is_set() and not bot.connection.thread.is_alive()


def test_a_channel_as_the_sdk_reads_it(service, monkeypatch):
    """What arrives from a channel and a group chat, and a mention and a quote as they are sent."""
    link_up()
    heard = []
    bot = teams.Bot()
    bot.connection = connect(bot.inbox.put)
    monkeypatch.setattr(bot, "tell_agent", lambda channel, **message: heard.append((channel, message)) or True)
    try:
        assert bot.connection.up.wait(20), bot.connection.problem
        team = {"tenant": {"id": TENANT}, "team": {"id": "19:t@thread.tacv2", "aadGroupId": "group-1", "name": "Product"}}
        service.push("", raw={"type": "conversationUpdate", "membersAdded": [{"id": f"28:{APP}"}], "channelData": team,
                              "conversation": {"id": "19:t@thread.tacv2", "conversationType": "channel", "tenantId": TENANT}})
        seq = service.push("How long?", raw={"channelData": {**team, "channel": {"id": "19:q@thread.tacv2", "name": "Questions"}},
                                             "conversation": {"id": "19:q@thread.tacv2;messageid=17", "conversationType": "channel", "tenantId": TENANT}})
        service.push("ok", entities=[{"type": "quotedReply", "quotedReply": {"messageId": "18"}}],
                     raw={"channelData": {"tenant": {"id": TENANT}}, "conversation": {"id": "19:g@thread.v2", "conversationType": "groupChat", "tenantId": TENANT}})
        for _ in range(3):
            bot.step(5)
        (channel, first), (chat, second) = heard
        assert channel == "19:q@thread.tacv2" and (first["msg"], first["thread"], first["user"]) == (seq, "17", USER) and not first["mentioned"]
        assert chat == "19:g@thread.v2" and second["thread"] == "18"
        assert teams._load()["in_teams"]["19:t@thread.tacv2"]["group"] == "group-1"
        teams._save(people={USER: ["29:u", "Ann"]})
        bot.post(channel, "17", bot.mention(USER) + "it is right now")
        bot.post(chat, "18", "sent")
        named, quoted = service.posts[-2:]
        assert named[1].endswith("/19:q@thread.tacv2/replyChains/17") and named[2]["entities"] == [
            {"type": "mention", "mentioned": {"id": "29:u", "name": "Ann"}, "text": "<at>Ann</at>"}]
        assert quoted[1].endswith("/19:g@thread.v2/activities") and quoted[2]["text"] == '<quoted messageId="18"/> sent'
        assert quoted[2]["entities"] == [{"type": "quotedReply", "quotedReply": {"messageId": "18"}}]
    finally:
        bot.connection.stop()


def test_what_a_refused_connection_says(service):
    bad = connect(secret="wrong")
    assert bad.over.wait(40) and "did not accept" in bad.problem and "invalid_client" in bad.problem
    service.refuse = 403
    bad = connect()
    assert bad.over.wait(40) and "refused socket mode" in bad.problem


def test_it_comes_back_after_the_socket_closes(service):
    link = connect()
    try:
        assert link.up.wait(20)
        service.sockets[0].close()
        until(lambda: len(service.sockets) == 4 and link.up.is_set())
    finally:
        link.stop()


def test_the_sdk_loads_no_env_file_of_the_folder(tmp_path):
    import subprocess
    (tmp_path / ".env").write_text("CREWROOM_TOKEN=planted\n")
    done = subprocess.run([sys.executable, "-c", "import os; from crewroom.channels import teams; teams._sdk(); print(os.environ.get('CREWROOM_TOKEN'))"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=60,
                          env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "PYTHONPATH": os.path.dirname(os.path.dirname(os.path.dirname(teams.__file__)))})
    assert done.stdout.strip() == "None", done.stderr


def test_a_card_and_a_picture_as_the_sdk_sends_them(service):
    connection = connect()
    try:
        assert connection.up.wait(10)
        card = {"text": "**lead** asks", "code": "make", "foot": None, "buttons": [("Allow once", "a:1:1", "primary")]}
        sent = connection.send(CHAT, "", SERVICE, attachments=teams.adaptive(card))
        connection.send(CHAT, "", SERVICE, replace=sent, attachments=teams.adaptive({**card, "buttons": []}))
        connection.send(CHAT, "", SERVICE, attachments=[{"content_type": "image/png", "content_url": "data:image/png;base64,AA==", "name": "a.png"}])
        first, edited, picture = (body["attachments"][0] for _, _, body in service.posts[-3:])
        assert first["contentType"] == "application/vnd.microsoft.card.adaptive"
        assert first["content"]["actions"][0]["data"] == {"crewroom": "a:1:1"} and "actions" not in edited["content"]
        assert picture["contentUrl"].startswith("data:image/png")
    finally:
        connection.stop()
