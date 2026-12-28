"""Starting up and staying connected."""

import logging
import os
from pathlib import Path

import discord
from discord import app_commands

from .commands import ALL
from .db import Store, default_path
from .ui import GM_ROLE, PLAYER_ROLE, Press, explain, log


class SteveBot(discord.Client):
    def __init__(self, store):
        # Slash commands only, so none of Discord's privileged intents are needed.
        super().__init__(
            intents=discord.Intents(guilds=True),
            activity=discord.Game("Minecraft RPG"),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.store = store
        self.tree = app_commands.CommandTree(self)
        self.tree.error(explain)
        for command in ALL:
            self.tree.add_command(command)

    async def setup_hook(self):
        self.add_dynamic_items(Press)
        commands = await self.tree.sync()
        log.info("%d commands ready", len(commands))

    async def on_ready(self):
        log.info("Logged in as %s, in %d servers", self.user, len(self.guilds))
        for guild in self.guilds:
            await self.make_roles(guild)

    async def on_guild_join(self, guild):
        await self.make_roles(guild)

    async def make_roles(self, guild):
        for name, colour in ((GM_ROLE, 0xFF9000), (PLAYER_ROLE, 0x009929)):
            if discord.utils.get(guild.roles, name=name):
                continue
            try:
                await guild.create_role(name=name, colour=discord.Colour(colour), reason="Used by SteveBot")
            except discord.HTTPException as e:
                log.warning("Couldn't make the %s role in %s, please make it by hand: %s", name, guild.name, e)


def find_token():
    token = os.getenv("TOKEN", "")
    if not token and Path("token.txt").is_file():
        token = Path("token.txt").read_text()
    if not token.strip():
        raise SystemExit("No bot token. Set the TOKEN environment variable, or put it in a file called token.txt.")
    return token.strip()


def main():
    discord.utils.setup_logging(level=logging.INFO)
    token = find_token()
    path = default_path()
    log.info("Using the save file at %s", os.path.abspath(path))
    try:
        SteveBot(Store(path)).run(token, log_handler=None)
    except discord.LoginFailure:
        raise SystemExit("Discord didn't accept that token. Get a new one from the Developer Portal.") from None
