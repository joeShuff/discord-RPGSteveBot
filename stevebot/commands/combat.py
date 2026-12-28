"""Initiative and turns. There's one fight card at a time, and it moves to the bottom every turn."""

from typing import Optional

import discord
from discord import app_commands
from discord.app_commands import Range, autocomplete, describe

from .. import art, game, rules
from ..rules import RuleError
from ..ui import (
    PING_USERS,
    Card,
    action,
    button,
    context,
    is_gm,
    log,
    mine,
    name_of,
    need_gm,
    owner_mention,
    pick,
    portraits,
    suggest_character,
    tell,
)
from .player import Mode

group = app_commands.Group(name="combat", description="Fights, initiative and turns", guild_only=True)


def fight_card(store, guild):
    state = store.game(guild)
    order, waiting = game.combat_order(store, guild), game.waiting_for(store, guild)
    everyone = [*(e.character for e in order), *waiting]
    if not everyone:
        raise RuleError("There's nobody here to fight.")
    fighting = state.live_initiative == game.FIGHTING
    card = Card(art.RED if fighting else art.GOLD)

    shown_order, shown_waiting = order[:20], waiting[: max(0, 20 - len(order))]
    alt = "Turn order: " + ", ".join(f"{e.character.character_name} {e.result}" for e in order)
    card.picture(
        art.combat_card(state.initiative_title, shown_order, shown_waiting, state.turn, state.round, portraits(store, everyone[:20])),
        alt + (f". Still to roll: {', '.join(c.character_name for c in waiting)}" if waiting else ""),
    )  # fmt: skip
    if fighting:
        current = store.character(state.turn)
        mention = owner_mention(current)
        card.text(f"{mention + ', ' if mention else ''}**{name_of(current)}** is up!")
        card.buttons(
            button("End turn", "turn", state.turn, discord.ButtonStyle.primary),
            button("Roll late", "initiative", rules.NORMAL) if waiting else None,
            button("End fight (GM)", "combat_end", state.round),
        )
    else:
        card.buttons(
            button("Roll initiative", "initiative", rules.NORMAL, discord.ButtonStyle.primary),
            button("Advantage", "initiative", rules.ADVANTAGE),
            button("Disadvantage", "initiative", rules.DISADVANTAGE),
        )
        card.buttons(button("Roll for the rest (GM)", "initiative_rest"), button("Start now (GM)", "combat_begin"))
    return card


async def repost(interaction):
    """Send a fresh fight card and tidy the old one away."""
    store, guild = context(interaction)
    old = store.game(guild)
    message_id = await fight_card(store, guild).send(interaction, mentions=PING_USERS)
    store.set_game(guild, initiative_message=message_id, initiative_channel=interaction.channel_id)
    await remove_card(interaction.client, guild, old)


async def remove_card(client, guild, state):
    if not state.initiative_message or not state.initiative_channel:
        return
    channel = client.get_partial_messageable(state.initiative_channel, guild_id=int(guild))
    try:
        await channel.get_partial_message(state.initiative_message).delete()
    except discord.HTTPException as e:
        log.info("Couldn't remove the old fight card: %s", e)


async def update(interaction, before):
    """After a roll: redraw in place, or bring the card down if the fight just began."""
    store, guild = context(interaction)
    if store.game(guild).live_initiative != before:
        await repost(interaction)
    else:
        await fight_card(store, guild).replace(interaction)


@group.command(description="Start a fight and ask everyone for initiative")
@describe(title="What's this fight called?")
async def start(interaction: discord.Interaction, title: Range[str, 1, 60] = "Combat"):
    need_gm(interaction)
    store, guild = context(interaction)
    game.require_session(store, guild)
    if not store.characters(guild, npcs=True, dead=False):
        raise RuleError("There's nobody here to fight.")
    game.start_combat(store, guild, title)
    await repost(interaction)


@group.command(description="Roll initiative for yourself, or as the GM for anyone")
@describe(mode="Roll twice and keep the better or worse one", character="GM only: who is rolling")
@autocomplete(character=suggest_character)
async def roll(interaction: discord.Interaction, mode: Optional[Mode] = None, character: Optional[str] = None):
    game.roll_initiative(context(interaction)[0], pick(interaction, character), mode or rules.NORMAL)
    await repost(interaction)


@group.command(name="next", description="Move on to the next turn")
async def next_command(interaction: discord.Interaction):
    await advance(interaction)


@group.command(description="Bring the fight card back to the bottom of the chat")
async def show(interaction: discord.Interaction):
    store, guild = context(interaction)
    if not store.game(guild).live_initiative:
        raise RuleError("There's no fight right now.")
    await repost(interaction)


@group.command(description="End the fight")
async def end(interaction: discord.Interaction):
    await finish(interaction)


async def advance(interaction):
    store, guild = context(interaction)
    current = store.game(guild).turn
    acting = store.character(current) if current else None
    if not is_gm(interaction) and (acting is None or acting.owner_id != str(interaction.user.id)):
        raise RuleError("It's not your turn.")
    game.next_turn(store, guild)
    await repost(interaction)


async def finish(interaction):
    need_gm(interaction)
    store, guild = context(interaction)
    state = store.game(guild)
    game.end_combat(store, guild)
    rounds = f" after {state.round} round{'s' * (state.round != 1)}" if state.round else ""
    title = discord.utils.escape_markdown(state.initiative_title or "Combat")
    await tell(interaction, f"### {title} is over{rounds}")
    await remove_card(interaction.client, guild, state)


@action("initiative")
async def press_roll(interaction, mode):
    store, guild = context(interaction)
    before = store.game(guild).live_initiative
    game.roll_initiative(store, mine(interaction), mode)
    await update(interaction, before)


@action("initiative_rest")
async def press_rest(interaction, _):
    need_gm(interaction)
    store, guild = context(interaction)
    before = store.game(guild).live_initiative
    if not before:
        raise RuleError("That fight is over.")
    with store.change(guild, "everyone else's initiative"):
        for character in game.waiting_for(store, guild):
            game.roll_initiative(store, character)
    await update(interaction, before)


@action("combat_begin")
async def press_begin(interaction, _):
    need_gm(interaction)
    store, guild = context(interaction)
    if store.game(guild).live_initiative != game.ROLLING:
        raise RuleError("That fight has already started.")
    game.begin_fight(store, guild)
    await repost(interaction)


@action("turn")
async def press_turn(interaction, character_id):
    store, guild = context(interaction)
    # Two people pressing at once shouldn't skip somebody.
    if str(store.game(guild).turn) != character_id:
        raise RuleError("That turn is already over.")
    await advance(interaction)


@action("combat_end")
async def press_end(interaction, _):
    await finish(interaction)
