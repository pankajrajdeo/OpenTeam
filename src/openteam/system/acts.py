"""Puts what a CLI reports about its tools into the few kinds of steps that people see, and judges commands and changes of files. Used by the adapters."""
from __future__ import annotations

import difflib
import json
import re
import shlex
import subprocess
from pathlib import Path

DIFF_FILE = 400_000      # a larger file is not compared, only its new text is shown

# The first pattern that fits the name of a tool decides.
NAMES = (("plan", r"todo|plan|^task_?(create|update|list)$"), ("agent", r"^(task|agent)$|sub_?agent"),
         ("web", r"web|url|browser"), ("search", r"grep|glob|search|find|^rg$|list_?dir|^ls$"),
         ("command", r"bash|shell|command|terminal|^exec$"), ("edit", r"edit|write|patch|create|replace|delete|notebook"),
         ("image", r"image|screenshot"), ("read", r"read|view|open|^cat$"))


def kind_of(name: str) -> str:
    return next((kind for kind, pattern in NAMES if re.search(pattern, name, re.I)), "tool")


def short(cwd: str, path) -> str:
    """A path as people read it: inside the folder without the folder, in the home folder with ~."""
    path = str(path or "")
    for folder in (Path(cwd), Path(cwd).resolve()):
        if path.startswith(f"{folder}/"):
            return path[len(str(folder)) + 1:]
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def unwrap(command: str) -> str:
    """The command itself, without the shell that a CLI puts around it."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    return parts[2] if len(parts) == 3 and re.fullmatch(r"(/\w+)*/?(ba|z|da)?sh", parts[0]) and re.fullmatch(r"-l?c", parts[1]) else command


def compare(before: str, after: str) -> str:
    lines = difflib.unified_diff(before.splitlines(), after.splitlines(), "before", "after", n=3, lineterm="")
    return "\n".join(list(lines)[2:])


def counts(diff: str) -> dict:
    rows = diff.splitlines()
    return {"added": sum(r.startswith("+") and not r.startswith("+++") for r in rows),
            "removed": sum(r.startswith("-") and not r.startswith("---") for r in rows)}


def as_new(text: str) -> str:
    return "\n".join("+" + line for line in text.splitlines())


def edited(cwd: str, given: dict) -> str:
    """The change that an edit tool is about to make, compared with the file as it is now."""
    path = Path(cwd) / str(given.get("file_path") or given.get("notebook_path") or given.get("path") or "")
    new = given.get("content", given.get("new_source"))
    try:
        now = path.read_text(errors="replace") if path.stat().st_size <= DIFF_FILE else None
    except (OSError, ValueError):
        now = "" if new is not None else None
    if new is not None:
        return as_new(new) if not now or "new_source" in given or len(new) > DIFF_FILE else compare(now, new)
    then, now_text = str(given.get("old_string") or ""), now
    if now_text is not None and then and then in now_text:
        times = -1 if given.get("replace_all") else 1
        return compare(now_text, now_text.replace(then, str(given.get("new_string") or ""), times))
    return compare(then, str(given.get("new_string") or ""))


def patched(result) -> str:
    """The change that was made, as Claude Code reports it."""
    hunks = result.get("structuredPatch") if isinstance(result, dict) else None
    return "\n".join(f"@@ -{h.get('oldStart')},{h.get('oldLines')} +{h.get('newStart')},{h.get('newLines')} @@\n" + "\n".join(h.get("lines") or [])
                     for h in hunks or [] if isinstance(h, dict))


def describe(cwd: str, name: str, given: dict) -> tuple[str, str, dict]:
    """(kind, title, details) of a call to a tool with an ordinary name."""
    server = re.match(r"mcp__(.+?)__(.+)", name)
    kind = "tool" if server else kind_of(name)   # find_issue of a tool server does not search files
    path = given.get("file_path") or given.get("notebook_path") or given.get("path") or given.get("Path") or given.get("filePath")
    if kind == "command" and given.get("command"):
        command = str(given["command"])
        return kind, str(given.get("description") or command), {"command": command}
    if kind == "edit" and path:
        diff = edited(cwd, given) if {"old_string", "content", "new_source"} & set(given) else ""
        return kind, short(cwd, path), {"path": short(cwd, path), **({"diff": diff, **counts(diff)} if diff else {})}
    if kind in ("read", "image") and path:
        lines = given.get("offset") and f" from line {given['offset']}"
        return "image" if re.search(r"\.(png|jpe?g|gif|webp|bmp|heic|tiff?)$", str(path), re.I) else "read", short(cwd, path) + (lines or ""), {"path": short(cwd, path)}
    if kind == "search":
        what = str(given.get("pattern") or given.get("query") or given.get("Query") or path or name)
        inside = f" in {short(cwd, path)}" if path and what != path else ""
        return kind, what + inside, {"query": what, **({"path": short(cwd, path)} if path else {})}
    if kind == "web":
        what = str(given.get("url") or given.get("Url") or given.get("query") or name)
        return kind, what, {"url": what} if re.match(r"https?:", what) else {"query": what}
    if kind == "plan":
        items = [{"text": str(t.get("content") or t.get("text") or t.get("subject")), "state": state(t.get("status"))}
                 for t in given.get("todos") or given.get("items") or [] if isinstance(t, dict)]
        return kind, "Plan", {"items": items}
    if kind == "agent":
        return kind, str(given.get("description") or name), {"task": str(given.get("prompt") or "")}
    title = f"{server[1]}: {server[2]}" if server else name
    return "tool", title.replace("_", " "), {"input": json.dumps(given, ensure_ascii=False, indent=1)} if given else {}


def state(word) -> str:
    """The state of one line of a plan."""
    word = str(word or "").lower()
    return "done" if word in ("completed", "done") else "running" if word in ("in_progress", "inprogress", "active") else "open"


def so_far(text: str, key: str) -> str:
    """The value of a text field in JSON that is still being written."""
    found = re.search(rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)*)', text, re.S)
    for cut in range(7) if found else ():
        try:
            return json.loads(f'"{found[1][:len(found[1]) - cut]}"', strict=False)
        except ValueError:  # it ends inside an escape such as \u00e
            pass
    return ""


# ---- commands that send something out ----------------------------------------------------------------------------

PREFIXES = {"sudo", "env", "command", "exec", "nohup", "time", "xargs", "then", "do", "else", "if", "while", "until", "!", "{"}
LOOKS = {"list", "view", "status", "diff", "checks", "checkout", "download", "verify", "verify-asset"}
UPLOADS = {("npm", "publish"), ("pnpm", "publish"), ("yarn", "publish"), ("bun", "publish"), ("cargo", "publish"), ("uv", "publish"), ("twine", "upload"), ("docker", "push")}
ELSEWHERE = re.compile(r"(?:rsync|sftp|scp)://|[^/\s:]+:(?!//)")
DATA = re.compile(r"-[a-zA-Z]*[dFT]\S*|--(?:data|form|json|upload-file|url-query)\S*")
AT_HOME = re.compile(r"(?:https?://)?(?:localhost|127\.0\.0\.1|\[::1\])(?:[:/]|$)", re.I)


def sends_out(command: str, depth: int = 0) -> bool:
    """Does a command send something out of this computer? A hint for the person who decides: a script can hide it, so no hint
    does not mean that nothing leaves."""
    try:
        words = shlex.shlex(re.sub(r"\\\n", " ", command).replace("`", " ; ").replace("$(", " ; ").replace("\n", " ; "), posix=True, punctuation_chars=";|&()")
        words.whitespace_split, words.commenters = True, ""
        words = list(words)
    except ValueError:                    # a quote that does not close
        words = re.sub(r"([;|&()`\n]+)", r" ; ", command).split()
    parts: list[list[str]] = [[]]
    for word in words:
        if set(word) <= set(";|&()"):
            parts.append([])
        else:
            parts[-1].append(word.strip('"'))
    return any(_sends(part, depth) for part in parts if part)


SECRETS = re.compile(r"""(?<![\w.-])(?:\.env(?:\.(?!example\b|sample\b|template\b)[\w-]+)*(?![\w.-])|\.(?:netrc|npmrc|pypirc|pgpass)\b|\.(?:ssh|aws|gnupg)(?=/|\s|["']|$)
    |id_(?:rsa|dsa|ecdsa|ed25519)\b(?!\.pub)|credentials(?:\.json)?(?![\w.-]))|\.(?:pem|p12|pfx|key|keystore)(?![\w.-])""", re.X | re.I)


def names_secret(command: str) -> bool:
    """Does a command name a file that by its name holds keys or passwords? A hint too: a folder can hold such a file unnamed."""
    return bool(SECRETS.search(command))


def _sends(words: list[str], depth: int) -> bool:
    while words and (words[0] in PREFIXES or re.match(r"\w+=", words[0]) or words[0].startswith("-")):
        words = words[1:]
    if not words:
        return False
    name, rest = words[0].rpartition("/")[2], words[1:]
    if name in ("sh", "bash", "zsh", "eval"):
        inner = next((rest[i + 1] for i, w in enumerate(rest[:-1]) if re.fullmatch(r"-\w*c", w)), " ".join(rest) if name == "eval" else "")
        return bool(inner) and depth < 3 and sends_out(inner, depth + 1)
    if name == "git":
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1:]
        return bool(rest) and rest[0] in ("push", "send-email")
    plain = [w for i, w in enumerate(rest) if not w.startswith("-") and rest[i - 1:i] not in (["-R"], ["--repo"])]
    if name == "gh":
        return bool(plain) and (plain[0] == "api" or plain[0] in ("pr", "issue", "release") and not set(plain[1:2]) & LOOKS and len(plain) > 1)
    if name == "curl":
        method = re.search(r"(?:^| )(?:-X ?|--request[ =])(POST|PUT|PATCH|DELETE)\b", " ".join(rest))
        return bool(method or any(DATA.fullmatch(w) for w in rest)) and not any(AT_HOME.match(w) for w in rest)
    if name in ("scp", "rsync", "sftp"):
        return any(ELSEWHERE.match(w) for w in plain)
    return bool(plain) and (name, plain[0]) in UPLOADS


# ---- commands that only look into the folder ---------------------------------------------------------------------

# What each may be given; everything else that begins with "-" is unknown, so the person is asked.
LOOKING = {"ls": r"-[aAlhrtRS1dFp]+", "pwd": r"-[LP]", "cat": r"-[nbsvet]+", "head": r"-[nc]?\d+|-[ncq]", "tail": r"-[nc]?\d+|-[ncq]", "wc": r"-[clmw]+"}
GIT_COMMON = r"--|-\d+|-n\d*|-p|--patch|--stat|--numstat|--shortstat|--summary|--name-only|--name-status|--no-color|--oneline|-w|-b"
GIT_LOOKING = {"status": r"--|-[sb]+|--short|--branch|--porcelain|--long", "diff": GIT_COMMON + r"|--cached|--staged|-U\d+",
               "log": GIT_COMMON + r"|--graph|--all|--decorate|--reverse|--merges|--no-merges|--follow", "show": GIT_COMMON}
# The settings of a repository that start no program and lead nowhere else.
HARMLESS = re.compile(r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks)|user\.(name|email)"
                      r"|remote\..+\.(url|fetch|pushurl)|branch\..+\.(remote|merge|rebase)|init\.defaultbranch", re.I)


def only_looks(cwd: str, command: str) -> bool:
    """Does this command do nothing but show what is in the folder? Only then it needs no yes. When in doubt: no."""
    folder = Path(cwd).resolve()
    if not re.fullmatch(r"[\w./@:+,= -]+", command) or re.search(r"(^| )=", command):    # no sign that means something to a shell
        return False
    name, *rest = command.split() or [""]
    options = LOOKING.get(name)
    if name == "git" and rest:
        options, rest = GIT_LOOKING.get(rest[0]), rest[1:]
    if not options:
        return False

    def fits(word):
        if word.startswith("-"):
            return re.fullmatch(options, word)
        return all((folder / path).resolve().is_relative_to(folder) for path in (word, word.rpartition(":")[2]))    # also HEAD:path
    try:
        return all(map(fits, rest)) and (name != "git" or _starts_nothing(folder))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False


def _starts_nothing(folder: Path) -> bool:
    """While git only looks, it can still start programs that the repository names. And in a folder inside a repository it shows the rest too."""
    def git(*args):
        return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL).stdout
    top, _, hook = git("rev-parse", "--show-toplevel", "--git-path", "hooks/post-index-change").strip().partition("\n")
    if not hook or Path(top).resolve() != folder or (folder / hook).exists():
        return False
    if "160000 " in {entry[:7] for entry in git("ls-files", "--stage", "-z").split("\0")}:      # a repository inside this one has settings of its own
        return False
    fields = git("config", "--list", "--show-scope", "-z").split("\0")
    return "local" in fields and all(scope not in ("local", "worktree") or HARMLESS.fullmatch(entry.partition("\n")[0]) for scope, entry in zip(fields[::2], fields[1::2]))


# ---- what a waiting action touches ---------------------------------------------------------------------------------

# The only commands whose text may wait behind a fold: everyday ones that test, build or save, as one plain command.
# Every other command is shown at once, so nobody allows unseen what deletes, leaves the computer or runs as administrator.
EVERYDAY = re.compile(r"""(?:(?:python3?\ -m\ )?(?:pytest|unittest|mypy|ruff)|tsc|eslint|make\ (?:test|check|lint|build)
    |(?:npm|pnpm|yarn|bun)(?:\ run)?\ (?:test|lint|build)|cargo\ (?:test|build|check|clippy|fmt)|go\ (?:test|build|vet|fmt)
    |git\ (?:add|commit|status|diff|log|show))(?:\ (?:[\w./:@=,+-]+|"[\w ./:,-]*"))*""", re.X)
SHORT = 80
CANNOT_TELL = "OpenTeam cannot tell what this changes"
OUT = "can send something out of this computer"
ADMIN = {"sudo", "doas", "su", "pkexec"}
DELETES = {"rm", "rmdir", "unlink", "shred", "srm", "trash", "-delete"}
NETWORK = {"curl", "wget", "ssh", "scp", "sftp", "ftp", "rsync", "nc", "telnet", "gh", "npx"}
INSTALLERS = {"npm", "pnpm", "yarn", "bun", "pip", "pip3", "uv", "brew", "apt", "apt-get", "cargo", "gem"}


def _facts(command: str) -> list[str]:
    """What the words of a command show that it does. A hint: a script can hide all of it, so an empty list says nothing."""
    words = {w.rpartition("/")[2] for w in re.findall(r"""[^\s;|&()`'"$<>]+""", command)}
    facts = ["runs as the administrator of this computer"] if words & ADMIN else []
    if words & DELETES or "git" in words and words & {"clean", "--hard"}:
        facts.append("can delete files")
    if sends_out(command):
        facts.append(OUT)
    elif words & NETWORK or words & INSTALLERS and words & {"install", "add", "update", "upgrade"} or "git" in words and words & {"clone", "pull", "fetch"}:
        facts.append("uses the network")
    return facts


def touches(kind: str, detail: dict, hidden: bool = False) -> dict:
    """What the person is told about a waiting action, from the kind of request and the command itself, never from what the
    agent says about it: {"touches": one sentence, "alarm": it warns, "fold": the command may wait behind a fold}."""
    command, facts = str(detail.get("command") or ""), []
    if kind == "command":
        facts = _facts(command)
        if detail.get("host") and OUT not in facts:
            facts.append(OUT)
        said = "This " + " and ".join(filter(None, [", ".join(facts[:-1]), facts[-1]])) if facts else CANNOT_TELL
    elif kind == "read":
        said = "This only reads a file" if detail.get("outside") else "This only reads your files"
    elif kind == "edit":
        does = {"delete": "deletes", "move": "moves"}.get(detail.get("does"), "changes")
        facts = ["deletes"] if does == "deletes" else []
        said = f"This {does} {'a file' if detail.get('outside') else 'files'}"
    elif kind == "web":
        facts, said = [OUT], f"This {OUT}"
    else:
        said = CANNOT_TELL
    fold = (kind == "command" and not facts and not hidden and not any(detail.get(k) for k in ("outside", "secret", "host", "typed", "sends"))
            and len(command) <= SHORT and bool(EVERYDAY.fullmatch(command)))
    return {"touches": said, **({"alarm": True} if facts else {}), **({"fold": True} if fold else {})}


STEERS = {"agents.md", "claude.md", "gemini.md"}
RUNS_LATER = {"conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py", "pytest.ini", "tox.ini", "noxfile.py", "mise.toml", "jenkinsfile",
              "azure-pipelines.yml", "bitbucket-pipelines.yml"}


def guarded(cwd: str, path: str) -> bool:
    """A file whose change always needs its own yes: outside the folder, hidden, one that tells agents what to do, or one
    that other programs run by themselves later."""
    folder = Path(cwd).resolve()
    full = (Path(path) if Path(path).is_absolute() else folder / path).resolve()
    if not full.is_relative_to(folder):
        return True
    return any(part.startswith(".") for part in full.relative_to(folder).parts) or full.name.lower() in STEERS | RUNS_LATER
