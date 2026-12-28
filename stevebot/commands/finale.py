"""Bosses, the doomsday clock, and the end of the world."""

import asyncio
from typing import Optional

import discord
from discord import app_commands, ui
from discord.app_commands import Range, autocomplete, describe

from .. import art, game
from ..db import NPC
from ..rules import RuleError
from ..ui import (
    Card,
    Form,
    action,
    button,
    context,
    current_boss,
    find,
    mine,
    name_of,
    need_gm,
    portraits,
    suggest_character,
)
from .cards import add_boss, attack_result, boss_buttons
from .gm import GMGroup

WEAPONS = ("Axe", "Bow", "Brawl", "Crossbow", "Sword", "Throw")

# --- bosses ---------------------------------------------------------------------------------------

boss = app_commands.Group(name="boss", description="Something very big and very angry", guild_only=True)


@boss.command(description="GM only: bring in a boss")
@describe(
    name="What it's called",
    health="Hit points. Players only see the bar.",
    phases="Splits the health bar, and announces each new phase",
    speed="Its initiative die",
    entrance="What everyone reads as it arrives",
    image="A picture of it",
)
async def spawn(
    interaction: discord.Interaction,
    name: Range[str, 1, 40],
    health: Range[int, 1, 9999],
    phases: Range[int, 1, 6] = 3,
    speed: Range[int, 1, 100] = 80,
    entrance: Range[str, 0, 300] = "",
    image: Optional[discord.Attachment] = None,
):
    need_gm(interaction)
    store, guild = context(interaction)
    picture = None
    if image:
        if image.size > 10_000_000:
            raise RuleError("That picture is too big. 10 MB is the limit.")
        await interaction.response.defer()
        try:
            picture = art.shrink_portrait(await image.read())
        except ValueError:
            raise RuleError("I can't read that as a picture. Try a PNG or JPG.") from None
    made = game.create_character(
        store, guild, name, NPC, hitpoints_max=health, hitpoints_curr=health, speed=speed, boss_phases=phases
    )
    if picture:
        store.set_portrait(made.id, picture)
    card = add_boss(Card(art.PURPLE), store, made)
    card.text(f"*{discord.utils.escape_markdown(entrance)}*" if entrance else None).buttons(*boss_buttons(made))
    await card.send(interaction)


@boss.command(description="How's the boss doing?")
@describe(character="Which one, if there are several")
@autocomplete(character=suggest_character)
async def show(interaction: discord.Interaction, character: Optional[str] = None):
    store, guild = context(interaction)
    found = find(interaction, character) if character else current_boss(store, guild)
    if found is None or not found.boss_phases:
        raise RuleError("There's no boss around. Enjoy it while it lasts.")
    await add_boss(Card(art.PURPLE), store, found).buttons(*boss_buttons(found)).send(interaction)


class AttackForm(Form, title="Attack!"):
    def __init__(self, store, attacker, target):
        super().__init__()
        self.attacker, self.target = attacker, target
        known = store.skills(attacker.id)
        weapons = [s for s in known if s.skill_name in WEAPONS]
        rest = [s for s in known if s.skill_name not in WEAPONS]
        # Skills made up for this game come before the everyday ones: they might be weapons too.
        usual = {s["name"] for s in game.DEFAULT_SKILLS}
        rest.sort(key=lambda s: s.skill_name in usual)
        self.weapon = ui.Select(
            options=[
                discord.SelectOption(
                    label=s.skill_name[:100], description=f"Hits on {s.pass_level} or less", value=s.skill_name
                )
                for s in [*weapons, *rest][:25]
            ]
        )
        self.damage = ui.TextInput(placeholder="2d6+3", max_length=100)
        self.add_item(ui.Label(text="Weapon", component=self.weapon))
        self.add_item(ui.Label(text="Damage if it hits", component=self.damage))

    async def on_submit(self, interaction):
        store, _ = context(interaction)
        attacker, target = store.character(self.attacker.id), store.character(self.target.id)
        if attacker is None or target is None:
            raise RuleError("One of you isn't here any more.")
        result = game.attack(store, attacker, self.weapon.values[0], target, self.damage.value)
        await attack_result(store, attacker, result).send(interaction)


@action("attack")
async def press_attack(interaction, character_id):
    store, guild = context(interaction)
    attacker, target = mine(interaction), store.character(int(character_id))
    game.require_session(store, guild)
    if attacker.dead:
        raise RuleError(f"{name_of(attacker)} is dead. A haunting might still be possible, ask your GM.")
    if target is None or target.dead or target.hitpoints_curr <= 0:
        raise RuleError("It's already beaten!")
    if not store.skills(attacker.id):
        raise RuleError(f"{name_of(attacker)} doesn't have any skills to attack with.")
    await interaction.response.send_modal(AttackForm(store, attacker, target))


# --- the doomsday clock ---------------------------------------------------------------------------

doom = GMGroup(name="doom", description="The doomsday clock, and what happens when it runs out", guild_only=True)


def clock(store, guild):
    state = store.game(guild)
    if not state.doom_max:
        raise RuleError("The doomsday clock isn't running. Start it with `/doom start`.")
    left = state.doom_max - state.doom_now
    card = Card(art.mix(art.GOLD, art.RED, state.doom_now / state.doom_max)).picture(
        art.doom_card(state.doom_title, state.doom_now, state.doom_max),
        f"{state.doom_title}: {state.doom_now} of {state.doom_max} steps gone, {left} left",
    )
    return card


def clock_buttons(store, guild):
    state = store.game(guild)
    if state.doom_now >= state.doom_max:
        return (button("End the world (GM)", "apocalypse", "", discord.ButtonStyle.danger),)
    return ()


@doom.command(name="start", description="Start counting down to the end")
@describe(title="What's coming, as in: The moon is falling", steps="How many steps until it arrives")
async def doom_start(interaction: discord.Interaction, title: Range[str, 1, 40], steps: Range[int, 2, 20] = 10):
    store, guild = context(interaction)
    if store.game(guild).doom_max:
        raise RuleError("There's already a clock running. `/doom stop` it first.")
    game.start_doom(store, guild, title, steps)
    await clock(store, guild).send(interaction)


@doom.command(description="Bring the end closer, or push it back")
@describe(steps="How many steps. Negative pushes it back.", reason="What happened")
async def tick(interaction: discord.Interaction, steps: Range[int, -20, 20] = 1, reason: Range[str, 0, 200] = ""):
    store, guild = context(interaction)
    game.move_doom(store, guild, steps)
    card = clock(store, guild).text(f"*{discord.utils.escape_markdown(reason)}*" if reason else None)
    await card.buttons(*clock_buttons(store, guild)).send(interaction)


@doom.command(name="show", description="How long is left?")
async def doom_show(interaction: discord.Interaction):
    store, guild = context(interaction)
    await clock(store, guild).buttons(*clock_buttons(store, guild)).send(interaction)


@doom.command(name="stop", description="Call it off. The world is safe, for now.")
async def doom_stop(interaction: discord.Interaction):
    store, guild = context(interaction)
    if not store.game(guild).doom_max:
        raise RuleError("The doomsday clock isn't running.")
    game.start_doom(store, guild, "", 0)
    await Card(art.GREEN).text("### The world is safe\nFor now.").send(interaction)


@doom.command(description="End the world, right now")
async def apocalypse(interaction: discord.Interaction):
    await end_the_world(interaction)


@doom.command(name="credits", description="Roll the credits: everyone's fate, and the campaign's records")
@describe(title="Shown under THE END")
async def credits_command(interaction: discord.Interaction, title: Range[str, 0, 50] = ""):
    await roll_credits(interaction, title)


@action("apocalypse")
async def press_apocalypse(interaction, _):
    need_gm(interaction)
    await end_the_world(interaction)


@action("credits")
async def press_credits(interaction, _):
    need_gm(interaction)
    await roll_credits(interaction)


def world_title(store, interaction):
    return store.game(str(interaction.guild_id)).doom_title or interaction.guild.name


async def end_the_world(interaction):
    store, _ = context(interaction)
    await interaction.response.defer()
    title = world_title(store, interaction)
    movie = await asyncio.to_thread(art.apocalypse, title)
    card = Card(art.RED).picture(movie, "The moon falls. The world ends.", "gif")
    await card.buttons(button("Roll the credits (GM)", "credits")).send(interaction)


async def roll_credits(interaction, title=""):
    store, guild = context(interaction)
    cast = store.characters(guild, inactive=True)
    if not cast:
        raise RuleError("There's nobody to put in the credits.")
    state = store.game(guild)
    await interaction.response.defer()
    title = title or world_title(store, interaction)
    given = game.awards(store, guild)
    picture = art.credits_card(title, cast[:20], portraits(store, cast[:20]), given, state.session_no, state.day)
    fates = "; ".join(f"{c.character_name}: {c.fate or ('dead' if c.dead else 'survived')}" for c in cast)
    await Card(art.GOLD).picture(picture, f"The End. {title}. {fates}").send(interaction)
