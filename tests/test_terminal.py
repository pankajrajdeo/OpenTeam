"""The terminal in the page: a shell of the person, only for the page on this computer, only in a project's folder, and stopped whole."""
import base64
import http.client
import json
import os
import re
from pathlib import Path

import pytest

from openteam.projects import terminal
from openteam.system.callers import Principal, Refused
from stage import WEB, Client, git, until


def stream(port, page, **headers):
    """The output of a page's terminals, as the page reads it: (status, a function that gives what came so far)."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", f"/api/terminals/out?page={page}", headers=headers)
    reply = connection.getresponse()
    if reply.status != 200:
        return reply.status, json.loads(reply.read())["error"]["code"]
    seen = []

    def more():
        line = reply.fp.readline().decode()
        if line.startswith("data: ") and '"from"' in line:
            seen.append(base64.b64decode(json.loads(line[6:])["data"]).decode(errors="replace"))
        return "".join(seen)
    return reply.status, more


def test_a_terminal_is_the_pages_own_in_the_project_and_stops_with_all_it_started(site, monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/dash" if os.path.exists("/bin/dash") else "/bin/sh")      # it tells its background jobs nothing when it goes
    home = Path(os.environ["OPENTEAM_HOME"])
    (home / "config.toml").write_text(f'[projects]\nshop = "{site.repo}"\n')
    git(site.repo, "init", "-q")
    room = site.team(site.repo, "ada")["room"]
    port, page, other = site.port, "page-key-0123456789", "another-page-key-0123"
    code = site.core.login_code()
    cookie = Client(port).call("POST", "/api/session", {"code": code})[2].getheader("Set-Cookie").split(";")[0]
    me = {"Cookie": cookie, "Origin": f"http://127.0.0.1:{port}"}
    browser = Client(port)

    # Not the command line or an agent with the owner's token, not a phone, not outside a project.
    assert site.owner.call("POST", "/api/terminals", {"page": page, "room": room})[1]["error"]["code"] == "not_allowed"
    with pytest.raises(Refused, match="on the computer"):
        terminal.of(site.core).open(Principal("web", device=1), page, room=room)
    with pytest.raises(Refused) as no:
        terminal.of(site.core).open(WEB, page, project="elsewhere")
    assert no.value.code == "unknown_project"

    status, made, _ = browser.call("POST", "/api/terminals", {"page": page, "room": room, "cols": 90, "rows": 20}, **me)
    shell = made["terminals"][0]
    assert status == 200 and shell["project"] == "shop" and shell["alive"]
    # The sandboxed preview frame has no origin of its own, and its own navigations come from another site: neither reads the stream.
    assert stream(port, page, Cookie=cookie, Origin="null") == (403, "bad_origin")
    assert stream(port, page, Cookie=cookie, **{"Sec-Fetch-Site": "cross-site"}) == (403, "bad_origin")
    assert browser.call("GET", f"/api/terminals?page={other}", **me)[1]["terminals"] == []
    assert browser.call("POST", f"/api/terminals/{shell['id']}/keys", {"page": other, "data": "x"}, **me)[0] == 404

    _, read = stream(port, page, Cookie=cookie, **{"Sec-Fetch-Site": "same-origin"})
    browser.call("POST", f"/api/terminals/{shell['id']}/keys", {"page": page, "data": "pwd; sleep 300 & echo child=$!\r"}, **me)
    said = until(lambda: re.search(r"child=(\d+)", read()), 20)
    assert str(site.repo) in said.string
    child = int(said.group(1))

    browser.call("POST", f"/api/terminals/{shell['id']}/close", {"page": page}, **me)
    until(lambda: not alive(child), 15)

    # Archiving the conversation stops its terminals too.
    again = browser.call("POST", "/api/terminals", {"page": page, "room": room}, **me)[1]["terminals"][0]
    site.core.shelf.put(WEB, room, archived=True)
    until(lambda: again["id"] not in terminal.of(site.core).shells, 10)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
