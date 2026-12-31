"""A core with a scheduler and an in-process stand-in for the CLIs, for tests."""
import contextlib
import http.client
import json
import re
import subprocess
import threading
import time
import uuid

import pytest

from openteam.agents import adapters
from openteam.agents.adapters import Invalid, TurnResult
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.engine.scheduler import Scheduler
from openteam.server import mcp
from openteam.system.callers import OWNER, Principal, Refused

AGENT = Principal("owner", via="mcp")
WEB, SLACK, TEAMS, TELEGRAM = (Principal(scope) for scope in ("web", "slack", "teams", "telegram"))
both = pytest.mark.parametrize("chat", [SLACK, TEAMS, TELEGRAM], ids=lambda p: p.scope)      # the same rules for every chat app


class FakeAdapters:
    @staticmethod
    def available():
        ok = {"path": "/x", "version": "1.0", "ok": True, "reason": None}
        return {"claude": ok, "codex": ok, "antigravity": {**ok, "ok": False, "reason": "not found"}}

    @staticmethod
    def list_models(harness, refresh=False):
        return [{"id": "small", "name": "Small", "efforts": ["low"]}]

    @staticmethod
    def validate(harness, model, effort):
        if model not in (None, "small", "big"):
            raise Invalid("invalid_model", f"no model {model}", ["small", "big"])

    @staticmethod
    def writes_confined(harness):
        return harness == "codex"

    @staticmethod
    def boxed(harness):
        return harness == "claude"

    @staticmethod
    def asks(harness):
        return harness in ("claude", "codex")

    @staticmethod
    def resume_command(harness, session, cwd, account=None):
        return f"{harness} --resume {session}"

    get = staticmethod(adapters.get)
    about = staticmethod(adapters.about)
    kind = staticmethod(adapters.kind)
    outside = staticmethod(adapters.outside)
    efforts = staticmethod(adapters.efforts)
    read_only = staticmethod(adapters.read_only)
    lists_files = staticmethod(adapters.lists_files)
    reads_web = staticmethod(adapters.reads_web)
    subs = staticmethod(adapters.subs)
    modes = staticmethod(adapters.modes)
    session_form = staticmethod(adapters.session_form)
    tools = staticmethod(adapters.tools)
    check_sub = staticmethod(adapters.check_sub)
    own_rules = staticmethod(adapters.own_rules)
    remembered = staticmethod(lambda folder: [])


class Tools:
    """What a CLI can do during its turn: the core operations its token allows."""

    def __init__(self, core, token):
        self.core, self.p = core, core.principal(token)

    def call(self, name, **args):
        """The same over MCP, with the checks of the tool's schema."""
        return mcp._call(self.core, self.p, name, args, {})

    def __getattr__(self, name):
        return lambda *args, **kwargs: getattr(self.core, name)(self.p, *args, **kwargs)


class Stage:
    def __init__(self, path):
        self.core = Core(DB(path / "openteam.db"), FakeAdapters())
        self.turns = []          # (seat, spec) in the order they ran
        self.act = lambda seat, spec, tools: f"answer of {seat}"
        self.scheduler = None

    def start(self):
        self.scheduler = Scheduler(self.core, "http://x/mcp", self._run)
        self.scheduler.start()
        return self

    def _run(self, spec, *, on_start, on_session, cancel, on_step, on_text, on_limits, on_ask):
        tools = Tools(self.core, spec.token)
        tools.step, tools.text, tools.ask = on_step, on_text, on_ask
        self.turns.append((tools.p.seat, spec))
        on_start(1, 1.0)
        session = spec.session_id or str(uuid.uuid4())
        on_session(session)
        box = []

        def think():
            try:
                box.append(self.act(tools.p.seat, spec, tools))
            except Refused as error:
                box.append(TurnResult("failed", error=f"refused {error.code}"))
        thread = threading.Thread(target=think, daemon=True)
        thread.start()
        end = time.monotonic() + spec.timeout_s
        while thread.is_alive():
            thread.join(0.01)
            if cancel.is_set():
                return TurnResult("cancelled", error="cancelled")
            if time.monotonic() > end:
                return TurnResult("timeout", error="too slow")
        result = box[0]
        if isinstance(result, str):
            result = TurnResult("done", result, usage={"input": 10, "output": 2, "cost_usd": 0.01, "cumulative": {"n": len(self.turns)}}, mark=f"m{len(self.turns)}")
        if result.session_id is None and result.status != "session_lost":
            result.session_id = session
        return result

    def team(self, cwd, *names, p=AGENT, **more):
        seats = [{"name": n, "harness": "claude", "model": "small"} if isinstance(n, str) else n for n in names]
        return self.core.start_team(p, task=more.pop("task", "the task"), seats=seats, cwd=str(cwd), **more)

    def finish(self, room, seconds=10):
        self.core.wait(OWNER, room, seconds)
        result = self.core.result(OWNER, room)
        assert result["state"] not in ("queued", "running"), result
        return result

    def seats(self):
        return [seat for seat, _ in self.turns]

    def prompts(self, seat):
        return [spec.prompt for name, spec in self.turns if name == seat]

    def messages(self, room, kind=None):
        return [m for m in self.core.room(OWNER, room)["messages"] if kind in (None, m["kind"])]

    def stop(self):
        if self.scheduler:
            self.scheduler.stop(5)


def history(prompt):
    """What a prompt shows from others: only the framed blocks."""
    return "\n".join(body for _, body in re.findall(r"<<<(\w+)\n(.*?)\n\1>>>", prompt, re.S))


def until(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("it did not happen in time")


@contextlib.contextmanager
def running(app):
    """The process of a chat app as a thread that ends with the test. One that is left over finds the home of the next test
    and takes its messages."""
    stop, sleep = threading.Event(), time.sleep

    def until_stopped():
        with contextlib.suppress(SystemExit):
            app.run()

    def pause(seconds):
        if stop.is_set() and threading.current_thread() is worker:
            raise SystemExit
        sleep(seconds)

    worker = threading.Thread(target=until_stopped, daemon=True)
    time.sleep = pause
    try:
        worker.start()
        yield
    finally:
        app.off()
        stop.set()
        worker.join(10)
        time.sleep = sleep
    assert not worker.is_alive()


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                          capture_output=True, text=True).stdout


def configure(home, repo, **tables):
    lines = [f'[projects]\nsite = "{repo}"']
    for table, values in tables.items():
        lines.append(f"[{table}]\n" + "\n".join(f"{k} = {json.dumps(v)}" for k, v in values.items()))
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text("\n".join(lines))


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, caught.value.message
    return caught.value


def lead_act(stage, seats, seen=None, **more):
    def act(seat, spec, tools):
        if seat != "lead":
            return f"finding of {seat}"
        if "ended:" in spec.prompt:
            return "The team found it."
        try:
            started = tools.start_team(task="look into it", project="site", seats=seats, **more)
            return f"started {started['room']}"
        except Refused as error:
            tools.core.record_refusal(tools.p, error)
            return f"refused {error.code}: {error.next}"
    return act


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


def ask(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True).stdout.strip()


class Hub:
    """What GitHub would be: a bare repository, and the state that the fake gh reads."""

    def __init__(self, folder):
        self.folder, self.bare = folder / "gh", folder / "hub" / "acme" / "shop.git"
        self.folder.mkdir()
        self.bare.mkdir(parents=True)
        git(self.bare, "init", "-q", "--bare", "-b", "main")
        self.set(repos={"acme/shop": {}})

    def state(self):
        return json.loads((self.folder / "state.json").read_text())

    def set(self, **values):
        file = self.folder / "state.json"
        now = json.loads(file.read_text()) if file.exists() else {}
        new = file.with_suffix(".new")
        new.write_text(json.dumps({**now, **values}))
        new.replace(file)

    def shop(self, **values):
        self.set(repos={"acme/shop": {**self.state()["repos"]["acme/shop"], **values}})

    @property
    def pulls(self):
        return self.state()["repos"]["acme/shop"].get("pulls", {})

    def pull(self, number, /, **values):
        pulls = self.pulls
        pulls[str(number)] = {**pulls.get(str(number), {}), **values}
        self.shop(pulls=pulls)

    def calls(self, *begin):
        file = self.folder / "calls.jsonl"
        lines = [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []
        return [c for c in lines if c["args"][:len(begin)] == list(begin)]

    def head(self, branch):
        return ask(self.bare, "rev-parse", "--verify", "-q", f"refs/heads/{branch}")

    def branches(self):
        return ask(self.bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def connect(folder):
    git(folder, "branch", "-M", "main")
    git(folder, "remote", "add", "origin", "https://github.com/acme/shop.git")
    git(folder, "push", "-q", "origin", "main")
