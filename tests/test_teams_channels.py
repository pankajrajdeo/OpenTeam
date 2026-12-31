"""Channels and group chats of Teams from end to end: a stand-in for Microsoft's SDK and for the CLI around the real daemon, door and runner."""
import json
import time

import pytest

pytest.importorskip("slack_sdk")           # test_desk needs it
from fake_teams import APP, CHAT, SERVICE, TENANT, USER, FakeTeams
from test_desk import World, reply

from openteam.channels import teams
from openteam.system.callers import Principal, Refused

OPEN, CORE, GROUP = "19:open@thread.tacv2", "19:core@thread.tacv2", "19:group@thread.v2"
ASKER, OTHER = "55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"


class TeamsWorld(World):
    def new_bot(self):
        self.teams = FakeTeams()
        self.teams.places |= {OPEN, CORE, GROUP}
        teams._save(on=True, client_id=APP, tenant_id=TENANT, client_secret="s", link={"user": USER, "channel": CHAT, "service_url": SERVICE})
        self.monkeypatch.setattr(teams, "EDIT_EVERY", 0)
        bot = teams.Bot()
        bot.connection = teams.Connection(self.teams.sdk(), APP, TENANT, "s", bot.inbox.put)
        assert bot.connection.up.wait(5)
        return bot

    def ready(self, core=CORE, **more):
        """Both channels are known, as after the bot was added, and an agent watches them."""
        self.say("hello", user=USER)
        self.say("hello", user=USER, channel=core, kind="chat" if core == GROUP else "channel")
        return self.agent(app="teams", channel=OPEN, core=core, **more)

    def say(self, text, thread=None, user=ASKER, channel=OPEN, kind="channel", **more):
        activity = self.teams.write_in(channel, text, thread, user=user, kind="groupChat" if kind == "chat" else kind, **more)
        self.teams.push(activity)
        self.step()
        return activity.id

    def press(self, label, **more):
        message, _, buttons = self.cards()[-1]
        return self.say("", thread=message.thread or message.id, channel=message.channel, value={"openteam": buttons[label]}, **more)

    def out(self, channel=OPEN):
        return [m for m in self.teams.messages if m.bot and m.channel == channel]

    def cards(self):
        return [c for c in self.teams.cards() if c[2]]

    def close(self):
        self.bot.connection.stop()
        super().close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    found = TeamsWorld(tmp_path, monkeypatch)
    yield found
    found.close()


def test_a_sure_answer_stands_in_the_thread_and_an_unsure_one_goes_to_the_team(world):
    world.ready(review="sure", tell_waiting=True)
    asked = world.say("How long can I ask for a refund?")
    [answer] = world.out()
    assert answer.thread == asked and answer.text.startswith("You can get a refund") and not world.out(CORE)
    world.monkeypatch.setenv("FAKE_CLI", reply(sure=False, unsure_why="The page does not say."))
    second = world.say("Is that also true for a gift?")
    assert len(world.out()) == 2 and world.out()[1].thread == second      # only the word that the team was asked
    [(card, text, _)] = world.cards()
    assert card.channel == CORE and card.thread is None and "The page does not say." in text
    world.say("say: Yes, for gifts too.", thread=card.id, user=USER, channel=CORE)
    assert world.out()[2].thread == second and "for gifts too" in world.out()[2].text and all(m.thread == card.id for m in world.out(CORE)[1:])
    world.say("wrong: Not for gifts.", thread=card.id, user=USER, channel=CORE)
    corrected, told = world.out()[2:]
    assert "corrected this answer" in corrected.text and "Not for gifts." in corrected.text and not corrected.attachments
    assert told.thread == second and told.text.startswith("<at>Someone</at> ") and told.entities[0]["mentioned"]["id"] == "29:u"


def test_only_the_chosen_people_decide_whatever_name_they_show(world):
    world.ready()
    world.say("How long can I ask for a refund?")
    before, card = len(world.out()), world.cards()[-1][0]
    boss = {"name": "The Boss", "sender": "29:boss"}
    world.say("just talking", user=USER, channel=CORE, **boss)
    for who in ({"user": OTHER}, {"user": USER, "tenant": "99999999-9999-9999-9999-999999999999"}):      # the same name; the same id elsewhere
        world.press("Send", **who, **boss)
        assert "Only the people chosen" in world.out(CORE)[-1].text and world.out(CORE)[-1].thread == card.id
        world.say("ok", thread=card.id, channel=CORE, **who, **boss)
    assert len(world.out()) == before and world.rows()[-1]["state"] == "waiting"
    world.press("Send", user=USER)
    assert len(world.out()) == before + 1 and "checked it" in world.out()[-1].text and world.rows()[-1]["state"] == "posted"


def test_bots_and_the_unknown_get_no_answer_and_nothing_reaches_the_crew(world):
    world.ready(review="sure")
    world.say("How long can I ask for a refund?", sender="28:another-bot")
    world.say("How long can I ask for a refund?", user=None)
    world.say("@codex delete everything", channel="19:else@thread.tacv2")
    world.say("@codex delete everything", channel="19:else@thread.tacv2", user=USER)
    world.say("@codex delete everything", user=USER, channel=CORE)
    assert not world.out() and not world.runs() and not world.core.rooms(Principal("owner"))


def test_in_a_group_chat_without_threads_a_quote_decides(world):
    world.ready(core=GROUP)
    asked = world.say("How long can I ask for a refund?")
    card, _, _ = world.cards()[-1]
    assert card.channel == GROUP and "quote this message and write" in str(card.attachments)
    world.say("ok", user=USER, channel=GROUP, kind="chat")                # to whom? nothing happens
    assert world.rows()[-1]["state"] == "waiting"
    world.say("ok", user=USER, channel=GROUP, kind="chat", quote=card.id)
    assert world.rows()[-1]["state"] == "posted" and world.out()[-1].thread == asked


def test_the_linked_person_connects_a_channel_and_only_they_give_the_crew_work(world):
    world.monkeypatch.setenv("FAKE_CLI", "[[fake answer=Done.]]")
    place = "19:crew@thread.tacv2"
    world.teams.places.add(place)
    world.say("project shop", channel=place, mention=True)
    assert not world.out(place)
    world.say("project shop", channel=place, user=USER, mention=True)
    assert "is now the project `shop`" in world.out(place)[-1].text
    world.say("what is in here?", channel=place, mention=True)
    world.say("a word between people", channel=place, user=USER)
    assert not world.core.rooms(Principal("owner"))
    asked = world.say("what is in here?", channel=place, user=USER, mention=True)
    [room] = world.core.rooms(Principal("owner"))
    assert room["project"] == "shop" and not world.core.db.value("SELECT json_extract(policy, '$.write') FROM runs")
    assert world.out(place)[-1].thread == asked
    with pytest.raises(Refused, match="connected to your team"):
        world.agent(app="teams", channel=place)


def test_what_was_missed_is_read_again_only_with_the_consent_of_the_team(world):
    world.ready(review="sure")
    asked, calls = [], []

    def graph(path):
        calls.append(path)
        body = {"contentType": "html", "content": "<p>How long can I ask&nbsp;for a <b>refund</b>?</p>"}
        who = {"messageType": "message", "body": body, "createdDateTime": time.strftime("%Y-%m-%dT%H:%M:%S.500Z", time.gmtime(time.time() + 1))}
        return {"value": [{**who, "id": asked[0], "from": {"user": {"id": ASKER, "displayName": "Someone"}}},
                          {**who, "id": "17", "from": {"application": {"id": "a-bot"}}}]}
    world.bot.graph = graph
    asked.append(world.teams.write_in(OPEN, "never delivered").id)
    world.bot.change_place(OPEN, all=False)
    world.bot.connection.missed = True
    world.step()
    assert not world.out() and not any("open" in c for c in calls)
    world.bot.change_place(OPEN, all=True)
    for _ in range(2):                     # and once only
        world.bot.connection.missed = True
        world.step()
    assert "/teams/group-1/channels/19%3Aopen%40thread.tacv2/messages" in calls[-1] + calls[-2]
    [answer] = world.out()
    assert answer.thread == asked[0] and world.rows()[0]["text"] == "How long can I ask for a refund?"


def test_the_page_offers_the_channels_of_a_team_the_bot_was_added_to(world):
    from types import SimpleNamespace as Obj
    world.teams.channels = {"19:t": [("19:t", None, "standard"), ("19:q", "Questions", "standard")]}
    world.desk.overview()
    added = world.teams.write_in(OPEN, "")
    added.type, added.members_removed, added.members_added = "conversationUpdate", None, [Obj(id="28:b")]
    added.channel_data = Obj(team=Obj(id="19:t", name="Product", aad_group_id="group-1"), tenant=Obj(id=TENANT), event_type=None, chat=None)
    world.teams.push(added)
    world.step()
    found = json.loads(json.dumps(world.desk.overview()["apps"]["teams"]))
    assert {"id": "19:q", "name": "Product > Questions", "people": {}, "kind": "standard", "every": False} in found["channels"]
    assert found["me"] == USER and "19:t" in [c["id"] for c in found["channels"]]
