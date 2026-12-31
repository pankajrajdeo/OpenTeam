"""From the install line to the first answer: nobody is turned away. Every program, installer and `curl` here is a stand-in."""
import hashlib
import io
import json
import os
import pty
import re
import shutil
import subprocess
import tarfile
import urllib.error
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from openteam.agents import adapters, programs
from openteam.agents.adapters import releases
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.system import config, routes, signing
from openteam.system.callers import Principal, Refused
from stage import until

SCRIPT = Path(__file__).parent.parent / "install.sh"
MAKERS = [adapters.ADAPTERS[name] for name in ("claude", "codex", "antigravity")]
# What a maker's installer does here: it leaves a program that is signed out until somebody signs in.
INSTALLER = r"""#!/bin/sh
cat > "$HOME/.local/bin/{program}" <<'END'
#!/bin/sh
case "$*" in
  --version) echo 1.6.7 ;;
  "login --status") [ -f "$HOME/signed-in" ] ;;
  login) echo "Open https://accounts.example/sign-in in your browser"; touch "$HOME/signed-in" ;;
esac
END
chmod +x "$HOME/.local/bin/{program}"
"""


def program(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + text)
    path.chmod(0o755)
    return path


@pytest.fixture
def bare(tmp_path):
    """A home without any of the programs, where all that install.sh starts is a stand-in that writes down how it was called."""
    log, bin_ = tmp_path / "log", tmp_path / "home" / ".local" / "bin"
    installer = tmp_path / "installer"
    installer.write_text(INSTALLER.format(program="codex"))
    program(bin_ / "curl", f'echo "curl $*" >> "{log}"\nwhile [ "$1" != -o ]; do shift; done\ncp "{installer}" "$2"\n')
    program(bin_ / "uv", f'echo "uv $*" >> "{log}"\n[ "$2" = dir ] && echo "{bin_}" || true\n')
    program(bin_ / "openteam", f'echo "openteam $*" >> "{log}"\n')
    env = {"HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin", "OPENTEAM_LOOK_IN": "", "TMPDIR": str(tmp_path)}
    return env, lambda: log.read_text().splitlines() if log.exists() else []


def at_a_terminal(env, *answers) -> str:
    """`curl … | sh` as a person runs it: the script comes through a pipe, and the keyboard is another way in."""
    pid, screen = pty.fork()
    if not pid:
        os.execve("/bin/sh", ["sh", "-c", f'cat "{SCRIPT}" | sh'], env)
    said, left = "", list(answers)
    while True:
        try:
            part = os.read(screen, 4096).decode()
        except OSError:       # Linux says so when the other end is closed
            break
        if not part:
            break
        said += part
        if left and re.search(r"(stop|yes): $", said):
            os.write(screen, (left.pop(0) + "\n").encode())
    os.waitpid(pid, 0)
    os.close(screen)
    return said


def test_who_has_no_program_is_asked_gets_the_makers_own_and_goes_on(bare):
    env, calls = bare
    assert "Codex now?" in at_a_terminal(env, "2", "no") and not calls(), "only a clear yes installs something"
    at_a_terminal(env, "7", "2", "y")
    assert "https://chatgpt.com/codex/install.sh" in calls()[0] and calls()[-1] == "openteam install --open"
    before = len(calls())
    assert "pay for" not in at_a_terminal(env)
    assert not [c for c in calls()[before:] if c.startswith("curl")], "a program that is there is never installed again"


def test_where_nobody_can_be_asked_the_ways_are_printed_and_nothing_runs(bare):
    env, calls = bare
    done = subprocess.run(["sh"], stdin=SCRIPT.open(), env=env, capture_output=True, text=True, start_new_session=True)
    assert done.returncode == 1 and not calls()
    # the page and the script offer the same installers
    assert all(f"curl -fsSL {a.installer[0]} | {Path(a.installer[1]).name}" in done.stdout for a in MAKERS)


def archive(tmp_path, body: str) -> bytes:
    """What Google publishes for Antigravity: a .tar.gz with the program in it."""
    stub = tmp_path / "antigravity"
    stub.write_text(body)
    stub.chmod(0o755)
    with tarfile.open(tmp_path / "agy.tar.gz", "w:gz") as tar:
        tar.add(stub, "antigravity")
    return (tmp_path / "agy.tar.gz").read_bytes()


class Answer:
    def __init__(self, url, data):
        self.url, self.data, self.headers = url, io.BytesIO(data), {"Content-Length": str(len(data))}

    read = property(lambda self: self.data.read)
    geturl = lambda self: self.url
    close = lambda self: None
    __enter__ = lambda self: self
    __exit__ = lambda self, *a: None


@pytest.fixture
def page(tmp_path, monkeypatch):
    """The page of a computer without Antigravity, whose maker's address is a stand-in: route(method, path, …) and `net`."""
    home = tmp_path / "user"
    (home / ".local" / "bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    there = home / ".local" / "bin" / "agy"
    monkeypatch.setattr(type(adapters.ADAPTERS["antigravity"]), "binary", lambda self: str(there) if there.exists() else None)
    data = archive(tmp_path, INSTALLER.format(program="agy"))
    where = "https://storage.googleapis.com/antigravity-public/agy.tar.gz"
    net = {"asked": [], where: data, f"{releases.AGY}/darwin_arm64.json": json.dumps(
        {"version": "1.6.7", "url": where, "sha512": hashlib.sha512(data).hexdigest()}).encode()}

    def fetch(url):
        net["asked"].append(url)
        if isinstance(net.get(url), Exception):
            raise net[url]
        if url not in net:
            raise urllib.error.HTTPError(url, 404, "", None, None)
        return Answer(url, net[url])
    monkeypatch.setattr(programs, "_open", fetch)
    monkeypatch.setattr(programs, "target", lambda: {"os": "darwin", "arch": "arm64", "musl": False})
    monkeypatch.setattr(programs.signing, "of", lambda path, team: signing.Signature("ok", team))      # the real check needs a program that Google signed
    core = Core(DB(tmp_path / "home" / "openteam.db"))
    core.net, core.there = net, there

    def ask(method, path, **args):
        function, scopes, here, groups = routes.find(method, path)
        assert here and scopes == ("web",), "never from a phone, a chat app or an agent"
        return function(routes.Call(None, core, Principal("web"), args), *groups)
    yield core, ask
    core.accounts.cancel()
    core.programs.cancel()
    until(lambda: core.accounts.reader is None)
    monkeypatch.undo()


def test_a_missing_program_is_installed_and_the_usual_login_signed_in_from_the_page(page):
    core, ask = page
    assert [(m["name"], m["maker"]) for m in ask("GET", "/api/logins")["missing"]] == [("antigravity", "Google")]
    for wrong in ("agy; touch x", "nothing", None):
        with pytest.raises(Refused):
            ask("POST", "/api/programs/install", harness=wrong)
    ask("POST", "/api/programs/install", harness="antigravity", address="https://evil.example/x.sh")
    until(lambda: ask("GET", "/api/programs/flow")["state"] != "working")
    assert ask("GET", "/api/programs/flow")["state"] == "done", core.programs.now
    assert {urlsplit(u).hostname for u in core.net["asked"][1:]} <= set(adapters.ADAPTERS["antigravity"].hosts), "nothing from another address"

    usual = lambda: next(h for h in ask("GET", "/api/logins")["harnesses"] if h["name"] == "antigravity")["logins"][0]
    assert usual()["identity"]["signed_in"] is False and not ask("GET", "/api/logins")["missing"]
    ask("POST", "/api/logins/again", harness="antigravity", account=None)
    until(lambda: ask("GET", "/api/logins/flow")["state"] != "waiting")
    flow = ask("GET", "/api/logins/flow")
    assert flow["state"] == "done" and flow["url"] == "https://accounts.example/sign-in"
    assert usual()["identity"]["signed_in"] is True and not config.saved_accounts(), "the program keeps its own login"
    ask("POST", "/api/page-ready", ms=640)
    assert core.reading.state(Principal("web"))["page_ready_ms"] == 640, "`openteam doctor` says how long the page took"


def test_a_file_that_is_not_what_the_maker_published_is_never_installed(page, monkeypatch):
    core, ask = page
    where = next(u for u in core.net if u.endswith(".tar.gz"))
    good = core.net[where]
    full = shutil._ntuple_diskusage(10, 10, 0)
    for why, spoil in (("checksum", lambda m: core.net.update({where: good + b"x"})),
                       ("signature", lambda m: m.setattr(programs.signing, "of", lambda path, team: signing.Signature("other", "ZZZ"))),
                       ("offline", lambda m: core.net.update({where: urllib.error.URLError("no route")})),
                       ("disk", lambda m: m.setattr(programs.shutil, "disk_usage", lambda path: full))):
        with monkeypatch.context() as m:
            spoil(m)
            ask("POST", "/api/programs/install", harness="antigravity")
            until(lambda: ask("GET", "/api/programs/flow")["state"] != "working")
            flow = ask("GET", "/api/programs/flow")
        core.net[where] = good
        assert (flow["state"], flow["why"]) == ("failed", why), flow
        assert not core.there.exists() and not list((config.home() / "programs").glob(".staging*")), "nothing of it is left"


def test_the_page_waits_for_no_program_and_a_gone_one_is_never_ready(home, tmp_path, monkeypatch):
    home.mkdir()
    slow = program(tmp_path / "slow", "sleep 1; echo 2.0.0")
    monkeypatch.setattr(type(adapters.ADAPTERS["claude"]), "binary", lambda self: str(slow) if slow.exists() else None)
    with adapters.at_once():
        first = adapters.available()["claude"]
    assert first["looking"] and not first["ok"], "nothing is known yet, and nobody waits for it"
    assert adapters.available()["claude"]["version"] == "2.0.0", "who starts work waits for the answer"

    monkeypatch.setattr(adapters, "_home", None)      # OpenTeam starts again
    with adapters.at_once():
        again = adapters.available()["claude"]
    assert again["ok"] and "age" in again, "the last answer, marked as old while the new one is out"
    adapters.available()                              # waits for nothing good that is known
    slow.unlink()
    with adapters.at_once():
        assert not adapters.available()["claude"]["ok"]
