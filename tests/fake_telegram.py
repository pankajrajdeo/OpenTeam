"""A stand-in for Telegram's Bot API, over HTTP, for one private chat. The test plays the person."""
import email
import json
import re
import threading
import time
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "7000000001:AAH" + "x1_-" * 8
BOT, USER = 7000000001, 4242


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.text, self.bad = [], [], False

    def handle_starttag(self, tag, attrs):
        self.bad |= tag not in ("b", "i", "code", "pre") or bool(attrs) or ("code" in self.open or "pre" in self.open)
        self.open.append(tag)

    def handle_endtag(self, tag):
        self.bad |= not self.open or self.open.pop() != tag

    def handle_data(self, data):
        self.text.append(data)


def shown(text):
    """What a person sees of an HTML message, or None where Telegram would refuse it."""
    if re.search(r"&(?!lt;|gt;|amp;|quot;)|<(?!/?(b|i|code|pre)>)", text):
        return None
    parser = _Tags()
    parser.feed(text)
    parser.close()
    return None if parser.bad or parser.open else "".join(parser.text)


class Message:
    def __init__(self, **values):
        self.__dict__.update(values)


class FakeTelegram:
    def __init__(self):
        self.messages, self.updates, self.calls, self.fail, self.reactions = [], [], [], [], []
        self.number, self.update, self.commands, self.webhook, self.me = 0, 900, None, "", {}
        self.broken_html = False
        self.files, self.sent_files, self.toasts = {}, [], []
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):           # a file of the person
                data = fake.files.get(self.path.partition(f"/file/bot{TOKEN}/")[2])
                self.send_response(200 if data is not None else 404)
                self.send_header("Content-Length", str(len(data or b"")))
                self.end_headers()
                self.wfile.write(data or b"")

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if "multipart" in self.headers["Content-Type"]:
                    form = email.message_from_bytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
                    params = {}
                    for part in form.get_payload():
                        name = part.get_param("name", header="content-disposition")
                        value = part.get_payload(decode=True)
                        params[name] = (part.get_filename(), value) if part.get_filename() else value.decode()
                else:
                    params = json.loads(body)
                _, bot, method = self.path.split("/")
                status, reply = fake.handle(bot[3:], method, params)
                if status is None:        # done, but the answer never arrives
                    self.close_connection = True
                    return
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def write(self, text="", user=USER, chat_type="private", reply=None, at=None, **more):
        """The person writes. Returns the message number."""
        with self.lock:
            self.number += 1
            self.update += 1
            message = {"message_id": self.number, "date": int(at or time.time()), "from": {"id": user, "is_bot": False},
                       "chat": {"id": user if chat_type == "private" else -100, "type": chat_type}, **more}
            if text:
                message["text"] = text
            if reply:
                message["reply_to_message"] = {"message_id": reply}
            self.updates.append({"update_id": self.update, "message": message})
            return self.number

    def attach(self, ident, data):
        self.files[ident] = data
        return {"file_id": ident, "file_size": len(data)}

    def press(self, message, data, user=USER):
        """A person presses a button under a message of the bot."""
        with self.lock:
            self.update += 1
            self.updates.append({"update_id": self.update, "callback_query": {
                "id": f"cb{self.update}", "from": {"id": user}, "data": data,
                "message": {"message_id": message.id, "chat": {"id": int(message.chat), "type": "private"}}}})

    def do_getFile(self, params):
        return [{"file_path": params["file_id"]}]

    def do_answerCallbackQuery(self, params):
        self.toasts.append(params.get("text"))
        return [True]

    def _file(self, params, field):
        self.number += 1
        name, data = params[field]
        self.sent_files.append((field, name, data, params.get("reply_parameters")))
        return [{"message_id": self.number}]

    def do_sendPhoto(self, params):
        return self._file(params, "photo")

    def do_sendDocument(self, params):
        return self._file(params, "document")

    def from_bot(self):
        return [m.text for m in self.messages]

    def handle(self, token, method, params):
        with self.lock:
            self.calls.append((method, params))
            failure = next((f for f in self.fail if f[0] == method), None)
            if failure:
                self.fail.remove(failure)
                if failure[1] != "lost":
                    status, description, *extra = failure[1:]
                    return status, {"ok": False, "error_code": status, "description": description,
                                    **({"parameters": {"retry_after": extra[0]}} if extra else {})}
            if token != TOKEN:
                return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}
            result = getattr(self, f"do_{method}")(params)
            if isinstance(result, str):
                return 400, {"ok": False, "error_code": 400, "description": f"Bad Request: {result}"}
            return (None, None) if failure else (200, {"ok": True, "result": result[0]})

    def do_getMe(self, params):
        return [{"id": BOT, "is_bot": True, "username": "my_crew_bot", **self.me}]

    def do_getWebhookInfo(self, params):
        return [{"url": self.webhook}]

    def do_setMyCommands(self, params):
        self.commands = [c["command"] for c in params["commands"]]
        return [True]

    def do_setMessageReaction(self, params):
        self.reactions.append(params["message_id"])
        return [True]

    def do_getUpdates(self, params):
        self.updates = [u for u in self.updates if u["update_id"] >= params["offset"]]     # the rest is confirmed
        return [list(self.updates)]

    def _text(self, params):
        text = params["text"]
        if params.get("parse_mode") == "HTML":
            text = None if self.broken_html else shown(text)
            if text is None:
                return None, "can't parse entities: Unsupported start tag"
        if len(text.encode("utf-16-le")) // 2 > 4096:
            return None, "message is too long"
        assert params["link_preview_options"] == {"is_disabled": True}
        return text, None

    def do_sendMessage(self, params):
        text, error = self._text(params)
        if error:
            return error
        self.number += 1
        root = (params.get("reply_parameters") or {}).get("message_id")
        self.messages.append(Message(id=self.number, text=text, sent=params["text"], reply=root, chat=params["chat_id"],
                                     buttons=self._buttons(params)))
        return [{"message_id": self.number}]

    @staticmethod
    def _buttons(params):
        return {b["text"]: b["callback_data"] for row in (params.get("reply_markup") or {}).get("inline_keyboard", []) for b in row}

    def do_editMessageText(self, params):
        text, error = self._text(params)
        if error:
            return error
        found = next((m for m in self.messages if m.id == params["message_id"]), None)
        if not found:
            return "message to edit not found"
        if found.text == text:
            return "message is not modified"
        found.text, found.buttons = text, self._buttons(params)
        return [True]
