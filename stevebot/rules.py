"""The rules of the game. Nothing in here knows about Discord or the database."""

import random
import re
from dataclasses import dataclass

STATS = {
    "strength": "STR",
    "education": "EDU",
    "power": "POW",
    "size": "SIZ",
    "dexterity": "DEX",
    "constitution": "CON",
    "intelligence": "INT",
    "appearance": "APP",
}
STAT_FOR_MODIFIER = {short: stat for stat, short in STATS.items()}

XP_FOR_LEVEL = [0, 70, 160, 270, 400, 550, 720, 910, 1120, 1350, 1600, 1870, 2160, 2470, 2820, 3190]
FREE_IMPROVEMENTS_PER_LEVEL = 2

UNSTABLE_AT = 15.0  # % of the day's starting stability lost
INSANE_AT = 30.0

ACE, PASS, FAIL, CRITICAL, DISASTER = "ace", "pass", "fail", "critical", "disaster"

NORMAL, ADVANTAGE, DISADVANTAGE = "normal", "advantage", "disadvantage"


class RuleError(ValueError):
    """Something the player typed doesn't make sense. The message is shown to them."""


def d(sides):
    return random.randint(1, sides)


# --- dice ---------------------------------------------------------------------------------------

TERM = re.compile(r"([+-]?)(?:(\d*)d(\d+)|(\d+))")
MAX_DICE = 200
MAX_NUMBER = 10_000


@dataclass
class Roll:
    text: str
    total: int
    breakdown: str

    def __str__(self):
        """How it was rolled, for Discord. Plain numbers don't need explaining."""
        return f"`{self.text}` {self.breakdown}" if "d" in self.text else ""


def roll_dice(text):
    """Roll things like `d6`, `2d10+5` or `2d6+1d4-1`."""
    clean = re.sub(r"\s+", "", text.lower())
    terms = list(TERM.finditer(clean))
    if not clean or "".join(m.group(0) for m in terms) != clean or re.search(r"\d\s+\d", text):
        raise RuleError(f"I can't read `{text[:50]}` as dice. Try something like `6d9+1`.")
    if any(not m.group(1) for m in terms[1:]):
        raise RuleError(f"`{text[:50]}` is missing a + or - somewhere.")

    dice_count = sum(int(m.group(2) or 1) for m in terms if m.group(3))
    if dice_count > MAX_DICE:
        raise RuleError(f"That's too many dice. {MAX_DICE} is the limit.")
    if any(int(n) > MAX_NUMBER for m in terms for n in (m.group(3), m.group(4)) if n):
        raise RuleError(f"Numbers can't go above {MAX_NUMBER}.")

    total, parts = 0, []
    for m in terms:
        sign = -1 if m.group(1) == "-" else 1
        if m.group(3):
            if int(m.group(3)) < 1:
                raise RuleError("A die needs at least one side.")
            rolls = [d(int(m.group(3))) for _ in range(int(m.group(2) or 1))]
            value = sum(rolls)
            shown = f"({' + '.join(map(str, rolls))})" if len(rolls) < 20 else f"({len(rolls)} dice = {value})"
        else:
            value = int(m.group(4))
            shown = str(value)
        total += sign * value
        parts.append(("- " if sign < 0 else "+ " if parts else "") + shown)
    return Roll(clean, total, " ".join(parts))


def pick(rolls, mode, low_is_good):
    if mode == NORMAL:
        return rolls[0]
    want_low = (mode == ADVANTAGE) == low_is_good
    return min(rolls) if want_low else max(rolls)


# --- checks -------------------------------------------------------------------------------------


def modifier_for(value):
    """High stats take up to 5 off a roll, and low rolls are good."""
    return -max(0, min(value // 10 - 3, 5))


@dataclass
class Check:
    target: int
    rolls: list
    natural: int
    modifier: int
    result: int
    outcome: str

    @property
    def passed(self):
        return self.outcome in (ACE, PASS)


def outcome_of(result, target):
    if result <= target / 4:
        return ACE
    if result <= target:
        return PASS
    if result == 100:
        return DISASTER
    if result >= 98:
        return CRITICAL
    return FAIL


def check(target, modifier=0, mode=NORMAL):
    rolls = [d(100)] if mode == NORMAL else [d(100), d(100)]
    natural = pick(rolls, mode, low_is_good=True)
    result = min(100, max(1, natural + modifier))
    return Check(target, rolls, natural, modifier, result, outcome_of(result, target))


def initiative(speed, mode=NORMAL):
    rolls = [d(max(1, speed))] if mode == NORMAL else [d(max(1, speed)), d(max(1, speed))]
    return pick(rolls, mode, low_is_good=False), rolls


# --- stability ----------------------------------------------------------------------------------


def lost_today(start_of_day, current):
    """Stability lost since the day began, as points and as a percentage."""
    lost = max(0, start_of_day - current)
    return lost, (100.0 * lost / start_of_day if start_of_day else 0.0)


def mind_state(percent_lost):
    if percent_lost >= INSANE_AT:
        return "insane"
    if percent_lost >= UNSTABLE_AT:
        return "unstable"
    return "stable"


# --- growing ------------------------------------------------------------------------------------


def level_for(xp):
    return max(1, sum(xp >= needed for needed in XP_FOR_LEVEL))


def level_progress(xp):
    """How far through the current level, from 0 to 1, and the XP the next one needs."""
    level = level_for(xp)
    if level == len(XP_FOR_LEVEL):
        return 1.0, None
    low, high = XP_FOR_LEVEL[level - 1], XP_FOR_LEVEL[level]
    return max(0.0, (xp - low) / (high - low)), high


def improvement_die(value):
    for floor, sides in ((85, 1), (70, 2), (60, 3), (50, 4), (30, 5)):
        if value >= floor:
            return sides
    return 6


@dataclass
class Improvement:
    before: int
    after: int
    check: int | None  # None when a free improvement was spent
    sides: int


def improve(value, free=False):
    rolled = None if free else d(100)
    sides = improvement_die(value)
    if rolled is not None and rolled < value:
        return Improvement(value, value, rolled, sides)
    return Improvement(value, min(100, value + d(sides)), rolled, sides)
