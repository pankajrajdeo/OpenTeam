"""The team in a channel that the linked person connected to a project. Shared by Slack and Microsoft Teams."""
import re

from .calls import Refused
from .formatting import names_in


class ProjectChannel:
    """Part of a door.Bot."""
    called = "@team"      # how the team is addressed there

    def in_channel(self, channel, text, thread, inside):
        """A channel is one project. People talk there too: only what names a member, or answers an open question, is for
        the team. `inside` says that it is a reply. Returns the project when the team is to take it, else whether it is settled."""
        connected = self.store.load().get("channels") or {}
        project, names = connected.get(channel), names_in(text)
        connect = re.fullmatch(r"(?:@(?:team|crew)\s+)?project\s+`?([\w.-]+)`?", text, re.I)
        if connect:
            known = {n.lower(): n for n in self.projects()}
            name = known.get(connect[1].lower())
            if not name:
                raise Refused(f"There is no project `{connect[1]}`. Projects: {', '.join(known.values()) or 'none; add one on your computer'}.")
            self.store.save(channels={**connected, channel: name})
            return self.say(channel, f"This channel is now the project `{name}`. Write `{self.called}` and a task, or name one member, such as "
                                     "`@codex`. Everyone in this channel can read what we post; only you can give us work.", thread)
        if not project:
            if "crew" in names:
                self.say(channel, "This channel is not connected yet. Send `project NAME` here to choose its project.", thread)
            return "crew" in names
        if not names:
            command = text.lower().strip(" .!") in ("stop", "status")
            here = inside and self.thread_of(channel, thread)
            if not here or not (here["waiting"] or (command and here["rooms"])):
                return False
        elif not set(names) & {"crew", *self.members(channel, thread)} and not text.startswith("@"):
            return False
        return project
