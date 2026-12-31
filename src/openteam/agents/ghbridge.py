"""The tool server of GitHub, reached with the sign-in of `gh`. The CLI of a member starts this as a program on this computer:

    python -I ghbridge.py https://api.githubcopilot.com/mcp/

It asks `gh auth token` for the token, holds it in memory and sends it only to that address. It is in no file, no command line and no log.
What the CLI writes goes to the server, and what the server answers comes back. Nothing but the standard library is used.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request

# The only places the token may go. The second is for the tests, which have a stand-in on this computer.
ALLOWED = r"https://api\.githubcopilot\.com/\S*|http://127\.0\.0\.1:\d+/\S*"


def token() -> str:
    gh = os.environ.get("OPENTEAM_GH_BIN") or shutil.which("gh") or shutil.which("gh", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin")
    if not gh:
        return ""
    try:
        done = subprocess.run([gh, "auth", "token", "--hostname", "github.com"], capture_output=True, text=True, timeout=30,
                              env={**os.environ, "GH_PROMPT_DISABLED": "1"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    found = done.stdout.strip()
    return found if not done.returncode and re.fullmatch(r"\S{1,2000}", found) else ""


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Bridge:
    def __init__(self, url: str, key: str):
        self.url, self.key, self.session, self.lock = url, key, None, threading.Lock()
        self.open = urllib.request.build_opener(Stay).open

    def write(self, message) -> None:
        with self.lock:
            sys.stdout.write(json.dumps(message) + "\n")
            sys.stdout.flush()

    def send(self, message: dict) -> None:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "openteam",
                   "Authorization": f"Bearer {self.key}", **({"Mcp-Session-Id": self.session} if self.session else {})}
        ident = message.get("id") if message.get("method") else None
        try:
            with self.open(urllib.request.Request(self.url, json.dumps(message).encode(), headers), timeout=600) as reply:
                self.session = reply.headers.get("Mcp-Session-Id") or self.session
                if "event-stream" in (reply.headers.get("Content-Type") or ""):
                    for line in reply:
                        if line.startswith(b"data:") and line[5:].strip():
                            self.write(json.loads(line[5:]))
                else:
                    body = reply.read(8_000_000)
                    if body.strip():
                        self.write(json.loads(body))
        except (OSError, ValueError) as error:
            if ident is None:
                return
            code = getattr(error, "code", None)
            said = "GitHub no longer takes the sign-in of gh." if code == 401 else f"GitHub answered with the error {code}." if code else "GitHub could not be reached."
            self.write({"jsonrpc": "2.0", "id": ident, "error": {"code": -32000, "message": said}})


def main(url: str) -> int:
    if not re.fullmatch(ALLOWED, url):
        print("The sign-in of gh is sent to GitHub only.", file=sys.stderr)
        return 2
    key = token()
    if not key:
        print("gh is not signed in. Run `gh auth login` on this computer.", file=sys.stderr)
        return 1
    bridge, first = Bridge(url, key), True
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        if first or message.get("method", "").startswith("notifications/"):
            bridge.send(message)        # the first one brings the session, and notices keep their order
            first = False
        else:
            threading.Thread(target=bridge.send, args=(message,), daemon=False).start()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
