"""Running the game."""

from typing import Literal, Optional

import discord
from discord import app_commands, ui
from discord.app_commands import Range, autocomplete, describe

from .. import art, game, rules
from ..db import NPC
from ..rules import RuleError
from ..ui import (
    NOT_GM,
    Card,
    Form,
    action,
    context,
    doom_of,
    find,
    is_gm,
    join,
    mine,
    name_of,
    need_gm,
    pick_many,
    suggest_character,
    suggest_characters,
    suggest_skill,
    tell,
)
from .cards import callout, hurt_result, party, sheet
from .player import DiceText

Who = Range[str, 1, 200]


class GMGroup(app_commands.Group):
    """A group of commands that only the GM can run."""

    async def interaction_check(self, interaction):
        if not is_gm(interaction):
            raise app_commands.CheckFailure(NOT_GM)
        return True


# --- sessions -------------------------------------------------------------------------------------

session = GMGroup(name="session", description="Start, stop and pace a session", guild_only=True)


@session.command(description="Start playing. Rolls count from here on.")
@describe(
    number="Which session this is, if I've lost count. The old SteveBot didn't keep track.",
    day="Which in-game day it is",
)
async def start(
    interaction: discord.Interaction,
    number: Optional[Range[int, 1, 9999]] = None,
    day: Optional[Range[int, 1, 99999]] = None,
):
    store, guild = context(interaction)
    state = game.start_session(store, guild, number, day)
    title = f"Session {state.session_no}"
    card = Card(art.GOLD).picture(art.scene_card(title, f"Day {state.day}", doom_of(store, guild)), title)
    await card.send(interaction)


@session.command(description="A new day: everyone's stability tracking starts fresh")
async def newday(interaction: discord.Interaction):
    store, guild = context(interaction)
    game.new_day(store, guild)
    day = store.game(guild).day
    card = Card(art.GOLD).picture(art.scene_card(f"Day {day}", "Good mornin'", doom_of(store, guild)), f"Day {day}")
    if store.characters(guild):
        party(store, guild, card=card)
    await card.send(interaction)


@session.command(description="Stop playing. Rolls no longer count.")
async def end(interaction: discord.Interaction):
    store, guild = context(interaction)
    state = game.end_session(store, guild)
    card = Card(art.GOLD).text(f"### That's the end of session {state.session_no}")
    given = game.awards(store, guild, state.session_no)
    lines = [f"**{award}** · {join(map(discord.utils.escape_markdown, who))} · {words}" for award, who, words in given]
    await card.text("\n".join(lines)).small("Thanks for playing!").send(interaction)


# --- characters -----------------------------------------------------------------------------------

group = GMGroup(name="gm", description="Tools for the GM", guild_only=True)


@group.command(description="Make an NPC or monster")
@describe(name="What it's called", health="Hit points", speed="Its initiative die")
async def npc(
    interaction: discord.Interaction,
    name: Range[str, 1, 40],
    health: Range[int, 1, 9999] = 20,
    speed: Range[int, 1, 100] = 60,
):
    store, guild = context(interaction)
    made = game.create_character(store, guild, name, NPC, hitpoints_max=health, hitpoints_curr=health, speed=speed)
    await sheet(store, made).send(interaction, ephemeral=True)


async def suggest_value(interaction, typed):
    vitals = [app_commands.Choice(name=v, value=v) for v in game.VITALS if typed.lower() in v]
    return [*vitals, *await suggest_skill(interaction, typed)][:25]


@group.command(name="set", description="Set any number on a character sheet")
@describe(character="Whose sheet", what="A skill, stat, health or stability", value="The new number")
@autocomplete(character=suggest_character, what=suggest_value)
async def set_command(interaction: discord.Interaction, character: str, what: str, value: Range[int, 0, 9999]):
    store, _ = context(interaction)
    who = find(interaction, character)
    name, old, new = game.set_value(store, who, what, value)
    await tell(interaction, f"**{name_of(who)}** {name}: {old} → **{new}**")


@group.command(description="Add a new skill")
@describe(who="Names, or everyone", name="The skill", value="Starting level", modifier="Stat that helps with it")
@autocomplete(who=suggest_characters)
async def skill(
    interaction: discord.Interaction,
    who: Who,
    name: Range[str, 1, 30],
    value: Range[int, 0, 70] = 10,
    modifier: Optional[Literal["STR", "EDU", "POW", "SIZ", "DEX", "CON", "INT", "APP"]] = None,
):
    store, guild = context(interaction)
    name, given = game.add_skill(store, guild, pick_many(interaction, who), name, value, modifier or "NON")
    await tell(interaction, f"**{join(map(name_of, given))}** learned **{name}** at {value}")


@group.command(description="Mark a skill as passed or not, for improving later")
@describe(character="Whose skill", skill="Which skill", passed="Whether it counts as passed")
@autocomplete(character=suggest_character, skill=suggest_skill)
async def mark(interaction: discord.Interaction, character: str, skill: str, passed: bool = True):
    store, guild = context(interaction)
    who = find(interaction, character)
    found = game.find_skill(store, who, skill)
    if not found.id:
        raise RuleError("Base stats don't get marked, only skills.")
    with store.change(guild, f"marking {found.skill_name}"):
        store.update("skill", found.id, passed_prev=int(passed))
    await tell(interaction, f"**{name_of(who)}** {found.skill_name}: {'passed' if passed else 'not passed'}")


@group.command(description="Deal damage")
@describe(who="Names, or everyone", damage="A number or dice, like 2d6")
@autocomplete(who=suggest_characters)
async def hurt(interaction: discord.Interaction, who: Who, damage: DiceText):
    store, guild = context(interaction)
    targets = pick_many(interaction, who)
    roll = rules.roll_dice(damage)
    with store.change(guild, f"{max(0, roll.total)} damage to {join(t.character_name for t in targets)}"):
        hits = [game.hurt(store, t, roll.total) for t in targets]
    await hurt_result(store, guild, roll, hits).send(interaction)


@group.command(description="Restore health")
@describe(who="Names, or everyone", amount="A number or dice, like 2d6")
@autocomplete(who=suggest_characters)
async def heal(interaction: discord.Interaction, who: Who, amount: DiceText):
    store, guild = context(interaction)
    targets = pick_many(interaction, who)
    roll = rules.roll_dice(amount)
    with store.change(guild, f"healing {join(t.character_name for t in targets)}"):
        healed = [game.heal(store, t, roll.total) for t in targets]
    lines = [f"**{name_of(c)}** +{gained} → {c.hitpoints_curr}/{c.hitpoints_max}" for gained, c in healed]
    await Card(art.GREEN).text("\n".join(lines)).small(str(roll)).send(interaction)


@group.command(description="Restore stability")
@describe(who="Names, or everyone", amount="A number or dice, like d6")
@autocomplete(who=suggest_characters)
async def calm(interaction: discord.Interaction, who: Who, amount: DiceText):
    store, guild = context(interaction)
    targets = pick_many(interaction, who)
    lines = []
    with store.change(guild, f"calming {join(t.character_name for t in targets)}"):
        for t in targets:
            _, c = game.calm(store, t, amount)
            gained = c.stability_curr - t.stability_curr
            lines.append(f"**{name_of(c)}** +{gained} → {c.stability_curr}/{c.stability_max}")
    card = Card(art.MIND["stable"][1]).text("\n".join(lines))
    await card.small("Anyone unstable or insane stays that way until `/gm mind`").send(interaction)


@group.command(description="Set someone's state of mind")
@describe(character="Who", state="How they're doing")
@autocomplete(character=suggest_character)
async def mind(interaction: discord.Interaction, character: str, state: Literal["stable", "unstable", "insane"]):
    store, _ = context(interaction)
    who = game.set_mind(store, find(interaction, character), state)
    words = {"stable": "is sane again (for now)", "unstable": "became unstable", "insane": "went insane"}[state]
    await tell(interaction, f"### {name_of(who)} {words}", colour=art.MIND[state][1])


@group.command(description="Give out XP")
@describe(amount="A number or dice, like 2d5+5. Everyone gets the same.", who="Names, or everyone")
@autocomplete(who=suggest_characters)
async def xp(interaction: discord.Interaction, amount: DiceText, who: Who = "everyone"):
    store, guild = context(interaction)
    roll, results = game.give_xp(store, guild, pick_many(interaction, who), amount)
    card = Card(art.XP_GREEN).text(f"### +{max(0, roll.total)} XP").small(str(roll))
    card.text("\n".join(f"**{name_of(new)}** {old.xp} → {new.xp}" for old, new in results))
    levelled = [new for old, new in results if new.level > old.level]
    if levelled:
        card.line().text("\n".join(f"**{name_of(c)}** is now level {c.level}!" for c in levelled))
        card.small("Every level is 2 free improvements. Spend them with `/improve`.")
    await card.send(interaction)


@group.command(description="Put a character in or out of play. Inactive ones sit out of fights.")
@describe(character="Who", playing="Whether they're in play")
@autocomplete(character=suggest_character)
async def active(interaction: discord.Interaction, character: str, playing: bool):
    store, guild = context(interaction)
    who = find(interaction, character)
    if playing and who.owner_id != NPC:
        other = store.character_of(guild, who.owner_id)
        if other and other.id != who.id and not other.dead:
            raise RuleError(f"Their player is already playing **{name_of(other)}**. Make that one inactive first.")
    with store.change(guild, f"making {who.character_name} {'active' if playing else 'inactive'}"):
        store.update("character", who.id, is_active=int(playing))
    await tell(interaction, f"**{name_of(who)}** is {'back in play' if playing else 'sitting out'}")


# --- death ----------------------------------------------------------------------------------------


async def send_death(interaction, who, fate):
    store, _ = context(interaction)
    who = game.kill(store, who, " ".join(fate.split()))
    card = Card(art.RED).picture(
        art.death_card(who, store.portrait(who.id)), f"You died. {who.character_name} {who.fate}"
    )
    await card.send(interaction)


@group.command(description="Someone dies, for good")
@describe(character="Who", fate="What happened, as in: was slain by the Ender King")
@autocomplete(character=suggest_character)
async def kill(interaction: discord.Interaction, character: str, fate: Range[str, 1, 120] = "met their end"):
    await send_death(interaction, find(interaction, character), fate)


@group.command(description="Bring someone back")
@describe(character="Who", health="How much health they come back with")
@autocomplete(character=suggest_character)
async def revive(interaction: discord.Interaction, character: str, health: Range[int, 1, 9999] = 1):
    store, _ = context(interaction)
    who = game.revive(store, find(interaction, character), health)
    await tell(
        interaction,
        f"### {name_of(who)} lives again\n{who.hitpoints_curr}/{who.hitpoints_max} health",
        colour=art.GREEN,
    )


class DeathForm(Form, title="How did it end?"):
    fate = ui.TextInput(label="They...", placeholder="was slain by the Ender King", max_length=120)

    def __init__(self, character):
        super().__init__()
        self.character = character

    async def on_submit(self, interaction):
        await send_death(interaction, self.character, self.fate.value)


@action("died")
async def press_died(interaction, character_id):
    need_gm(interaction)
    who = context(interaction)[0].character(int(character_id))
    if who is None or who.dead or who.hitpoints_curr > 0:
        raise RuleError("They're not down any more.")
    await interaction.response.send_modal(DeathForm(who))


# --- everyone at once -----------------------------------------------------------------------------


@group.command(description="Ask the whole party to roll. They each press a button.")
@describe(skill="Skill everyone rolls", stability="Or a stability check, with this much lost on a fail")
@autocomplete(skill=suggest_skill)
async def call(interaction: discord.Interaction, skill: Optional[str] = None, stability: Optional[DiceText] = None):
    if bool(skill) == bool(stability):
        raise RuleError("Pick a skill or a stability check, one or the other.")
    store, guild = context(interaction)
    made = game.start_callout(store, guild, "stability" if stability else "skill", stability or skill)
    await callout(store, made).send(interaction)


@action("callout")
async def press_callout(interaction, callout_id):
    store, _ = context(interaction)
    who = mine(interaction)
    if who.dead:
        raise RuleError(f"{name_of(who)} is past caring.")
    game.answer_callout(store, int(callout_id), [who])
    await callout(store, int(callout_id)).replace(interaction)


@action("callout_rest")
async def press_callout_rest(interaction, callout_id):
    need_gm(interaction)
    store, guild = context(interaction)
    game.answer_callout(store, int(callout_id), store.characters(guild, dead=False))
    await callout(store, int(callout_id)).replace(interaction)


@group.command(description="Show a title card")
@describe(title="The big words", subtitle="The small words")
async def scene(interaction: discord.Interaction, title: Range[str, 1, 50], subtitle: Range[str, 0, 80] = ""):
    store, guild = context(interaction)
    card = Card(art.GOLD).picture(art.scene_card(title, subtitle, doom_of(store, guild)), f"{title}. {subtitle}")
    await card.send(interaction)


# --- oops -----------------------------------------------------------------------------------------


@group.command(description="Take back the last thing that changed the game")
async def undo(interaction: discord.Interaction):
    store, guild = context(interaction)
    label = store.undo(guild)
    if label is None:
        raise RuleError("There's nothing to undo.")
    await tell(interaction, f"Undid {discord.utils.escape_markdown(label)}.")


@group.command(description="Clear SteveBot's recent messages from this channel")
@describe(messages="How many recent messages to look through")
async def clean(interaction: discord.Interaction, messages: Range[int, 1, 200] = 50):
    if not interaction.app_permissions.manage_messages or not interaction.app_permissions.read_message_history:
        raise RuleError("I need the Manage Messages and Read Message History permissions for that.")
    await interaction.response.defer(ephemeral=True)
    me = interaction.client.user
    gone = await interaction.channel.purge(
        limit=messages, check=lambda m: m.author == me, before=interaction.created_at
    )
    await tell(interaction, f"Cleared {len(gone)} message{'s' * (len(gone) != 1)}.", ephemeral=True)
