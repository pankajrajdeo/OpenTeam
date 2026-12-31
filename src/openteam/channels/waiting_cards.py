"""What others ask for, in the chat apps: a colleague's message in a project channel is kept, the colleague reads one line,
and the person gets it privately with "Run" and "Ignore". The press is theirs; the daemon starts nothing by itself.
"""
import logging

log = logging.getLogger("openteam.door")

NOTED = "Noted. It waits until the person who runs OpenTeam here takes it up."
FULL = "Too many messages wait here already, so this one was not kept."
ENDED = {"run": "**Run.**", "ignored": "**Not run.**"}


class WaitingCards:
    """Part of a door.Bot."""

    def colleague(self, channel, thread, msg, who, text, earlier=()):
        """A message in a project channel from somebody else. True when it is for the crew, so that it was kept."""
        from .door import names_in
        names = names_in(text)
        if not names:
            return False
        members = self.members(channel, thread)
        to = [n for n in names if n in members]
        if not to and "crew" not in names:
            return False
        kept = self.api("POST", "/api/waiting", channel=channel, thread=thread, msg=msg, who=who, text=text, names=to,
                        earlier=list(earlier), request_id=f"{self.name}:waiting:{channel}:{msg}")
        self.say(channel, NOTED if kept.get("id") else FULL, thread)
        return True

    def follow_waiting(self):
        """Tell the person of what waits, and bring the cards up to date."""
        from .door import CODE, CODE_LINES, Refused, visible
        home = (self.store.load().get("link") or {}).get("channel")
        if not home:
            return
        try:
            items = {i["id"]: i for i in self.api("GET", "/api/waiting")}
        except Refused:
            return
        told = self.store.load().get("told_waiting", [])
        for item in items.values():
            if item["id"] in told or item["state"] != "waiting":
                continue
            if item["kind"] == "github":
                self.say(home, f"A request on GitHub waits for `{item['project']}`, on #{item['number']}. Run or ignore it on the OpenTeam page "
                               "on your computer.", None)
            else:
                body = visible(item["text"])
                whole = len(body) <= CODE and body.count("\n") < CODE_LINES
                who = visible(item["who"]).replace("*", "").replace("`", "'")
                card = {"text": f"**{who}** asks in a channel of `{item['project']}`. If you run it, it works with your rights there.",
                        "code": body if whole else None,
                        "foot": None if whole else "It is too long to show here. Read all of it, and run it, on the OpenTeam page on your computer.",
                        "buttons": [*([("Run", f"w:{item['id']}:1", "primary")] if whole else []), ("Ignore", f"w:{item['id']}:0", "")]}
                sent = self.post_card(home, None, card)
                cards = {**self.store.load().get("cards", {}), f"w:{item['id']}": {"channel": home, "ts": sent, "who": who}}
                self.store.save(cards=dict(list(cards.items())[-100:]))
            told = [*told, item["id"]][-200:]
            self.store.save(told_waiting=told)
        for key, card in list(self.store.load().get("cards", {}).items()):
            if not key.startswith("w:"):
                continue
            item = items.get(int(key[2:]))
            if item and item["state"] == "waiting":
                continue
            word = ENDED.get(item and item["state"], "**No longer waiting.**")
            try:
                self.edit_card(card["channel"], card["ts"], {"text": f"{word} The message of {card['who']}.", "code": None, "foot": None, "buttons": []})
            except Exception as e:
                if self.later(e) is not None:
                    raise
            self.store.save(cards={k: v for k, v in self.store.load()["cards"].items() if k != key})
            if item and item["state"] == "run" and item["room"]:      # the channel sees it go
                channel, thread = self.place(item["ref"])
                if self.known(channel):
                    self.follow(channel, thread, item["room"])

    def press_waiting(self, ident, choice, channel):
        from .door import Down, Refused
        card = self.store.load().get("cards", {}).get(f"w:{ident}")
        if not card or card["channel"] != channel:
            return "This is no longer open. Look at the OpenTeam page on your computer."
        try:
            self.api("POST", f"/api/waiting/{int(ident)}", do="run" if choice == "1" else "ignore", request_id=f"{self.name}:waiting:{ident}:{choice}")
        except Refused as e:
            self.follow_waiting()
            return str(e)
        except Down:
            return "OpenTeam on your computer is not answering. Please try again in a minute."
        self.follow_waiting()
        return ""
