"""Storage. One SQLite file, using the same tables as the original SteveBot so old saves just open."""

import json
import os
import shutil
import sqlite3
import time
from contextlib import contextmanager
from types import SimpleNamespace

NPC = "NPC"
UNDO_LIMIT = 25

# table -> column -> SQL type. Anything missing from an older file is added when it's opened.
SCHEMA = {
    "guild_game": {
        "game_created_at": "TEXT",
        "guild": "TEXT",
        "active": "INTEGER DEFAULT 0",
        "live_initiative": "INTEGER DEFAULT 0",  # 0 off, 1 rolling, 2 fighting
        "initiative_title": "TEXT DEFAULT ''",
        "initiative_message": "INTEGER",
        "initiative_channel": "INTEGER",
        "round": "INTEGER DEFAULT 0",
        "turn": "INTEGER",  # character id
        "session_no": "INTEGER DEFAULT 0",
        "day": "INTEGER DEFAULT 1",
        "doom_title": "TEXT DEFAULT ''",
        "doom_max": "INTEGER DEFAULT 0",
        "doom_now": "INTEGER DEFAULT 0",
    },
    "character": {
        "created_at": "TEXT",
        "is_active": "INTEGER DEFAULT 1",
        "character_image": "TEXT DEFAULT ''",
        "character_name": "TEXT DEFAULT 'Character'",
        "character_slug": "TEXT DEFAULT 'char'",
        "owner_id": f"TEXT DEFAULT '{NPC}'",
        "guild_id": "TEXT",
        "xp": "INTEGER DEFAULT 0",
        "level": "INTEGER DEFAULT 1",
        "strength": "INTEGER DEFAULT 50",
        "education": "INTEGER DEFAULT 50",
        "power": "INTEGER DEFAULT 50",
        "size": "INTEGER DEFAULT 50",
        "dexterity": "INTEGER DEFAULT 50",
        "constitution": "INTEGER DEFAULT 50",
        "appearance": "INTEGER DEFAULT 50",
        "intelligence": "INTEGER DEFAULT 50",
        "hitpoints_max": "INTEGER DEFAULT 20",
        "hitpoints_curr": "INTEGER DEFAULT 20",
        "stability_max": "INTEGER DEFAULT 80",
        "stability_curr": "INTEGER DEFAULT 80",
        "start_of_day_stability": "INTEGER DEFAULT 80",
        "unstable": "INTEGER DEFAULT 0",
        "insane": "INTEGER DEFAULT 0",
        "free_improvements": "INTEGER DEFAULT 0",
        "speed": "INTEGER DEFAULT 60",
        "dead": "INTEGER DEFAULT 0",
        "fate": "TEXT DEFAULT ''",
        "boss_phases": "INTEGER DEFAULT 0",  # above 0 makes this NPC a boss
    },
    "skill": {
        "character_id": "INTEGER",
        "synonyms": "TEXT",
        "skill_name": "TEXT",
        "pass_level": "INTEGER",
        "modifier": "TEXT DEFAULT 'NON'",
        "passed_prev": "INTEGER DEFAULT 0",
    },
    "character_initiative": {
        "guild": "TEXT",
        "character_id": "INTEGER",
        "init_result": "TEXT",
        "roll_result": "INTEGER",
    },
    "item": {"character_id": "INTEGER", "name": "TEXT", "quantity": "INTEGER DEFAULT 1"},
    "portrait": {"character_id": "INTEGER", "png": "BLOB"},
    "event": {
        "guild": "TEXT",
        "session_no": "INTEGER",
        "character_id": "INTEGER",
        "kind": "TEXT",
        "value": "INTEGER DEFAULT 0",
        "detail": "TEXT DEFAULT ''",
        "at": "INTEGER",
    },
    # A roll everyone was asked to make, and what they got: {character id: [word, tone, number]}
    "callout": {"guild": "TEXT", "title": "TEXT", "kind": "TEXT", "detail": "TEXT", "results": "TEXT DEFAULT '{}'"},
    "history": {"guild": "TEXT", "label": "TEXT", "snapshot": "TEXT"},
}

# What /undo puts back. Everything is found by guild, or by a character in that guild.
BY_GUILD = {
    "guild_game": "guild",
    "character": "guild_id",
    "character_initiative": "guild",
    "callout": "guild",
    "event": "guild",
}
BY_CHARACTER = ("skill", "item")


def default_path():
    """Next to bot.py if an original save is there, otherwise in the data folder."""
    if os.getenv("DB_PATH"):
        return os.environ["DB_PATH"]
    old = "steve_bot_storage.db"
    return old if os.path.isfile(old) else os.path.join("data", old)


class Store:
    def __init__(self, path):
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        existed = os.path.isfile(path) and os.path.getsize(path) > 0
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = lambda cur, row: SimpleNamespace(**{c[0]: v for c, v in zip(cur.description, row)})
        self._in_change = False
        self._migrate(path if existed else None)

    # --- plumbing -----------------------------------------------------------------------------

    def _columns(self, table):
        return {c.name for c in self.db.execute(f"PRAGMA table_info({table})")}

    def _migrate(self, existing_path):
        legacy = "character" in self.tables() and "dead" not in self._columns("character")
        if legacy and existing_path:
            backup = existing_path + ".before-2.0"
            if not os.path.exists(backup):
                shutil.copy2(existing_path, backup)

        with self.transaction():
            for table, columns in SCHEMA.items():
                body = ", ".join(f"{name} {kind}" for name, kind in columns.items())
                self.db.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY AUTOINCREMENT, {body})")
                for name in columns.keys() - self._columns(table):
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {columns[name]}")
            self.db.execute("CREATE INDEX IF NOT EXISTS event_guild ON event (guild, session_no)")
            self.db.execute("CREATE INDEX IF NOT EXISTS skill_character ON skill (character_id)")
            if legacy:
                # The original left blanks here and there, and any fight it had open is long over.
                self.db.execute("UPDATE skill SET passed_prev = 0 WHERE passed_prev IS NULL")
                self.db.execute("UPDATE skill SET modifier = 'NON' WHERE modifier IS NULL")
                self.db.execute(
                    "UPDATE character SET start_of_day_stability = stability_curr WHERE start_of_day_stability IS NULL"
                )
                for column in ("unstable", "insane", "free_improvements"):
                    self.db.execute(f"UPDATE character SET {column} = 0 WHERE {column} IS NULL")
                self.db.execute(
                    "UPDATE guild_game SET live_initiative = 0, initiative_title = '', initiative_message = NULL"
                )
                self.db.execute("DELETE FROM character_initiative")

    def tables(self):
        return {r.name for r in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def all(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def insert(self, table, **values):
        marks = ", ".join("?" * len(values))
        cur = self.db.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", list(values.values()))
        return cur.lastrowid

    def update(self, table, row_id, **values):
        sets = ", ".join(f"{name} = ?" for name in values)
        self.db.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*values.values(), row_id])

    # --- undo ---------------------------------------------------------------------------------

    @contextmanager
    def change(self, guild, label):
        """Group edits so they all happen or none do, and so /undo can take them back."""
        if self._in_change:
            yield
            return
        with self.transaction():
            self._in_change = True
            try:
                self.insert("history", guild=guild, label=label, snapshot=json.dumps(self._snapshot(guild)))
                self.db.execute(
                    "DELETE FROM history WHERE guild = ? AND id NOT IN "
                    "(SELECT id FROM history WHERE guild = ? ORDER BY id DESC LIMIT ?)",
                    (guild, guild, UNDO_LIMIT),
                )
                yield
            finally:
                self._in_change = False

    def _snapshot(self, guild):
        state = {}
        for table, column in BY_GUILD.items():
            if table == "event":  # only ever added to, so remembering where it ended is enough
                state[table] = self.one("SELECT COALESCE(MAX(id), 0) AS n FROM event").n
            else:
                state[table] = [vars(r) for r in self.all(f"SELECT * FROM {table} WHERE {column} = ?", guild)]
        for table in BY_CHARACTER:
            rows = self.all(
                f"SELECT * FROM {table} WHERE character_id IN (SELECT id FROM character WHERE guild_id = ?)", guild
            )
            state[table] = [vars(r) for r in rows]
        return state

    def undo(self, guild):
        """Put the guild back to how it was before the last change. Returns that change's label."""
        last = self.one("SELECT * FROM history WHERE guild = ? ORDER BY id DESC LIMIT 1", guild)
        if last is None:
            return None
        state = json.loads(last.snapshot)
        card = self.game(guild)
        with self.transaction():
            for table in BY_CHARACTER:
                self.db.execute(
                    f"DELETE FROM {table} WHERE character_id IN (SELECT id FROM character WHERE guild_id = ?)", (guild,)
                )
            self.db.execute("DELETE FROM event WHERE guild = ? AND id > ?", (guild, state.pop("event")))
            for table in BY_GUILD.keys() - {"event"}:
                self.db.execute(f"DELETE FROM {table} WHERE {BY_GUILD[table]} = ?", (guild,))
            for table, rows in state.items():
                for row in rows:
                    self.insert(table, **row)
            # Discord messages can't be un-posted, so keep pointing at the newest fight card.
            self.update(
                "guild_game",
                card.id,
                initiative_message=card.initiative_message,
                initiative_channel=card.initiative_channel,
            )
            self.db.execute("DELETE FROM portrait WHERE character_id NOT IN (SELECT id FROM character)")
            self.db.execute("DELETE FROM history WHERE id = ?", (last.id,))
        return last.label

    # --- lookups ------------------------------------------------------------------------------

    def game(self, guild):
        row = self.one("SELECT * FROM guild_game WHERE guild = ?", guild)
        if row is None:
            self.insert("guild_game", guild=guild, game_created_at=str(int(time.time() * 1000)), active=0)
            row = self.one("SELECT * FROM guild_game WHERE guild = ?", guild)
        return row

    def set_game(self, guild, **values):
        self.update("guild_game", self.game(guild).id, **values)

    def character(self, character_id):
        return self.one("SELECT * FROM character WHERE id = ?", character_id)

    def character_of(self, guild, owner):
        return self.one(
            "SELECT * FROM character WHERE guild_id = ? AND owner_id = ? AND is_active = 1 ORDER BY dead, id LIMIT 1",
            guild,
            str(owner),
        )

    def find_character(self, guild, text):
        text = text.strip().lower()
        for column in ("character_slug", "character_name"):
            found = self.one(
                f"SELECT * FROM character WHERE guild_id = ? AND lower({column}) = ? ORDER BY is_active DESC, id",
                guild,
                text,
            )
            if found:
                return found
        return None

    def characters(self, guild, players=True, npcs=False, inactive=False, dead=True):
        rows = self.all("SELECT * FROM character WHERE guild_id = ? ORDER BY id", guild)
        return [
            c
            for c in rows
            if (npcs if c.owner_id == NPC else players) and (inactive or c.is_active) and (dead or not c.dead)
        ]

    def skills(self, character_id):
        return self.all("SELECT * FROM skill WHERE character_id = ? ORDER BY skill_name COLLATE NOCASE", character_id)

    def items(self, character_id):
        return self.all("SELECT * FROM item WHERE character_id = ? ORDER BY name COLLATE NOCASE", character_id)

    def portrait(self, character_id):
        row = self.one("SELECT png FROM portrait WHERE character_id = ?", character_id)
        return row.png if row else None

    def set_portrait(self, character_id, png):
        with self.transaction():
            self.db.execute("DELETE FROM portrait WHERE character_id = ?", (character_id,))
            self.insert("portrait", character_id=character_id, png=png)
