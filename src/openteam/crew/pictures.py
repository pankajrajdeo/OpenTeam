"""Profile pictures: of each member, the Team lead ("lead") and the person ("human").

One is chosen from ours in web/assets/faces, or given by the person; those are kept in ~/.openteam/pictures under the hash of what
is in them. Who has none is shown with a letter. A new member gets the first of ours that nobody has."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from pathlib import Path

from ..projects.files import PICTURES, dimensions, picture
from ..system import config
from ..system.callers import Principal, Refused
from ..system.routes import Download, route

OURS = sorted((f.stem for f in (Path(__file__).parents[1] / "web" / "assets" / "faces").glob("*.webp")),
              key=lambda n: (not n.startswith("person-"), len(n), n))
KINDS = ("image/png", "image/jpeg", "image/webp")
MOST, EDGE = 400_000, 1024                         # bytes and pixels; the page sends 256 x 256


class Pictures:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def all(self) -> dict[str, str]:
        return self.core._setting("pictures") or {}

    def begin(self) -> None:
        """The members of an installation that had no pictures yet get one too, once."""
        with self.db.tx():
            if self.core._setting("pictures") is None:
                self.core._set("pictures", {})
                for member in self.core.members():
                    self.suggest(member["name"])

    def suggest(self, name: str) -> None:
        taken = self.all()
        free = next((n for n in OURS if n not in taken.values()), None)
        if free:
            self.core._set("pictures", {**taken, name: free})

    def moved(self, old: str, new: str | None) -> None:
        """A member has a new name, or is gone."""
        rest = self.all()
        had = rest.pop(old, None)
        if had:
            self.core._set("pictures", {**rest, new: had} if new else rest)

    def set(self, p: Principal, who, chosen) -> dict:
        self.core._allow(p, "web")
        with self.db.tx():
            name = who if who in ("lead", "human") else (self.core._member(who) or {}).get("name")
            if not name:
                raise Refused("not_found", f"There is no member {who!r}.", 404)
            if chosen is not None and chosen not in OURS and not self.file(chosen):
                raise Refused("invalid", "There is no such picture.", field="picture")
            now = {k: v for k, v in self.all().items() if k != name}
            self.core._set("pictures", {**now, name: chosen} if chosen else now)
        return {"pictures": self.all()}

    # ---- those that the person gave --------------------------------------------------------------------------

    @staticmethod
    def file(ident) -> Path | None:
        path = config.home() / "pictures" / str(ident)
        return path if re.fullmatch(r"[0-9a-f]{32}", str(ident)) and path.is_file() else None

    def keep(self, p: Principal, data) -> dict:
        self.core._allow(p, "web")
        try:
            raw = base64.b64decode(str(data), validate=True)
        except binascii.Error:
            raw = b""
        kind = picture(raw[:65536])
        width, height = dimensions(kind, raw) if kind in KINDS else (None, None)
        if not width or not height or max(width, height) > EDGE or len(raw) > MOST:
            raise Refused("invalid", "Choose a PNG, JPEG or WebP picture.", field="picture")
        folder = config.home() / "pictures"
        folder.mkdir(mode=0o700, exist_ok=True)
        for old in folder.iterdir():                # those that nobody has any more
            if old.name not in self.all().values():
                old.unlink(missing_ok=True)
        ident = hashlib.sha256(raw).hexdigest()[:32]
        (folder / ident).write_bytes(raw)
        return {"picture": ident}


@route("POST", "/api/pictures", "web", here=True)
def _set(call):
    """{"data"}: keeps a picture and says how it is called. {"who", "picture"}: gives it to somebody; null: the letter again."""
    if "data" in call.args:
        return call.core.pictures.keep(call.p, call.args["data"])
    return call.core.pictures.set(call.p, call.args.get("who"), call.args.get("picture"))


@route("GET", "/api/pictures/([0-9a-f]{32})", "web")
def _get(call, ident):
    path = Pictures.file(ident)
    if not path:
        raise Refused("not_found", "This picture is not here any more.", 404)
    with path.open("rb") as file:
        kind = picture(file.read(65536))
    return Download(path, kind, ident + PICTURES[kind], inline=True)
