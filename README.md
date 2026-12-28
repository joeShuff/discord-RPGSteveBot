# SteveBot

A Discord bot that runs our Minecraft RPG, a homebrew game loosely based on
[Call of Cthulhu](https://en.wikipedia.org/wiki/Call_of_Cthulhu_(role-playing_game)). It keeps the character sheets,
rolls the dice, runs the fights, slowly drives everyone insane, and ends the world when you ask it to.

![The end of the world](art/screenshots/apocalypse.gif)

## Running it

You need the bot's token from the [Discord Developer Portal](https://discord.com/developers/applications).

**With Docker**

```sh
echo "TOKEN=your-bot-token" > .env
docker compose up -d --build
```

**With Python 3.11 or newer**

```sh
pip install -r requirements.txt
echo "your-bot-token" > token.txt
python bot.py
```

To add the bot to a server, use the portal's OAuth2 URL generator with the `bot` and `applications.commands` scopes,
and give it **Manage Roles**. **Manage Messages** and **Read Message History** are only needed for `/gm clean`.
It doesn't need any privileged intents.

The bot makes two roles, **GameMaster** and **Explorer**. Anyone with GameMaster, or who can manage the server, is a GM.

### Bringing your old characters

The new bot opens the original `steve_bot_storage.db` as it is, and first saves a copy next to it ending in
`.before-2.0`. Stop the old bot, then:

- **Docker:** put the file in the `data` folder, next to `docker-compose.yml`.
- **Python:** leave it next to `bot.py`, or put it in `data`.

`DB_PATH` points the bot at a save file anywhere else.

## Playing

| | |
|---|---|
| `/create` `/me` `/portrait` | Make a character, see the sheet, give them a face |
| `/check` | d100 against a skill or stat, with advantage or disadvantage |
| `/attack` | Weapon check, then damage straight onto the target |
| `/stability` | Something horrible happened |
| `/improve` | Improve the skills you passed (the GM approves), or spend a free improvement |
| `/items` `/party` `/recap` `/roll` | What you carry, how everyone's doing, who's done the most, any dice |

<img src="art/screenshots/sheet.png" width="420"> <img src="art/screenshots/checks.png" width="420">
<img src="art/screenshots/stability.png" width="420"> <img src="art/screenshots/party.png" width="420">

## Running the game

| | |
|---|---|
| `/session start` `newday` `end` | Rolls only count during a session |
| `/combat start` | Everyone rolls with a button, then the bot tracks turns and pings whoever's up |
| `/gm npc` `set` `skill` `mark` `active` | Characters and monsters |
| `/gm hurt` `heal` `calm` `mind` `xp` `kill` `revive` | Things that happen to them. Most take several names, or `everyone` |
| `/gm call` | Ask the whole party for the same roll, on one card |
| `/gm scene` | A title card |
| `/gm undo` | Take back the last change, up to 25 times |

<img src="art/screenshots/combat.png" width="420"> <img src="art/screenshots/call.png" width="420">

## Ending the world

1. `/doom start` sets up a doomsday clock. `/doom tick` brings the moon closer.
2. `/boss spawn` brings in a boss with a health bar and phases. Players press **Attack**.
3. When the clock runs out, press **End the world**. Or don't wait, and use `/doom apocalypse`.
4. **Roll the credits** shows everyone's fate and the campaign's records.

<img src="art/screenshots/doom.png" width="420"> <img src="art/screenshots/attack.png" width="420">
<img src="art/screenshots/death.png" width="420"> <img src="art/screenshots/credits.png" width="420">

The screenshots come from the real bot talking to the pretend Discord in `tests/fake_discord.py`, drawn to look like
the Discord app.

## If you knew the old commands

| Old | New |
|---|---|
| `?check sword a` | `/check` |
| `?startinit` `?initiative` `?endinit` | `/combat start`, then buttons |
| `?xp 2d5+5 @everyone` | `/gm xp` |
| `?start` `?end` `?newday` | `/session` |
| `?today` | `/party` |
| `?set` `?skill create` `?mark` `?unmark` | `/gm set` `skill` `mark` |
| `?insane` `?unstable` | `/gm mind` |
| `?activate` `?deactivate` | `/gm active` |
| `?clean` | `/gm clean` |

## Working on it

```sh
pip install -r requirements-dev.txt
pytest
```

`rules.py` is the rules, `game.py` is what can happen, `db.py` is the save file, `art.py` draws the pictures and
`commands/` is what Discord sees. The font is [Jersey 10](https://fonts.google.com/specimen/Jersey+10), under the
[Open Font License](stevebot/assets/Jersey10-OFL.txt).
