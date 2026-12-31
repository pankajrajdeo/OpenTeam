"""The fence around an agent that OpenTeam does not know well enough to trust: the operating system decides what it may write and read.

Such an agent says what it does, and may ask before it does it. Nothing makes it. So it is started inside `sandbox-exec` on macOS and
`bwrap` on Linux, together with all that it starts itself. Where neither is there it does not start at all.

What the fence holds:
  - it writes only into its own folders and a private folder for temporary files, and with `write` also into the working folder;
  - in the working folder never what `guarded` names: hidden files, those that steer agents, and those that other programs run later;
  - in its own folders never the settings that can name a program (SETTINGS): the person's own copy of the agent would run it later;
  - it reads neither the logins of other programs (LOGINS), nor OpenTeam's folder, nor what lies openly in the home folder, such as Desktop,
    Documents and other projects. The working folder and what the turn needs stay open, and so do the programs on the PATH;
  - macOS: it reaches no other program, such as Finder, launchd, a terminal or the keychain, except over the network.
  - macOS: it reaches no server that ran on this computer before the turn, except for OpenTeam's own, those of local models, and those that the
    person named in its variables. Such a server can often do anything: OpenCode's own in the background runs commands, a browser opens pages.
The rest of the network stays open, because the agent needs its model. SECURITY.md says what follows from that."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..engine.approvals import RUNS_LATER, STEERS
from ..system import config

# Folders and files in the home folder that hold a login or the traces of one.
LOGINS = (".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".netrc", ".npmrc", ".yarnrc.yml", ".pypirc", ".git-credentials", ".pgpass", ".my.cnf",
          ".vault-token", ".terraform.d", ".terraformrc", ".cargo/credentials", ".cargo/credentials.toml", ".gem/credentials", ".m2/settings.xml",
          ".gradle/gradle.properties", ".password-store", ".databrickscfg", ".boto", ".s3cfg", ".oci", ".fly", ".railway", ".wrangler", ".huggingface",
          ".cache/huggingface/token", ".kaggle", ".config/gh", ".config/glab-cli", ".config/gcloud", ".config/op", ".config/doctl", ".config/hub",
          ".config/git/credentials", ".config/rclone", ".config/containers", ".config/google-chrome", ".config/chromium", ".config/BraveSoftware",
          ".mozilla", ".thunderbird", ".local/share/keyrings", ".local/share/kwalletd", ".bash_history", ".zsh_history", ".zsh_sessions", ".psql_history",
          ".python_history", ".node_repl_history",
          # coding agents: each reads only its own
          ".claude", ".claude.json", ".codex", ".gemini", ".copilot", ".config/github-copilot", ".cursor", ".config/cursor", ".local/share/opencode",
          ".config/goose", ".local/share/goose", ".pi", ".deepagents", ".qwen", ".kimi", ".kimi-code", ".grok", ".factory", ".cline", ".vibe",
          ".continue", ".aider.conf.yml", ".amp", ".config/amp", ".local/share/amp", ".augment", ".kiro", ".junie",
          "Library/Keychains", "Library/Cookies", "Library/Accounts", "Library/Mail", "Library/Messages", "Library/Safari", "Library/Containers",
          "Library/Group Containers", "Library/HTTPStorages", "Library/WebKit", "Library/Application Support/Google", "Library/Application Support/Chromium",
          "Library/Application Support/BraveSoftware", "Library/Application Support/Microsoft Edge", "Library/Application Support/Arc",
          "Library/Application Support/Firefox", "Library/Application Support/Slack", "Library/Application Support/1Password", "Library/Application Support/Claude",
          "Library/Application Support/Codex", "Library/Application Support/Cursor", "Library/Application Support/Code", "Library/Application Support/gh",
          "Library/Application Support/com.apple.TCC")
# Inside the agent's own folders: what can make the person's copy of it start a program, or do as somebody else says.
SETTINGS = (r"[^/]*settings[^/]*\.(json[c5]?|toml|ya?ml)", r"[^/]*mcp[^/]*\.(json[c5]?|toml|ya?ml)", "hooks?", r"hooks\.[^/]*",
            "plugins?", "extensions?", "commands?", "skills?", "agents", "rules?", "modes?", "prompts?", "[^/]*permissions?[^/]*", "[^/]*polic(y|ies)[^/]*", "trusted[^/]*",
            r"[^/]*config[^/]*\.(json[c5]?|toml|ya?ml)", r"\.env[^/]*", "tools?", "bin", "node_modules", "packages?", "versions?", "downloads?", *sorted(STEERS))
# What a program on macOS must be able to ask for: names, whether a certificate is trusted, the clock and the log. Nothing here starts or steers
# another program. The keychain is not among them, also for an agent that keeps its own login there: it holds those of all others too.
SERVICES = ("com.apple.trustd", "com.apple.trustd.agent", "com.apple.TrustEvaluationAgent", "com.apple.system.opendirectoryd.libinfo", "com.apple.system.opendirectoryd.membership",
            "com.apple.SystemConfiguration.configd", "com.apple.SystemConfiguration.DNSConfiguration", "com.apple.networkd", "com.apple.dnssd.service",
            "com.apple.logd", "com.apple.logd.events", "com.apple.system.logger", "com.apple.diagnosticd", "com.apple.system.notification_center",
            "com.apple.FSEvents", "com.apple.bsd.dirhelper", "com.apple.espd", "com.apple.system.DirectoryService.libinfo_v1")
OPENLY = ("Library", "Applications")        # in the home folder without a dot, and no papers of the person: the settings and files of programs
LOCAL_MODELS = (11434, 1234)       # Ollama and LM Studio
SEATBELT = "/usr/bin/sandbox-exec"
MOST = 200_000          # so many files of a folder are looked through for guarded ones
HOLDERS = 3_000         # so many folders that hold a guarded file are kept in their place


def missing() -> str | None:
    """Why there can be no fence on this computer, in words for the person."""
    if sys.platform == "darwin":
        return None if os.access(SEATBELT, os.X_OK) else "This Mac has no `sandbox-exec`, and OpenTeam starts such an agent only inside it."
    if not shutil.which("bwrap"):
        return "OpenTeam starts such an agent only inside a sandbox. Install bubblewrap (`bwrap`), then try again."
    return None


def around(argv: list[str], *, cwd: str, write: bool, own, temp: str, reads=(), ports=()) -> list[str]:
    """The same command inside the fence. `own` are the agent's folders, `reads` may be read although they lie in a closed place,
    `ports` are the servers on this computer that it may reach."""
    folder = os.path.realpath(cwd)
    if write and Path.home().resolve().is_relative_to(folder):
        raise OSError("An agent of this kind changes files in a project folder only, not in your whole home folder.")
    own = [os.path.realpath(p) for p in own if _harmless(p)]
    closed, open_ = places(folder, temp, *own, *reads)
    make = _seatbelt if sys.platform == "darwin" else _bwrap
    # the working folder is open, but not the logins in it, when it is the home folder
    around_, inside = [c for c in closed if not c.startswith(folder + "/")], [c for c in closed if c.startswith(folder + "/")]
    return make(argv, folder, write, own, os.path.realpath(temp), around_, inside, open_, {*ports, *LOCAL_MODELS})


def places(folder: str, *more: str) -> tuple[list[str], list[str]]:
    """What nobody fenced in may read, and what stays open inside of that: the programs of the PATH, the repository of a separate copy, and `more`."""
    home = Path.home().resolve()
    closed = [str(home / name) for name in LOGINS] + [os.path.realpath(config.home())]
    if not home.is_relative_to(folder):
        closed += [str(home / name) for name in _entries(str(home)) if not name.startswith(".") and name not in OPENLY]
    return closed, [os.path.realpath(p) for p in (*_programs(), *_repository(folder), *more, sys.prefix, sys.base_prefix)]


def _programs() -> list[str]:
    """Where the programs of the PATH lie that are in the home folder, such as miniconda3: with the folder around `bin`, which holds the rest."""
    home, out = Path.home().resolve(), []
    for name in filter(None, os.environ.get("PATH", "").split(os.pathsep)):
        folder = Path(os.path.realpath(name))
        if folder.is_relative_to(home) and folder != home:
            whole = folder.name == "bin" and folder.parent.name not in ("Desktop", "Documents", "Downloads") and _harmless(str(folder.parent))
            out.append(str(folder.parent if whole else folder))
    return out


def _repository(folder: str) -> list[str]:
    """A separate copy of a project (a worktree) has only a file `.git`, which names the place of the real one."""
    try:
        at = re.fullmatch(r"gitdir: (.+)", Path(folder, ".git").read_text().strip())
        common = Path(at[1]).parents[1] if at else None
        return [str(common)] if common and common.name == ".git" and (common / "objects").is_dir() else []
    except (OSError, ValueError, IndexError):
        return []


def _harmless(path: str) -> bool:
    """A folder of the agent's own is never the home folder, one above it, or a place that many programs share."""
    home, full = Path.home().resolve(), Path(os.path.realpath(path))
    shared = {home, *home.parents, *(home / p for p in (".config", ".local", ".local/share", ".local/state", ".local/bin", ".cache", "Library", "Library/Caches",
                                                        "Library/Application Support", ".ssh", ".aws", ".gnupg", ".docker", ".kube", ".npm"))}
    return full not in shared and not Path(os.path.realpath(config.home())).is_relative_to(full)


# ---- macOS ------------------------------------------------------------------------------------------------------

def _text(value: str) -> str:
    if re.search(r"[\x00-\x1f]", value):
        raise OSError(f"a folder has a name that cannot be fenced: {value!r}")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _pattern(value: str) -> str:
    return '#"' + value.replace('"', '\\"') + '"'


def _any_case(name: str) -> str:
    return "".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else re.escape(c) for c in name)


def _inside(folder: str, names) -> str:
    """One of these names, as a file or folder anywhere in `folder`, and all in it."""
    return f"^{re.escape(folder)}/(.*/)?({'|'.join(names)})(/.*)?$"


def _servers(allowed) -> list[str]:
    """Closes the way to each server that runs here now. One that the agent starts itself comes later, and stays open to it."""
    try:
        listed = subprocess.run(["/usr/sbin/netstat", "-an", "-p", "tcp"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise OSError(f"the servers on this computer could not be listed: {error}") from None
    found = {(at.rpartition(".")[0], int(at.rpartition(".")[2])) for at in re.findall(r"^tcp\S*\s+\d+\s+\d+\s+(\S+\.\d+)\s.*LISTEN", listed, re.M)}
    # One that listens everywhere is reached by the other addresses of this computer too, and a rule can name no address but localhost
    rules = {f'(remote ip "{"localhost" if at in ("127.0.0.1", "::1") or port in (80, 443) else "*"}:{port}")' for at, port in found if port not in allowed}
    return [f"(deny network-outbound {' '.join(sorted(rules))})"] if rules else []


def _seatbelt(argv, cwd, write, own, temp, closed, inside, open_, ports) -> list[str]:
    paths = lambda kind, items: " ".join(f"({kind} {_text(i)})" for i in dict.fromkeys(items))
    rules = ["(version 1)", "(deny default)", "(allow process-exec process-fork)", "(allow process-info* signal (target same-sandbox))",
             # sysctl also shows the environment of the person's other programs, and no rule of `sandbox-exec` changes that (tried on macOS 26.6)
             "(allow sysctl-read)", "(allow ipc-posix-sem ipc-posix-shm)", "(allow pseudo-tty)", "(allow system-socket)", "(allow file-ioctl)",
             f"(allow mach-lookup {paths('global-name', SERVICES)})",
             # a socket file is a way to another program: a terminal, Docker, the ssh agent
             "(allow network*)", "(deny network-outbound (remote unix-socket))",
             *_servers(ports),
             f"(allow network-outbound (literal \"/private/var/run/mDNSResponder\") {paths('subpath', [temp])})",
             # reading: all but the logins, then again what this turn needs
             "(allow file-read* file-test-existence file-map-executable)", f"(deny file-read* {paths('subpath', closed)})",
             f"(allow file-read* {paths('subpath', [cwd])})", f"(deny file-read* {paths('subpath', inside)})" if inside else "",
             f"(allow file-read* {paths('subpath', open_)})",
             # the way to them: that these folders are there, not what is in them
             f"(allow file-read-metadata {paths('literal', [str(p) for o in (cwd, *open_) for p in Path(o).parents])})",
             # writing
             '(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/ptmx") (literal "/dev/dtracehelper"))',
             '(allow file-read* file-write* (require-all (regex #"^/dev/ttys[0-9]+") (extension "com.apple.sandbox.pty")))',
             # bash puts a here-document there, whatever TMPDIR says, when it finds that it may write to the folder. The folder alone allows no other file
             r'(allow file-write* (literal "/private/tmp") (regex #"^/private/tmp/sh-thd[-.0-9]*$"))',             f"(allow file-write* {paths('subpath', [temp, *own])})"]
    names = [_any_case(n) if re.fullmatch(r"[\w.-]+", n) else n for n in SETTINGS]
    rules += [f"(deny file-write* (regex {_pattern(_inside(folder, names))}))" for folder in own]
    if write:
        rules += [f"(allow file-write* (subpath {_text(cwd)}))",
                  f"(deny file-write* (regex {_pattern(_inside(cwd, [r'[.][^/]*', *map(_any_case, sorted(STEERS | RUNS_LATER))]))}))"]
        # own folders that lie inside the working folder stay as they were
        rules += [f"(allow file-write* (subpath {_text(p)}))" for p in own if p.startswith(cwd + "/")]
    # None of these can be moved away, changed there and put back. A folder with a guarded file in it is one of them.
    holders = [str(p) for path in (guarded_in(cwd) if write else ()) for p in Path(cwd, path).parents if p != Path(cwd) and p.is_relative_to(cwd)]
    rules.append(f"(deny file-write-unlink {paths('literal', [cwd, temp, *own, *list(dict.fromkeys(holders))[:HOLDERS]])})")
    rules.append('(deny process-exec (literal "/usr/bin/security"))')
    return [SEATBELT, "-p", "\n".join(rules), *argv]


# ---- Linux ------------------------------------------------------------------------------------------------------

def _bwrap(argv, cwd, write, own, temp, closed, inside, open_, ports) -> list[str]:
    """Written from the manual of bubblewrap; see SECURITY.md for what was not tried."""
    out = [shutil.which("bwrap") or "bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", "/tmp", "--tmpfs", "/var/tmp", "--tmpfs", f"/run/user/{os.getuid()}"]
    for socket in ("/run/docker.sock", "/run/containerd/containerd.sock", "/run/podman/podman.sock"):
        out += ["--ro-bind-try", "/dev/null", socket] if os.path.exists(socket) else []
    shut_off = lambda paths: [x for p in paths if os.path.exists(p) for x in (("--tmpfs", p) if os.path.isdir(p) else ("--ro-bind", "/dev/null", p))]
    out += [*shut_off(closed), "--bind" if write else "--ro-bind", cwd, cwd]
    for path in _hidden_in(cwd) if write else ():          # the whole folder, so that nothing new appears in it either, such as a git hook
        out += ["--ro-bind-try", path, path]
    out += shut_off(inside)
    for path in open_:
        out += ["--ro-bind-try", path, path]
    for path in (*own, temp):
        out += ["--bind-try", path, path]
    shut = [os.path.join(folder, name) for folder in own for name in _entries(folder) if re.fullmatch("|".join(SETTINGS), name, re.I)]
    shut += [os.path.join(cwd, path) for path in guarded_in(cwd)] if write else []
    for path in shut:
        out += ["--ro-bind-try", path, path]
    return [*out, "--chdir", cwd, "--", *argv]


def _entries(folder: str) -> list[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


# ---- what appeared nevertheless -----------------------------------------------------------------------------------

def _hidden_in(cwd: str) -> list[str]:
    """The hidden folders of a working folder, such as `.git`, at any depth."""
    found, seen = [], 0
    for at, folders, files in os.walk(cwd):
        found += [os.path.join(at, f) for f in folders if f.startswith(".")]
        folders[:] = [f for f in folders if not f.startswith(".") and f != "node_modules"]
        seen += len(folders) + len(files)
        if seen > MOST:
            break
    return found


def guarded_in(cwd: str) -> dict[str, tuple]:
    """The guarded files of a working folder and how they are. Neither fence can stop a new folder from being made elsewhere and moved in,
    and on Linux nothing stops a new guarded name outside the hidden folders. So a turn that writes compares this before and after."""
    found, seen = {}, 0
    for at, folders, files in os.walk(cwd):
        inside = os.path.relpath(at, cwd)
        if os.path.basename(at) == ".git":            # git changes the rest all the time, and starts nothing from it
            folders[:], files = [f for f in folders if f == "hooks"], [f for f in files if f == "config"]
        folders[:] = [f for f in folders if f != "node_modules"]
        seen += len(folders) + len(files)
        for name in files:
            path = os.path.normpath(os.path.join(inside, name))
            if any(part.startswith(".") for part in path.split(os.sep)) or name.lower() in STEERS | RUNS_LATER:
                try:
                    state = os.lstat(os.path.join(at, name))
                    found[path] = (state.st_ino, state.st_size, state.st_mtime_ns)
                except OSError:
                    pass
        if seen > MOST:
            break
    return found
