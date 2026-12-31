"""Where each maker publishes the program for this computer, how to read what it published, and how the checked file is put in place.

Nothing is fetched here: `get(url)` is given and returns the bytes of a small page. `agents/programs.py` downloads the program itself,
checks it against what these functions return, and only then calls `put`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from ...system import config

VERSION = re.compile(r"\d+\.\d+\.\d+(-[0-9A-Za-z.]{1,30})?")
HEX = {"sha256": re.compile(r"[0-9a-f]{64}"), "sha512": re.compile(r"[0-9a-f]{128}")}


class Unreadable(Exception):
    """What the maker published could not be understood: not a page of the maker, or one in another shape than expected."""


class Unsupported(Exception):
    """The maker has no build for this computer."""


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    algo: str                 # "sha256" or "sha512"
    digest: str               # in hex, as the maker published it
    kind: str = "file"        # "file": the program itself. "tar": a .tar.gz that holds it
    program: str = ""         # where the program stands in the archive; for a plain file its name
    size: int | None = None


def _json(get, url: str, limit: int = 4_000_000) -> dict:
    try:
        found = json.loads(get(url, limit))
    except ValueError:
        raise Unreadable(url) from None
    if not isinstance(found, dict):
        raise Unreadable(url)
    return found


def _release(version, url, algo, digest, hosts, **more) -> Release:
    digest = str(digest).lower().removeprefix(f"{algo}:")
    if not (isinstance(version, str) and VERSION.fullmatch(version) and HEX[algo].fullmatch(digest)):
        raise Unreadable("the version or the checksum has an unexpected shape")
    if not (isinstance(url, str) and re.fullmatch(r"https://([a-z0-9.-]+)/[\w./%~+-]+", url) and url.split("/")[2] in hosts):
        raise Unreadable("the address of the file is not one of the maker's")
    return Release(version, url, algo, digest, **more)


# ---- Claude Code: a manifest with the SHA-256 of one file per platform; the program installs itself -------------------------------

CLAUDE = "https://downloads.claude.ai/claude-code-releases"


def claude(target: dict, get) -> Release:
    platform = f"{target['os']}-{target['arch']}{'-musl' if target['musl'] else ''}"
    version = get(f"{CLAUDE}/latest", 200).decode("ascii", "replace").strip()
    if not VERSION.fullmatch(version):
        raise Unreadable("not a version")
    found = (_json(get, f"{CLAUDE}/{version}/manifest.json").get("platforms") or {}).get(platform)
    if not isinstance(found, dict):
        raise Unsupported(platform)
    return _release(version, f"{CLAUDE}/{version}/{platform}/claude", "sha256", found.get("checksum"), ("downloads.claude.ai",),
                    program="claude", size=found.get("size") if isinstance(found.get("size"), int) else None)


def put_claude(root: Path, release: Release, run) -> None:
    """The program's own `install` copies it to ~/.local/bin and sets up the shell, as the maker's script does after its download."""
    code, said = run([str(root / release.program), "install", release.version])
    if code:
        raise OSError(said or "its own setup did not finish")


# ---- Codex: a release list with the SHA-256 of each file; a folder that holds the program and what it needs ------------------------

CODEX = "https://releases.openai.com/codex"
TRIPLES = {("darwin", "arm64"): "aarch64-apple-darwin", ("darwin", "x64"): "x86_64-apple-darwin",
           ("linux", "arm64"): "aarch64-unknown-linux-musl", ("linux", "x64"): "x86_64-unknown-linux-musl"}


def codex(target: dict, get) -> Release:
    triple = TRIPLES.get((target["os"], target["arch"]))
    if not triple:
        raise Unsupported(target["arch"])
    listed = _json(get, f"{CODEX}/channels/latest")
    version = str(listed.get("tag_name") or "").removeprefix("rust-v")
    asset = next((a for a in listed.get("assets") or [] if isinstance(a, dict) and a.get("name") == f"codex-package-{triple}.tar.gz"), None)
    if not asset:
        raise Unreadable("the list holds no package for this computer")
    return _release(version, asset.get("browser_download_url"), "sha256", asset.get("digest"), ("releases.openai.com",), kind="tar", program="bin/codex")


def codex_folder(version: str) -> Path:
    return config.home() / "programs" / "codex" / version


def put_codex(root: Path, release: Release, run) -> None:
    """A folder of OpenTeam's own, with a link in programs/bin, where `binary()` also looks. The maker's updater has no part in it."""
    there, bin_ = codex_folder(release.version), config.home() / "programs" / "bin"
    there.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.rmtree(there, ignore_errors=True)
    os.replace(root, there)
    bin_.mkdir(parents=True, exist_ok=True, mode=0o700)
    link = bin_ / ".codex.new"
    link.unlink(missing_ok=True)
    link.symlink_to(there / release.program)
    os.replace(link, bin_ / "codex")
    for other in there.parent.iterdir():
        if other != there:
            shutil.rmtree(other, ignore_errors=True)


# ---- Antigravity: a small page per platform with the SHA-512 of one archive that holds the program ------------------------------

AGY = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests"


def antigravity(target: dict, get) -> Release:
    if target["musl"]:
        raise Unsupported("musl")
    platform = f"{target['os']}_{'arm64' if target['arch'] == 'arm64' else 'amd64'}"
    found = _json(get, f"{AGY}/{platform}.json", 100_000)
    url = found.get("url")
    return _release(found.get("version"), url, "sha512", found.get("sha512"), ("storage.googleapis.com",),
                    kind="tar" if isinstance(url, str) and ".tar.gz" in url else "file", program="antigravity")


def put_antigravity(root: Path, release: Release, run) -> None:
    bin_ = Path.home() / ".local" / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    there, new = bin_ / "agy", bin_ / ".agy.new"
    shutil.copyfile(root / release.program, new)
    new.chmod(0o755)
    os.replace(new, there)
    run([str(there), "install"])        # its own setup of the shell; the maker's script too goes on when this says no
