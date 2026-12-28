"""A tiny pretend Discord, just big enough for the real bot to log in, take commands and send messages."""

import asyncio
import io
import itertools
import json
import re
from types import SimpleNamespace

import discord
from aiohttp import web
from yarl import URL

APP, GUILD, CHANNEL = 731917492498333767, 1000, 2000
GM_ROLE_ID, PLAYER_ROLE_ID = 3000, 3001
STRING, INTEGER, BOOLEAN, USER, ATTACHMENT = 3, 4, 5, 6, 11


def reply(data, status=200):
    # discord.py only reads JSON when the content type is exactly this, with no charset
    return web.Response(body=json.dumps(data).encode(), status=status, headers={"Content-Type": "application/json"})


def person(user_id, name, roles=(), permissions=0):
    return SimpleNamespace(id=user_id, name=name, roles=list(roles), permissions=permissions)


class FakeDiscord:
    def __init__(self, port=0):
        self.port = port
        self.ids = itertools.count(10_000)
        self.messages = {}  # id -> message, in the order they were sent
        self.files = {}  # url -> bytes
        self.commands = {}
        self.roles = [{"id": str(GUILD), "name": "@everyone", "permissions": "0", "position": 0}]
        self.pending = {}  # interaction token -> what's happening with it
        self.deleted = []
        self.ws = None
        self.ready = asyncio.Event()

    async def start(self):
        app = web.Application(client_max_size=50_000_000)
        app.router.add_get("/gateway", self.gateway)
        app.router.add_get("/cdn/{name:.*}", self.cdn)
        app.router.add_route("*", "/api/{path:.*}", self.api)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", self.port)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]
        self.real = discord.http.Route.BASE, discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY
        discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY = URL(f"ws://127.0.0.1:{self.port}/gateway")
        discord.http.Route.BASE = f"http://127.0.0.1:{self.port}/api"

    async def stop(self):
        discord.http.Route.BASE, discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY = self.real
        await self.runner.cleanup()

    # --- what the bot talks to ------------------------------------------------------------------

    async def cdn(self, request):
        return web.Response(body=self.files[request.path])

    async def gateway(self, request):
        self.ws = ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"op": 10, "d": {"heartbeat_interval": 40000}, "s": None, "t": None})
        async for message in ws:
            data = json.loads(message.data)
            if data["op"] == 1:
                await ws.send_json({"op": 11, "d": None, "s": None, "t": None})
            elif data["op"] == 2:
                await self.emit("READY", {
                    "v": 10, "user": self.bot_user(), "guilds": [{"id": str(GUILD), "unavailable": True}],
                    "session_id": "x", "resume_gateway_url": f"ws://127.0.0.1:{self.port}/gateway",
                    "application": {"id": str(APP), "flags": 0},
                })  # fmt: skip
                await self.emit("GUILD_CREATE", self.guild())
                self.ready.set()
        return ws

    async def emit(self, event, data):
        await self.ws.send_json({"op": 0, "t": event, "s": next(self.ids), "d": data})

    @staticmethod
    def bot_user():
        return {"id": str(APP), "username": "SteveBot", "discriminator": "0", "avatar": None, "bot": True}

    def guild(self):
        channel = {"id": str(CHANNEL), "type": 0, "name": "the-end-times", "position": 0, "permission_overwrites": []}
        return {
            "id": str(GUILD), "name": "Test Server", "owner_id": "1", "roles": self.roles, "channels": [channel],
            "members": [{"user": self.bot_user(), "roles": [], "joined_at": "2021-01-01T00:00:00+00:00", "deaf": False, "mute": False, "flags": 0}],
            "emojis": [], "features": [], "threads": [], "stickers": [], "member_count": 6, "verification_level": 0,
            "default_message_notifications": 0, "explicit_content_filter": 0, "mfa_level": 0, "nsfw_level": 0,
            "system_channel_flags": 0, "premium_tier": 0, "preferred_locale": "en-GB", "afk_timeout": 300,
            "large": False, "unavailable": False, "voice_states": [], "presences": [], "stage_instances": [],
        }  # fmt: skip

    async def read(self, request):
        if not request.content_type.startswith("multipart/"):
            return (await request.json() if request.can_read_body else {}), {}
        payload, files = {}, {}
        async for part in await request.multipart():
            if part.name == "payload_json":
                payload = json.loads(await part.text())
            else:
                files[part.filename] = bytes(await part.read())
        return payload, files

    def store(self, payload, files, message_id=None, ephemeral=False, author=None):
        """Save a message, checking the things real Discord would refuse."""
        old = self.messages.get(message_id, {})
        message_id = message_id or str(next(self.ids))
        flags = payload.get("flags", old.get("flags", 0)) | (64 if ephemeral else 0)
        components = json.loads(json.dumps(payload.get("components", old.get("components", []))))
        attachments = [a for a in old.get("attachments", []) if not files]
        for name, data in files.items():
            url = f"/cdn/{message_id}/{next(self.ids)}/{name}"
            self.files[url] = data
            full = f"http://127.0.0.1:{self.port}{url}"
            attachments.append(
                {"id": str(next(self.ids)), "filename": name, "size": len(data), "url": full, "proxy_url": full}
            )
        by_name = {a["filename"]: a["url"] for a in attachments}

        ids, texts, count = set(), 0, 0
        for c in walk(components):
            count += 1
            texts += len(c.get("content", ""))
            if c["type"] == 10:
                assert c["content"], "Discord refuses empty text"
            if c.get("custom_id"):
                assert c["custom_id"] not in ids, "Discord refuses duplicate button ids"
                assert len(c["custom_id"]) <= 100 and len(c.get("label") or "") <= 80
                ids.add(c["custom_id"])
            for item in c.get("items", []):
                url = item["media"]["url"]
                if url.startswith("attachment://"):
                    item["media"] = {"url": by_name[url.removeprefix("attachment://")]}
        assert count <= 40 and texts <= 4000, "Discord refuses messages this big"
        message = {
            "id": message_id, "channel_id": str(CHANNEL), "author": self.bot_user(), "content": payload.get("content") or "",
            "timestamp": "2026-12-27T20:00:00+00:00", "edited_timestamp": None, "tts": False, "mention_everyone": False,
            "mentions": [], "mention_roles": [], "attachments": attachments, "embeds": [], "pinned": False, "type": 0,
            "flags": flags, "components": components, "allowed_mentions": payload.get("allowed_mentions"),
            "used": author or old.get("used"),
        }  # fmt: skip
        self.messages[message_id] = message
        return message

    async def api(self, request):
        path, method = request.match_info["path"].split("/"), request.method
        if path[0] == "users" or path[:2] == ["applications", "@me"] or path[:2] == ["oauth2", "applications"]:
            me = {
                **self.bot_user(),
                "name": "SteveBot",
                "description": "",
                "bot_public": True,
                "bot_require_code_grant": False,
            }
            return reply({**me, "icon": None, "owner": self.bot_user(), "summary": "", "verify_key": "", "flags": 0})
        if path[0] == "gateway":
            limit = {"total": 1000, "remaining": 1000, "reset_after": 0, "max_concurrency": 1}
            return reply({"url": f"ws://127.0.0.1:{self.port}/gateway", "shards": 1, "session_start_limit": limit})
        payload, files = await self.read(request)
        if path[0] == "applications" and path[2] == "commands":
            for described in [*payload, *(o for c in payload for o in options_of(c))]:
                assert 1 <= len(described["description"]) <= 100, described["name"]
                assert re.fullmatch(r"[a-z_-]{1,32}", described["name"])
            self.commands = {c["name"]: c for c in payload}
            made = [{**c, "id": str(next(self.ids)), "application_id": str(APP), "version": "1"} for c in payload]
            return reply(made)
        if path[0] == "guilds" and path[2] == "roles":
            role_id = {"GameMaster": GM_ROLE_ID, "Explorer": PLAYER_ROLE_ID}[payload["name"]]
            role = {"id": str(role_id), "permissions": "0", "position": 1, **payload}
            self.roles.append(role)
            await self.emit("GUILD_ROLE_CREATE", {"guild_id": str(GUILD), "role": role})
            return reply(role)
        if path[0] == "interactions":
            return self.callback(path[2], payload, files)
        if path[0] == "webhooks":
            return self.webhook(method, path[2], payload, files)
        if path[0] == "channels" and method == "DELETE":
            self.deleted.append(path[3])
            if self.messages.pop(path[3], None) is None:
                return reply({"code": 10008, "message": "Unknown Message"}, status=404)
            return web.Response(status=204)
        raise AssertionError(f"The bot asked for something this fake doesn't do: {method} {'/'.join(path)}")

    def callback(self, token, payload, files):
        state, kind, data = self.pending[token], payload["type"], payload.get("data") or {}
        assert state.kind is None, "Discord only takes one response"
        state.kind, message = kind, None
        if kind == 4:
            message = self.store(data, files, ephemeral=bool(data.get("flags", 0) & 64), author=state.used)
        elif kind == 7:
            message = self.store(data, files, state.message_id)
        elif kind == 8:
            state.result = data["choices"]
        elif kind == 9:
            state.result = data
        elif kind == 5:
            state.deferred = True
        if message:
            state.result = message
        if kind not in (5, 6):
            state.done.set()
        resource = {"type": kind, **({"message": message} if message else {})}
        info = {"id": "1", "type": state.type, "response_message_id": message["id"] if message else None}
        return reply({"interaction": info, "resource": resource})

    def webhook(self, method, token, payload, files):
        state = self.pending[token]
        if method != "POST":
            raise AssertionError(f"unexpected webhook {method}")
        message = self.store(payload, files, ephemeral=bool(payload.get("flags", 0) & 64), author=state.used)
        state.result = message
        state.done.set()
        return reply(message)

    # --- what people do -------------------------------------------------------------------------

    async def interact(self, who, kind, data, message=None, used=None):
        token = f"token{next(self.ids)}"
        message_id = message["id"] if message else None
        state = SimpleNamespace(
            type=kind, kind=None, result=None, done=asyncio.Event(), message_id=message_id, used=used
        )
        self.pending[token] = state
        user = {
            "id": str(who.id),
            "username": who.name.lower(),
            "global_name": who.name,
            "discriminator": "0",
            "avatar": None,
        }
        member = {
            "user": user, "roles": [str(r) for r in who.roles], "joined_at": "2021-01-01T00:00:00+00:00", "deaf": False,
            "mute": False, "permissions": str(who.permissions), "nick": None, "avatar": None, "flags": 0,
        }  # fmt: skip
        channel = {"id": str(CHANNEL), "type": 0, "name": "the-end-times", "permissions": "0", "guild_id": str(GUILD)}
        await self.emit("INTERACTION_CREATE", {
            "id": str(next(self.ids)), "application_id": str(APP), "type": kind, "token": token, "version": 1, "data": data,
            "guild_id": str(GUILD), "guild": {"id": str(GUILD), "features": [], "locale": "en-GB"}, "channel_id": str(CHANNEL),
            "channel": channel, "member": member, "locale": "en-GB", "guild_locale": "en-GB", "app_permissions": "0",
            "entitlements": [], "authorizing_integration_owners": {"0": str(GUILD)}, "context": 0, "attachment_size_limit": 10485760,
            **({"message": message} if message else {}),
        })  # fmt: skip
        await asyncio.wait_for(state.done.wait(), 15)
        return state.result

    def _options(self, name, values, focused=None):
        """Check what's typed against the commands the bot registered, as Discord's own app would."""
        command, *rest = name.split()
        level, resolved = self.commands[command], {}
        if rest:
            level = next(o for o in level["options"] if o["name"] == rest[0])
        known = {o["name"]: o for o in level.get("options", [])}
        missing = [n for n, o in known.items() if o.get("required") and n not in values]
        assert focused or not missing, f"/{name} needs {missing}"
        options = []
        for key, value in values.items():
            kind = known[key]["type"]
            if kind == ATTACHMENT:
                url = f"/cdn/upload/{next(self.ids)}.png"
                self.files[url] = value
                full, file_id = f"http://127.0.0.1:{self.port}{url}", str(next(self.ids))
                resolved["attachments"] = {
                    file_id: {"id": file_id, "filename": "a.png", "size": len(value), "url": full, "proxy_url": full}
                }
                value = file_id
            elif kind == USER:
                user = {"id": str(value.id), "username": value.name, "discriminator": "0", "avatar": None}
                resolved["users"] = {str(value.id): user}
                resolved["members"] = {
                    str(value.id): {
                        "roles": [],
                        "joined_at": "2021-01-01T00:00:00+00:00",
                        "permissions": "0",
                        "flags": 0,
                    }
                }
                value = str(value.id)
            options.append({"name": key, "type": kind, "value": value, **({"focused": True} if key == focused else {})})
        if rest:
            options = [{"name": rest[0], "type": 1, "options": options}]
        data = {"id": "5", "name": command, "type": 1, "options": options, "resolved": resolved}
        return data

    async def slash(self, who, name, /, **values):
        return await self.interact(who, 2, self._options(name, values), used=(who.name, name))

    async def autocomplete(self, who, name, focused, /, **values):
        return await self.interact(who, 4, self._options(name, values, focused))

    async def press(self, who, message, label):
        found = next(c for c in walk(message["components"]) if c["type"] == 2 and c["label"].startswith(label))
        data = {"custom_id": found["custom_id"], "component_type": 2}
        return await self.interact(who, 3, data, self.messages[message["id"]], used=(who.name, None))

    async def submit(self, who, modal, *values):
        fields = [c for c in walk(modal["components"]) if c["type"] in (3, 4)]
        rows = []
        for field, value in zip(fields, values, strict=True):
            answer = {"values": [value]} if field["type"] == 3 else {"value": value}
            inner = {"type": field["type"], "custom_id": field["custom_id"], "id": field.get("id", 1), **answer}
            rows.append({"type": 18, "id": 1, "component": inner})
        data = {"custom_id": modal["custom_id"], "components": rows}
        return await self.interact(who, 5, data, used=(who.name, None))


def options_of(command):
    for option in command.get("options", []):
        yield option
        yield from options_of(option)


def walk(components):
    for c in components:
        yield c
        yield from walk(c.get("components", []))
        yield from walk([c[k] for k in ("component", "accessory") if k in c])


def words(message):
    """All the text in a message, alt text included."""
    out = []
    for c in walk(message["components"]):
        out += [c["content"]] if c["type"] == 10 else [i.get("description") or "" for i in c.get("items", [])]
    return "\n".join(out)


def pictures(message):
    return [i["media"]["url"] for c in walk(message["components"]) for i in c.get("items", [])]


def png():
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (300, 200), (200, 60, 60)).save(out, "PNG")
    return out.getvalue()
