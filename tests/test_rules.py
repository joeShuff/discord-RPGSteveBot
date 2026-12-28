import pytest

from stevebot import rules
from stevebot.rules import RuleError


def test_modifiers_match_the_original_table():
    table = {0: 0, 39: 0, 40: -1, 49: -1, 50: -2, 60: -3, 70: -4, 79: -4, 80: -5, 100: -5}
    assert {value: rules.modifier_for(value) for value in table} == table


@pytest.mark.parametrize(
    "result, target, outcome",
    [
        (5, 20, rules.ACE),
        (6, 20, rules.PASS),
        (20, 20, rules.PASS),
        (21, 20, rules.FAIL),
        (97, 20, rules.FAIL),
        (98, 20, rules.CRITICAL),
        (100, 20, rules.DISASTER),
        (99, 99, rules.PASS),
    ],
)
def test_outcomes(result, target, outcome):
    assert rules.outcome_of(result, target) == outcome


def test_dice_reach_both_ends():
    assert {rules.d(6) for _ in range(500)} == {1, 2, 3, 4, 5, 6}


def test_advantage_is_low_for_checks_and_high_for_initiative(monkeypatch):
    rolls = iter([70, 30, 70, 30, 10, 50, 10, 50])
    monkeypatch.setattr(rules, "d", lambda sides: next(rolls))
    assert rules.check(50, 0, rules.ADVANTAGE).natural == 30
    assert rules.check(50, 0, rules.DISADVANTAGE).natural == 70
    assert rules.initiative(60, rules.ADVANTAGE)[0] == 50
    assert rules.initiative(60, rules.DISADVANTAGE)[0] == 10


def test_checks_stay_between_1_and_100(monkeypatch):
    monkeypatch.setattr(rules, "d", lambda sides: 2)
    assert rules.check(50, -5).result == 1


def test_dice_text(monkeypatch):
    monkeypatch.setattr(rules, "d", lambda sides: sides)
    assert rules.roll_dice("2d10 + 5").total == 25
    assert rules.roll_dice("d6").total == 6
    assert rules.roll_dice("2d6+1d4-1").total == 15
    assert rules.roll_dice("7").total == 7
    assert rules.roll_dice("2d6+1d4-1").breakdown == "(6 + 6) + (4) - 1"


@pytest.mark.parametrize("text", ["", "banana", "2d", "d0", "201d6", "150d6+150d6", "2d6 3", "1d99999", "2d6++1"])
def test_bad_dice(text):
    with pytest.raises(RuleError):
        rules.roll_dice(text)


def test_stability_thresholds():
    assert rules.lost_today(80, 68) == (12, 15.0)
    assert [rules.mind_state(p) for p in (14.9, 15, 29.9, 30)] == ["stable", "unstable", "unstable", "insane"]
    assert rules.lost_today(50, 60) == (0, 0.0)
    assert rules.lost_today(0, 0) == (0, 0.0)


def test_levels():
    assert [rules.level_for(xp) for xp in (0, 69, 70, 436, 3190, 99999)] == [1, 1, 2, 5, 16, 16]
    assert rules.level_progress(99999) == (1.0, None)


def test_improving(monkeypatch):
    monkeypatch.setattr(rules, "d", lambda sides: 40)
    assert rules.improve(41).after == 41
    assert rules.improve(40).after == 80
    assert rules.improve(99, free=True).after == 100
    assert [rules.improvement_die(v) for v in (0, 30, 50, 60, 70, 85)] == [6, 5, 4, 3, 2, 1]
