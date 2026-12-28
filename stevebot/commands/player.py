"""What players can do. The GM can use all of these for any character."""

from typing import Literal, Optional

import discord
from discord import app_commands
from discord.app_commands import Range, autocomplete, describe

from .. import art, game, rules
from ..db import NPC
from ..rules import RuleError
from ..ui import (
    Card,
    action,
    button,
    context,
    current_boss,
    find,
    is_gm,
    join,
    name_of,
    need_gm,
    pick,
    suggest_character,
    suggest_item,
    suggest_skill,
    tell,
)
from .cards import attack_result, check_result, party, sheet, stability_result

Mode = Literal["advantage", "disadvantage"]
DiceText = Range[str, 1, 100]


@app_commands.command(description="Make your character. GMs make an NPC, unless they pick a player.")
@describe(name="Their full name", player="GM only: whose character this is")
async def create(interaction: discord.Interaction, name: Range[str, 1, 40], player: Optional[discord.Member] = None):
    store, guild = context(interaction)
    if player and player != interaction.user:
        need_gm(interaction)
    owner = player.id if player else NPC if is_gm(interaction) else interaction.user.id
    character = game.create_character(store, guild, name, owner)
    card = sheet(store, character)
    kind = "NPC" if owner == NPC else "character"
    card.small(f"New {kind}! In commands they're `{character.character_slug}`.")
    await card.send(interaction)


@app_commands.command(description="Your character sheet")
@describe(character="GM only: whose sheet to look at", private="Only show it to you")
@autocomplete(character=suggest_character)
async def me(interaction: discord.Interaction, character: Optional[str] = None, private: bool = False):
    store, _ = context(interaction)
    who = pick(interaction, character)
    await sheet(store, who).send(interaction, ephemeral=private or who.owner_id == NPC)


@app_commands.command(description="Give your character a face")
@describe(image="Any picture. It gets cropped to a square.", character="GM only: whose portrait to change")
@autocomplete(character=suggest_character)
async def portrait(interaction: discord.Interaction, image: discord.Attachment, character: Optional[str] = None):
    store, _ = context(interaction)
    who = pick(interaction, character)
    if image.size > 10_000_000:
        raise RuleError("That picture is too big. 10 MB is the limit.")
    await interaction.response.defer()
    try:
        store.set_portrait(who.id, art.shrink_portrait(await image.read()))
    except ValueError:
        raise RuleError("I can't read that as a picture. Try a PNG or JPG.") from None
    await sheet(store, who).send(interaction)


@app_commands.command(description="How is everyone holding up?")
async def party_command(interaction: discord.Interaction):
    store, guild = context(interaction)
    await party(store, guild).send(interaction)


party_command.name = "party"


@app_commands.command(description="Roll a d100 against a skill or stat")
@describe(
    skill="Skill or stat to roll",
    mode="Roll twice and keep the better or worse one",
    character="GM only: who is rolling",
    secret="Only you see it, and it doesn't count towards improving",
)
@autocomplete(skill=suggest_skill, character=suggest_character)
async def check(
    interaction: discord.Interaction,
    skill: str,
    mode: Optional[Mode] = None,
    character: Optional[str] = None,
    secret: bool = False,
):
    store, _ = context(interaction)
    who = pick(interaction, character)
    found, result = game.skill_check(store, who, skill, mode or rules.NORMAL, secret)
    await check_result(store, who, found, result).send(interaction, ephemeral=secret)


@app_commands.command(description="Attack! Rolls the weapon skill, and damage if you hit")
@describe(
    weapon="Skill to attack with",
    damage="Damage dice, like 2d6+3",
    target="Who to hit. Leave empty for the boss.",
    mode="Roll twice and keep the better or worse one",
    character="GM only: who is attacking",
)
@autocomplete(weapon=suggest_skill, target=suggest_character, character=suggest_character)
async def attack(
    interaction: discord.Interaction,
    weapon: str,
    damage: DiceText,
    target: Optional[str] = None,
    mode: Optional[Mode] = None,
    character: Optional[str] = None,
):
    store, _ = context(interaction)
    who = pick(interaction, character)
    result = game.attack(store, who, weapon, choose_target(interaction, target), damage, mode or rules.NORMAL)
    await attack_result(store, who, result).send(interaction)


def choose_target(interaction, target):
    if target:
        return find(interaction, target)
    boss = current_boss(*context(interaction))
    if boss is None:
        raise RuleError("There's no boss to hit, so pick a target.")
    return boss


@app_commands.command(description="Something horrible happened. Can you keep it together?")
@describe(damage="Stability lost if you fail, like d6", character="GM only: who is checking")
@autocomplete(character=suggest_character)
async def stability(interaction: discord.Interaction, damage: DiceText, character: Optional[str] = None):
    store, _ = context(interaction)
    result = game.stability_check(store, pick(interaction, character), damage)
    await stability_result(result).send(interaction)


@app_commands.command(description="Roll any dice")
@describe(dice="Like 6d9+1 or 2d6+1d4", secret="Only you see it")
async def roll(interaction: discord.Interaction, dice: DiceText, secret: bool = False):
    result = rules.roll_dice(dice)
    who = interaction.user.display_name
    card = Card((86, 134, 236)).picture(art.roll_card(who, result), f"{who} rolled {result.text}: {result.total}")
    await card.send(interaction, ephemeral=secret)


# --- improving ------------------------------------------------------------------------------------


@app_commands.command(description="Improve the skills you've passed, or spend a free improvement on one")
@describe(skill="Spend a free improvement on this skill. Leave empty to roll for every skill you passed.")
@autocomplete(skill=suggest_skill)
async def improve(interaction: discord.Interaction, skill: Optional[str] = None):
    store, guild = context(interaction)
    who = pick(interaction, None)
    if skill:
        name, step = game.improve_free(store, who, skill)
        left = who.free_improvements - 1
        card = Card(art.XP_GREEN).text(f"### {name_of(who)} improved {name}\n{describe_step(step)}")
        await card.small(f"{left} free improvement{'s' * (left != 1)} left").send(interaction)
        return

    game.require_session(store, guild)
    passed = [s.skill_name for s in store.skills(who.id) if s.passed_prev]
    if not passed:
        raise RuleError("You haven't passed any skill checks since you last improved.")
    card = Card(art.GOLD).text(f"### {name_of(who)} wants to improve\n{join(passed)}")
    card.small("Waiting for the GM").buttons(
        button("Approve", "improve_yes", who.id, discord.ButtonStyle.success),
        button("Not yet", "improve_no", who.id),
    )
    await card.send(interaction)


def describe_step(step):
    die = f"d{step.sides}"
    if step.check is None:
        return f"{step.before} → **{step.after}** ({die})"
    if step.after == step.before:
        return f"stays at {step.before} (rolled {step.check}, needed {step.before} or more)"
    return f"{step.before} → **{step.after}** (rolled {step.check}, then {die})"


@action("improve_yes")
async def approve(interaction, character_id):
    need_gm(interaction)
    store, _ = context(interaction)
    who = store.character(int(character_id))
    results = game.improve_passed(store, who) if who else []
    if not results:
        raise RuleError("There's nothing left to improve. They may have done it already.")
    better = sum(step.after > step.before for _, step in results)
    card = Card(art.XP_GREEN if better else art.STONE_LIGHT)
    card.text(f"### {name_of(who)} improved {better} of {len(results)} skill{'s' * (len(results) != 1)}")
    card.text("\n".join(f"**{name}** {describe_step(step)}" for name, step in results))
    await card.replace(interaction)


@action("improve_no")
async def deny(interaction, character_id):
    need_gm(interaction)
    store, _ = context(interaction)
    who = store.character(int(character_id))
    if who is None:
        raise RuleError("That character is gone.")
    card = Card().text(f"### {name_of(who)} wants to improve\nNot yet. Passed skills are kept for next time.")
    await card.replace(interaction)


# --- everything else ------------------------------------------------------------------------------

items = app_commands.Group(name="items", description="What your character is carrying", guild_only=True)


@items.command(name="add", description="Pick something up")
@describe(item="What it is", quantity="How many", character="GM only: who gets it")
@autocomplete(character=suggest_character)
async def items_add(
    interaction: discord.Interaction,
    item: Range[str, 1, 40],
    quantity: Range[int, 1, 9999] = 1,
    character: Optional[str] = None,
):
    store, _ = context(interaction)
    who = pick(interaction, character)
    now = game.give_item(store, who, item, quantity)
    await tell(interaction, f"**{name_of(who)}** picked up {quantity} × **{item}** and now has {now}.")


@items.command(name="drop", description="Use, lose or drop something")
@describe(item="What it is", quantity="How many", character="GM only: who loses it")
@autocomplete(item=suggest_item, character=suggest_character)
async def items_drop(
    interaction: discord.Interaction,
    item: Range[str, 1, 40],
    quantity: Range[int, 1, 9999] = 1,
    character: Optional[str] = None,
):
    store, _ = context(interaction)
    who = pick(interaction, character)
    now = game.give_item(store, who, item, -quantity)
    await tell(interaction, f"**{name_of(who)}** used {quantity} × **{item}** and has {now or 'none'} left.")


@app_commands.command(description="Who's done the most this session, or ever")
@describe(whole_campaign="Count every session instead of only this one")
async def recap(interaction: discord.Interaction, whole_campaign: bool = False):
    store, guild = context(interaction)
    session_no = None if whole_campaign else store.game(guild).session_no
    given = game.awards(store, guild, session_no)
    if not given:
        raise RuleError("Nothing has happened yet. Roll something first!")
    title = "The campaign so far" if whole_campaign else f"Session {session_no} so far"
    lines = [f"**{award}** · {join(map(discord.utils.escape_markdown, who))} · {words}" for award, who, words in given]
    await Card(art.GOLD).text(f"### {title}").text("\n".join(lines)).send(interaction)


PLAYER_HELP = """\
`/create` your character, `/me` for the sheet, `/portrait` for a face
`/check` a skill or stat, `/attack` the boss, `/roll` any dice
`/stability` when something horrible happens
`/improve` the skills you passed, or spend a free level-up improvement
`/items` you're carrying, `/party` health, `/recap` highlights
In a fight, press **Roll initiative**, then **End turn** when you're done."""

GM_HELP = """\
**Session** `/session start`, `newday`, `end`
**Fights** `/combat start`, then the buttons. `/boss spawn` for something big
**Characters** `/gm npc`, `set`, `hurt`, `heal`, `calm`, `xp`, `skill`, `kill`, `revive`
**Everyone at once** `/gm call` asks the whole party for the same roll
**Atmosphere** `/gm scene` title cards, `/doom` for the doomsday clock and the end of the world
**Oops** `/gm undo` takes back the last thing, up to 25 times"""


@app_commands.command(description="What SteveBot can do")
async def help_command(interaction: discord.Interaction):
    card = Card(art.GOLD).text("### Playing").text(PLAYER_HELP)
    if is_gm(interaction):
        card.line().text("### Running the game").text(GM_HELP)
    await card.send(interaction, ephemeral=True)


help_command.name = "help"

COMMANDS = [create, me, portrait, party_command, check, attack, stability, roll, improve, items, recap, help_command]
for command in COMMANDS:
    command.guild_only = True
