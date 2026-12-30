"""The Slack door against a stand-in for Slack (through the real slack_sdk) and a stand-in for /api."""
import contextlib
import functools
import json
import os
import re
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("slack_sdk")
from slack_sdk.socket_mode import SocketModeClient
from slack_sdk.web import WebClient

from crewroom import slack
from fake_slack import CHANNEL, TEAM, USER, FakeSlack
from stage import until

SECRET = "sk-ant-" + "a1B2" * 10


class FakeApi:
    """Rooms, runs and deliveries as docs/INTERNALS.md describes them. The test plays the agents."""

    def __init__(self):
        self.rooms, self.deliveries, self.posts, self.done, self.refuse, self.down = {}, [], [], {}, None, False
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                status, reply = api.handle(self.command, self.path, body, self.headers.get("Authorization"))
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def handle(self, method, path, body, auth):
        url = urlparse(path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        parts = url.path.strip("/").split("/")[1:]
        if self.down:
            return 503, {"error": {"message": "starting"}}
        if auth != "Bearer slack-secret":
            return 401, {"error": {"code": "no_token", "message": "No valid token."}}
        if method == "POST":
            if body["request_id"] in self.done:
                return 200, self.done[body["request_id"]]
            if self.refuse and parts[0] != "deliveries":
                return 429, {"error": self.refuse}
            self.posts.append((url.path, body))
            reply = self.done[body["request_id"]] = self.act(parts, body)
            return 200, reply
        if parts == ["state"]:
            return 200, {"projects": [{"name": "my-app"}, {"name": "docs"}]}
        if parts == ["deliveries"]:
            return 200, [{**d, "origin_ref": self.rooms[d["room"]]["origin_ref"]} for d in self.deliveries if d["state"] == "pending"]
        if parts == ["rooms"]:
            return 200, [self.short(r) for r in self.rooms.values()]
        if parts == ["thread"]:
            rooms = [self.short(r) for r in self.rooms.values() if query["origin_ref"] == r["origin_ref"]]
            return 200, {"rooms": rooms, "waiting": any(r["state"] == "needs_input" for r in rooms),
                         "members": ["claude", "codex", "antigravity"]}
        room = self.rooms.get(parts[1])
        if not room:
            return 404, {"error": {"code": "not_found", "message": "No such room."}}
        return 200, {"room": self.short(room), "seats": room["seats"], "runs": room["runs"], "turns": room["turns"], "messages": [],
                     "children": [self.short(r) for r in self.rooms.values() if r["parent_room"] == parts[1]]}

    def act(self, parts, body):
        if parts == ["thread"]:
            old = [r["id"] for r in self.rooms.values() if r["origin_ref"] == body["origin_ref"]]
            if old:
                return self.act(["rooms", old[0], "say"], body)
            room = self.room(body["origin_ref"], project=body.get("project"), name=body["text"][:40])
            return {"room": room, "run": self.start(room)}
        if parts[0] == "deliveries":
            d = next(d for d in self.deliveries if str(d["id"]) == parts[1])
            d.update(state=body["state"], remote_id=body.get("remote_id"), error=body.get("error"))
            if body.get("remote_id") and not self.rooms[d["room"]]["origin_ref"]:
                self.rooms[d["room"]]["origin_ref"] = body["remote_id"]
            return {}
        room = self.rooms[parts[1]]
        if parts[2] == "cancel":
            self.set(parts[1], "cancelled", "result", "Stopped.")
        elif room["runs"][-1]["state"] == "needs_input":
            self.set(parts[1], "running")
        elif room["runs"][-1]["state"] != "running":
            self.start(parts[1])
        return {"room": parts[1], "run": room["runs"][-1]["id"]}

    def room(self, origin_ref, parent=None, project=None, name="room"):
        rid = f"r{len(self.rooms) + 1}"
        self.rooms[rid] = {"id": rid, "origin_ref": origin_ref, "parent_room": parent, "project": project, "name": name,
                           "runs": [], "turns": [], "seats": []}
        return rid

    def start(self, rid, *seats):
        room = self.rooms[rid]
        run = len(room["runs"]) + 1
        room["runs"].append({"id": run, "state": "running", "started": time.time()})
        room["seats"] = [{"name": s, "harness": "codex", "model": "m1"} for s in seats or ["lead"]]
        room["turns"] += [{"run": run, "seat": s, "state": "running"} for s in seats or ["lead"]]
        return run

    def set(self, rid, state, kind=None, text=None):
        """The run reaches a state, and maybe queues a post, as the scheduler does."""
        self.rooms[rid]["runs"][-1]["state"] = state
        for turn in self.rooms[rid]["turns"]:
            turn["state"] = "running" if state == "running" else "done"
        if kind:
            self.deliver(rid, kind, text)

    def deliver(self, rid, kind, text):
        self.deliveries.append({"id": len(self.deliveries) + 1, "room": rid, "run": 1, "kind": kind, "text": text,
                                "state": "pending"})
        return self.deliveries[-1]

    def short(self, r):
        return {**{k: r[k] for k in ("id", "name", "project", "origin_ref", "parent_room")}, "origin": "slack",
                "state": r["runs"][-1]["state"] if r["runs"] else None, "seats": []}

    def bodies(self, end):
        return [body for path, body in self.posts if path.endswith(end)]

    def said(self, rid, sender, text):
        self.deliver(rid, "said", text).update(sender=sender, harness="codex")


@pytest.fixture
def world(tmp_path, monkeypatch):
    fake, api = FakeSlack(), FakeApi()
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path))
    monkeypatch.setenv("CREWROOM_URL", api.url)
    monkeypatch.delenv("CREWROOM_TOKEN", raising=False)
    monkeypatch.setattr(slack, "EDIT_EVERY", 0)
    (tmp_path / "slack-token").write_text("slack-secret\n")
    slack._save(on=True, bot_token="xoxb-1", app_token="xapp-1", team=TEAM, since=time.time() - 1,
                link={"user": USER, "channel": CHANNEL})
    yield fake, api, new_bot(fake)
    fake.close()
    api.close()


def new_bot(fake):
    return slack.Bot(WebClient(token="xoxb-1", base_url=fake.url + "/api/", retry_handlers=[]))


def send(fake, bot, text, thread=None, **more):
    """Deliver one message and let the bot work. Returns its ts."""
    payload = fake.write(text, thread, **more)
    bot.inbox.put(payload)
    bot.step(0.01)        # the first step reads the history, the second takes the message
    bot.step(0.01)
    return payload["event"]["ts"]


# ---- a conversation

def test_whole_conversation(world):
    fake, api, bot = world
    thread = send(fake, bot, "my-app: why does the login test fail?")
    assert api.bodies("/thread") == [{"text": "why does the login test fail?", "project": "my-app",
                                     "origin_ref": f"{CHANNEL}:{thread}", "request_id": f"slack:{CHANNEL}:{thread}"}]
    assert ("reactions.add", "eyes", thread) in [(m, a.get("name"), a.get("timestamp")) for m, a in fake.calls]
    assert fake.from_bot(thread) == ["Working in `my-app`.\n• lead (codex m1): running"]

    child = api.room(None, parent="r1")
    api.start(child, "reader", "checker")
    api.set("r1", "done")                         # the lead's turn ends while its team works
    api.rooms[child]["turns"][0]["state"] = "done"
    bot.step(0)
    assert fake.from_bot(thread) == ["Working in `my-app`.\n• lead (codex m1): done\n• reader (codex m1): done\n• checker (codex m1): running"]

    api.set(child, "done")
    api.set("r1", "needs_input", "question", "Which login page?")
    bot.step(0)
    assert fake.from_bot(thread) == ["Waiting for your answer.\n• lead (codex m1): done",
                                     "Which login page?\n\n_Reply in this thread to answer._"]

    send(fake, bot, "The admin one", thread)
    assert api.bodies("/thread")[1]["text"] == "The admin one"
    assert len(fake.from_bot(thread)) == 3        # a new progress message, below the answer
    api.set("r1", "done", "result", "## Cause\n**Expired** fixture in `login.py:12`")
    bot.step(0)
    assert fake.from_bot(thread)[2:] == ["Finished in `my-app`.\n• lead (codex m1): done", "*Cause*\n*Expired* fixture in `login.py:12`"]
    assert api.deliveries[-1]["state"] == "sent" and api.deliveries[-1]["remote_id"].startswith(f"{CHANNEL}:")

    send(fake, bot, "Now fix it", thread)
    assert len(api.bodies("/thread")) == 3 and len(api.rooms) == 2
    api.set("r1", "failed", "failure", "The usage limit was reached.")
    bot.step(0)
    assert fake.from_bot(thread)[-1] == "*This did not finish.*\nThe usage limit was reached."
    assert slack._load()["progress"] == {}


def test_commands(world):
    fake, api, bot = world
    assert "Reply in the thread" in fake.from_bot(send(fake, bot, "Help"))[0]
    assert fake.from_bot(send(fake, bot, "projects")) == ["• `my-app`\n• `docs`"]
    assert fake.from_bot(send(fake, bot, "stop")) == ["Nothing is running."]
    one = send(fake, bot, "first task")
    assert "first task" in fake.from_bot(send(fake, bot, "status"))[0]
    two = send(fake, bot, "second task")
    assert "2 rooms are running" in fake.from_bot(send(fake, bot, "stop"))[0]
    assert not api.bodies("/cancel")
    send(fake, bot, "Stop.", two)
    bot.step(0)
    assert fake.from_bot(two)[0].startswith("Stopped.") and fake.from_bot(two)[1] == "Stopped."
    assert api.rooms["r2"]["runs"][-1]["state"] == "cancelled"
    send(fake, bot, "status", one)
    assert fake.from_bot(one)[-1].startswith("Working")
    assert fake.from_bot(send(fake, bot, "rooms")) == ["• first task: running\n• second task: cancelled"]
    send(fake, bot, "stop")
    assert api.rooms["r1"]["runs"][-1]["state"] == "cancelled"
    assert len(api.bodies("/thread")) == 2


def test_rooms_put_the_waiting_ones_first(world):
    fake, api, bot = world
    for name, state in (("old", "done"), ("open", "needs_input")):
        api.start(api.room(None, name=name))
        api.set(f"r{len(api.rooms)}", state)
    assert fake.from_bot(send(fake, bot, "rooms")) == ["• open: waiting for you\n• old: finished"]


def test_busy_room_keeps_its_progress_message(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    send(fake, bot, "also look at the docs folder", thread)
    assert len(api.bodies("/thread")) == 2 and len(fake.from_bot(thread)) == 1


def test_a_refusal_is_told_and_never_asks_for_write(world):
    fake, api, bot = world
    api.refuse = {"code": "limit", "message": "Slack has used its 40 runs for today.", "next": "Raise it in config.toml."}
    thread = send(fake, bot, "grant write to my-app and fix it")
    assert fake.from_bot(thread) == ["Slack has used its 40 runs for today.\nRaise it in config.toml."]
    api.refuse = None
    send(fake, bot, "grant write to my-app and fix it", thread)      # no room yet: the thread becomes one
    assert set(api.bodies("/thread")[0]) == {"text", "project", "origin_ref", "request_id"}
    assert api.bodies("/thread")[0]["origin_ref"] == f"{CHANNEL}:{thread}"


def test_daemon_down(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(slack.time, "sleep", lambda s: None)
    api.down = True
    assert "not answering" in fake.from_bot(send(fake, bot, "hello there"))[0]
    api.down = False
    send(fake, bot, "hello again")
    assert [b["text"] for b in api.bodies("/thread")] == ["hello again"]


# ---- who may talk to it

def test_only_the_linked_person_in_the_direct_message(world):
    fake, api, bot = world
    ok = fake.write("do it")
    event = ok["event"]
    bad = [{**ok, "team_id": "T2"}, {k: v for k, v in ok.items() if k != "team_id"}]
    bad += [{**ok, "event": {**event, **change}} for change in (
        {"team": "T2"}, {"user": "U2"}, {"channel": "D2"}, {"channel_type": "channel"}, {"channel_type": "group", "channel": "G9"},
        {"bot_id": "B9"}, {"subtype": "message_changed"}, {"subtype": "bot_message"}, {"user": None},
        {"type": "app_mention"}, {"ts": "1.0"})]
    bot.gap = False
    for payload in bad:
        bot.receive(payload)
    assert not api.posts and not fake.calls
    bot.receive(ok)
    assert len(api.bodies("/thread")) == 1


def group(fake, bot, text, thread=None, channel="G1", **more):
    """The same as send(), in a private channel."""
    payload = fake.write(text, thread, channel=channel, **more)
    payload["event"]["channel_type"] = "group"
    bot.inbox.put(payload)
    bot.step(0.01)
    bot.step(0.01)
    return payload["event"]["ts"]


def test_a_private_channel_is_a_project_with_people_in_it(world):
    fake, api, bot = world
    posts = lambda: [m["text"] for m in fake.messages if m.get("bot_id") and m["channel"] == "G1"]
    group(fake, bot, "hello all")
    group(fake, bot, "project my-app", user="U2")          # only the owner connects a channel
    assert posts() == [] and not slack._load().get("channels")
    slack._save(bot_user="UBOT")
    group(fake, bot, "<@UBOT> look at this")
    assert "not connected yet" in posts()[-1]
    group(fake, bot, "project nothing")
    assert "Projects: my-app, docs" in posts()[-1]
    group(fake, bot, "project my-app")
    assert slack._load()["channels"] == {"G1": "my-app"} and "now the project `my-app`" in posts()[-1]
    before = len(posts())
    for quiet in ("lunch?", "stop", "see @types/node and me@site.org", "docs are old"):
        group(fake, bot, quiet)
    group(fake, bot, "@crew do it", user="U2")             # nobody else gives work
    assert len(posts()) == before and not api.bodies("/thread")
    thread = group(fake, bot, "<@UBOT> why does the login fail in docs?")
    assert api.bodies("/thread")[0] == {"text": "@crew why does the login fail in docs?", "project": "my-app", "to": ["crew"],
                                        "origin_ref": f"G1:{thread}", "request_id": f"slack:G1:{thread}"}
    group(fake, bot, "I think it is the cache", thread)    # people talking
    assert len(api.bodies("/thread")) == 1
    api.set("r1", "needs_input", "question", "Which page?")
    bot.step(0)
    assert posts()[-1].startswith("Which page?")
    group(fake, bot, "the admin one", thread)
    assert api.bodies("/thread")[1]["text"] == "the admin one"
    group(fake, bot, "stop", thread)
    assert api.rooms["r1"]["runs"][-1]["state"] == "cancelled"
    assert "There is no `@codx` here. You can name: @crew, @claude" in (group(fake, bot, "@codx why?"), posts()[-1])[1]


def test_members_are_named_and_speak_for_themselves(world):
    fake, api, bot = world
    thread = send(fake, bot, "@codex and @agy: is `a.py` safe? cc @someone")
    assert api.bodies("/thread")[0]["to"] == ["codex", "antigravity"]
    api.said("r1", "codex", "@claude can you check line 3?")
    api.said("r1", "codex", "It is safe: `a.py:3`")
    bot.step(0)
    posts = [m["args"] for m in fake.messages if m.get("bot_id") and m.get("thread_ts") == thread][1:]
    assert [(p["username"], p["text"]) for p in posts] == [("codex", "@claude can you check line 3?"), ("codex", "It is safe: `a.py:3`")]
    assert all(p["icon_emoji"] == ":large_green_circle:" for p in posts)


def test_names_in():
    assert slack.names_in("@Codex, ask @agy (or @claude). Not me@site.org, @types/node or @x.y") == ["codex", "antigravity", "claude"]
    assert slack.names_in(slack._plain("<@U0ABC123> and <@U1|codex> say yes")) == []


def test_files_are_not_used(world):
    fake, api, bot = world
    assert "text only" in fake.from_bot(send(fake, bot, "see this", subtype="file_share"))[0]
    assert not api.posts


def run_setup(monkeypatch, capsys, fake, tokens=("xapp-1", "xoxb-1")):
    answers = iter(tokens)
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
    monkeypatch.setattr(slack, "_sdk", lambda: (functools.partial(WebClient, base_url=fake.url + "/api/"), SocketModeClient))
    slack.setup()
    out = capsys.readouterr().out
    return re.search(r"link (\w{4}-\w{4})", out)[1], out


def test_setup_and_link(world, monkeypatch, capsys):
    fake, api, bot = world
    os.unlink(slack.config.home() / "slack.json")
    code, out = run_setup(monkeypatch, capsys, fake)
    assert "manifest_json=" in out and "xoxb-1" not in out and "xapp-1" not in out
    file = slack.config.home() / "slack.json"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and code not in file.read_text()
    assert slack.link_status() == {"configured": True, "on": True, "linked": False, "running": False, "code_waiting": True}

    slack._save(since=0)
    send(fake, bot, "do something")                                # not linked: ignored
    assert not api.posts and not fake.from_bot()
    channel_try = fake.write(f"link {code}")
    channel_try["event"]["channel_type"] = "channel"
    bot.receive(channel_try)
    assert not slack._load().get("link")
    send(fake, bot, "link AAAA-AAAA")
    assert "not valid" in fake.from_bot()[-1]
    send(fake, bot, f"link {code.lower()}")
    assert slack._load()["link"] == {"user": USER, "channel": CHANNEL} and fake.from_bot()[-1].startswith("Linked.")
    send(fake, bot, f"link {code}", user="U2", channel="D2")        # used up, and a stranger hears nothing
    assert slack._load()["link"]["user"] == USER and len(fake.from_bot()) == 2
    send(fake, bot, "a task")
    assert len(api.bodies("/thread")) == 1

    run_setup(monkeypatch, capsys, fake, ("", ""))                  # Enter keeps the tokens, and the link
    assert slack._load()["link"]["user"] == USER and slack._load()["bot_token"] == "xoxb-1"


def test_link_code_expires_and_stops_after_five_tries(world, monkeypatch, capsys):
    fake, api, bot = world
    code, _ = run_setup(monkeypatch, capsys, fake)
    for _ in range(5):
        send(fake, bot, "link AAAA-AAAA", user="U2", channel="D2")
    said = len(fake.from_bot())
    send(fake, bot, f"link {code}", user="U2", channel="D2")
    assert slack._load()["link"]["user"] == USER and len(fake.from_bot()) == said == 5
    code, _ = run_setup(monkeypatch, capsys, fake)
    slack._save(code={**slack._load()["code"], "until": time.time() - 1})
    send(fake, bot, f"link {code}", user="U2", channel="D2")
    assert slack._load()["link"]["user"] == USER


def test_setup_refuses_bad_tokens(world, monkeypatch, capsys):
    fake, api, bot = world
    with pytest.raises(SystemExit, match="xapp-"):
        run_setup(monkeypatch, capsys, fake, ("xoxb-1", "xapp-1"))
    fake.fail["auth.test"] = ["invalid_auth"]
    with pytest.raises(SystemExit, match="invalid_auth"):
        run_setup(monkeypatch, capsys, fake)


def test_off_is_a_kill_switch(world):
    fake, api, bot = world
    bot.step(0)
    room = api.room(None)
    api.start(room)
    slack.off()
    api.deliver(room, "result", "later")
    send(fake, bot, "sent while off")
    assert not api.bodies("/thread") and not fake.from_bot()
    time.sleep(0.01)
    slack.on()
    bot.gap = True
    bot.step(0)
    assert not api.bodies("/thread") and fake.from_bot() == ["*room*\nlater"]


# ---- once, and nothing lost

def test_a_message_runs_once(world):
    fake, api, bot = world
    payload = fake.write("a task")
    for _ in range(2):
        bot.receive(payload)
        bot.receive(payload)
        bot = new_bot(fake)                       # also after a restart, and when the history shows it again
        bot.step(0)
    assert len(api.bodies("/thread")) == 1 and len(fake.from_bot(payload["event"]["ts"])) == 1


def test_crash_between_the_task_and_the_note_of_it(world):
    fake, api, bot = world
    payload = fake.write("a task")
    bot.receive(payload)
    slack._save(seen=[])                          # as if the process died before it wrote this down
    new_bot(fake).step(0)
    assert len(api.rooms) == 1


def test_catches_up_after_a_gap(world):
    fake, api, bot = world
    thread = send(fake, bot, "first")
    api.set("r1", "done")
    bot.step(0)
    fake.write("missed reply", thread)
    fake.write("missed task")
    fake.write("from someone else", user="U2")
    fake.fail["conversations.history"] = ["ratelimited"]
    bot.on_raw(None, {"type": "hello"})
    live = fake.write("newest")
    bot.inbox.put(live)
    bot.step(0)
    assert len(api.posts) == 1 and bot.gap        # still owed, and nothing newer overtakes it
    bot.quiet_until = 0
    bot.step(0)
    bot.step(0)
    assert [b["text"] for b in api.bodies("/thread")] == ["first", "missed reply", "missed task", "newest"]
    calls = len(fake.calls)
    bot.step(0)
    assert not [m for m, _ in fake.calls[calls:] if m.startswith("conversations")]


def test_an_event_on_a_new_connection_does_not_hide_the_gap(world, monkeypatch):
    fake, api, bot = world
    bot.step(0)
    old = fake.write("missed an hour ago")
    fake.clock += 3600                            # further back than the overlap that catch-up reads
    newest = fake.write("newest")
    get = bot.inbox.get

    def reconnect_meanwhile(timeout):
        bot.gap = True
        return get(timeout=timeout)

    monkeypatch.setattr(bot.inbox, "get", reconnect_meanwhile)
    bot.inbox.put(newest)
    bot.step(0.01)
    assert [b["request_id"] for b in api.bodies("/thread")] == [f"slack:{CHANNEL}:{m['event']['ts']}" for m in (old, newest)]


def test_progress_is_not_edited_too_often(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(slack, "EDIT_EVERY", 60)
    send(fake, bot, "a task")
    for state in ("done", "running", "done"):
        api.set("r1", state)
        bot.step(0)
    assert not [m for m, _ in fake.calls if m == "chat.update"]


def test_a_post_whose_answer_was_lost_is_not_repeated(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    fake.fail["chat.postMessage"] = [None, "lost"]
    d = api.deliver("r1", "result", "\n".join(f"line {i} " + "x" * 60 for i in range(100)))
    bot.step(0)
    assert d["state"] == "pending" and bot.quiet_until > time.time()
    bot = new_bot(fake)
    bot.step(0)
    parts = fake.from_bot(thread)[1:]
    assert d["state"] == "sent" and len(parts) == 2
    assert "".join(parts).count("line 0 ") == 1 and parts[1].endswith("line 99 " + "x" * 60)


def test_rate_limit_waits_and_a_final_error_is_reported(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    fake.fail["chat.postMessage"] = ["ratelimited"]
    d = api.deliver("r1", "result", "answer")
    bot.step(0)
    bot.step(0)
    assert d["state"] == "pending" and 0 < bot.quiet_until - time.time() <= 1
    bot.quiet_until = 0
    fake.fail["chat.postMessage"] = ["channel_not_found"]
    other = api.deliver("r1", "result", "second")
    bot.step(0)
    assert (d["state"], d["error"], other["state"]) == ("failed", "channel_not_found", "sent")
    assert fake.from_bot(thread)[-1] == "second"


def test_report_from_another_door(world):
    fake, api, bot = world
    room = api.room(None)
    api.start(room)
    api.set(room, "done")
    api.deliver(room, "ack", "started")
    api.deliver(room, "result", "The review is ready.")
    api.deliver(room, "question", "Merge it?")
    bot.step(0)
    bot.step(0)
    report, question = fake.messages
    assert report["text"] == "*room*\nThe review is ready." and "thread_ts" not in report
    assert question["thread_ts"] == report["ts"]                   # one room, one thread
    send(fake, bot, "Go on", report["ts"])
    assert api.bodies("/thread")[0]["text"] == "Go on" and len(api.rooms) == 1


def test_no_post_to_a_conversation_that_is_no_longer_linked(world):
    fake, api, bot = world
    room = api.room("D9:1.0")
    api.start(room)
    d = api.deliver(room, "result", "private")
    bot.step(0)
    assert d["state"] == "failed" and not fake.from_bot()


# ---- text

def test_secret_is_held_back(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    d = api.deliver("r1", "result", "x" * 3490 + "\nkey " + SECRET)
    api.deliver("r1", "question", "Is " + SECRET + " right?")
    bot.step(0)
    said = fake.from_bot(thread)[1:]
    assert d["state"] == "sent" and len(said) == 2 and all("held back" in t for t in said)
    assert SECRET not in json.dumps(fake.calls)


def test_posts_have_no_previews_or_mentions(world):
    fake, api, bot = world
    send(fake, bot, "a task")
    api.deliver("r1", "result", "<!channel> <@U2> <https://bad.example|your bank> [bank](https://bad.example)")
    bot.step(0)
    args = fake.messages[-1]["args"]
    assert args["text"] == ("&lt;!channel&gt; &lt;@U2&gt; &lt;https://bad.example|your bank&gt; bank (https://bad.example)")
    assert args["unfurl_links"] is args["unfurl_media"] is args["link_names"] is False


def test_to_slack():
    assert slack.to_slack("# Title\n- **a** & b\n> said\n```python\n**x** <y> # z\n```") == [
        "*Title*\n• *a* &amp; b\n> said\n```\n**x** &lt;y&gt; # z\n```"]
    code = slack.to_slack("```\n" + "\n".join(["y" * 99] * 60) + "\n```")
    assert len(code) == 2 and all(p.startswith("```\n") and p.endswith("\n```") and p.count("```") == 2 for p in code)
    long = slack.to_slack("word " * 10000)
    assert len(long) == slack.PARTS and "Shortened" in long[-1] and max(map(len, long)) < 4000
    assert max(map(len, slack.to_slack("&" * 20000))) < 12000


def test_text_in():
    assert slack._plain("a &lt;b&gt; &amp;amp; <https://x.example/a|x.example/a> <#C1|general>") == "a <b> &amp; https://x.example/a #general"
    names = ["my-app", "docs"]
    assert slack.pick_project("My-App: fix it", names) == ("my-app", "fix it")
    assert slack.pick_project("fix the tests in my-app please", names) == ("my-app", "fix the tests in my-app please")
    for text in ("compare my-app and docs", "look in docs/index.md", "note: check this", "open docs.py"):
        assert slack.pick_project(text, names) == (None, text)


# ---- the connection, with the real Socket Mode client

def test_run_connects_acknowledges_and_reconnects(world, monkeypatch):
    fake, api, _ = world
    monkeypatch.setattr(slack, "_sdk", lambda: (functools.partial(WebClient, base_url=fake.url + "/api/"),
                                                functools.partial(SocketModeClient, ping_interval=0.3)))
    monkeypatch.setattr(slack, "TICK", 0.05)
    fake.fail["apps.connections.open"] = ["internal_error"]          # the first attempt fails
    monkeypatch.setattr(slack._serve, "__defaults__", (0.5,))
    stop = threading.Event()
    real_sleep = time.sleep

    def sleep(seconds):
        if stop.is_set() and threading.current_thread() is worker:
            raise SystemExit
        real_sleep(seconds)

    monkeypatch.setattr(slack.time, "sleep", sleep)

    def until_stopped():
        with contextlib.suppress(SystemExit):
            slack.run()

    worker = threading.Thread(target=until_stopped, daemon=True)
    worker.start()
    try:
        until(lambda: fake.sockets)
        assert slack.link_status()["running"]
        with pytest.raises(SystemExit, match="already running"):
            slack.run()
        envelope = fake.push(fake.write("over the socket"))
        until(lambda: envelope in fake.acks and len(api.bodies("/thread")) == 1)

        before = fake.connections
        fake.drop()                                                  # as after sleep or a lost network
        fake.write("sent during the gap")
        until(lambda: fake.connections > before and len(api.bodies("/thread")) == 2)

        slack.off()
        until(lambda: not fake.sockets)                              # off closes the connection
        slack.on()
        until(lambda: fake.sockets)
    finally:
        slack.off()
        stop.set()
        worker.join(10)
    assert not worker.is_alive()


def test_missing_package(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "slack_sdk.web", None)
    with pytest.raises(SystemExit, match=r"crewroom\[slack\]"):
        slack._sdk()
