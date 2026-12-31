"""Installing a program that is missing, from the page on this computer, after the person's yes there.

OpenTeam downloads the maker's own program from an address of the maker's that the adapter names, and puts it in place only when it is what
the maker published: the SHA-256 (Antigravity: SHA-512) from the maker's own list, and on a Mac the maker's code signature. A file that
fails either is deleted and nothing is installed. No script is run, only the program's own setup after the checks. From the request
comes only which of the programs it is, and that is looked up here.
"""
from __future__ import annotations

import errno
import hashlib
import hmac
import logging
import platform
import shutil
import ssl
import subprocess
import tarfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from ..system import config, signing, trust
from ..system.callers import refuse
from ..system.processes import end_group
from ..system.redact import redact
from ..system.routes import route
from . import adapters
from .adapters.releases import Release, Unreadable, Unsupported

log = logging.getLogger("openteam")

SETUP_S = 600
READ_S = 30                      # a download that sends nothing for this long has stalled
BIGGEST = 2_000_000_000
ROOM = 400_000_000               # what must stay free besides the file and what is made of it


class Failed(Exception):
    """why: offline, stalled, download, checksum, signature, disk, unsupported or setup."""

    def __init__(self, why: str, message: str):
        super().__init__(message)
        self.why, self.message = why, message


def _open(url: str):
    """The answer to a request for `url`. Tests put their own here."""
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "OpenTeam"}), timeout=READ_S, context=trust.context())


def _musl() -> bool:
    if any(Path("/lib").glob("libc.musl-*")):
        return True
    try:
        said = subprocess.run(["ldd", "/bin/ls"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return "musl" in said.stdout + said.stderr


def target() -> dict | None:
    """{"os", "arch", "musl"} of this computer, as the makers name them, or None where nothing is built (Windows outside WSL)."""
    system, machine = platform.system(), platform.machine().lower()
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}.get(machine)
    if system not in ("Darwin", "Linux") or not arch:
        return None
    if system == "Darwin" and arch == "x64":      # a program that runs under Rosetta on a Mac with Apple silicon gets the native build
        try:
            said = subprocess.run(["sysctl", "-n", "sysctl.proc_translated"], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            said = ""
        arch = "arm64" if said == "1" else arch
    return {"os": system.lower(), "arch": arch, "musl": system == "Linux" and _musl()}


def words(why: str, adapter, said: str = "") -> str:
    """What the person reads of a failure, with what to do about it."""
    maker, label, host = adapter.maker, adapter.label, adapter.hosts[0]
    return {
        "offline": f"OpenTeam could not reach {host}. Check the internet connection, then try again.",
        "stalled": f"The download from {host} stopped coming. Try again.",
        "download": f"{host} did not hand out the file of {maker}. A company network may block it, or it is not offered in your country.",
        "checksum": f"The file that arrived is not the one {maker} published: it was damaged or changed on the way. It was deleted and nothing was installed. "
                    "Try again. If it happens again, a network on the way may be changing files.",
        "signature": f"The program that arrived is not signed by {maker}. It was deleted and nothing was installed.",
        "disk": f"There is not enough room on this disk for {label}. Free about 1 GB, then try again.",
        "unsupported": f"{maker} has no build of {label} for this computer.",
        "setup": f"{label} was checked but could not be put in place. {said}".strip(),
    }[why]


class Programs:
    def __init__(self, core):
        self.core = core
        self.lock = threading.Lock()
        self.now: dict | None = None        # one at a time: {"state", "harness", "stage", "received", "total", "why", "message"}
        self.proc: subprocess.Popen | None = None

    def missing(self) -> list[dict]:
        """The built-in programs that are not on this computer, with what the page has to say before it installs one."""
        found = self.core.adapters.available()
        return [{"name": a.name, "label": a.label, "maker": a.maker, "plan": a.plan, "host": a.hosts[0], "page": a.installer[2],
                 "checks": "SHA-256 and code signature" if signing.possible() else "SHA-256"}
                for a in adapters.ADAPTERS.built_in.values() if a.installer and a.name in found and not found[a.name].get("path")]

    def install(self, args: dict) -> dict:
        adapter = adapters.ADAPTERS.built_in.get(str(args.get("harness")))
        if not adapter or not adapter.installer:
            raise refuse("invalid", "There is no such program.")
        with self.lock:
            if self.now and self.now["state"] == "working":
                if self.now["harness"] == adapter.name:     # pressed twice, or the page was loaded again
                    return self.progress()
                raise refuse("busy", "Another program is being installed. Wait until it is there.", 409)
            if adapter.binary():
                adapters.available(refresh=True)
                raise refuse("there", f"{adapter.label} is on this computer already.", 409)
            self.now = {"state": "working", "harness": adapter.name, "stage": "looking", "received": 0, "total": None, "why": "", "message": ""}
            threading.Thread(target=self._work, args=(self.now, adapter), name="install", daemon=True).start()
        return self.progress()

    @staticmethod
    def _live(now: dict) -> bool:
        return now["state"] == "working"

    def _work(self, now: dict, adapter) -> None:
        staging = config.home() / "programs" / f".staging-{adapter.name}"
        problem = None
        try:
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True, exist_ok=True, mode=0o700)
            here = target()
            if not here:
                raise Failed("unsupported", words("unsupported", adapter))
            release = self._plan(adapter, here)
            root = self._fetch(now, adapter, release, staging)
            if self._live(now):
                now["stage"] = "checking"
                self._sign(adapter, root / release.program)
                now["stage"] = "installing"
                adapter.put(root, release, lambda argv: self._run(now, argv, staging))
                adapters.available(refresh=True)
                if not adapter.binary():
                    raise Failed("setup", words("setup", adapter))
        except Failed as failure:
            problem = failure
        except OSError as error:
            why = "disk" if error.errno == errno.ENOSPC else "setup"
            problem = Failed(why, words(why, adapter, redact(str(error))[:200] if why == "setup" else ""))
        except Exception as error:      # nothing may end the thread without saying so
            log.warning("%s could not be installed: %s", adapter.name, type(error).__name__)
            problem = Failed("setup", words("setup", adapter))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        adapters.available(refresh=True)
        if not problem and self._live(now):
            self._connect(adapter)
        with self.lock:
            if self._live(now):
                now.update(state="failed" if problem else "done", why=problem.why if problem else "", message=problem.message if problem else "")

    def _plan(self, adapter, here: dict) -> Release:
        try:
            return adapter.release(here, lambda url, limit: self._read(url, limit, adapter))
        except Unsupported:
            raise Failed("unsupported", words("unsupported", adapter)) from None
        except Unreadable:
            raise Failed("download", words("download", adapter)) from None

    def _read(self, url: str, limit: int, adapter) -> bytes:
        with self._get(url, adapter) as reply:
            body = reply.read(limit + 1)
        if len(body) > limit:
            raise Failed("download", words("download", adapter))
        return body

    @staticmethod
    def _get(url: str, adapter):
        """An open answer to `url`, which must be an address of the maker, also after the maker has sent us on."""
        if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in adapter.hosts:
            raise Failed("download", words("download", adapter))
        try:
            reply = _open(url)
        except urllib.error.HTTPError as error:
            raise Failed("download", words("download", adapter)) from error
        except (TimeoutError, ssl.SSLError) as error:
            why = "stalled" if isinstance(error, TimeoutError) else "offline"
            raise Failed(why, words(why, adapter)) from error
        except OSError as error:        # also URLError
            raise Failed("offline", words("offline", adapter)) from error
        if urlsplit(reply.geturl()).hostname not in adapter.hosts:
            reply.close()
            raise Failed("download", words("download", adapter))
        return reply

    def _fetch(self, now: dict, adapter, release: Release, staging: Path) -> Path:
        """The program, downloaded and compared with the maker's checksum, then unpacked. Where its files stand."""
        file = staging / ("download" if release.kind == "tar" else release.program)
        now["stage"] = "downloading"
        with self._get(release.url, adapter) as reply:
            total = int(reply.headers.get("Content-Length") or 0) or release.size
            if total and total > BIGGEST:
                raise Failed("download", words("download", adapter))
            if shutil.disk_usage(staging).free < (total or 400_000_000) * 3 + ROOM:
                raise Failed("disk", words("disk", adapter))
            now["total"], hasher = total, hashlib.new(release.algo)
            try:
                with open(file, "wb") as out:
                    while self._live(now) and (block := reply.read(1 << 20)):
                        hasher.update(block)
                        out.write(block)
                        now["received"] += len(block)
                        if now["received"] > BIGGEST:
                            raise Failed("download", words("download", adapter))
            except TimeoutError as error:
                raise Failed("stalled", words("stalled", adapter)) from error
            except OSError as error:
                why = "disk" if error.errno == errno.ENOSPC else "offline"
                raise Failed(why, words(why, adapter)) from error
        if not self._live(now):
            return staging
        now["stage"] = "checking"
        if not hmac.compare_digest(hasher.hexdigest(), release.digest):
            file.unlink(missing_ok=True)
            raise Failed("checksum", words("checksum", adapter))
        if release.kind == "file":
            file.chmod(0o755)
            return staging
        root = staging / "unpacked"
        try:
            unpack(file, root)
        except OSError as error:
            why = "disk" if error.errno == errno.ENOSPC else "download"
            raise Failed(why, words(why, adapter)) from error
        except (tarfile.TarError, EOFError, ValueError):
            raise Failed("download", words("download", adapter)) from None
        file.unlink(missing_ok=True)
        return root

    @staticmethod
    def _sign(adapter, program: Path) -> None:
        if signing.of(str(program), adapter.team).state not in ("ok", "unchecked"):      # a script has no maker's signature, and is not what was published
            raise Failed("signature", words("signature", adapter))

    def _run(self, now: dict, argv: list[str], folder: Path) -> tuple[int, str]:
        """The exit code and the last line that was said."""
        with self.lock:
            if not self._live(now):
                return 1, ""
            self.proc = proc = subprocess.Popen(argv, env=adapters.clean_env(), cwd=str(folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        try:
            said, _ = proc.communicate(timeout=SETUP_S)
        except subprocess.TimeoutExpired:
            end_group(proc)
            return 1, "It took too long."
        lines = [line.strip() for line in said.splitlines() if line.strip()]
        return proc.returncode, lines[-1][:300] if lines else ""

    @staticmethod
    def _connect(adapter) -> None:
        """What `openteam install` does for the programs it finds. A trial run has no copy of its own, and leaves their settings alone."""
        from ..system import install  # it needs the adapters
        if install.script().exists():
            for problem in install.register([(adapter.name, None)]):
                log.warning("a new program was not told about OpenTeam: %s", problem)

    def progress(self) -> dict:
        return dict(self.now or {"state": "none"})

    def cancel(self) -> dict:
        with self.lock:
            if self.now and self.now["state"] == "working":
                self.now["state"] = "cancelled"
                if self.proc and self.proc.poll() is None:
                    end_group(self.proc)
        return self.progress()


def unpack(archive: Path, into: Path) -> None:
    """A .tar.gz put into `into`. A name or link that leads out of it, and anything but files, folders and links, stops it."""
    into.mkdir(parents=True)
    inside = into.resolve()
    with tarfile.open(archive) as tar:
        for member in tar:
            there = (inside / member.name).resolve()
            if not there.is_relative_to(inside) or not (member.isfile() or member.isdir() or member.issym()):
                raise ValueError(member.name)
            if member.issym() and not (there.parent / member.linkname).resolve().is_relative_to(inside):
                raise ValueError(member.name)
        tar.extractall(into, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


@route("GET", "/api/programs/flow", "web", here=True)
def _flow(call):
    return call.core.programs.progress()


@route("POST", "/api/programs/install", "web", here=True)
def _install(call):
    return call.core.programs.install(call.args)


@route("POST", "/api/programs/cancel", "web", here=True)
def _cancel(call):
    return call.core.programs.cancel()
