"""Messages that more than one command sends."""

import discord

from .. import art, game
from ..db import NPC
from ..rules import RuleError
from ..ui import Card, button, doom_of, join, name_of, owner_mention, portraits


def signed(number):
    return f"{number:+d}".replace("-", "−")


def sheet(store, character):
    _, colour = art.status_of(character)
    card = Card(colour).picture(
        art.sheet_card(character, store.skills(character.id), store.items(character.id), store.portrait(character.id)),
        f"Character sheet for {character.character_name}: level {character.level}, "
        f"health {character.hitpoints_curr} of {character.hitpoints_max}, "
        f"stability {character.stability_curr} of {character.stability_max}",
    )
    notes = [owner_mention(character) or "NPC"]
    if not character.is_active:
        notes.append("inactive")
    if character.free_improvements:
        n = character.free_improvements
        notes.append(f"{n} free improvement{'s' * (n != 1)} to spend with `/improve`")
    if character.dead and character.fate:
        notes.append(discord.utils.escape_markdown(character.fate))
    return card.small(" · ".join(notes))


def party(store, guild, card=None):
    characters = store.characters(guild)
    if not characters:
        raise RuleError("There aren't any characters yet. Players can make one with `/create`.")
    title = f"Day {store.game(guild).day}"
    alt = "; ".join(
        f"{c.character_name}: health {c.hitpoints_curr}/{c.hitpoints_max}, stability {c.stability_curr}/{c.stability_max}, "
        f"{art.status_of(c)[0].lower()}"
        for c in characters
    )
    card = card or Card(art.GOLD)
    for i in range(0, len(characters), 10):  # one picture per ten, so big parties stay readable
        some = characters[i : i + 10]
        card.picture(art.party_card(title, some, portraits(store, some)), alt)
    return card


def check_words(skill, result):
    dice = "`d100`" if len(result.rolls) == 1 else "`2d100`"
    shown = str(result.natural)
    if len(result.rolls) == 2:
        dropped = result.rolls[1] if result.rolls[0] == result.natural else result.rolls[0]
        shown += f" ~~{dropped}~~"
    if result.modifier:
        shown += f" {signed(result.modifier)} ({skill.modifier}) = **{result.result}**"
    return f"{dice} {shown}" + (" *Nice.*" if result.result == 69 else "")


def check_result(store, character, skill, result):
    word, colour = art.OUTCOMES[result.outcome]
    card = Card(colour).picture(
        art.check_card(character, skill, result),
        f"{character.character_name}'s {skill.skill_name} check: rolled {result.result}, "
        f"needed {result.target} or less. {word}",
    )
    note = check_words(skill, result)
    if not store.game(character.guild_id).active:
        note += " · no session running, so this isn't saved"
    return card.small(note)


def stability_result(r):
    colour = art.GREEN if r.passed else art.RED
    if r.changed:
        colour = art.MIND[r.state][1]
    held = "held on" if r.passed else f"lost {r.lost} stability"
    card = Card(colour).picture(
        art.stability_card(r), f"{r.character.character_name} rolled {r.rolled} against {r.before} stability and {held}"
    )
    if r.changed:
        how = "went insane" if r.state == "insane" else "became unstable"
        card.text(f"### {name_of(r.character)} {how}")
    if not r.passed:
        lost, percent = r.today
        how = f"{r.damage} = {max(0, r.damage.total)} · " if str(r.damage) else ""
        card.small(f"{how}{lost} lost today ({percent:.0f}%)")
    return card


def add_boss(card, store, boss, phase=None):
    phase = phase or game.phase_of(boss)
    state = "defeated" if boss.dead or boss.hitpoints_curr <= 0 else f"phase {phase} of {max(1, boss.boss_phases)}"
    return card.picture(
        art.boss_card(boss, phase, doom_of(store, boss.guild_id), store.portrait(boss.id)),
        f"{boss.character_name}, {state}",
    )


def boss_buttons(boss):
    if boss.dead or boss.hitpoints_curr <= 0:
        return ()
    return (button("Attack", "attack", boss.id, discord.ButtonStyle.danger),)


def hit_news(hit):
    """The headline when someone goes down or a boss changes phase."""
    target = hit.target
    if hit.downed:
        return f"### {name_of(target)} {'is defeated!' if target.owner_id == NPC else 'is down!'}"
    if hit.new_phase:
        return f"### {name_of(target)} enters phase {hit.new_phase}"
    return None


def attack_result(store, attacker, r):
    card = check_result(store, attacker, r.skill, r.check)
    if not r.hit:
        return card.text(f"**{name_of(attacker)}** misses **{name_of(r.target)}**.").buttons(*boss_button_for(r.target))
    dealt = f"**{name_of(attacker)}** hits **{name_of(r.target)}** for **{max(0, r.damage.total)}**"
    card.text(dealt).small(str(r.damage)).text(hit_news(r.hit))
    return after_hit(card, store, r.target)


def boss_button_for(target):
    return boss_buttons(target) if target.boss_phases else ()


def after_hit(card, store, target):
    if target.boss_phases:
        return add_boss(card, store, target).buttons(*boss_buttons(target))
    if target.owner_id != NPC and target.hitpoints_curr <= 0:
        card.buttons(button("They're dead (GM)", "died", target.id, discord.ButtonStyle.danger))
    return card


def hurt_result(store, guild, roll, hits):
    card = Card(art.RED)
    names = join(name_of(h.target) for h in hits)
    card.text(f"**{names}** {'takes' if len(hits) == 1 else 'take'} **{max(0, roll.total)}** damage")
    card.small(str(roll))
    for hit in hits:
        card.text(hit_news(hit))
    people = [h.target for h in hits if h.target.owner_id != NPC]
    if people:
        party_card = art.party_card("After the dust settles", people[:10], portraits(store, people[:10]))
        card.picture(party_card, "Health of everyone who was hurt")
    bosses = [h.target for h in hits if h.target.boss_phases]
    if bosses:
        add_boss(card, store, bosses[0])
    card.buttons(
        *(button(f"{p.character_name[:40]} died (GM)", "died", p.id, discord.ButtonStyle.danger) for p in people[:4] if p.hitpoints_curr <= 0),
        *(boss_buttons(bosses[0]) if bosses else ()),
    )  # fmt: skip
    return card


def callout(store, callout_id):
    row = store.one("SELECT * FROM callout WHERE id = ?", callout_id)
    if row is None:
        raise RuleError("That roll isn't open any more.")
    people = game.callout_rows(store, row)
    drawn = [(c, r[0], art.OUTCOMES[r[1]][1], r[2]) if r else (c, None, None, None) for c, r in people]
    card = Card(art.GOLD).picture(
        art.callout_card(row.title, drawn[:20], portraits(store, [c for c, _ in people[:20]])),
        "; ".join(f"{c.character_name}: {r[0].lower() if r else 'waiting'}" for c, r in people),
    )
    if any(r is None for _, r in people):
        if row.kind == "stability":
            card.small(f"Failing costs `{row.detail}` stability")
        card.buttons(
            button("Roll", "callout", callout_id, discord.ButtonStyle.primary),
            button("Roll for the rest (GM)", "callout_rest", callout_id),
        )
    return card
