"""The real bot, logged in to a pretend Discord, playing through a whole finale."""

import asyncio

import pytest
from fake_discord import GM_ROLE_ID, PLAYER_ROLE_ID, FakeDiscord, person, pictures, png, walk, words

from stevebot import rules
from stevebot.db import Store
from stevebot.main import SteveBot

JOE = person(100, "Joe", [GM_ROLE_ID])
KARL = person(101, "Karl", [PLAYER_ROLE_ID])
WEZ = person(102, "Wez", [PLAYER_ROLE_ID])
G = "1000"


def labels(message):
    return [c["label"] for c in walk(message["components"]) if c["type"] == 2]


def private(message):
    return bool(message["flags"] & 64)


@pytest.fixture
def play(tmp_path):
    """Run an async test with the bot connected."""

    def run(test):
        async def main():
            fake = FakeDiscord()
            await fake.start()
            bot = SteveBot(Store(str(tmp_path / "save.db")))
            task = asyncio.create_task(bot.start("token"))
            try:
                await asyncio.wait(
                    [task, asyncio.create_task(fake.ready.wait())], timeout=10, return_when="FIRST_COMPLETED"
                )
                if task.done():
                    await task  # shows why it couldn't log in
                while len(fake.roles) < 3:
                    await asyncio.sleep(0.02)
                await test(fake, bot)
            finally:
                await bot.close()
                await asyncio.gather(task, return_exceptions=True)
                await fake.stop()

        asyncio.run(main())

    return run


async def set_up(fake):
    await fake.slash(KARL, "create", name="Bruno Seymour")
    await fake.slash(WEZ, "create", name="Caydrel")
    await fake.slash(JOE, "session start")


def test_the_finale(play, monkeypatch):
    async def story(fake, bot):
        assert {r["name"] for r in fake.roles} == {"@everyone", "GameMaster", "Explorer"}
        sheet = await fake.slash(KARL, "create", name="Bruno Seymour")
        assert "Bruno Seymour" in words(sheet) and pictures(sheet)
        await fake.slash(WEZ, "create", name="Caydrel")
        await fake.slash(KARL, "portrait", image=png())
        assert bot.store.portrait(1)

        no = await fake.slash(KARL, "session start")
        assert private(no) and "GM" in words(no)
        assert "Session 1" in words(await fake.slash(JOE, "session start"))
        assert "`2d100`" in words(await fake.slash(KARL, "check", skill="Sword", mode="advantage"))

        # everyone rolls for stability
        call = await fake.slash(JOE, "gm call", stability="d6")
        call = await fake.press(KARL, call, "Roll")
        assert "Caydrel: waiting" in words(call)
        assert "Already" in words(await fake.press(KARL, call, "Roll"))
        call = await fake.press(JOE, call, "Roll for the rest")
        assert "waiting" not in words(call) and labels(call) == []

        # the clock
        await fake.slash(JOE, "doom start", title="The moon is falling", steps=3)
        await fake.slash(JOE, "doom tick", steps=2, reason="Somebody rang the bell")

        # the boss
        boss = await fake.slash(JOE, "boss spawn", name="The Ender King", health=30, phases=3, entrance="It *sees* you")
        assert labels(boss) == ["Attack"]
        form = await fake.press(KARL, boss, "Attack")
        monkeypatch.setattr(rules, "d", lambda sides: 1)
        hit = await fake.submit(KARL, form, "Sword", "10")
        assert "for **10**" in words(hit) and "enters phase 2" in words(hit) and len(pictures(hit)) == 2

        # the fight
        rolls = iter([50, 40, 30])
        monkeypatch.setattr(rules, "d", lambda sides: next(rolls))
        fight = await fake.slash(JOE, "combat start", title="The Last Stand")
        fight = await fake.press(KARL, fight, "Roll initiative")
        assert fight["id"] in fake.messages and "Still to roll" in words(fight)
        started = await fake.press(JOE, fight, "Roll for the rest")
        await asyncio.sleep(0.05)
        assert fight["id"] in fake.deleted, "the old fight card goes away"
        assert "<@101>" in words(started) and "users" in started["allowed_mentions"]["parse"]
        assert "not your turn" in words(await fake.press(WEZ, started, "End turn"))
        second = await fake.press(KARL, started, "End turn")
        assert "<@102>" in words(second)
        stale = {**started}
        fake.messages[started["id"]] = stale
        assert "already over" in words(await fake.press(KARL, stale, "End turn"))

        # someone falls
        monkeypatch.setattr(rules, "d", lambda sides: 1)
        down = await fake.slash(JOE, "gm hurt", who="caydrel", damage="25")
        assert "is down!" in words(down)
        form = await fake.press(JOE, down, "Caydrel died")
        dead = await fake.submit(JOE, form, "was flattened by the moon")
        assert "flattened by the moon" in words(dead)
        assert "is dead" in words(await fake.press(WEZ, boss, "Attack"))
        assert "Undid Caydrel" in words(await fake.slash(JOE, "gm undo"))
        assert bot.store.character(2).dead == 0
        await fake.slash(JOE, "gm kill", character="caydrel", fate="was flattened by the moon")

        won = await fake.slash(KARL, "attack", weapon="sword", damage="50")
        assert "is defeated!" in words(won) and labels(won) == []
        assert "is over after 1 round" in words(await fake.slash(JOE, "combat end"))

        # and the end of everything
        clock = await fake.slash(JOE, "doom tick")
        assert "GM" in words(await fake.press(KARL, clock, "End the world"))
        end = await fake.press(JOE, clock, "End the world")
        assert pictures(end)[0].endswith(".gif")
        credits = await fake.press(JOE, end, "Roll the credits")
        assert "Caydrel: was flattened by the moon" in words(credits)
        assert "Heavy Hitter" in words(await fake.slash(KARL, "recap"))
        assert "end of session 1" in words(await fake.slash(JOE, "session end"))

    play(story)


def test_improving_needs_the_gm(play, monkeypatch):
    async def story(fake, bot):
        await set_up(fake)
        assert "haven't passed" in words(await fake.slash(KARL, "improve"))
        await fake.slash(JOE, "gm mark", character="bruno", skill="Sword")
        ask = await fake.slash(KARL, "improve")
        assert private(await fake.press(KARL, ask, "Approve"))
        monkeypatch.setattr(rules, "d", lambda sides: sides)
        done = await fake.press(JOE, ask, "Approve")
        assert done["id"] == ask["id"] and "35 → **40**" in words(done)
        assert "No free" in words(await fake.slash(KARL, "improve", skill="Sword"))
        await fake.slash(JOE, "gm xp", amount="70")
        assert "40 → **45**" in words(await fake.slash(KARL, "improve", skill="Sword"))

    play(story)


def test_every_other_command(play):
    async def story(fake, bot):
        await set_up(fake)
        both = "bruno, caydrel"
        for who, name, values, expected in [
            (JOE, "gm npc", {"name": "Zombie"}, "Zombie"),
            (JOE, "gm set", {"character": "bruno", "what": "dex", "value": 70}, "50 → **70**"),
            (JOE, "gm set", {"character": "bruno", "what": "max health", "value": 30}, "20 → **30**"),
            (JOE, "gm set", {"character": "bruno", "what": "sword", "value": 101}, "0 to 100"),
            (JOE, "gm skill", {"who": both, "name": "sewing", "value": 35, "modifier": "DEX"}, "learned **Sewing**"),
            (JOE, "gm skill", {"who": both, "name": "Sewing"}, "already have"),
            (JOE, "gm heal", {"who": "everyone", "amount": "d6"}, "Bruno"),
            (JOE, "gm calm", {"who": "<@101> <@102>", "amount": "d6"}, "Caydrel"),
            (JOE, "gm mind", {"character": "bruno", "state": "insane"}, "went insane"),
            (JOE, "gm active", {"character": "zombie", "playing": False}, "sitting out"),
            (JOE, "gm revive", {"character": "zombie", "health": 5}, "lives again"),
            (JOE, "gm scene", {"title": "The Final Night"}, "The Final Night"),
            (JOE, "gm call", {"skill": "stealth"}, "waiting"),
            (JOE, "gm call", {}, "one or the other"),
            (JOE, "gm clean", {}, "permissions"),
            (JOE, "gm hurt", {"who": "nobody", "damage": "1"}, "no character called"),
            (JOE, "session newday", {}, "Day 2"),
            (JOE, "check", {"skill": "sword", "character": "bruno", "secret": True}, "Bruno"),
            (JOE, "me", {}, "don't have a character"),
            (JOE, "create", {"name": "Dex Stevens", "player": person(103, "Leo")}, "<@103>"),
            (KARL, "me", {}, "Bruno"),
            (KARL, "me", {"character": "caydrel"}, "Only the GM"),
            (KARL, "gm undo", {}, "GM"),
            (KARL, "party", {}, "Caydrel"),
            (KARL, "roll", {"dice": "2d6+1"}, "rolled 2d6+1"),
            (KARL, "roll", {"dice": "lots"}, "as dice"),
            (KARL, "stability", {"damage": "d6"}, "stability"),
            (KARL, "items add", {"item": "Torch", "quantity": 3}, "now has 3"),
            (KARL, "items drop", {"item": "torch", "quantity": 5}, "only has 3"),
            (KARL, "items drop", {"item": "torch", "quantity": 3}, "none left"),
            (KARL, "attack", {"weapon": "bow", "damage": "d6"}, "no boss"),
            (KARL, "attack", {"weapon": "bow", "damage": "d6", "target": "caydrel"}, "Caydrel"),
            (KARL, "boss show", {}, "no boss"),
            (KARL, "boss spawn", {"name": "Me", "health": 1}, "GM"),
            (KARL, "help", {}, "Playing"),
            (JOE, "help", {}, "Running the game"),
            (JOE, "combat start", {}, "Still to roll"),
            (KARL, "combat roll", {"mode": "advantage"}, "Bruno"),
            (JOE, "combat show", {}, "Bruno"),
            (JOE, "combat next", {}, "hasn't started"),
            (JOE, "doom show", {}, "isn't running"),
            (JOE, "doom start", {"title": "Doom"}, "0 of 10"),
            (JOE, "doom stop", {}, "safe"),
            (JOE, "doom credits", {"title": "Goodbye"}, "Goodbye"),
            (JOE, "session end", {}, "end of session"),
            (JOE, "session start", {"number": 12, "day": 40}, "Session 12"),
            (JOE, "session end", {}, "end of session 12"),
            (KARL, "stability", {"damage": "d6"}, "no session"),
        ]:
            said = words(await fake.slash(who, name, **values))
            assert expected in said, f"/{name} {values} said: {said}"
            assert "Something went wrong" not in said

    play(story)


def test_suggestions(play):
    async def story(fake, bot):
        await set_up(fake)

        async def values(*args, **kwargs):
            return [c["value"] for c in await fake.autocomplete(*args, **kwargs)]

        assert await values(KARL, "check", "skill", skill="sw") == ["Sword"]
        assert await values(JOE, "gm set", "what", character="bruno", what="heal") == ["health", "max health"]
        assert await values(JOE, "gm hurt", "who", who="") == ["everyone", "bruno", "caydrel"]
        assert await values(JOE, "gm hurt", "who", who="bruno, cay") == ["bruno, caydrel"]
        await fake.slash(KARL, "items add", item="Torch")
        assert await values(KARL, "items drop", "item", item="") == ["Torch"]

    play(story)


def test_a_crowd_still_fits_in_one_message(play):
    async def story(fake, bot):
        await set_up(fake)
        for i in range(24):
            await fake.slash(JOE, "create", name=f"Person {i} *with* a_very_long_name", player=person(500 + i, "X"))
        for name, values in [
            ("party", {}),
            ("combat start", {}),
            ("gm call", {"skill": "dodge"}),
            ("gm hurt", {"who": "everyone", "damage": "99"}),
            ("doom credits", {}),
            ("session newday", {}),
        ]:
            assert "Something went wrong" not in words(await fake.slash(JOE, name, **values)), name

    play(story)


def test_surprises_are_logged_not_shown(play, monkeypatch, caplog):
    async def story(fake, bot):
        await set_up(fake)
        monkeypatch.setattr("stevebot.art.roll_card", lambda *a: 1 / 0)
        said = await fake.slash(KARL, "roll", dice="d6")
        assert private(said) and "Something went wrong" in words(said)
        assert "ZeroDivisionError" in caplog.text

    play(story)
