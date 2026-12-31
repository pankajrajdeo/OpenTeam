"""Install on this machine: a private venv, the jobs that launchd or systemd keep running, the bridge in each client, and `doctor`.

Everything can be repeated and reversed. `--dry-run` prints what would happen and changes nothing. A person sees a few plain lines;
paths and files are said with `--verbose`.
The clients' own `mcp add` commands write their settings; the only files edited here are our plists and, on Linux, units.
"""
from __future__ import annotations

import importlib
import json
import os
import plistlib
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import __version__
from ..agents import adapters
from . import config, shellenv, signing, trust, unit

NAME = "openteam"
DAEMON = "com.openteam.daemon"
SDKS = {"slack": ("slack_sdk", "slack_sdk>=3.30"),      # for each chat app: what is imported, and what is installed
        "teams": ("microsoft_teams.apps", "microsoft-teams-apps>=2.2.1,<3")}


class InstallError(Exception):
    pass


def venv() -> Path:
    return config.home() / "venv"


def venv_python() -> Path:
    return venv() / "bin" / "python"


def daemon_python() -> Path:
    """The daemon's own copy of the interpreter. macOS ties permission for folders such as Desktop to the program that asks: its own
    copy keeps that permission to OpenTeam, and the name of the file is the name in the question. It has a folder of its own, because
    `bin` holds `openteam`, which is the same name on a disk that ignores letter case."""
    return venv() / "service" / "OpenTeam"


def older_python() -> Path:
    """What it was called before. macOS asked for "openteamd" then."""
    return venv() / "bin" / "openteamd"


def script() -> Path:
    return venv() / "bin" / NAME


def command(*args: str) -> list[str]:
    """How launchd and the clients start openteam. A script path, not `-m`, so that an `openteam`
    folder in the working directory is never imported instead."""
    return [str(venv_python()), str(script()), *args]


def plist_path(label: str) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def _run(argv, env=None, timeout=180):
    return subprocess.run(argv, env=env or adapters.clean_env(), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


verbose = False         # `--verbose`: every step with its paths


def _say(dry: bool, text: str) -> None:
    if dry or verbose:
        print(("would " if dry else "") + text, flush=True)


def _plain(dry: bool, text: str) -> None:
    """One of the few lines that everybody sees."""
    if not dry:
        print(text, flush=True)


# ---- the private copy ----------------------------------------------------------------------------------------

def install_package(dry: bool = False) -> None:
    """A copy, not an editable install: launchd may be refused access to folders such as Desktop."""
    source = Path(__file__).resolve().parent.parent
    _say(dry, f"copy openteam {__version__} into {venv()}")
    if dry:
        return
    home = config.home()
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    home.chmod(0o700)
    if not venv_python().exists() or _run([str(venv_python()), "-c", "pass"]).returncode:
        shutil.rmtree(venv(), ignore_errors=True)
        done = _run([sys.executable, "-m", "venv", str(venv())])
        if done.returncode:
            raise InstallError(f"could not create the venv: {done.stderr.strip()[-500:]}")
    make_daemon_python()
    where = _run([str(venv_python()), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"])
    target = Path(where.stdout.strip() or sysconfig.get_paths()["purelib"]) / NAME
    if not target.resolve().is_relative_to(venv().resolve()):
        raise InstallError(f"unexpected package folder {target}")
    if source != target.resolve():
        fresh = target.with_name(f".{NAME}.new")
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(source, fresh, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.rmtree(target, ignore_errors=True)
        fresh.rename(target)
    script().write_text(f"#!{venv_python()}\nfrom openteam.__main__ import main\n\nmain()\n")
    script().chmod(0o755)


def make_daemon_python() -> None:
    """Left alone while it works, because a new copy would need the permission again."""
    if daemon_python().exists() and _run([str(daemon_python()), "-c", "pass"]).returncode == 0:
        return
    daemon_python().parent.mkdir(exist_ok=True)
    daemon_python().unlink(missing_ok=True)
    base = _run([str(venv_python()), "-c", "import sys; print(sys.base_prefix)"]).stdout.strip()
    # The Python of python.org and Homebrew only starts this second program, and macOS would ask for "Python".
    inner = Path(base) / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python"
    shutil.copy2(inner if base and inner.is_file() else venv_python().resolve(), daemon_python())
    if shutil.which("codesign"):  # a stable identity for the permission
        _run(["codesign", "--force", "--sign", "-", "--identifier", DAEMON, str(daemon_python())])
    if _run([str(daemon_python()), "-c", "pass"]).returncode:  # some builds cannot be copied
        daemon_python().unlink()
        daemon_python().symlink_to(venv_python())


def chat_job(name: str) -> str:
    return f"com.openteam.{name}"


def ensure_sdk(name: str, dry: bool = False) -> None:
    if name not in SDKS:      # it needs nothing but Python
        return
    module, package = SDKS[name]
    if not venv_python().exists():
        if dry:
            return
        raise InstallError("run `openteam install` first")
    if _run([str(venv_python()), "-c", f"import {module}"]).returncode == 0:
        return
    _say(dry, f"install {package} into {venv()}")
    if dry:
        return
    done = _run([str(venv_python()), "-m", "pip", "install", "--quiet", package], timeout=600)
    if done.returncode:
        raise InstallError(f"pip could not install {package}: {done.stderr.strip()[-500:]}")


# ---- launchd and systemd ---------------------------------------------------------------------------------------------

def search_path() -> str:
    """launchd gives a job almost no PATH. Some CLIs need another program, and seats need the usual tools."""
    folders, known = [], adapters.ADAPTERS.built_in.values()
    for name in (*(n for a in known for n in a.needs), *(a.program for a in known), "git", *adapters.programs()):
        found = shutil.which(name)
        if found:
            folders.append(str(Path(found).parent))
    folders += [str(Path.home() / ".local" / "bin"), *(str(Path(f).expanduser()) for a in known for f in a.fallbacks),
                "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    return ":".join(dict.fromkeys(folders))


def job(label: str) -> dict:
    name = label.rsplit(".", 1)[1]
    log = str(config.home() / "logs" / f"{name}.out.log")  # crashes; daemon.log is the daemon's own
    env = {"PATH": search_path(), "OPENTEAM_HOME": str(config.home())}
    if os.environ.get("OPENTEAM_PORT"):
        env["OPENTEAM_PORT"] = os.environ["OPENTEAM_PORT"]
    args = [str(daemon_python()), str(script()), "serve"] if label == DAEMON else command(name, "run")
    return {"Label": label, "ProgramArguments": args, "RunAtLoad": True, "KeepAlive": True,
            "ThrottleInterval": 10, "EnvironmentVariables": env, "WorkingDirectory": str(config.home()),
            "StandardOutPath": log, "StandardErrorPath": log}


def manager() -> str | None:
    """What starts jobs here: "launchd", "systemd" or nothing."""
    if os.environ.get("OPENTEAM_LAUNCHCTL"):
        return "launchd"
    if os.environ.get("OPENTEAM_SYSTEMCTL"):
        return "systemd"
    if sys.platform == "darwin":
        return "launchd"
    return "systemd" if unit.available() else None


def job_file(label: str) -> Path:
    return unit.path(label) if manager() == "systemd" else plist_path(label)


def _launchctl(*args: str):
    """None when launchd must not be touched: not macOS, or HOME is not this user's real home
    (a test or a trial run would otherwise replace the real job)."""
    tool = os.environ.get("OPENTEAM_LAUNCHCTL")
    if not tool:
        import pwd
        if sys.platform != "darwin" or Path.home() != Path(pwd.getpwuid(os.getuid()).pw_dir):
            return None
        tool = "/bin/launchctl"
    return _run([tool, *args], timeout=30)


def load_job(label: str, dry: bool = False) -> None:
    how = manager()
    if not how:
        args = " ".join(job(label)["ProgramArguments"][-2:] if label != DAEMON else ["serve"])
        print(f"This system has no service manager that OpenTeam can use, so nothing starts {label} by itself. Start it yourself, "
              f"also after an update and after a restart:\n  {script()} {args}" + (f"\n{unit.NO_SYSTEMD_IN_WSL}" if unit.wsl() else ""))
        return
    path, wanted = job_file(label), job(label)
    if how == "systemd":
        data = unit.text(wanted["ProgramArguments"], wanted["EnvironmentVariables"], wanted["WorkingDirectory"], wanted["StandardOutPath"]).encode()
    else:
        data = plistlib.dumps(wanted)
    _say(dry, f"write {path} and start {label}")
    if dry:
        return
    (config.home() / "logs").mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != data:
        if path.exists():
            backup = config.home() / "backup" / f"{label}.{int(time.time())}{path.suffix}"
            backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copy2(path, backup)
            _say(dry, f"keep the earlier {path.name} in {backup}")
        path.write_bytes(data)
        if how == "systemd":
            unit.systemctl("daemon-reload")
    _start_job(label)


def _start_job(label: str) -> None:
    """Start it from its file, or start it again."""
    if manager() == "systemd":
        for verb in ("enable", "restart"):
            done = unit.systemctl(verb, unit.name(label))
            if done is None:
                print("  systemd was left alone (not this user's real home); start it with `openteam serve`")
                return
            if done.returncode:
                raise InstallError(f"systemd could not {verb} {unit.name(label)}: {done.stderr.strip()[-500:]}")
        return
    path = plist_path(label)
    domain = f"gui/{os.getuid()}"
    if _launchctl("bootout", f"{domain}/{label}") is None:
        print("  launchd was left alone (not this user's real home); start it with `openteam serve`")
        return
    for _ in range(80):  # bootout finishes in the background (a daemon may take 20 s to stop); bootstrap fails until then
        done = _launchctl("bootstrap", domain, str(path))
        if done.returncode == 0:
            return
        time.sleep(0.5)
    raise InstallError(f"launchd did not load {label}: {done.stderr.strip()}")


def unload_job(label: str, dry: bool = False) -> None:
    path = plist_path(label)
    if path.exists():
        _say(dry, f"stop {label} and remove {path}")
        if not dry:
            _launchctl("bootout", f"gui/{os.getuid()}/{label}")
            path.unlink()
    path = unit.path(label)
    if path.exists():       # also where systemd cannot be reached now, such as after `su`
        _say(dry, f"stop {label} and remove {path}")
        if not dry:
            unit.systemctl("disable", "--now", unit.name(label))
            path.unlink()
            unit.systemctl("daemon-reload")


# ---- registration with the clients ---------------------------------------------------------------------------

def _record() -> dict:
    try:
        return json.loads((config.home() / "install.json").read_text())
    except (OSError, ValueError):
        return {}


def _record_key(adapter) -> str:
    return adapter.account_option.replace("-", "_") + "s"  # such as claude_profiles


def targets(folders: dict | None = None) -> list[tuple[str, str | None]]:
    """(harness, login folder or None for the default) for each client that is installed. `folders` holds more login
    folders by harness; those given at an earlier install are remembered."""
    saved = _record()
    out = []
    for harness, adapter in adapters.ADAPTERS.items():
        if not adapter.registers or not adapter.binary():
            continue
        extra = [*saved.get(_record_key(adapter), []), *(folders or {}).get(harness, [])] if adapter.account_option else []
        out += [(harness, folder) for folder in (None, *dict.fromkeys(str(Path(f).expanduser().resolve()) for f in extra))]
    return out


def _client(harness: str, folder: str | None):
    adapter = adapters.ADAPTERS[harness]
    return adapter, adapter.client_env(folder), harness + (f" ({folder})" if folder else "")


def _ours() -> list[str]:
    """Environment the bridge needs when the defaults were changed."""
    out = []
    if os.environ.get("OPENTEAM_HOME"):
        out.append(f"OPENTEAM_HOME={config.home()}")
    if os.environ.get("OPENTEAM_PORT"):
        out.append(f"OPENTEAM_PORT={os.environ['OPENTEAM_PORT']}")
    return out


def registration(adapter) -> adapters.Registration:
    return adapter.registration(NAME, command("stdio"), _ours())


def register(found, dry: bool = False) -> list[str]:
    problems = []
    for harness, folder in found:
        adapter, env, label = _client(harness, folder)
        ours, binary = registration(adapter), adapter.binary()
        _say(dry, f"register the bridge with {label}: " + " ".join([binary, *ours.add]))
        if dry:
            continue
        _run([binary, *ours.remove], env)  # makes a second install replace the first; fails harmlessly if absent
        done = _run([binary, *ours.add], env)
        if done.returncode:
            problems.append(f"{adapter.label}{f' ({folder})' if folder else ''}: {(done.stderr or done.stdout).strip()[-300:]}")
    return problems


def busy() -> int:
    """How many agents are at work now."""
    file = config.home() / "openteam.db"
    if not file.exists():
        return 0
    db = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        return db.execute("SELECT count(*) FROM turns WHERE state='running'").fetchone()[0]
    except sqlite3.Error:
        return 0  # nothing that an install could interrupt
    finally:
        db.close()


def install(folders: dict | None = None, dry: bool = False, now: bool = False) -> int:
    for folder in (f for given in (folders or {}).values() for f in given):
        if not Path(folder).expanduser().is_dir():
            raise InstallError(f"not a folder: {folder}")
    working = 0 if now or dry else busy()
    if working:
        raise InstallError(f"{working} agent(s) at work. A restart would stop them, and one that changes files is not "
                           "started again. Wait until they are done, or use --now.")
    found = targets(folders)
    _plain(dry, "Setting it up and starting it")
    install_package(dry)
    load_job(DAEMON, dry)
    if older_python().is_symlink() or older_python().exists():      # its successor runs now
        _say(dry, f"remove {older_python()}, which is called OpenTeam now")
        if not dry:
            older_python().unlink()
    for name in config.CHATS:
        if job_file(chat_job(name)).exists():
            ensure_sdk(name, dry)
            load_job(chat_job(name), dry)  # restart it on the new copy
    if found:
        _plain(dry, "Connecting " + " and ".join(dict.fromkeys(adapters.ADAPTERS[h].label for h, _ in found)))
    problems = register(found, dry)
    from . import app  # it builds on this module
    app.refresh(dry)
    if not dry:
        saved = _record()
        config.write_private(config.home() / "install.json", json.dumps({
            _record_key(a): [f for h, f in found if h == a.name and f] or saved.get(_record_key(a), [])
            for a in adapters.ADAPTERS.values() if a.account_option}))
        for reason in blocked_projects(wait=10) if plist_path(DAEMON).exists() and _launchctl("version") is not None else ():
            todo = _allow(reason)
            print(f"{reason} {todo[0].upper()}{todo[1:]}")
        _say(dry, f"use the command {script()}")
        if manager() == "systemd" and unit.note():
            _plain(dry, unit.note())
    if not found:
        _plain(dry, f"None of {adapters.labels()} is on this computer yet. The page helps you to get one.")
    for problem in problems:
        print(f"Not connected with {problem}\nThe page works all the same.", file=sys.stderr)
    return 1 if problems else 0


def ready(seconds: float = 20) -> bool:
    """Does it answer, now or within this time?"""
    end = time.monotonic() + seconds
    while health() is None:
        if time.monotonic() >= end:
            return False
        time.sleep(0.5)
    return True


def start() -> int:
    """`openteam start`: what the button of the Mac app does. The job is started as it was set up: the app knows less than the
    Terminal about where programs are, so a new file would lose some."""
    if health() is None:
        how = manager()
        if not how:
            raise InstallError(f"Nothing starts OpenTeam by itself on this system. Keep this running: {script()} serve")
        if not script().exists():
            raise InstallError("OpenTeam is not set up on this computer. Paste its install line into Terminal once.")
        make_daemon_python()       # an update of Python may have taken away what it was made from
        try:
            known = (unit.path(DAEMON).exists() if how == "systemd"
                     else Path(plistlib.loads(plist_path(DAEMON).read_bytes())["ProgramArguments"][0]).exists())
        except (OSError, ValueError, KeyError, IndexError, plistlib.InvalidFileException):
            known = False
        _start_job(DAEMON) if known else load_job(DAEMON)
        if not ready():
            raise InstallError(f"It was started and does not answer. {_last_words()}".strip())
    print("OpenTeam is running.")
    return 0


def _last_words() -> str:
    """The last line of what the daemon said when it broke off."""
    try:
        with open(config.home() / "logs" / "daemon.out.log", "rb") as file:
            file.seek(max(0, file.seek(0, os.SEEK_END) - 4000))
            lines = [line.strip() for line in file.read().decode("utf-8", "replace").splitlines() if line.strip()]
    except OSError:
        return ""
    return f"The last thing it wrote is: {lines[-1][:300]}" if lines else ""


def purge(dry: bool = False) -> None:
    """Delete what OpenTeam keeps in its folder. The copies that the team made stay: they hold its work."""
    home = config.home()
    _say(dry, f"delete {home}")
    if dry or not home.is_dir():
        return
    for item in home.iterdir():
        if item.name == "copies":
            continue
        shutil.rmtree(item, ignore_errors=True) if item.is_dir() and not item.is_symlink() else item.unlink(missing_ok=True)
    try:
        home.rmdir()
    except OSError:
        pass


def uninstall(folders: dict | None = None, dry: bool = False, delete: bool = False) -> int:
    for name in config.CHATS:
        unload_job(chat_job(name), dry)
    unload_job(DAEMON, dry)
    from . import app
    app.remove(dry)
    for harness, folder in targets(folders):
        adapter, env, label = _client(harness, folder)
        _say(dry, f"remove the bridge from {label}")
        if not dry:
            _run([adapter.binary(), *registration(adapter).remove], env)
    _say(dry, f"remove {venv()}")
    if not dry:
        shutil.rmtree(venv(), ignore_errors=True)
        (config.home() / "install.json").unlink(missing_ok=True)
    if delete:
        purge(dry)
        print("Everything that OpenTeam kept is deleted.")
    else:
        print(f"Conversations, settings and logs are kept in {config.home()}. `openteam uninstall --delete-data` removes them too, after a backup.")
    return 0


def _chat(name: str):
    return importlib.import_module(f"..channels.{name}", __package__)


def chat_on(name: str, dry: bool = False) -> None:
    ensure_sdk(name, dry)
    if not dry:
        _chat(name).on()
    load_job(chat_job(name), dry)


def chat_off(name: str, dry: bool = False) -> None:
    if not dry:
        _chat(name).off()  # first: the running process stops by itself even if launchd does not
    unload_job(chat_job(name), dry)


# ---- doctor --------------------------------------------------------------------------------------------------

def health() -> dict | None:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(config.url() + "/health", timeout=5) as reply:
            return json.loads(reply.read() or b"{}")
    except (OSError, ValueError):
        return None


def blocked_projects(wait: float = 0) -> list[str]:
    """Which project folders the daemon cannot read, asked of the daemon: this shell has its own permissions.
    Asking also makes macOS show its prompt."""
    end = time.monotonic() + wait
    while True:
        try:
            token = (config.home() / "token").read_text().strip()
            ask = urllib.request.Request(config.url() + "/api/state", headers={"Authorization": f"Bearer {token}"})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=20) as reply:
                return [p["blocked"] for p in json.loads(reply.read())["projects"] if p.get("blocked")]
        except (OSError, ValueError, KeyError):
            if time.monotonic() >= end:
                return []
            time.sleep(0.5)


ALLOW = ("click Allow in the question that names OpenTeam, or switch the folder on for it in System Settings > "
         "Privacy & Security > Files and Folders.")


def _allow(reason: str) -> str:
    """What a person does about a folder that cannot be read."""
    from ..projects.folders import macos_decides
    if macos_decides(reason) and "click Allow" in reason:
        return "if you see no question, switch the folder on for OpenTeam in System Settings > Privacy & Security > Files and Folders."
    return ALLOW if macos_decides(reason) else "choose its folder again on the page, under Settings > Projects."


def _signed_in(harness: str, folder: str | None):
    adapter, env, label = _client(harness, folder)
    if not adapter.login_check:
        return None, f"{label}: it has no command that tells whether it is signed in", adapter.login_help(folder)
    try:
        done = _run([adapter.binary(), *adapter.login_check], env, timeout=40)
        good = adapter.signed_in(done.returncode, done.stdout)
    except subprocess.TimeoutExpired:
        return None, f"{label}: the check of its sign-in took too long, so nothing is known", adapter.login_help(folder)
    except (OSError, subprocess.SubprocessError):
        good = False
    return good, f"{label} is signed in" if good else f"{label}: sign-in check failed", adapter.login_help(folder)


def _registered(harness: str, folder: str | None):
    adapter, env, label = _client(harness, folder)
    ours = registration(adapter)
    try:
        done = _run([adapter.binary(), *ours.check], env, timeout=60)
        good = done.returncode == 0 and (not ours.listed or NAME in done.stdout)
    except (OSError, subprocess.SubprocessError):
        good = False
    return (good, f"{label} has the openteam tools" if good else f"{label} does not have the openteam tools",
            "run `openteam install" + (f" --{adapter.account_option} {folder}" if folder else "") + "`")


def _signed(name: str, adapter, path: str):
    """Is the program that was found the one its maker signed? Only a Mac can say."""
    said = signing.of(path, adapter.team)
    if said.state == "ok":
        return True, f"{name} is signed by {adapter.maker}", ""
    if said.state == "script":
        return None, f"{name} is a script that another program runs, so it has no signature to check", ""
    if said.state == "unchecked":
        return None
    who = {"other": f"{name} is signed by somebody else than {adapter.maker}", "unsigned": f"{name} is not signed by {adapter.maker}",
           "broken": f"the signature of {name} does not hold"}[said.state]
    return None if said.state == "unsigned" else False, who, f"install it again from Settings > Agent programs, or remove {path}"


GIT_FROM = (2, 31)         # GIT_CONFIG_COUNT, with which OpenTeam keeps a repository's own programs from running


def _git():
    from ..projects import folders
    program = folders._program()
    if not program:
        return False, "git was not found, and projects need it", "install it, on a Mac with `xcode-select --install`"
    try:
        said = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return False, f"git at {program} does not start", "install it again"
    found = re.search(r"(\d+)\.(\d+)", said)
    if found and tuple(map(int, found.groups())) < GIT_FROM:
        return False, f"git {found[0]} is too old: OpenTeam needs {GIT_FROM[0]}.{GIT_FROM[1]} or newer", "update git"
    return True, said.strip() or "git works", ""


SHELL_WORDS = {"cd", "export", "source", "echo", "test", "set", "if", "then", "else", "fi", "for", "do", "done", "while", "exit", "true", "false", "eval", "exec", "time", "command", "env", "sudo", "["}


def _first_word(line: str) -> str:
    try:
        words = shlex.split(line, comments=True)
    except ValueError:
        return ""
    while words and re.fullmatch(r"[A-Za-z_]\w*=.*", words[0]):       # FOO=1 make test
        words.pop(0)
    return words[0] if words else ""


def _tools_of_projects():
    """The programs that the setup and checks of each project start, which must be on this computer for them to work."""
    path = shellenv.merged(os.environ).get("PATH")
    for name in config.load()["projects"]:
        entry = config.project(name)
        lines = [line for text in (entry["setup"], *(c["command"] for c in entry["checks"])) for line in text.splitlines()]
        for word in dict.fromkeys(filter(None, map(_first_word, lines))):
            if word not in SHELL_WORDS and not word.startswith((".", "/", "~", "$", "(", "{")) and not shutil.which(word, path=path):
                yield None, f"project {name}: `{word}` is started by its setup or checks and was not found", "install it, or change what the project runs under Settings > Projects"


def _github():
    """Only pull requests need it, so without it nothing is wrong."""
    from ..projects import github
    try:
        return True, f"gh is signed in to github.com as {github.login('github.com')}", ""
    except github.Trouble as error:
        return None, f"no pull requests from OpenTeam: {error.message}", error.next or "try again later"


def checks():
    """Yield (ok, what, how to fix)."""
    try:
        config.load()
        yield True, "config.toml is readable", ""
    except config.ConfigError as error:
        yield False, str(error), f"correct {config.path()}"
        return
    available = adapters.available(refresh=True)
    for name, found in available.items():
        adapter = adapters.ADAPTERS[name]
        if found["ok"]:
            yield True, " ".join(filter(None, [name, found["version"], "at", found["path"]])), ""
            if adapter.team and (signed := _signed(name, adapter, found["path"])):
                yield signed
            if adapter.experimental:
                yield None, f"{name} is experimental", f"{adapter.experimental}. {adapter.read_only}"
            elif adapters.newer(found["version"], adapter.tested):
                yield (None, f"{name} {found['version']} is newer than {adapter.tested}, the last version tried with OpenTeam",
                       "it will probably work. If a turn fails at once or reads what it should not, please report it: the "
                       "program may have changed its options")
            for program in adapter.needed():
                if not shutil.which(program, path=search_path()):
                    yield False, f"{program} was not found, and {name} needs it", f"install {program}"
        else:
            yield None, f"{name}: {found['reason']}", "install it, or leave this member out of your groups"
    if not any(f["ok"] for f in available.values()):
        yield False, "no coding CLI works", f"install one of these: {adapters.labels()}"
    yield _git()
    yield from _tools_of_projects()
    if (reached := trust.reachable()) is not None:
        yield ((True, "macOS checks certificates", "") if reached else
               (False, "the certificate service of macOS does not answer, so gh and other programs fail with “x509 … -26276”", "log out and in again, or restart the Mac"))
    bad = [v for v in adapters.CERT_VARS if os.environ.get(v)]
    if bad:
        yield (None, f"this shell sets {' and '.join(bad)}, which can stop codex and uv from connecting",
               f"openteam removes them for its seats; for your own use run `unset {' '.join(bad)}`")
    yield ((True, f"private copy in {venv()}", "") if script().exists()
           else (False, "openteam is not installed", "run `openteam install`"))
    state = health()
    yield ((True, f"the daemon answers at {config.url()}", "") if state is not None
           else (False, f"the daemon does not answer at {config.url()}",
                 f"run `openteam install`, then look in {config.home() / 'logs'}" if manager()
                 else f"start it: `{script()} serve`"))
    for reason in blocked_projects() if state is not None else ():
        yield False, reason, _allow(reason)
    how = manager()
    if how and job_file(DAEMON).exists():
        systemd = how == "systemd"
        done = unit.systemctl("is-active", unit.name(DAEMON)) if systemd else _launchctl("print", f"gui/{os.getuid()}/{DAEMON}")
        if done is not None:
            yield done.returncode == 0, f"{how} {'runs' if done.returncode == 0 else 'does not run' if systemd else 'does not know'} " \
                f"{unit.name(DAEMON) if systemd else DAEMON}", "run `openteam install`"
    elif how:
        yield False, f"{job_file(DAEMON)} is missing", "run `openteam install`"
    found = [(h, f) for h, f in targets() if available[h]["ok"]]
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(check, h, f) for h, f in found for check in (_signed_in, _registered)]
        for done in jobs:
            yield done.result()
    yield _github()
    from . import app
    yield from app.check()
    for name in config.CHATS:
        yield from _chat_checks(name)


def _chat_checks(name: str):
    title, setup = config.app_name(name), f"`openteam {name} setup`"
    try:
        status = _chat(name).link_status()
    except (ImportError, OSError, ValueError):
        return
    if not status["configured"]:
        yield None, f"{title} is not set up", f"optional: {setup}"
    elif not status["on"]:
        yield None, f"{title} is off", f"`openteam {name} on`"
    elif not status["linked"]:
        yield False, f"{title} is on but no person is linked", f"{setup}, then send the code to the bot"
    elif status["running"] and status.get("problem"):
        yield False, f"{title}: {status['problem']}", f"if it stays, see https://github.com/pankajrajdeo/OpenTeam/blob/main/docs/{name}.md and run {setup} again"
    else:
        yield status["running"], f"{title} process " + ("is running" if status["running"] else "is not running"), f"`openteam {name} on`"


def refused(harnesses: list[dict]) -> list[str]:
    """What only the daemon has seen: a turn that could not use a sign-in, also where the program says it is signed in."""
    return [login["limits"]["note"] for harness in harnesses for login in harness["logins"] if (login["limits"] or {}).get("refused")]


def doctor() -> int:
    """ok, note (nothing to do unless you want it) or FIX. Exit code 1 when something needs fixing."""
    failed = 0
    for ok, what, fix in checks():
        mark = "ok  " if ok else "note" if ok is None else "FIX "
        print(f"{mark} {what}" + ("" if ok else f"\n       {fix}"), flush=True)
        failed += ok is False
    return 1 if failed else 0
