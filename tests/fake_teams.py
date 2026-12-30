"""A stand-in for Microsoft's Teams SDK and the service behind it: the few classes and methods that teams.py uses,
with the names, arguments and errors of microsoft-teams-apps 2.3.1. test_teams_sdk.py checks them against the real one.
"""
import asyncio
import threading
import time
from types import SimpleNamespace as Obj

TENANT, USER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
APP, CHAT, SERVICE = "33333333-3333-3333-3333-333333333333", "19:u_b@unq.gbl.spaces", "https://smba.example/amer/tenant/"


class HTTPStatusError(Exception):
    """As httpx2 has it."""

    def __init__(self, status, text="", headers=None):
        super().__init__(f"{status} {text}")
        self.response = Obj(status_code=status, headers=headers or {}, text=text)


class ReadTimeout(Exception):
    pass


ReadTimeout.__module__ = "httpx2"          # teams.py knows network errors by the library they come from


class NegotiateError(RuntimeError):
    def __init__(self, status):
        super().__init__(f"Socket Mode negotiate failed: HTTP {status}.")
        self.status_code = status


class FakeTeams:
    """The chat as Teams shows it. `threads` says whether this account has threads in one-to-one chats."""

    def __init__(self, threads=True):
        self.threads, self.messages, self.fail, self.apps, self.refuse = threads, [], [], [], None
        self.clock, self.starts = int(time.time() * 1000), 0
        self.lock = threading.Lock()

    def sdk(self):
        fake = self

        class App(_App):
            teams = fake
        return App, lambda **options: Obj(**options), lambda **fields: Obj(**fields)

    def stamp(self):
        with self.lock:
            self.clock += 1
            return str(self.clock)

    # What a person does.
    def write(self, text, thread=None, user=USER, tenant=TENANT, chat=CHAT, kind="personal", quote=None, files=(), **more):
        """A person's message as the activity the SDK hands over. It is not delivered yet."""
        seq = self.stamp()
        data = Obj(tenant=Obj(id=tenant), chat=Obj(id=chat), reply_chain=Obj(id=thread or seq) if self.threads else None)
        self.messages.append(Obj(id=seq, text=text, thread=thread, bot=False, attachments=[]))
        entities = [Obj(type="quotedReply", quoted_reply=Obj(message_id=quote))] if quote else None
        files = [Obj(content_type="text/html"), *(Obj(content_type=f) for f in files)]
        return Obj(**{"type": "message", "id": seq, "text": text, "from_": Obj(id="29:u", aad_object_id=user), "recipient": Obj(id="28:b"),
                      "conversation": Obj(id="a:opaque", tenant_id=tenant, conversation_type=kind), "channel_data": data,
                      "service_url": SERVICE, "entities": entities, "attachments": files, **more})

    def attach(self, name, url):
        return Obj(content_type="application/vnd.microsoft.teams.file.download.info", name=name, content={"downloadUrl": url})

    def press(self, data, user=USER):
        """A button of a card: a message without words, with a value."""
        activity = self.write("", user=user)
        activity.value, activity.attachments = {"crewroom": data}, []
        return activity

    def cards(self):
        """[(message, words, {label: data})] of the cards the bot posted."""
        def read(block):
            if block["type"] == "Container":
                return [word for item in block["items"] for word in read(item)]
            return ["".join(run["text"] for run in block["inlines"])]
        out = []
        for m in self.messages:
            for a in m.attachments:
                if a.get("content_type") == "application/vnd.microsoft.card.adaptive":
                    words = "\n".join(word for block in a["content"]["body"] for word in read(block))
                    out.append((m, words, {b["title"]: b["data"]["crewroom"] for b in a["content"].get("actions", [])}))
        return out

    def push(self, activity):
        """Over the socket, to every handler of the running app."""
        app = self.apps[-1]
        asyncio.run_coroutine_threadsafe(app.handler(Obj(activity=activity)), app.loop).result(5)

    def drop(self, terminal=False):
        app = self.apps[-1]
        error = NegotiateError(403) if terminal else ConnectionError("gone")
        app.loop.call_soon_threadsafe(app.socket_mode.events.emit, "disconnected", Obj(geo="emea", error=error, terminal=terminal))

    def from_bot(self, thread=None):
        return [m.text for m in self.messages if m.bot and thread in (None, m.thread)]

    # What Teams answers.
    async def post(self, chat, thread, message, service_url):
        failure = self.fail.pop(0) if self.fail else None
        if failure and failure != "lost":
            raise failure
        if service_url != SERVICE or chat != CHAT:
            raise HTTPStatusError(404, "Conversation not found.")
        if message.text_format != "extendedmarkdown":
            raise HTTPStatusError(400, "BadArgument")
        if message.id:
            row = next(m for m in self.messages if m.id == message.id)
            row.text, row.attachments = message.text, getattr(message, "attachments", [])
            return Obj(id=row.id)
        if thread and not self.threads:
            raise HTTPStatusError(400, "Reply chains is not allowed in this thread type.")
        if thread and thread not in [m.id for m in self.messages if not m.thread]:
            raise HTTPStatusError(404, "Message does not exist in the thread.")
        row = Obj(id=self.stamp(), text=message.text, thread=thread, bot=True, attachments=getattr(message, "attachments", []))
        self.messages.append(row)
        if failure == "lost":              # done, but the answer never arrives
            raise ReadTimeout()
        return Obj(id=row.id)


class _Events:
    def __init__(self):
        self.handlers = {}

    def on(self, name, handler):
        self.handlers.setdefault(name, []).append(handler)

    def emit(self, name, value):
        for handler in self.handlers.get(name, []):
            handler(value)


class _App:
    teams = None

    def __init__(self, *, client_id, client_secret, tenant_id, socket_mode, client):
        assert socket_mode is True and client.timeout
        self.secret, self.socket_mode = client_secret, Obj(events=_Events(), geo_list=("amer", "emea", "apac"))
        self.teams.apps.append(self)

    def on_message(self, handler):
        self.handler = handler
        return handler

    async def start(self):
        self.loop, self.ended = asyncio.get_running_loop(), asyncio.Event()
        self.teams.starts += 1
        if self.teams.refuse:
            raise self.teams.refuse
        for geo in self.socket_mode.geo_list:
            self.socket_mode.events.emit("ready", Obj(geo=geo))
        await self.ended.wait()

    async def stop(self):
        self.ended.set()

    async def send(self, conversation_id, activity, *, service_url=None):
        return await self.teams.post(conversation_id, None, activity, service_url)

    async def reply(self, conversation_id, message_id, activity, *, service_url=None):
        return await self.teams.post(conversation_id, message_id, activity, service_url)
