"""The part of a chat door that serves channel agents (crew/desk): hand over what is written in their channels, pass on a
pressed button, and post what is queued. It decides nothing.

A Bot gives it `api`, `post`, `post_card`, `edit_card`, `later`, `reason`, `store`, and `desk_thread(id)`: how it names
the message that a post answers. `mention(user)` names a person so that they are notified, or is empty.
"""
import logging
import time

from . import door

log = logging.getLogger("crewroom.door")


class Link:
    def __init__(self, bot):
        self.bot = bot
        self.watch = {"listen": [], "core": [], "off": []}

    def refresh(self):
        try:
            self.watch = self.bot.api("GET", "/api/desk/door")
        except door.Refused:      # the daemon was not restarted since an update: nothing to watch yet
            self.watch = {"listen": [], "core": [], "off": []}
        return self.watch

    def channels(self):
        return {*self.watch["listen"], *self.watch["core"], *self.watch["off"]}

    def heard(self, **message):
        """True when the message was for a channel agent. `door.Down` means: give it again."""
        if str(message["channel"]) not in self.channels():
            return False
        return self.bot.api("POST", "/api/desk/door/message", **message)["mine"]

    @staticmethod
    def ours(data):
        return str(data).startswith("d:")

    def press(self, data, channel, user):
        try:
            note = self.bot.api("POST", "/api/desk/door/press", channel=channel, user=str(user), data=data)["note"]
        except door.Refused as e:
            return str(e)
        except door.Down:
            return "Crewroom on your computer is not answering. Please try again in a minute."
        return note

    def deliver(self):
        """Refresh what is watched, then post what is queued, one at a time: a later post may answer an earlier one."""
        self.refresh()
        if not self.channels():
            return
        for _ in range(20):
            waiting = self.bot.api("GET", "/api/desk/door/outbox")
            if not waiting:
                return
            self.send(waiting[0])

    def send(self, item):
        done = self.bot.store.load().get("desk_posted") or {}
        state, remote = "sent", done.get(str(item["id"]))
        if not remote:
            card = item["card"]
            card = {**card, "text": self.bot.checked(card["text"], "The message"), "buttons": [tuple(b) for b in card["buttons"]]}
            thread = item["thread"] and self.bot.desk_thread(item["thread"])
            try:
                if item["kind"] == "edit":
                    self.bot.edit_card(item["channel"], item["target"], card)
                elif item["kind"] == "card":
                    remote = self.bot.post_card(item["channel"], thread, card)
                else:
                    for part in self.bot.parts(card["text"]):
                        named = self.bot.mention(card["to"]) if card.get("to") and not remote else ""
                        sent = self.bot.post(item["channel"], thread, named + part)
                        remote = remote or sent
            except Exception as e:
                if self.bot.later(e) is not None:
                    raise                  # stays queued, tried again
                log.warning("%s: could not post for a channel agent: %s", self.bot.name, self.bot.reason(e))
                state = "failed"
            if remote:      # posted; if the daemon misses the news, it is not posted twice
                done = {**done, str(item["id"]): str(remote), "at": time.time()}
                self.bot.store.save(desk_posted=dict(list(done.items())[-100:]))
        self.bot.api("POST", f"/api/desk/door/outbox/{item['id']}", state=state, remote_id=remote and str(remote))
