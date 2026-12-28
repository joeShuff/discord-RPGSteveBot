"""Everything shared between commands: building messages, buttons that survive restarts, who's who."""

import io
import logging
import re

import discord
from discord import app_commands, ui
from discord.utils import escape_markdown

from . import art
from .db import NPC
from .rules import RuleError

log = logging.getLogger("stevebot")

GM_ROLE = "GameMaster"
PLAYER_ROLE = "Explorer"
NO_PINGS = discord.AllowedMentions.none()
PING_USERS = discord.AllowedMentions(everyone=False, roles=False, users=True)


def name_of(character):
    return escape_markdown(character.character_name)


def join(names):
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if names else "nobody"


# --- messages -------------------------------------------------------------------------------------


class Card:
    """One message: a coloured box holding pictures, words and buttons, in the order they're added."""

    def __init__(self, colour=art.STONE_LIGHT):
        self.box = ui.Container(accent_colour=discord.Colour.from_rgb(*colour))
        self.files = []

    def picture(self, data, description, kind="png"):
        filename = f"card{len(self.files)}.{kind}"
        file = discord.File(io.BytesIO(data), filename)
        self.files.append(file)
        self.box.add_item(ui.MediaGallery(discord.MediaGalleryItem(file, description=description[:1000])))
        return self

    def text(self, words):
        if words:
            self.box.add_item(ui.TextDisplay(words[:3900]))
        return self

    def small(self, words):
        return self.text("\n".join(f"-# {line}" for line in words.splitlines()))

    def line(self):
        self.box.add_item(ui.Separator())
        return self

    def buttons(self, *buttons):
        buttons = [b for b in buttons if b]
        if buttons:
            self.box.add_item(ui.ActionRow(*buttons))
        return self

    @property
    def view(self):
        return ui.LayoutView(timeout=None).add_item(self.box)

    async def send(self, interaction, ephemeral=False, mentions=NO_PINGS):
        """Reply with this card. Returns the new message's id."""
        if interaction.response.is_done():
            message = await interaction.followup.send(
                view=self.view, files=self.files, ephemeral=ephemeral, allowed_mentions=mentions, wait=True
            )
            return message.id
        sent = await interaction.response.send_message(
            view=self.view, files=self.files, ephemeral=ephemeral, allowed_mentions=mentions
        )
        return sent.message_id

    async def replace(self, interaction):
        """Swap this card in for the one whose button was pressed."""
        await interaction.response.edit_message(view=self.view, attachments=self.files, allowed_mentions=NO_PINGS)


async def tell(interaction, words, ephemeral=False, colour=art.STONE_LIGHT):
    await Card(colour).text(words).send(interaction, ephemeral)


# --- buttons --------------------------------------------------------------------------------------

ACTIONS = {}


def action(name):
    """Register what happens when a button made with `button(..., name, arg)` is pressed."""

    def register(function):
        ACTIONS[name] = function
        return function

    return register


class Press(ui.DynamicItem[ui.Button], template=r"steve:(?P<action>[a-z_]+):(?P<arg>.*)"):
    """All of SteveBot's buttons. What they do lives in their id, so old messages keep working."""

    def __init__(self, item, action, arg):
        super().__init__(item)
        self.action, self.arg = action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(item, match["action"], match["arg"])

    async def callback(self, interaction):
        try:
            if self.action not in ACTIONS:
                raise RuleError("That button is from an older SteveBot and doesn't do anything now.")
            await ACTIONS[self.action](interaction, self.arg)
        except Exception as e:
            await explain(interaction, e)


def button(label, action, arg="", style=discord.ButtonStyle.secondary, disabled=False):
    item = ui.Button(label=label, style=style, custom_id=f"steve:{action}:{arg}", disabled=disabled)
    return Press(item, action, str(arg))


class Form(ui.Modal):
    async def on_error(self, interaction, error):
        await explain(interaction, error)


async def explain(interaction, error):
    """Tell only the person who hit the problem. Anything unexpected also goes in the log."""
    error = getattr(error, "original", error)
    if isinstance(error, RuleError):
        words = str(error)
    elif isinstance(error, app_commands.AppCommandError) and not isinstance(error, app_commands.CommandInvokeError):
        words = str(error)
    else:
        log.error("Something broke", exc_info=error)
        words = "Something went wrong on my end, sorry. The details are in the bot's log."
    try:
        await tell(interaction, words, ephemeral=True, colour=art.RED)
    except discord.HTTPException:
        log.exception("Couldn't even say sorry")


# --- who's who ------------------------------------------------------------------------------------


def context(interaction):
    return interaction.client.store, str(interaction.guild_id)


def is_gm(interaction):
    user = interaction.user
    return any(r.name == GM_ROLE for r in getattr(user, "roles", ())) or interaction.permissions.manage_guild


NOT_GM = f"That's for the GM. Ask for the **{GM_ROLE}** role if that should be you."


def need_gm(interaction):
    if not is_gm(interaction):
        raise RuleError(NOT_GM)


def mine(interaction):
    store, guild = context(interaction)
    character = store.character_of(guild, interaction.user.id)
    if character is None:
        raise RuleError("You don't have a character here yet. Make one with `/create`.")
    return character


def pick(interaction, text):
    """The named character if the GM (or its player) asks, otherwise your own."""
    if not text:
        return mine(interaction)
    store, guild = context(interaction)
    character = find(interaction, text)
    if not is_gm(interaction) and character.owner_id != str(interaction.user.id):
        raise RuleError("Only the GM can do that for other characters.")
    return character


def find(interaction, text):
    store, guild = context(interaction)
    character = store.find_character(guild, text)
    if character is None:
        raise RuleError(f"There's no character called `{text[:50]}` here.")
    return character


def pick_many(interaction, text):
    """`everyone`, or any mix of names and @mentions separated by commas or spaces."""
    store, guild = context(interaction)
    if text.strip().lower() in ("everyone", "@everyone"):
        found = store.characters(guild, dead=False)
        if not found:
            raise RuleError("There aren't any living player characters here.")
        return found
    whole = store.find_character(guild, text)
    if whole:
        return [whole]
    found = {}
    for part in filter(None, map(str.strip, text.split(",") if "," in text else text.split())):
        mention = re.fullmatch(r"<@!?(\d+)>", part)
        character = store.character_of(guild, mention[1]) if mention else store.find_character(guild, part)
        if character is None:
            raise RuleError(f"There's no character called `{part[:50]}` here.")
        found[character.id] = character
    if not found:
        raise RuleError("Say who, or `everyone`.")
    return list(found.values())


def current_boss(store, guild):
    bosses = [c for c in store.characters(guild, players=False, npcs=True, dead=False) if c.boss_phases]
    return next((b for b in reversed(bosses) if b.hitpoints_curr > 0), None)


def doom_of(store, guild):
    """How far gone the world is, from 0 to 1."""
    game = store.game(guild)
    return game.doom_now / game.doom_max if game.doom_max else 0.0


def portraits(store, characters):
    return {c.id: store.portrait(c.id) for c in characters}


# --- suggestions while typing ---------------------------------------------------------------------


def _suggest(options, typed):
    typed = typed.lower()
    return [app_commands.Choice(name=n[:100], value=v) for n, v in options if typed in n.lower()][:25]


async def suggest_character(interaction, typed):
    store, guild = context(interaction)
    found = store.characters(guild, npcs=True, inactive=is_gm(interaction))
    return _suggest([(f"{c.character_name}{' (dead)' if c.dead else ''}", c.character_slug) for c in found], typed)


async def suggest_characters(interaction, typed):
    """Like suggest_character, but keeps what's already been typed before the last comma."""
    before, comma, last = typed.rpartition(",")
    options = await suggest_character(interaction, last.strip())
    if comma:
        for o in options:
            o.name, o.value = f"{before}, {o.name}"[:100], f"{before}, {o.value}"
        return [o for o in options if len(o.value) <= 100]
    everyone = [app_commands.Choice(name="everyone", value="everyone")] if typed.lower() in "everyone" else []
    return [*everyone, *options][:25]


def _whose(interaction):
    store, guild = context(interaction)
    named = getattr(interaction.namespace, "character", None)
    if named and (is_gm(interaction)):
        return store.find_character(guild, named)
    return store.character_of(guild, interaction.user.id) or next(iter(store.characters(guild)), None)


async def suggest_skill(interaction, typed):
    character = _whose(interaction)
    if character is None:
        return []
    store, _ = context(interaction)
    options = [(f"{s.skill_name} ({s.pass_level})", s.skill_name) for s in store.skills(character.id)]
    options += [(f"{s.title()} ({getattr(character, s)})", s.title()) for s in (*art.rules.STATS, "speed")]
    return _suggest(options, typed)


async def suggest_item(interaction, typed):
    character = _whose(interaction)
    store, _ = context(interaction)
    return (
        _suggest([(f"{i.name} ({i.quantity})", i.name) for i in store.items(character.id)], typed) if character else []
    )


def owner_mention(character):
    return None if character.owner_id == NPC else f"<@{character.owner_id}>"
