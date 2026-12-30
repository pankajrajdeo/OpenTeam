"""Install on this machine: a private venv, launchd jobs, the bridge in each client, and `doctor`.

Everything can be repeated and reversed. `--dry-run` prints what would happen and changes nothing.
The clients' own `mcp add` commands write their settings; the only files edited here are our plists.
"""
from __future__ import annotations

import importlib
import json
import os
import plistlib
import pwd
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, adapters, config

NAME = "crewroom"
DAEMON = "com.crewroom.daemon"
SDKS = {"slack": ("slack_sdk", "slack_sdk>=3.30"),      # for each chat app: what is imported, and what is installed
        "teams": ("microsoft_teams.apps", "microsoft-teams-apps>=2.2.1,<3")}


class InstallError(Exception):
    pass


def venv() -> Path:
    return config.home() / "venv"


def venv_python() -> Path:
    return venv() / "bin" / "python"


def daemon_python() -> Path:
    """The daemon's own copy of the interpreter. macOS ties permission for folders such as Desktop to
    the program that asks: its own copy keeps that permission to crewroom, and its name is in the prompt."""
    return venv() / "bin" / "crewroomd"


def script() -> Path:
    return venv() / "bin" / NAME


def command(*args: str) -> list[str]:
    """How launchd and the clients start crewroom. A script path, not `-m`, so that a `crewroom`
    folder in the working directory is never imported instead."""
    return [str(venv_python()), str(script()), *args]


def plist_path(label: str) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def _run(argv, env=None, timeout=180):
    return subprocess.run(argv, env=env or adapters.clean_env(), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def _say(dry: bool, text: str) -> None:
    print(("would " if dry else "") + text)


# ---- the private copy ----------------------------------------------------------------------------------------

def install_package(dry: bool = False) -> None:
    """A copy, not an editable install: launchd may be refused access to folders such as Desktop."""
    source = Path(__file__).resolve().parent
    _say(dry, f"copy crewroom {__version__} into {venv()}")
    if dry:
        return
    if sys.version_info < (3, 10):
        raise InstallError("Python 3.10 or later is needed")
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
    script().write_text(f"#!{venv_python()}\nfrom crewroom.__main__ import main\n\nmain()\n")
    script().chmod(0o755)


def make_daemon_python() -> None:
    """Left alone while it works, because a new copy would need the permission again."""
    if daemon_python().exists() and _run([str(daemon_python()), "-c", "pass"]).returncode == 0:
        return
    shutil.copy2(venv_python().resolve(), daemon_python())
    if shutil.which("codesign"):  # a stable identity for the permission
        _run(["codesign", "--force", "--sign", "-", "--identifier", DAEMON, str(daemon_python())])
    if _run([str(daemon_python()), "-c", "pass"]).returncode:  # some builds cannot be copied
        daemon_python().unlink()
        daemon_python().symlink_to(venv_python())


def chat_job(name: str) -> str:
    return f"com.crewroom.{name}"


def ensure_sdk(name: str, dry: bool = False) -> None:
    module, package = SDKS[name]
    if not venv_python().exists():
        if dry:
            return
        raise InstallError("run `crewroom install` first")
    if _run([str(venv_python()), "-c", f"import {module}"]).returncode == 0:
        return
    floor = getattr(_chat(name), "PYTHON", None)
    if floor and _run([str(venv_python()), "-c", f"import sys; sys.exit(sys.version_info < {floor})"]).returncode:
        raise InstallError(_chat(name).OLD_PYTHON)
    _say(dry, f"install {package} into {venv()}")
    if dry:
        return
    done = _run([str(venv_python()), "-m", "pip", "install", "--quiet", package], timeout=600)
    if done.returncode:
        raise InstallError(f"pip could not install {package}: {done.stderr.strip()[-500:]}")


# ---- launchd -------------------------------------------------------------------------------------------------

def search_path() -> str:
    """launchd gives a job almost no PATH. Codex needs node, and seats need the usual tools."""
    folders = []
    for name in ("node", "claude", "codex", "agy", "git"):
        found = shutil.which(name)
        if found:
            folders.append(str(Path(found).parent))
    folders += [str(Path.home() / ".local" / "bin"), str(Path.home() / ".gemini" / "bin"),
                "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    return ":".join(dict.fromkeys(folders))


def job(label: str) -> dict:
    name = label.rsplit(".", 1)[1]
    log = str(config.home() / "logs" / f"{name}.out.log")  # crashes; daemon.log is the daemon's own
    env = {"PATH": search_path(), "CREWROOM_HOME": str(config.home())}
    if os.environ.get("CREWROOM_PORT"):
        env["CREWROOM_PORT"] = os.environ["CREWROOM_PORT"]
    args = [str(daemon_python()), str(script()), "serve"] if label == DAEMON else command(name, "run")
    return {"Label": label, "ProgramArguments": args, "RunAtLoad": True, "KeepAlive": True,
            "ThrottleInterval": 10, "EnvironmentVariables": env, "WorkingDirectory": str(config.home()),
            "StandardOutPath": log, "StandardErrorPath": log}


def _launchctl(*args: str):
    """None when launchd must not be touched: not macOS, or HOME is not this user's real home
    (a test or a trial run would otherwise replace the real job)."""
    tool = os.environ.get("CREWROOM_LAUNCHCTL")
    if not tool:
        if sys.platform != "darwin" or Path.home() != Path(pwd.getpwuid(os.getuid()).pw_dir):
            return None
        tool = "/bin/launchctl"
    return _run([tool, *args], timeout=30)


def load_job(label: str, dry: bool = False) -> None:
    path = plist_path(label)
    data = plistlib.dumps(job(label))
    _say(dry, f"write {path} and start {label}")
    if dry:
        return
    (config.home() / "logs").mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != data:
        backup = config.home() / "backup" / f"{label}.{int(time.time())}.plist"
        backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(path, backup)
        print(f"  the earlier {path.name} is kept in {backup}")
    path.write_bytes(data)
    domain = f"gui/{os.getuid()}"
    if _launchctl("bootout", f"{domain}/{label}") is None:
        print("  launchd was left alone (not this user's real home); start it with `crewroom serve`")
        return
    for _ in range(80):  # bootout finishes in the background (a daemon may take 20 s to stop); bootstrap fails until then
        done = _launchctl("bootstrap", domain, str(path))
        if done.returncode == 0:
            return
        time.sleep(0.5)
    raise InstallError(f"launchd did not load {label}: {done.stderr.strip()}")


def unload_job(label: str, dry: bool = False) -> None:
    path = plist_path(label)
    if not path.exists():
        return
    _say(dry, f"stop {label} and remove {path}")
    if dry:
        return
    _launchctl("bootout", f"gui/{os.getuid()}/{label}")
    path.unlink()


# ---- registration with the clients ---------------------------------------------------------------------------

def _record() -> dict:
    try:
        return json.loads((config.home() / "install.json").read_text())
    except (OSError, ValueError):
        return {}


def targets(claude_profiles=(), codex_homes=()) -> list[tuple[str, str | None]]:
    """(harness, login folder or None for the default) for each client that is installed, including
    the folders given now or at an earlier install."""
    saved = _record()
    out = []
    for harness, adapter in adapters.ADAPTERS.items():
        if not adapter.binary():
            continue
        extra = {"claude": [*saved.get("claude_profiles", []), *claude_profiles],
                 "codex": [*saved.get("codex_homes", []), *codex_homes]}.get(harness, [])
        folders = dict.fromkeys(str(Path(f).expanduser().resolve()) for f in extra)
        out += [(harness, folder) for folder in (None, *folders)]
    return out


def _client(harness: str, folder: str | None):
    variable = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}.get(harness)
    env = adapters.clean_env()
    if variable:
        env.pop(variable, None)
        if folder:
            env[variable] = folder
    label = harness + (f" ({folder})" if folder else "")
    return adapters.ADAPTERS[harness].binary(), env, label


def _ours() -> list[str]:
    """Environment the bridge needs when the defaults were changed."""
    out = []
    if os.environ.get("CREWROOM_HOME"):
        out.append(f"CREWROOM_HOME={config.home()}")
    if os.environ.get("CREWROOM_PORT"):
        out.append(f"CREWROOM_PORT={os.environ['CREWROOM_PORT']}")
    return out


def register_argv(harness: str, binary: str) -> tuple[list[str], list[str]]:
    """The client's own commands to add and to remove the bridge."""
    bridge = command("stdio")
    env = _ours()
    if harness == "claude":
        flags = [x for pair in env for x in ("-e", pair)]  # after the name: -e takes several values
        return ([binary, "mcp", "add", "--scope", "user", NAME, *flags, "--", *bridge],
                [binary, "mcp", "remove", "--scope", "user", NAME])
    flags = [x for pair in env for x in ("--env", pair)]
    if harness == "codex":
        return [binary, "mcp", "add", NAME, *flags, "--", *bridge], [binary, "mcp", "remove", NAME]
    return [binary, "mcp", "add", *flags, NAME, *bridge], [binary, "mcp", "remove", NAME]


def register(found, dry: bool = False) -> list[str]:
    problems = []
    for harness, folder in found:
        binary, env, label = _client(harness, folder)
        add, remove = register_argv(harness, binary)
        _say(dry, f"register the bridge with {label}")
        if dry:
            print("  " + " ".join(add))
            continue
        _run(remove, env)  # makes a second install replace the first; fails harmlessly if absent
        done = _run(add, env)
        if done.returncode:
            problems.append(f"{label}: {(done.stderr or done.stdout).strip()[-300:]}")
    return problems


def busy() -> int:
    """How many agents are at work now."""
    file = config.home() / "crewroom.db"
    if not file.exists():
        return 0
    db = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        return db.execute("SELECT count(*) FROM turns WHERE state='running'").fetchone()[0]
    except sqlite3.Error:
        return 0  # nothing that an install could interrupt
    finally:
        db.close()


def install(claude_profiles=(), codex_homes=(), dry: bool = False, now: bool = False) -> int:
    for folder in (*claude_profiles, *codex_homes):
        if not Path(folder).expanduser().is_dir():
            raise InstallError(f"not a folder: {folder}")
    working = 0 if now or dry else busy()
    if working:
        raise InstallError(f"{working} agent(s) at work. A restart would stop them, and one that changes files is not "
                           "started again. Wait until they are done, or use --now.")
    found = targets(claude_profiles, codex_homes)
    install_package(dry)
    load_job(DAEMON, dry)
    for name in config.CHATS:
        if plist_path(chat_job(name)).exists():
            ensure_sdk(name, dry)
            load_job(chat_job(name), dry)  # restart it on the new copy
    problems = register(found, dry)
    if not dry:
        folders = lambda harness: [f for h, f in found if h == harness and f]  # noqa: E731
        saved = _record()
        config.write_private(config.home() / "install.json", json.dumps({
            "claude_profiles": folders("claude") or saved.get("claude_profiles", []),
            "codex_homes": folders("codex") or saved.get("codex_homes", [])}))
        for reason in blocked_projects(wait=10) if plist_path(DAEMON).exists() and _launchctl("version") is not None else ():
            print(f"\n{reason}\n  To let your teams work there: {ALLOW}")
        if sys.platform != "darwin":
            print(f"\nNothing starts the daemon on this system yet: keep `{script()} serve` running, for example as a user service.")
        print(f"\nInstalled. The command is {script()}\nCheck it with: {script()} doctor")
    if not found:
        print("No coding CLI was found (claude, codex, agy). Install one and run this again.")
    for problem in problems:
        print(f"could not register with {problem}", file=sys.stderr)
    return 1 if problems else 0


def uninstall(claude_profiles=(), codex_homes=(), dry: bool = False) -> int:
    for name in config.CHATS:
        unload_job(chat_job(name), dry)
    unload_job(DAEMON, dry)
    for harness, folder in targets(claude_profiles, codex_homes):
        binary, env, label = _client(harness, folder)
        _say(dry, f"remove the bridge from {label}")
        if not dry:
            _run(register_argv(harness, binary)[1], env)
    _say(dry, f"remove {venv()}")
    if not dry:
        shutil.rmtree(venv(), ignore_errors=True)
        (config.home() / "install.json").unlink(missing_ok=True)
    print(f"Rooms, settings and logs are kept in {config.home()}; delete that folder to remove them.")
    return 0


def _chat(name: str):
    return importlib.import_module(f".{name}", __package__)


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


ALLOW = ("click Allow in the prompt that names crewroomd, or switch the folder on for it in System Settings > "
         "Privacy & Security > Files and Folders")


def _signed_in(harness: str, folder: str | None):
    binary, env, label = _client(harness, folder)
    ask, fix = {
        "claude": (["auth", "status"], "run `claude auth login`"),
        "codex": (["login", "status"], "run `codex login`"),
        "antigravity": (["models"], "run `agy login`"),
    }[harness]
    try:
        done = _run([binary, *ask], env, timeout=40)
        good = done.returncode == 0 and '"loggedIn": false' not in done.stdout
    except (OSError, subprocess.SubprocessError):
        good = False
    if folder:
        fix += f" with {'CLAUDE_CONFIG_DIR' if harness == 'claude' else 'CODEX_HOME'}={folder}"
    return good, f"{label} is signed in" if good else f"{label}: sign-in check failed", fix


def _registered(harness: str, folder: str | None):
    binary, env, label = _client(harness, folder)
    ask = ["mcp", "list"] if harness == "antigravity" else ["mcp", "get", NAME]
    try:
        done = _run([binary, *ask], env, timeout=60)
        good = done.returncode == 0 and (harness != "antigravity" or NAME in done.stdout)
    except (OSError, subprocess.SubprocessError):
        good = False
    return (good, f"{label} has the crewroom tools" if good else f"{label} does not have the crewroom tools",
            "run `crewroom install`" + (f" --{'claude-profile' if harness == 'claude' else 'codex-home'} {folder}"
                                        if folder else ""))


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
        if found["ok"]:
            yield True, f"{name} {found['version']} at {found['path']}", ""
        else:
            yield None, f"{name}: {found['reason']}", "install it, or leave this member out of your teams"
    if not any(f["ok"] for f in available.values()):
        yield False, "no coding CLI works", "install Claude Code, Codex or Antigravity"
    if available["codex"]["path"] and not shutil.which("node", path=search_path()):
        yield False, "node was not found, and codex needs it", "install Node.js"
    bad = [v for v in adapters.CERT_VARS if os.environ.get(v)]
    if bad:
        yield (None, f"this shell sets {' and '.join(bad)}, which can stop codex and uv from connecting",
               f"crewroom removes them for its seats; for your own use run `unset {' '.join(bad)}`")
    yield ((True, f"private copy in {venv()}", "") if script().exists()
           else (False, "crewroom is not installed", "run `crewroom install`"))
    state = health()
    yield ((True, f"the daemon answers at {config.url()}", "") if state is not None
           else (False, f"the daemon does not answer at {config.url()}",
                 f"run `crewroom install`, then look in {config.home() / 'logs'}"))
    for reason in blocked_projects() if state is not None else ():
        yield False, reason, ALLOW
    if plist_path(DAEMON).exists():
        done = _launchctl("print", f"gui/{os.getuid()}/{DAEMON}")
        if done is not None:
            yield done.returncode == 0, f"launchd {'runs' if done.returncode == 0 else 'does not know'} {DAEMON}", \
                "run `crewroom install`"
    else:
        yield False, f"{plist_path(DAEMON)} is missing", "run `crewroom install`"
    found = [(h, f) for h, f in targets() if available[h]["ok"]]
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(check, h, f) for h, f in found for check in (_signed_in, _registered)]
        for done in jobs:
            yield done.result()
    for name in config.CHATS:
        yield from _chat_checks(name)


def _chat_checks(name: str):
    title, setup = name.capitalize(), f"`crewroom {name} setup`"
    try:
        status = _chat(name).link_status()
    except (ImportError, OSError, ValueError):
        return
    if not status["configured"]:
        yield None, f"{title} is not set up", f"optional: {setup}"
    elif not status["on"]:
        yield None, f"{title} is off", f"`crewroom {name} on`"
    elif not status["linked"]:
        yield False, f"{title} is on but no person is linked", f"{setup}, then send the code to the bot"
    elif status["running"] and status.get("problem"):
        yield False, f"{title}: {status['problem']}", f"if it stays, look in docs/{name.upper()}.md and run {setup} again"
    else:
        yield status["running"], f"{title} process " + ("is running" if status["running"] else "is not running"), f"`crewroom {name} on`"


def doctor() -> int:
    """ok, note (nothing to do unless you want it) or FIX. Exit code 1 when something needs fixing."""
    failed = 0
    for ok, what, fix in checks():
        mark = "ok  " if ok else "note" if ok is None else "FIX "
        print(f"{mark} {what}" + ("" if ok else f"\n       {fix}"), flush=True)
        failed += ok is False
    return 1 if failed else 0
