"""A chat app's saved state: tokens, link, what was already handled, and the code that links a person."""
import contextlib
import hashlib
import hmac
import json
import re
import secrets
import time

from ..system import config, keys

CODE_TTL = 600        # seconds a link code is valid
CODE_TRIES = 5
SECRETS = {"slack": ("bot_token", "app_token"), "teams": ("client_secret",), "telegram": ("token",)}      # kept in the keychain where there is one


class Store:
    """NAME.json in the OpenTeam folder (mode 0600). Where the computer has a keychain, a token stands there as a pointer to it (system/keys.py)."""

    def __init__(self, name):
        self.name = name

    def path(self, end):
        return config.home() / f"{self.name}{end}"

    def _raw(self):
        try:
            return json.loads(self.path(".json").read_text())
        except FileNotFoundError:
            return {}

    def load(self):
        state = self._raw()
        return {**state, **{key: keys.live(state[key]) for key in SECRETS.get(self.name, ()) if state.get(key)}}

    def save(self, **changes):
        """Merge. The lock keeps `setup`, `on` and `off` from racing with `run`."""
        config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
        import fcntl  # Unix only

        with open(self.path(".json.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            was = self._raw()
            for key in SECRETS.get(self.name, ()):
                if key in changes:
                    changes[key] = keys.protect(f"{self.name}.{key}", changes[key])
                    if was.get(key) != changes[key]:
                        keys.drop_in(was.get(key))
            state = {**was, **changes}
            config.write_private(self.path(".json"), json.dumps(state))
        return {**state, **{key: keys.live(state[key]) for key in SECRETS.get(self.name, ()) if state.get(key)}}

    @contextlib.contextmanager
    def only_one(self):
        """Yields True for the one process of this door, False if another holds the place."""
        config.home().mkdir(mode=0o700, parents=True, exist_ok=True)
        import fcntl  # Unix only

        with open(self.path(".run.lock"), "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True

    def protect(self):
        """Tokens that an earlier version left in the file go to the keychain, if there is one."""
        found = self._raw()
        loose = {key: found[key] for key in SECRETS.get(self.name, ()) if found.get(key) and not keys.is_pointer(found[key])}
        if loose and keys.how() != "file":
            self.save(**loose)

    def off(self):
        self.save(on=False)

    def note(self, problem, log=None):
        """What stands in the way, for `status`, `doctor` and the settings page."""
        if self.load().get("problem") != problem:
            self.save(problem=problem)
            if log and problem:
                log.warning("%s", problem)

    def status(self, configured):
        """`configured` names the value that only `setup` saves."""
        s = self._raw()      # whether a token is there; its value is not needed
        with self.only_one() as free:
            running = not free
        code = s.get("code") or {}
        return {"configured": bool(s.get(configured)), "on": bool(s.get("on")), "linked": bool(s.get("link")),
                "running": running, "code_waiting": bool(code) and time.time() < code["until"]}

    def try_code(self, code):
        """True for the waiting code, False for a wrong one, None when no code is waiting."""
        waiting = self.load().get("code") or {}
        if not waiting or time.time() >= waiting["until"] or waiting["tries"] >= CODE_TRIES:
            return None
        if hmac.compare_digest(waiting["hash"], hashlib.sha256(code.encode()).hexdigest()):
            return True
        self.save(code={**waiting, "tries": waiting["tries"] + 1})
        return False


def new_code():
    """(the code to show, what to save)"""
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(2))
    return code, {"hash": hashlib.sha256(code.encode()).hexdigest(), "until": time.time() + CODE_TTL, "tries": 0}


def link_code(text):
    found = re.fullmatch(r"link\s+(\w{4}-\w{4})", text, re.I)
    return found and found[1].upper()
