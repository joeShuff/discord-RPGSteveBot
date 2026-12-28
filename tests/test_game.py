import sqlite3
from pathlib import Path

import pytest

from stevebot import art, game, rules
from stevebot.db import Store
from stevebot.rules import RuleError

G = "1"


@pytest.fixture
def store(tmp_path):
    store = Store(str(tmp_path / "save.db"))
    game.start_session(store, G)
    return store


def fixed(monkeypatch, *numbers):
    rolls = iter(numbers)
    monkeypatch.setattr(rules, "d", lambda sides: next(rolls))


def test_original_save_opens(tmp_path):
    path = tmp_path / "steve_bot_storage.db"
    old = sqlite3.connect(path)
    old.executescript((Path(__file__).parent / "legacy.sql").read_text())
    old.close()

    guild = "403277441650393099"
    store = Store(str(path))
    bruno = store.character_of(guild, 101)
    assert (bruno.character_name, bruno.xp, bruno.level, bruno.stability_curr) == ("Bruno Seymour", 436, 5, 63)
    skills = {s.skill_name: s for s in store.skills(bruno.id)}
    assert len(skills) == 30 and skills["Sewing"].pass_level == 35 and skills["Crafting"].passed_prev == 1
    assert store.game(guild).active == 1 and store.game(guild).live_initiative == 0
    assert [c.character_name for c in store.characters(guild, players=False, npcs=True)] == ["Zombie Pigman"]
    game.skill_check(store, bruno, "crafting")
    game.stability_check(store, bruno, "d4")
    assert game.create_character(store, guild, "Bruno Two").character_slug == "bruno_1"

    backup = sqlite3.connect(str(path) + ".before-2.0")
    assert backup.execute("SELECT count(*) FROM character").fetchone() == (3,)
    Store(str(path))  # opening it again is fine


def test_one_living_character_each(store):
    bruno = game.create_character(store, G, "Bruno Seymour", "5")
    with pytest.raises(RuleError):
        game.create_character(store, G, "Another", "5")
    game.kill(store, bruno, "fell")
    second = game.create_character(store, G, "Bruno Again", "5")
    assert second.character_slug == "bruno_1"
    assert store.character_of(G, "5").id == second.id


def test_finding_skills(store):
    c = game.create_character(store, G, "Bruno", "5")
    assert game.find_skill(store, c, "libraryuse").skill_name == "Library Use"
    assert game.find_skill(store, c, "alch").skill_name == "Alchemy"
    assert game.find_skill(store, c, "DEX").skill_name == "Dexterity"
    for text in ("c", "nope", ""):
        with pytest.raises(RuleError):
            game.find_skill(store, c, text)


def test_passing_marks_the_skill_only_in_a_session(store, monkeypatch):
    c = game.create_character(store, G, "Bruno", "5")
    fixed(monkeypatch, 1, 1)
    game.skill_check(store, c, "sword")
    assert game.find_skill(store, c, "sword").passed_prev == 1
    game.end_session(store, G)
    game.skill_check(store, c, "bow")
    assert game.find_skill(store, c, "bow").passed_prev == 0


def test_losing_your_mind(store, monkeypatch):
    c = game.create_character(store, G, "Bruno", "5")
    fixed(monkeypatch, 12, 99, 12, 99, 1, 1)
    r = game.stability_check(store, c, "d20")
    assert (r.lost, r.state, r.changed) == (12, "unstable", True)
    r = game.stability_check(store, r.character, "d20")
    assert (r.after, r.state, r.changed) == (56, "insane", True)
    r = game.stability_check(store, r.character, "d20")
    assert r.passed and r.after == 56
    game.new_day(store, G)
    fixed(monkeypatch, 10, 99)
    r = game.stability_check(store, store.character(c.id), "d20")
    assert r.state == "insane", "a bad day doesn't make an insane character merely unstable"


def test_boss_phases_and_kills(store, monkeypatch):
    c = game.create_character(store, G, "Bruno", "5")
    boss = game.create_character(store, G, "King", hitpoints_max=90, hitpoints_curr=90, boss_phases=3)
    assert [game.phase_of(boss, hp) for hp in (90, 61, 60, 31, 30, 1, 0)] == [1, 1, 2, 2, 3, 3, 3]
    fixed(monkeypatch, 30, 1, 99, 99, 99, 1)
    r = game.attack(store, c, "sword", boss, "d30")
    assert r.hit.new_phase == 2
    r = game.attack(store, c, "sword", r.target, "d100")
    assert r.hit is None and r.target.hitpoints_curr == 60
    r = game.attack(store, c, "sword", r.target, "d100")
    assert r.hit.downed and r.hit.amount == 60
    with pytest.raises(RuleError):
        game.attack(store, c, "sword", r.target, "5")
    given = {title: words for title, _, words in game.awards(store, G)}
    assert given["Heavy Hitter"] == "90 damage dealt" and given["Monster Slayer"] == "1 kill"


def test_xp_levels_and_free_improvements(store):
    c = game.create_character(store, G, "Bruno", "5")
    game.give_xp(store, G, [c], "170")
    c = store.character(c.id)
    assert (c.level, c.free_improvements) == (3, 4)
    name, step = game.improve_free(store, c, "sword")
    assert name == "Sword" and step.after > 35
    assert store.character(c.id).free_improvements == 3


def test_turns_skip_the_dead_and_count_rounds(store, monkeypatch):
    people = [game.create_character(store, G, name, str(i)) for i, name in enumerate("ABC")]
    zombie = game.create_character(store, G, "Zombie")
    game.start_combat(store, G, "Fight")
    fixed(monkeypatch, 40, 30, 20, 10)
    for c in [*people, zombie]:
        game.roll_initiative(store, c)
    assert (store.game(G).live_initiative, store.game(G).turn, store.game(G).round) == (game.FIGHTING, people[0].id, 1)
    game.kill(store, people[1], "tripped")
    game.hurt(store, zombie, 99)
    assert game.next_turn(store, G).character_name == "C"
    assert game.next_turn(store, G).character_name == "A"
    assert store.game(G).round == 2
    game.kill(store, people[0], "x")  # dies on their own turn
    assert game.next_turn(store, G).character_name == "C"
    assert store.game(G).round == 2
    game.next_turn(store, G)
    assert store.game(G).round == 3


def test_undo_puts_everything_back(store):
    c = game.create_character(store, G, "Bruno", "5")
    before = store._snapshot(G)
    game.hurt(store, c, 5)
    game.kill(store, c, "oops")
    game.give_item(store, c, "Torch", 2)
    assert store.undo(G) == "changing Bruno's items"
    assert store.undo(G) == "Bruno's death"
    assert store.undo(G) == "5 damage to Bruno"
    assert store._snapshot(G) == before
    assert store.undo(G) == "creating Bruno"
    assert store.characters(G) == []


def test_failed_changes_leave_nothing_behind(store):
    c = game.create_character(store, G, "Bruno", "5")
    with pytest.raises(ZeroDivisionError), store.change(G, "a bad idea"):
        game.hurt(store, c, 5)
        1 / 0  # noqa: B018
    assert store.character(c.id).hitpoints_curr == 20
    assert store.undo(G) == "creating Bruno"


def test_guilds_dont_mix(store):
    c = game.create_character(store, G, "Bruno", "5")
    other = game.create_character(store, "2", "Bruno", "5")
    game.hurt(store, other, 5)
    store.undo("2")
    assert store.character(c.id).hitpoints_curr == store.character(other.id).hitpoints_curr == 20


def test_bad_uploads_are_refused():
    with pytest.raises(ValueError):
        art.shrink_portrait(b"not a picture")
