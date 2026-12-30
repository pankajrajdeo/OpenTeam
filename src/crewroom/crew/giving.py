"""Which members have a skill or a tool server: the same lists as in the settings of each member, seen from the other side."""
from __future__ import annotations

import json

from ..agents import tools as toolbox
from ..system.routes import route
from . import skills


class Giving:
    def __init__(self, core):
        self.core = core

    def set(self, what: str, name: str, members: list[str]) -> dict:
        """These members have it from now on, and no others."""
        from ..engine.core import Refused
        most = {"skills": skills.PER_MEMBER, "tools": toolbox.PER_MEMBER}[what]
        with self.core.db.tx():
            crew = self.core.members()
            unknown = set(members) - {m["name"] for m in crew}
            if unknown:
                raise Refused("not_found", f"There is no member {sorted(unknown)[0]!r}.", 404)
            for member in crew:
                has, gets = name in member[what], member["name"] in members
                if has == gets:
                    continue
                now = [*member[what], name] if gets else [n for n in member[what] if n != name]
                if len(now) > most:
                    raise Refused("too_many", f"{member['name']} has {most} already, which is the most. Take one away under Crew first.")
                self.core.db.run(f"UPDATE members SET {what}=? WHERE name=?", json.dumps(now), member["name"])
        return {"name": name, "members": members}


@route("POST", "/api/give", "web", here=True)
def _give(call):
    what, name, members = (call.args.get(k) for k in ("what", "name", "members"))
    from ..engine.core import Refused
    if what not in ("skills", "tools") or not isinstance(members, list):
        raise Refused("invalid", "Say what is given, and to which members.")
    if members:
        (skills.Skills.check if what == "skills" else toolbox.check)([name])
    return call.core.giving.set(what, name, members)
