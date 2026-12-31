"""Team channels and group chats of Microsoft Teams: where the bot is, what is said there, and reading again what was missed.

Everybody there may write to a channel agent, which decides itself whose word counts. The team works only for the linked
person, in a channel that they connected. A person is their Microsoft Entra object id, never the name they show.
"""
import html
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from .calls import Refused, download

log = logging.getLogger("openteam.teams")

GRAPH = "https://graph.microsoft.com/v1.0"
LOGIN = "https://login.microsoftonline.com"
LOOK_EVERY = 300       # seconds between looks at which channels the teams have
MENTION = re.compile(r"<at>[^<]*</at>")


def words(content, bot=()):
    """The text of a message as Microsoft Graph gives it. `bot` are the numbers of the mentions that mean this bot."""
    def named(m):
        return "" if m[1] in bot else "(a person)"
    text = re.sub(r'<at id="(\d+)"[^>]*>.*?</at>', named, content or "", flags=re.S)
    text = re.sub(r"<br\s*/?>|</(?:p|div|li|h\d|tr|pre|blockquote)>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]*>", "", text)).replace("\xa0", " ")
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def _seconds(moment):
    return datetime.fromisoformat(str(moment)).timestamp()


class Places:
    """The part of the Microsoft Teams bot that works in channels and group chats. In the saved state:

    `places`: id -> name, kind (standard, shared, private or chat), service_url, team, threads (whether replies have a
    place of their own) and `all`: whether messages arrive that do not mention the bot. Microsoft Teams hands those over only with
    the consent of the team or chat, and never says so, so it is learned from the first one.
    `in_teams`: the teams the bot was added to. `people`: how to mention somebody. `desk_at`: how far a channel was read."""
    def __init__(self):
        self.token = ("", 0.0)
        self.look_after = self.read_after = 0.0

    def saved(self, key):
        return self.store.load().get(key) or {}

    def change_place(self, ident, **values):
        places = self.saved("places")
        new = {**places.get(ident, {}), **values}
        if new != places.get(ident):
            self.store.save(places={**places, ident: new})
        return new

    # ---- incoming

    def moved(self, s, activity):
        """The bot was added somewhere or removed, or a team has changed."""
        data, away = activity.channel_data, {m.id for m in activity.members_removed or []}
        gone = activity.recipient.id in away or (data and data.event_type in ("teamDeleted", "teamHardDeleted"))
        if s.get("tenant_id") != (activity.conversation.tenant_id or data and data.tenant and data.tenant.id):
            return
        teams, places = self.saved("in_teams"), self.saved("places")
        if data and data.team and data.team.id:
            ident = data.team.id
            teams = {k: v for k, v in teams.items() if k != ident}
            if gone:
                places = {k: v for k, v in places.items() if v.get("team") != ident}
            else:
                teams[ident] = {"name": data.team.name, "group": data.team.aad_group_id, "service_url": activity.service_url}
            self.store.save(in_teams=teams, places=places)
            self.look_after = 0.0
        elif gone:
            self.store.save(places={k: v for k, v in places.items() if k != activity.conversation.id})
        elif activity.conversation.conversation_type == "groupChat":
            self.change_place(activity.conversation.id, kind="chat", name=activity.conversation.name or "", service_url=activity.service_url)

    def in_place(self, s, activity):
        """One message, or one pressed button, of a channel or a group chat."""
        data, sender, me = activity.channel_data, activity.from_, activity.recipient.id
        if not data or not activity.id or not sender.aad_object_id or sender.id.startswith("28:") or getattr(sender, "role", None) in ("bot", "skill"):
            return                         # another bot, or nobody that Microsoft has identified
        whole, _, root = activity.conversation.id.partition(";messageid=")
        channel = getattr(data, "channel", None) and data.channel.id or data.chat and data.chat.id or whole
        tenants = [t for t in (getattr(sender, "tenant_id", None), activity.conversation.tenant_id, data.tenant and data.tenant.id) if t]
        if s.get("tenant_id") not in tenants and channel not in self.desk.channels():
            return
        # A shared channel has people of other organisations. They may ask, and are never taken for one of ours.
        other = next((t for t in tenants if t != s.get("tenant_id")), None)
        user = f"{sender.aad_object_id}@{other}" if other else sender.aad_object_id
        mentioned = any(e.type == "mention" and e.mentioned.id == me for e in activity.entities or [])
        value = activity.value if isinstance(getattr(activity, "value", None), dict) else {}
        place = self.met(activity, channel, user, all=not mentioned and not value)
        quoted = next((e.quoted_reply.message_id for e in activity.entities or [] if e.type == "quotedReply"), None)
        root = data.reply_chain and data.reply_chain.id or root or activity.id
        if root == activity.id and quoted:
            root = s.get("posts", {}).get(quoted, quoted)
        if value.get("openteam"):
            return self.pressed_here(s, channel, user, activity, root, value["openteam"])
        if self.tell_agent(channel, msg=activity.id, thread=root, user=user, who=sender.name or "", text=self.typed(activity, ""),
                           mentioned=mentioned, title=place["name"]):
            return
        link, key = s.get("link") or {}, f"{channel}:{activity.id}"
        if link and key not in s.get("seen", []):
            def work():
                if user == link.get("user"):
                    return self.for_crew(channel, activity, root)
                return channel in (s.get("channels") or {}) and self.colleague(
                    channel, root, activity.id, sender.name or "", self.typed(activity, "@team"), self.lines(channel, root, activity.id))
            if self.attempt(work, channel, root):
                self.store.save(seen=[*self.store.load().get("seen", []), key][-500:])

    def met(self, activity, channel, user, all):
        """Keep what is needed to answer here, and to offer this place on the page."""
        data, place = activity.channel_data, self.saved("places").get(channel, {})
        new = {"service_url": activity.service_url}
        if getattr(data, "channel", None):
            new |= {"kind": data.channel.type or place.get("kind") or "standard", "threads": True, "team": data.team and data.team.id or place.get("team")}
            if data.team and data.team.id and data.team.id not in self.saved("in_teams"):
                self.store.save(in_teams={**self.saved("in_teams"), data.team.id: {
                    "name": data.team.name, "group": data.team.aad_group_id, "service_url": activity.service_url}})
                self.look_after = 0.0
            new["name"] = place.get("name") or " > ".join(filter(None, [data.team and data.team.name, data.channel.name]))
        else:
            new |= {"kind": "chat", "threads": bool(data.reply_chain), "name": activity.conversation.name or place.get("name") or ""}
        if all:
            new["all"] = True
        people = self.saved("people")
        if activity.from_.name and people.get(user) != [activity.from_.id, activity.from_.name]:
            rest = {k: v for k, v in people.items() if k != user}
            self.store.save(people=dict([*rest.items(), (user, [activity.from_.id, activity.from_.name])][-500:]))
        return self.change_place(channel, **new)

    def tell_agent(self, channel, **message):
        """A message for the channel agents. True when one of them took it."""
        if channel not in self.desk.channels() and not (self.desk.refresh().get("learn") or channel in self.desk.channels()):
            return False
        number = message["msg"]            # the milliseconds at which it was written, cut
        at = (int(number) + 1) / 1000 if number.isdigit() and len(number) == 13 else time.time()
        try:
            mine = self.api("POST", "/api/desk/door/message", channel=channel, at=at, **message)["mine"]
        except Refused as e:
            log.warning("a channel agent did not take a message: %s", e)
            mine = True
        if not self.connection.missed:     # else this may be newer than something not read yet
            self.read_until(channel, at)
        return mine

    def read_until(self, channel, at):
        if channel in self.desk.channels():
            known = self.saved("desk_at")
            self.store.save(desk_at={**known, channel: max(at, known.get(channel, 0))})

    def pressed_here(self, s, channel, user, activity, root, data):
        key = f"{channel}:{activity.id}"
        if key in s.get("seen", []):
            return
        self.store.save(seen=[*s.get("seen", []), key][-500:])
        if self.desk.ours(data):           # who may decide is the channel agent's own list
            note = self.desk.press(data, channel, user)
        elif channel not in (s.get("channels") or {}):
            return
        elif user != (s.get("link") or {}).get("user"):
            note = "Only the person who linked OpenTeam can answer this."
        else:
            note = self.press(data, channel)
        if note:
            try:
                self.say(channel, note, root)
            except Exception as e:
                log.warning("could not reply: %s", self.reason(e))

    def for_crew(self, channel, activity, root):
        """A message of the linked person. Returns whether it was for the team."""
        text, msg = self.typed(activity, "@team"), activity.id
        found = self.in_channel(channel, text, root, root != msg)
        if not isinstance(found, str):
            return found
        if any((a.content_type or "") != "text/html" for a in activity.attachments or []):
            raise Refused("Microsoft Teams does not give a bot the files of a channel, so nothing was run. Send the file in our own chat.")
        earlier = self.lines(channel, root, msg) if root != msg and not self.thread_of(channel, root)["rooms"] else None
        return self.act(channel, root, msg, text, root == msg, found, access="read", earlier=earlier)

    def lines(self, channel, root, msg):
        """The last few messages of a post before this reply, as [who, text]. Only where Microsoft Teams lets the bot read all."""
        place = self.saved("places").get(channel) or {}
        group = (self.saved("in_teams").get(place.get("team")) or {}).get("group")
        if root == msg or not place.get("all") or not group:
            return []
        path = "/teams/{}/channels/{}/messages/{}".format(*(urllib.parse.quote(x, safe="") for x in (group, channel, root)))
        try:
            found = [self.graph(path), *self.graph(f"{path}/replies?$top=50")["value"]]
        except (OSError, ValueError, KeyError) as e:
            log.warning("cannot read the thread: %s", getattr(e, "code", None) or type(e).__name__)
            return []
        out = []
        for m in sorted(found, key=lambda m: m.get("createdDateTime", "")):
            body, who = m.get("body") or {}, m.get("from") or {}
            if str(m.get("id")) == str(msg):
                break
            text = words(body.get("content")) if body.get("contentType") == "html" else body.get("content") or ""
            if text and m.get("messageType") == "message":
                out.append([(who.get("user") or {}).get("displayName") or ("OpenTeam" if who.get("application") else "somebody"), text])
        return out[-6:]

    # ---- outgoing

    def mention(self, user):
        return f"<at>{html.escape(self.saved('people')[user][1])}</at> " if user in self.saved("people") else ""

    def desk_thread(self, ident):
        return ident

    def post_here(self, place, channel, thread, text, attachments=None):
        entities = [{"type": "mention", "text": named[0], "mentioned": {"id": who, "name": name}}
                    for named in [MENTION.match(text)] if named
                    for who, name in self.saved("people").values() if named[0] == f"<at>{html.escape(name)}</at>"][:1]
        root = thread
        if thread and place.get("kind") == "chat" and not place.get("threads"):      # a quote says what this answers
            text, thread = f'<quoted messageId="{thread}"/> {text}', None
            entities.append({"type": "quotedReply", "quoted_reply": {"message_id": root}})
        if not place.get("all"):
            text = text.replace("reply `human` to this message", "reply to this message, mention me and write `human`")
        sent = self.connection.send(channel, text, place["service_url"], thread=thread, attachments=attachments, entities=entities)
        posts = {**self.saved("posts"), sent: root or sent}
        self.store.save(posts=dict(list(posts.items())[-300:]))
        return sent

    def card_here(self, place, channel, thread, card):
        """A card, with words that fit how one replies here. It is remembered as one: what was a card stays one when it changes."""
        foot = card["foot"]
        if foot and place.get("kind") == "chat" and not place.get("threads"):
            foot = foot.replace("reply in this thread", "quote this message and write")
        if foot and not place.get("all"):
            foot += " Mention me in the reply, or I do not get it."
        sent = self.post_here(place, channel, thread, "", self.drawn({**card, "foot": foot}))
        self.store.save(cards_here=[*(self.store.load().get("cards_here") or []), sent][-300:])
        return sent

    def change_here(self, place, channel, ident, card):
        if ident in (self.store.load().get("cards_here") or []):
            self.connection.send(channel, "", place["service_url"], replace=ident, attachments=self.drawn(card))
        else:
            self.connection.send(channel, self.parts(card["text"])[0], place["service_url"], replace=ident)

    # ---- which channels there are

    def look_around(self):
        """The names of the channels of each team, while somebody may be choosing one."""
        if not self.desk.watch.get("learn") or time.time() < self.look_after:
            return
        self.look_after = time.time() + LOOK_EVERY
        for ident, team in self.saved("in_teams").items():
            try:
                about, channels = self.connection.team(ident, team["service_url"])
            except Exception as e:
                log.warning("cannot list the channels of a team: %s", self.reason(e))
                continue
            team = {**team, "name": about.name or team["name"], "group": about.aad_group_id or team["group"]}
            self.store.save(in_teams={**self.saved("in_teams"), ident: team})
            for one in channels:
                known = self.saved("places").get(one.id, {})
                self.change_place(one.id, name=f"{team['name'] or 'Team'} > {one.name or 'General'}", kind=one.type or known.get("kind") or "standard",
                                  team=ident, threads=True, service_url=known.get("service_url") or team["service_url"])

    # ---- what was written while no socket was open

    def catch_up(self):
        """Microsoft Teams does not deliver it later. Where the bot may read all messages, Microsoft Graph has them."""
        if not self.connection.missed or not self.connection.up.is_set() or time.time() < self.read_after:
            return
        self.desk.refresh()
        after, places = self.saved("desk_at"), self.saved("places")
        for channel in self.desk.channels():
            place = places.get(channel) or {}
            if not place.get("all"):
                continue
            since, found = after.get(channel, time.time() - 3600) - 60, []
            try:
                found = self.history(channel, place)
            except (OSError, ValueError, KeyError) as e:       # HTTPError is an OSError
                code = getattr(e, "code", None)
                log.warning("cannot read what was missed in a channel: %s", code or type(e).__name__)
                if code == 403:            # the consent is gone
                    self.change_place(channel, all=False)
                elif code is None or code == 429 or code >= 500:
                    self.read_after = time.time() + 60
                    return
            for m in sorted(found, key=lambda m: m["createdDateTime"]):
                if _seconds(m["createdDateTime"]) > since:
                    self.read_again(channel, place, m)
        self.connection.missed = False

    def history(self, channel, place):
        """The last 50 messages of a chat, or the last 50 posts of a channel with their replies."""
        name = urllib.parse.quote(channel, safe="")
        if place["kind"] == "chat":
            return self.graph(f"/chats/{name}/messages?$top=50")["value"]
        group = (self.saved("in_teams").get(place.get("team")) or {}).get("group")
        if not group:
            return []
        posts = self.graph(f"/teams/{urllib.parse.quote(group, safe='')}/channels/{name}/messages?$top=50&$expand=replies")["value"]
        return [*posts, *(reply for post in posts for reply in post.get("replies") or [])]

    def read_again(self, channel, place, m):
        s, who = self.store.load(), (m.get("from") or {}).get("user") or {}
        if m.get("messageType") != "message" or m.get("deletedDateTime") or not who.get("id"):
            return
        me = [str(x["id"]) for x in m.get("mentions") or [] if ((x.get("mentioned") or {}).get("application") or {}).get("id") == s.get("client_id")]
        body, user = m.get("body") or {}, who["id"]
        if who.get("tenantId") and who["tenantId"] != s.get("tenant_id"):
            user = f"{user}@{who['tenantId']}"
        text = words(body.get("content"), me) if body.get("contentType") == "html" else body.get("content") or ""
        quoted = next((a.get("id") for a in m.get("attachments") or [] if a.get("contentType") == "messageReference"), None)
        self.tell_agent(channel, msg=m["id"], thread=m.get("replyToId") or (quoted and s.get("posts", {}).get(quoted, quoted)) or m["id"],
                        user=user, who=who.get("displayName") or "", text="\n".join(filter(None, [m.get("subject"), text])), mentioned=bool(me),
                        title=place.get("name", ""))
        self.read_until(channel, _seconds(m["createdDateTime"]))

    def graph(self, path):
        """A question to Microsoft Graph as the app itself. It sees only the teams and chats that gave their consent."""
        s = self.store.load()
        if time.time() > self.token[1]:
            form = urllib.parse.urlencode({"client_id": s["client_id"], "client_secret": s["client_secret"], "grant_type": "client_credentials",
                                           "scope": "https://graph.microsoft.com/.default"}).encode()
            with urllib.request.urlopen(f"{LOGIN}/{s['tenant_id']}/oauth2/v2.0/token", form, timeout=20) as reply:
                found = json.load(reply)
            self.token = (found["access_token"], time.time() + int(found.get("expires_in", 3600)) - 300)
        return json.loads(download(GRAPH + path.replace(" ", "%20"), {"Authorization": f"Bearer {self.token[0]}"}, 20)[0])
