"""The way out to GitHub: the person's own `gh` and `git`. Nothing here decides whether something may be sent; see pulls.py.

No token is read, kept or shown. `gh` holds the sign-in, and it hands git what it needs without passing through Crewroom.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from typing import NamedTuple

from ..agents import adapters
from ..system import config
from ..system.redact import redact
from . import folders as projects

# These would send gh to another place, or make it print what it sends.
DROPPED = ("GH_REPO", "GH_HOST", "GH_DEBUG", "DEBUG", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_FORCE_TTY")
HOST = r"[A-Za-z0-9][A-Za-z0-9.\-]*"
NAME = r"[A-Za-z0-9_.][A-Za-z0-9_.\-]*"


class Trouble(Exception):
    """`kind`: missing | signed_out | not_found | offline | refused | failed. `message` is for people."""

    def __init__(self, kind: str, message: str, next: str = ""):
        super().__init__(message)
        self.kind, self.message, self.next = kind, message, next


class Repo(NamedTuple):
    host: str
    owner: str
    name: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def full(self) -> str:
        return f"{self.host}/{self.slug}"


def binary() -> str:
    from ..system.install import search_path
    found = os.environ.get("CREWROOM_GH_BIN") or shutil.which("gh") or shutil.which("gh", path=search_path())
    if not found:
        raise Trouble("missing", "The program `gh`, with which Crewroom reaches GitHub, is not on this computer.",
                      "Install it from cli.github.com, then run `gh auth login` in a terminal.")
    return found


def _env() -> dict:
    env = {k: v for k, v in adapters.clean_env().items() if k not in DROPPED}
    return {**env, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1", "GIT_TERMINAL_PROMPT": "0"}


def run(*args: str, data: str | None = None, timeout: float = 30) -> str:
    """One call of gh. It never runs inside a repository, whose settings could be an agent's."""
    space = config.home()
    space.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        done = subprocess.run([binary(), *args], input=data if data is not None else "", capture_output=True, text=True, errors="replace",
                              timeout=timeout, cwd=space, env=_env())
    except subprocess.TimeoutExpired:
        raise Trouble("offline", "GitHub did not answer in time.", "Try again.") from None
    except OSError as error:
        raise Trouble("missing", f"`gh` could not be started: {error.strerror}.") from None
    if done.returncode:
        raise _trouble(done.returncode, done.stderr)
    return done.stdout


def ask(*args: str, data: str | None = None, timeout: float = 30):
    """The same for a call that answers in JSON."""
    try:
        return json.loads(run(*args, data=data, timeout=timeout) or "null")
    except ValueError:
        raise Trouble("failed", "`gh` gave an answer that Crewroom does not understand.", "Update it with `brew upgrade gh`, then try again.") from None


def _trouble(code: int, said: str) -> Trouble:
    low = said.lower()
    if code == 4 or "gh auth login" in low or "http 401" in low or "bad credentials" in low:
        return Trouble("signed_out", "`gh` is not signed in to GitHub.", "Run `gh auth login` in a terminal on this computer, then try again.")
    if "could not resolve to a" in low or "http 404" in low:
        return Trouble("not_found", "GitHub does not show it to your account, or it does not exist.")
    if any(w in low for w in ("error connecting", "dial tcp", "no such host", "timeout", "timed out", "connection refused", "network is unreachable", "http 502", "http 503")):
        return Trouble("offline", "GitHub cannot be reached.", "Check the connection, then try again.")
    if "rate limit" in low or "http 429" in low:
        return Trouble("refused", "GitHub takes no more requests for now.", "Try again in some minutes.")
    return Trouble("failed", f"GitHub said no: {last_words(said)}")


def last_words(said: str) -> str:
    lines = [line.strip() for line in redact(said).splitlines() if line.strip()]
    return " ".join(lines[-3:])[-300:] or "no reason was given"


def login(host: str) -> str:
    """The name that `gh` is signed in with. Whatever is sent carries it."""
    try:
        name = run("api", "user", "--hostname", host, "--jq", ".login").strip()
    except Trouble as error:
        if error.kind == "signed_out":
            error.message = f"`gh` is not signed in to {host}."
            error.next = f"Run `gh auth login --hostname {host}` in a terminal on this computer, then try again."
        raise
    if not re.fullmatch(r"[\w.\-\[\]]{1,100}", name):
        raise Trouble("failed", "`gh` did not say who is signed in.")
    return name


# ---- addresses ------------------------------------------------------------------------------------------------

def parse(address: str) -> Repo | None:
    """The repository that an address of git means: https and ssh only."""
    for form in (rf"https://(?:[^@/\s]+@)?({HOST})/({NAME})/({NAME})", rf"(?:[\w.\-]+@)({HOST}):/?({NAME})/({NAME})", rf"ssh://(?:[\w.\-]+@)?({HOST})(?::\d+)?/({NAME})/({NAME})"):
        found = re.fullmatch(form, address.rstrip("/"))
        if found:
            host, owner, name = found.groups()
            return Repo("github.com" if host.lower() == "ssh.github.com" else host.lower(), owner, name.removesuffix(".git"))
    return None


LINK = re.compile(rf"https://({HOST})/({NAME})/({NAME})/(pull|issues)/(\d{{1,9}})(?:[/?#]\S*)?")


def link(text: str) -> tuple[Repo, str, int] | None:
    """(repository, "issue" or "pull", number) of the address of an issue or a pull request."""
    found = LINK.fullmatch(text.strip())
    return (Repo(found[1].lower(), found[2], found[3]), "pull" if found[4] == "pull" else "issue", int(found[5])) if found else None


# ---- the settings of a repository -------------------------------------------------------------------------------

LFS = {"clean": "git-lfs clean -- %f", "smudge": "git-lfs smudge -- %f", "process": "git-lfs filter-process"}
HARMLESS_HTTP = ("postbuffer", "version", "lowspeedlimit", "lowspeedtime")


def _diverts(key: str, value: str) -> bool:
    """Could this setting start a program, or lead what is sent or who sends it elsewhere?"""
    parts = key.split(".")
    section, name = parts[0].lower(), parts[-1].lower()
    if section in ("credential", "url"):
        return True
    if section == "core":
        return name in ("sshcommand", "gitproxy", "askpass", "alternaterefscommand")
    if section == "remote":
        return name in ("pushurl", "receivepack", "uploadpack", "proxy", "proxyauthmethod", "vcs") or name == "mirror" and value.lower() not in ("false", "no", "0")
    if section == "http":
        return name not in HARMLESS_HTTP
    if section == "gpg":
        return name in ("program", "defaultkeycommand")
    if section == "filter" and name in LFS:
        return not (parts[1:-1] == ["lfs"] and value.removesuffix(" --skip") == LFS[name])
    return False


def origin(folder: str) -> tuple[Repo, str]:
    """(repository, the address that git will use) of `origin`. Refused when the repository's own settings could divert what is
    sent: they are a file in the reach of an agent. The person's own settings (`git config --global`) count as they are."""
    listed = projects.git(folder, "config", "--list", "--show-scope", "-z")
    if listed.returncode:
        raise projects.refuse("no_git", "The settings of this repository cannot be read, so nothing is sent.")
    fields = listed.stdout.split("\0")
    addresses = []
    for scope, entry in zip(fields[::2], fields[1::2]):
        key, _, value = entry.partition("\n")
        if scope not in ("local", "worktree"):
            continue
        if _diverts(key, value):
            raise projects.refuse("config_diverts", f"The settings of this repository (.git/config) contain `{key}`. That could start a program or lead "
                                  "what is sent to another place, so Crewroom sends nothing.", 409,
                                  next="Look at it with `git config --local --list`. If it is yours, keep it in your own settings with `git config --global`, or send the branch yourself.")
        if key.lower() == "remote.origin.url":
            addresses.append(value)
    if not addresses:
        raise projects.refuse("no_origin", "This repository has no `origin`, so Crewroom does not know where to send the branch.", 409,
                              next="Add one with `git remote add origin ADDRESS`, then try again.")
    repo = parse(addresses[0]) if len(addresses) == 1 else None
    if not repo:
        raise projects.refuse("bad_origin", "The address of `origin` is not one of a repository on GitHub that Crewroom can use.", 409,
                              next="It should look like https://github.com/OWNER/REPO.git or git@github.com:OWNER/REPO.git.")
    if re.match(r"https?://[^/@]*:[^/@]*@", addresses[0]) or redact(addresses[0]) != addresses[0]:
        raise projects.refuse("token_in_origin", "The address of `origin` holds a password or a token.", 409,
                              next="Take it out with `git remote set-url origin https://…`. Then `gh` signs you in.")
    used = projects.git(folder, "remote", "get-url", "--push", "origin").stdout.strip()
    return repo, used


def git(folder: str, repo: Repo, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """A git command that goes to the network. Over https it signs in with `gh`, so that it is the same person as for the rest."""
    sign = f"credential.https://{repo.host}.helper"
    return projects.git(folder, "-c", "credential.helper=", "-c", f"{sign}=", "-c", f"{sign}=!{shlex.quote(binary())} auth git-credential",
                        *args, timeout=timeout, env=_env())


def fetch(folder: str, repo: Repo, ref: str, into: str) -> subprocess.CompletedProcess:
    return git(folder, repo, "fetch", "--quiet", "--no-tags", "--recurse-submodules=no", "--no-write-fetch-head", "origin", f"+{ref}:{into}")
