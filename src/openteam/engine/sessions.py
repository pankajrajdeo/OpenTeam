"""Who is calling: the tokens of the doors and of the page."""
from __future__ import annotations

import hashlib
import secrets
import time

from ..system import config
from ..system.callers import Principal, Refused
from ..system.config import CHATS

WEB_SESSION_S = 30 * 86400


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Sessions:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def ensure_token_files(self) -> None:
        for scope, name in (("owner", "token"), *((door, f"{door}-token") for door in CHATS)):
            file = config.home() / name
            try:
                token = file.read_text().strip()
            except FileNotFoundError:
                token = ""
            if not token:
                token = "crw_" + secrets.token_urlsafe(32)
                config.write_private(file, token + "\n")
            with self.db.tx():
                self.db.run("DELETE FROM tokens WHERE scope=?", scope)
                self.db.insert("tokens", hash=_hash(token), scope=scope)

    def renew(self, token: str) -> bool:
        """A sign-in of the page counts its 30 days from the last use. Written at most once a day."""
        later = time.time() + WEB_SESSION_S
        return bool(self.db.run("UPDATE tokens SET expires=? WHERE hash=? AND scope='web' AND expires BETWEEN ? AND ?",
                                later, _hash(token), time.time(), later - 86400).rowcount)

    def principal(self, token: str, via: str = "api") -> Principal | None:
        row = self.db.one("SELECT * FROM tokens WHERE hash=? AND scope!='login'", _hash(token)) if token else None
        if not row or (row["expires"] and row["expires"] < time.time()):
            return None
        return Principal(row["scope"], row["room"], row["seat"], row["turn"], via)

    def login_code(self) -> str:
        code = secrets.token_urlsafe(24)
        self.db.insert("tokens", hash=_hash(code), scope="login", expires=time.time() + 600)
        return code

    def session(self, code) -> str:
        """Exchange the one-time code for a web token."""
        with self.db.tx():
            self.db.run("DELETE FROM tokens WHERE expires<?", time.time())
            if not self.db.run("DELETE FROM tokens WHERE hash=? AND scope='login'", _hash(str(code))).rowcount:
                raise Refused("bad_code", "This sign-in link was used already or has expired.", 401,
                              next="Run `openteam open` for a new one.")
            token = "crw_" + secrets.token_urlsafe(32)
            self.db.insert("tokens", hash=_hash(token), scope="web", expires=time.time() + WEB_SESSION_S)
        return token
