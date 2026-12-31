"""HTTP, for the chat apps: the client of the local /api, and files that go to a chat app or come from one."""
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from ..projects import files
from ..system import config


class Refused(Exception):
    """The daemon said no. The text is meant for the person."""


class Down(Exception):
    """The daemon did not answer."""


_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy


def api(door, method, path, **body):
    data = json.dumps(body).encode() if body else None
    return json.loads(_send(door, method, path, data, {"Content-Type": "application/json"}) or b"null")


def fetch(door, ident):
    """The bytes of a file that the daemon keeps."""
    return _send(door, "GET", f"/api/files/{ident}", None, {})


def upload(door, name, data):
    """Hand a file that the person sent to the daemon. Returns its id."""
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": urllib.parse.quote(name)}
    return json.loads(_send(door, "POST", "/api/files", data, headers))["id"]


def _send(door, method, path, data, headers):
    try:
        token = os.environ.get("OPENTEAM_TOKEN") or (config.home() / f"{door}-token").read_text().strip()
    except FileNotFoundError:
        raise Down(f"no {door}-token yet") from None
    request = urllib.request.Request(config.url() + path, method=method, data=data,
                                     headers={"Authorization": f"Bearer {token}", **headers})
    for pause in (0.5, 1, 2, None):     # repeating a POST is safe: each carries a request_id
        try:
            with _local.open(request, timeout=15) as reply:
                return reply.read()
        except urllib.error.HTTPError as e:
            if e.code < 500:
                try:
                    error = json.loads(e.read())["error"]
                except (ValueError, KeyError, TypeError):
                    error = {"message": f"OpenTeam refused this ({e.code})."}
                allowed = error.get("allowed")
                extra = [error.get("next"), f"Allowed: {', '.join(map(str, allowed))}" if allowed else None]
                raise Refused("\n".join(filter(None, [error.get("message"), *extra]))) from None
            problem = e
        except (OSError, ValueError) as e:
            problem = e
        if pause:
            time.sleep(pause)
    raise Down(str(problem))


def multipart(fields, name, filename, data):
    """(body, content type) of a form with one file."""
    edge = secrets.token_hex(16)
    out = [f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    filename = re.sub(r'[\r\n"\\]', "_", filename)
    out.append(f'--{edge}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
               "Content-Type: application/octet-stream\r\n\r\n".encode())
    return b"".join([*out, data, f"\r\n--{edge}--\r\n".encode()]), f"multipart/form-data; boundary={edge}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):      # a redirect would take the token to another host
        return None


def download(url, headers=None, wait=60):
    """(bytes, content type) of a file at a chat app. Stops after the size that files.py takes."""
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(urllib.request.Request(url, headers=headers or {}), timeout=wait) as reply:
        data = reply.read(files.MAX_FILE + 1)
        if len(data) > files.MAX_FILE:
            raise Refused(too_large("That file"))
        return data, reply.headers.get_content_type()


def too_large(name, most=None):
    return f"{name} is larger than {(most or files.MAX_FILE) // 1_000_000} MB, so I did not take it."
