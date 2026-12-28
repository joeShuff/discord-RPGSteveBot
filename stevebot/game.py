"""What can happen in a game: every action reads and writes the store and returns what happened."""

import json
import re
import time
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from . import rules
from .db import NPC
from .rules import RuleError

DEFAULT_SKILLS = json.loads((Path(__file__).parent / "assets" / "default_skills.json").read_text())
ROLLING, FIGHTING = 1, 2


def squash(text):
    return re.sub(r"\s+", "", text).lower()


def log(store, character, kind, value=0, detail=""):
    session_no = store.game(character.guild_id).session_no
    store.insert(
        "event",
        guild=character.guild_id,
        session_no=session_no,
        character_id=character.id,
        kind=kind,
        value=value,
        detail=detail,
        at=int(time.time()),
    )


def require_session(store, guild):
    if not store.game(guild).active:
        raise RuleError("There's no session running. The GM can start one with `/session start`.")


def start_session(store, guild, number=None, day=None):
    state = store.game(guild)
    if state.active:
        raise RuleError("A session is already running.")
    with store.change(guild, "starting the session"):
        store.set_game(guild, active=1, session_no=number or state.session_no + 1, day=day or state.day)
    return store.game(guild)


def end_session(store, guild):
    require_session(store, guild)
    with store.change(guild, "ending the session"):
        if store.game(guild).live_initiative:
            end_combat(store, guild)
        store.set_game(guild, active=0)
    return store.game(guild)


# --- characters -----------------------------------------------------------------------------------


def create_character(store, guild, name, owner=NPC, **stats):
    name = " ".join(name.split())
    if not 1 <= len(name) <= 40:
        raise RuleError("Names need to be between 1 and 40 characters.")
    if owner != NPC and (existing := store.character_of(guild, owner)) and not existing.dead:
        raise RuleError(f"There's already a character here for that player: **{existing.character_name}**.")

    base = re.sub(r"[^\w-]", "", name.split()[0].lower()) or "char"
    slug, n = base, 1
    while store.find_character(guild, slug):
        slug, n = f"{base}_{n}", n + 1

    with store.change(guild, f"creating {name}"):
        character_id = store.insert(
            "character",
            created_at=str(int(time.time() * 1000)),
            character_name=name,
            character_slug=slug,
            owner_id=str(owner),
            guild_id=guild,
            **stats,
        )
        for skill in DEFAULT_SKILLS:
            store.insert(
                "skill",
                character_id=character_id,
                skill_name=skill["name"],
                synonyms=",".join(skill["synonyms"]),
                pass_level=skill["default_value"],
                modifier=skill["modifier"],
            )
    return store.character(character_id)


def find_skill(store, character, text):
    """A skill or a base stat, by name, abbreviation or unambiguous beginning."""
    wanted = squash(text)
    skills = store.skills(character.id)
    for skill in skills:
        if squash(skill.skill_name) == wanted:
            return skill
    for stat, short in {**rules.STATS, "speed": "SPD"}.items():
        if wanted in (stat, short.lower()):
            return SimpleNamespace(
                id=None, skill_name=stat.title(), pass_level=getattr(character, stat), modifier="NON", passed_prev=0
            )
    close = [
        s
        for s in skills
        if wanted in (s.synonyms or "").split(",") or (wanted and squash(s.skill_name).startswith(wanted))
    ]
    if len(close) == 1:
        return close[0]
    raise RuleError(f"{character.character_name} doesn't have a skill called `{text[:50]}`.")


def add_skill(store, guild, characters, name, value, modifier="NON"):
    name = " ".join(name.split()).title()
    if not 1 <= len(name) <= 30:
        raise RuleError("Skill names need to be between 1 and 30 characters.")
    new = [c for c in characters if squash(name) not in {squash(s.skill_name) for s in store.skills(c.id)}]
    if not new:
        raise RuleError(f"They already have a skill called **{name}**.")
    with store.change(guild, f"adding the {name} skill"):
        for c in new:
            store.insert("skill", character_id=c.id, skill_name=name, synonyms="", pass_level=value, modifier=modifier)
    return name, new


VITALS = {
    "health": "hitpoints_curr",
    "max health": "hitpoints_max",
    "stability": "stability_curr",
    "max stability": "stability_max",
}


def set_value(store, character, what, value):
    """GM override for any number on the sheet. Returns its name, the old value and the new one."""
    vital = VITALS.get(what.strip().lower())
    if vital:
        if not 0 <= value <= 9999 or (vital.endswith("max") and value < 1):
            raise RuleError("That number is out of range.")
        cap = {"hitpoints_curr": character.hitpoints_max, "stability_curr": character.stability_max}.get(vital)
        value = min(value, cap) if cap else value
        changes = {vital: value}
        if vital == "hitpoints_max":
            changes["hitpoints_curr"] = min(value, character.hitpoints_curr)
        if vital == "stability_max":
            changes["stability_curr"] = min(value, character.stability_curr)
        with store.change(character.guild_id, f"setting {character.character_name}'s {what}"):
            old = getattr(character, vital)
            store.update("character", character.id, **changes)
        return what.capitalize(), old, value

    skill = find_skill(store, character, what)
    if not 0 <= value <= 100 or (skill.skill_name == "Speed" and value < 1):
        raise RuleError("Stats and skills go from 0 to 100, and speed can't be 0.")
    with store.change(character.guild_id, f"setting {character.character_name}'s {skill.skill_name}"):
        if skill.id:
            store.update("skill", skill.id, pass_level=value)
        else:
            store.update("character", character.id, **{skill.skill_name.lower(): value})
    return skill.skill_name, skill.pass_level, value


def give_item(store, character, name, quantity):
    """Positive to give, negative to take. Returns how many they now hold."""
    name = " ".join(name.split())
    if not 1 <= len(name) <= 40:
        raise RuleError("Item names need to be between 1 and 40 characters.")
    held = next((i for i in store.items(character.id) if i.name.lower() == name.lower()), None)
    have = held.quantity if held else 0
    if have + quantity < 0 or (quantity < 0 and not held):
        raise RuleError(f"{character.character_name} only has {have} × {name}.")
    with store.change(character.guild_id, f"changing {character.character_name}'s items"):
        if not held:
            store.insert("item", character_id=character.id, name=name, quantity=quantity)
        elif have + quantity:
            store.update("item", held.id, quantity=have + quantity)
        else:
            store.db.execute("DELETE FROM item WHERE id = ?", (held.id,))
    return have + quantity


# --- rolling --------------------------------------------------------------------------------------


def skill_check(store, character, skill_text, mode=rules.NORMAL, secret=False):
    skill = find_skill(store, character, skill_text)
    stat = rules.STAT_FOR_MODIFIER.get(skill.modifier)
    modifier = rules.modifier_for(getattr(character, stat)) if stat else 0
    result = rules.check(skill.pass_level, modifier, mode)
    if store.game(character.guild_id).active and not secret:
        with store.change(character.guild_id, f"{character.character_name}'s {skill.skill_name} check"):
            if skill.id and result.passed:
                store.update("skill", skill.id, passed_prev=1)
            log(store, character, "check", result.result, result.outcome)
    return skill, result


def stability_check(store, character, damage_dice):
    """Roll against stability. Failing costs whatever the damage dice say."""
    require_session(store, character.guild_id)
    damage = rules.roll_dice(damage_dice)
    rolled = rules.d(100)
    passed = rolled < character.stability_curr
    before = character.stability_curr
    was = state_of(character)

    with store.change(character.guild_id, f"{character.character_name}'s stability check"):
        lost = 0 if passed else min(before, max(0, damage.total))
        after = before - lost
        if lost:
            _set_stability(store, character, after)
        log(store, character, "stability", lost, "pass" if passed else "fail")

    character = store.character(character.id)
    now = state_of(character)
    return SimpleNamespace(
        character=character,
        rolled=rolled,
        passed=passed,
        before=before,
        after=after,
        lost=lost,
        damage=damage,
        today=rules.lost_today(character.start_of_day_stability, after),
        state=now,
        changed=now != was,
    )


def state_of(character):
    return "insane" if character.insane else "unstable" if character.unstable else "stable"


def _set_stability(store, character, value):
    store.update("character", character.id, stability_curr=value)
    state = rules.mind_state(rules.lost_today(character.start_of_day_stability, value)[1])
    # Losing more never makes someone better, so this only ever moves them towards insane.
    if state == "insane":
        store.update("character", character.id, insane=1, unstable=0)
    elif state == "unstable" and not character.insane:
        store.update("character", character.id, unstable=1)


def set_mind(store, character, state):
    with store.change(character.guild_id, f"marking {character.character_name} {state}"):
        store.update("character", character.id, insane=int(state == "insane"), unstable=int(state == "unstable"))
    return store.character(character.id)


def calm(store, character, dice):
    roll = rules.roll_dice(dice)
    after = min(character.stability_max, character.stability_curr + max(0, roll.total))
    with store.change(character.guild_id, f"calming {character.character_name}"):
        store.update("character", character.id, stability_curr=after)
    return roll, store.character(character.id)


def new_day(store, guild):
    require_session(store, guild)
    with store.change(guild, "the new day"):
        store.set_game(guild, day=store.game(guild).day + 1)
        store.db.execute("UPDATE character SET start_of_day_stability = stability_curr WHERE guild_id = ?", (guild,))
    return store.characters(guild, dead=False)


def start_callout(store, guild, kind, detail):
    """Ask the whole party for the same roll. `detail` is a skill name, or dice for lost stability."""
    require_session(store, guild)
    party = store.characters(guild, dead=False)
    if not party:
        raise RuleError("There's nobody to roll.")
    if kind == "stability":
        detail = rules.roll_dice(detail).text
        title = "Stability check"
    else:
        detail = find_skill(store, party[0], detail).skill_name
        title = f"{detail} check"
    with store.change(guild, f"calling for a {title.lower()}"):
        return store.insert("callout", guild=guild, title=title, kind=kind, detail=detail)


def callout_rows(store, callout):
    """(character, result) for everyone it concerns. Result is None until they've rolled."""
    results = json.loads(callout.results)
    party = store.characters(callout.guild, inactive=True)
    return [(c, results.get(str(c.id))) for c in party if str(c.id) in results or (c.is_active and not c.dead)]


def answer_callout(store, callout_id, characters):
    """Roll for these characters, skipping anyone who already has."""
    callout = store.one("SELECT * FROM callout WHERE id = ?", callout_id)
    if callout is None:
        raise RuleError("That roll isn't open any more.")
    results = json.loads(callout.results)
    todo = [c for c in characters if str(c.id) not in results]
    if not todo:
        raise RuleError("Already rolled!")
    with store.change(callout.guild, f"rolls for the {callout.title.lower()}"):
        for c in todo:
            if callout.kind == "stability":
                r = stability_check(store, c, callout.detail)
                word = "HELD ON" if r.passed else f"LOST {r.lost}"
                tone = rules.PASS if r.passed else rules.FAIL
                if r.changed:
                    word, tone = r.state.upper(), rules.CRITICAL
                results[str(c.id)] = [word, tone, r.rolled]
            else:
                _, r = skill_check(store, c, callout.detail)
                word = {rules.ACE: "ACE!", rules.PASS: "PASS", rules.FAIL: "FAIL"}.get(r.outcome, "CRITICAL FAIL")
                results[str(c.id)] = [word, r.outcome, r.result]
        store.update("callout", callout_id, results=json.dumps(results))


# --- hurting and healing --------------------------------------------------------------------------


def phase_of(character, hp=None):
    """Which phase a boss is in, starting from 1."""
    hp = character.hitpoints_curr if hp is None else hp
    phases = max(1, character.boss_phases)
    if hp <= 0:
        return phases
    return min(phases, phases - -(-hp * phases // character.hitpoints_max) + 1)


def hurt(store, target, amount, by=None):
    before, after = target.hitpoints_curr, max(0, target.hitpoints_curr - max(0, amount))
    with store.change(target.guild_id, f"{before - after} damage to {target.character_name}"):
        store.update("character", target.id, hitpoints_curr=after)
        log(store, target, "hurt", before - after)
        if by:
            log(store, by, "dealt", before - after, target.character_name)
            if before > 0 and after == 0:
                log(store, by, "kill", 1, target.character_name)
    new = store.character(target.id)
    return SimpleNamespace(
        target=new,
        amount=before - after,
        downed=before > 0 and after == 0,
        new_phase=phase_of(new) if after and phase_of(new) > phase_of(target) else None,
    )


def heal(store, target, amount):
    if target.dead:
        raise RuleError(f"{target.character_name} is dead. `/gm revive` brings them back.")
    after = min(target.hitpoints_max, target.hitpoints_curr + max(0, amount))
    with store.change(target.guild_id, f"healing {target.character_name}"):
        store.update("character", target.id, hitpoints_curr=after)
    return after - target.hitpoints_curr, store.character(target.id)


def attack(store, attacker, skill_text, target, damage_dice, mode=rules.NORMAL):
    require_session(store, attacker.guild_id)
    if target.dead or (target.owner_id == NPC and target.hitpoints_curr <= 0):
        raise RuleError(f"{target.character_name} is already dead.")
    damage = rules.roll_dice(damage_dice)
    with store.change(attacker.guild_id, f"{attacker.character_name}'s attack on {target.character_name}"):
        skill, result = skill_check(store, attacker, skill_text, mode)
        hit = hurt(store, target, damage.total, by=attacker) if result.passed else None
    return SimpleNamespace(skill=skill, check=result, damage=damage, hit=hit, target=hit.target if hit else target)


def kill(store, character, fate):
    with store.change(character.guild_id, f"{character.character_name}'s death"):
        store.update("character", character.id, dead=1, hitpoints_curr=0, fate=fate)
        log(store, character, "death", 1, fate)
    return store.character(character.id)


def revive(store, character, hp):
    with store.change(character.guild_id, f"reviving {character.character_name}"):
        store.update(
            "character", character.id, dead=0, fate="", hitpoints_curr=max(1, min(hp, character.hitpoints_max))
        )
    return store.character(character.id)


# --- growing --------------------------------------------------------------------------------------


def give_xp(store, guild, characters, dice):
    require_session(store, guild)
    roll = rules.roll_dice(dice)
    gained = max(0, roll.total)
    results = []
    with store.change(guild, f"{gained} XP"):
        for c in characters:
            level = max(c.level, rules.level_for(c.xp + gained))
            free = c.free_improvements + (level - c.level) * rules.FREE_IMPROVEMENTS_PER_LEVEL
            store.update("character", c.id, xp=c.xp + gained, level=level, free_improvements=free)
            log(store, c, "xp", gained)
            results.append((c, store.character(c.id)))
    return roll, results


def improve_passed(store, character):
    """Roll to improve every skill passed since last time."""
    require_session(store, character.guild_id)
    results = []
    with store.change(character.guild_id, f"{character.character_name}'s improvements"):
        for skill in store.skills(character.id):
            if skill.passed_prev:
                step = rules.improve(skill.pass_level)
                store.update("skill", skill.id, pass_level=step.after, passed_prev=0)
                results.append((skill.skill_name, step))
    return results


def improve_free(store, character, skill_text):
    require_session(store, character.guild_id)
    if character.free_improvements < 1:
        raise RuleError("No free improvements left. Level up to get 2 more.")
    skill = find_skill(store, character, skill_text)
    if not skill.id:
        raise RuleError("Free improvements are for skills, not base stats.")
    if skill.pass_level >= 100:
        raise RuleError(f"{skill.skill_name} is already at 100.")
    step = rules.improve(skill.pass_level, free=True)
    with store.change(character.guild_id, f"{character.character_name} improving {skill.skill_name}"):
        store.update("skill", skill.id, pass_level=step.after)
        store.update("character", character.id, free_improvements=character.free_improvements - 1)
    return skill.skill_name, step


# --- combat ---------------------------------------------------------------------------------------


def can_act(character):
    if not character.is_active or character.dead:
        return False
    return character.owner_id != NPC or character.hitpoints_curr > 0


def start_combat(store, guild, title):
    require_session(store, guild)
    if store.game(guild).live_initiative:
        raise RuleError("There's already a fight going on. End it with `/combat end`.")
    with store.change(guild, "starting combat"):
        store.db.execute("DELETE FROM character_initiative WHERE guild = ?", (guild,))
        store.set_game(guild, live_initiative=ROLLING, initiative_title=title[:60], round=0, turn=None)


def combat_order(store, guild):
    """Everyone who has rolled, fastest first."""
    rows = store.all("SELECT * FROM character_initiative WHERE guild = ?", guild)
    entries = [
        SimpleNamespace(character=c, result=r.roll_result, shown=r.init_result)
        for r in rows
        if (c := store.character(r.character_id))
    ]
    return sorted(entries, key=lambda e: (-e.result, -e.character.speed, e.character.id))


def waiting_for(store, guild):
    rolled = {e.character.id for e in combat_order(store, guild)}
    return [c for c in store.characters(guild, npcs=True, dead=False) if can_act(c) and c.id not in rolled]


def roll_initiative(store, character, mode=rules.NORMAL):
    guild = character.guild_id
    if not store.game(guild).live_initiative:
        raise RuleError("There's no fight right now.")
    if not can_act(character):
        raise RuleError(f"{character.character_name} is in no state to fight.")
    if character.id not in {c.id for c in waiting_for(store, guild)}:
        raise RuleError(f"{character.character_name} has already rolled.")
    result, rolls = rules.initiative(character.speed, mode)
    other = f" ~~{rolls[1] if rolls[0] == result else rolls[0]}~~" if len(rolls) > 1 else ""
    with store.change(guild, f"{character.character_name}'s initiative"):
        store.insert(
            "character_initiative",
            guild=guild,
            character_id=character.id,
            init_result=f"d{character.speed} = {result}{other}",
            roll_result=result,
        )
        if store.game(guild).live_initiative == ROLLING and not waiting_for(store, guild):
            begin_fight(store, guild)
    return result


def begin_fight(store, guild):
    order = [e for e in combat_order(store, guild) if can_act(e.character)]
    if not order:
        raise RuleError("Nobody has rolled initiative yet.")
    with store.change(guild, "starting the first round"):
        store.set_game(guild, live_initiative=FIGHTING, round=1, turn=order[0].character.id)


def next_turn(store, guild):
    game = store.game(guild)
    if game.live_initiative != FIGHTING:
        raise RuleError("The fight hasn't started yet.")
    order = combat_order(store, guild)
    ids = [e.character.id for e in order]
    at = ids.index(game.turn) if game.turn in ids else -1
    for step in range(1, len(order) + 1):
        position = at + step
        character = order[position % len(order)].character
        if can_act(character):
            with store.change(guild, "the last turn"):
                store.set_game(guild, turn=character.id, round=game.round + position // len(order))
            return character
    raise RuleError("There's nobody left standing.")


def end_combat(store, guild):
    if not store.game(guild).live_initiative:
        raise RuleError("There's no fight right now.")
    with store.change(guild, "ending combat"):
        store.db.execute("DELETE FROM character_initiative WHERE guild = ?", (guild,))
        store.set_game(guild, live_initiative=0, initiative_title="", round=0, turn=None)


# --- the end of the world -------------------------------------------------------------------------


def start_doom(store, guild, title, steps):
    with store.change(guild, "starting the doomsday clock"):
        store.set_game(guild, doom_title=title[:60], doom_max=steps, doom_now=0)


def move_doom(store, guild, steps):
    game = store.game(guild)
    if not game.doom_max:
        raise RuleError("The doomsday clock isn't running. Start it with `/doom start`.")
    now = min(game.doom_max, max(0, game.doom_now + steps))
    with store.change(guild, "moving the doomsday clock"):
        store.set_game(guild, doom_now=now)
    return store.game(guild)


# --- looking back ---------------------------------------------------------------------------------

AWARDS = [
    # title, how it's described, event kind, detail (or None for any), count events or add up values
    ("Ace of Aces", "{} aces", "check", (rules.ACE,), "count"),
    ("Heavy Hitter", "{} damage dealt", "dealt", None, "sum"),
    ("Monster Slayer", "{} kills", "kill", None, "sum"),
    ("Punching Bag", "{} damage taken", "hurt", None, "sum"),
    ("Most Haunted", "{} stability lost", "stability", None, "sum"),
    ("Cursed Dice", "{} critical fails", "check", (rules.CRITICAL, rules.DISASTER), "count"),
    ("Busy Hands", "{} skill checks", "check", None, "count"),
]


def awards(store, guild, session_no=None):
    """Who did the most of everything, among player characters. Ties go to everyone in them."""
    events = store.all("SELECT * FROM event WHERE guild = ?", guild)
    if session_no is not None:
        events = [e for e in events if e.session_no == session_no]
    names = {c.id: c.character_name for c in store.characters(guild, inactive=True)}
    given = []
    for title, words, kind, detail, how in AWARDS:
        totals = defaultdict(int)
        for e in events:
            if e.kind == kind and e.character_id in names and (detail is None or e.detail in detail):
                totals[e.character_id] += e.value if how == "sum" else 1
        best = max(totals.values(), default=0)
        if best > 0:
            winners = [names[i] for i, total in totals.items() if total == best]
            text = words.format(best)
            given.append((title, winners, text[:-1] if best == 1 and text.endswith("s") else text))
    return given
