"""Pixel art, drawn small and scaled up. Every card function returns PNG (or GIF) bytes."""

import io
import math
import random
import zlib
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import rules

W = 340  # every card is this many art pixels wide
SCALE = 3
FONT = Path(__file__).parent / "assets" / "Jersey10-Regular.ttf"
FONT_SIZE = 1400 / 75  # the size at which one font pixel is one art pixel

INK = (24, 22, 30)
STONE = (43, 40, 52)
STONE_LIGHT = (66, 62, 79)
STONE_DARK = (30, 28, 38)
TEXT = (240, 236, 228)
MUTED = (163, 156, 176)
RED = (222, 60, 56)
GREEN = (98, 194, 82)
GOLD = (250, 196, 60)
XP_GREEN = (142, 232, 60)
PURPLE = (164, 104, 224)
ORANGE = (240, 138, 52)

OUTCOMES = {
    rules.ACE: ("ACE!", GOLD),
    rules.PASS: ("PASS", GREEN),
    rules.FAIL: ("FAIL", RED),
    rules.CRITICAL: ("CRITICAL FAIL", PURPLE),
    rules.DISASTER: ("COULDN'T FAIL MORE", PURPLE),
}
MIND = {"stable": ("STABLE", (104, 200, 212)), "unstable": ("UNSTABLE", ORANGE), "insane": ("INSANE", RED)}


def mix(a, b, t):
    t = min(1.0, max(0.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def seeded(text):
    return random.Random(zlib.crc32(text.encode()))


# --- drawing basics -------------------------------------------------------------------------------


@cache
def font(times):
    return ImageFont.truetype(str(FONT), FONT_SIZE * times)


def text_width(text, times=1):
    return round(font(times).getlength(text))


def fit(text, width, times=1):
    """Shorten text with .. until it fits."""
    if text_width(text, times) <= width:
        return text
    while text and text_width(text + "..", times) > width:
        text = text[:-1]
    return text.rstrip() + ".."


def wrap(text, width, lines):
    out, line = [], ""
    for word in text.split():
        joined = f"{line} {word}".strip()
        if line and text_width(joined) > width:
            out.append(line)
            line = word
        else:
            line = joined
    out.append(line)
    if len(out) > lines:
        out = [*out[: lines - 1], " ".join(out[lines - 1 :])]
    return [fit(row, width) for row in out]


class Canvas:
    def __init__(self, width, height, fill=STONE):
        self.im = Image.new("RGB", (width, height), fill)
        self.d = ImageDraw.Draw(self.im)
        self.d.fontmode = "1"
        self.w, self.h = width, height

    def text(self, x, y, text, fill=TEXT, times=1, align="left", shadow=True):
        """Draw text whose capital letters start exactly at y and are 10 pixels tall per size."""
        width = text_width(text, times)
        x -= {"left": 0, "center": width // 2, "right": width}[align]
        y -= self._cap_top(times)
        if shadow:
            self.d.text((x + times, y + times), text, font=font(times), fill=mix(fill, INK, 0.78))
        self.d.text((x, y), text, font=font(times), fill=fill)
        return x + width

    @staticmethod
    @cache
    def _cap_top(times):
        return round(font(times).getbbox("H")[1])

    def box(self, x, y, w, h, fill):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=fill)

    def bevel(self, x, y, w, h, fill, light, dark):
        self.box(x, y, w, h, fill)
        self.box(x, y, w, 1, light)
        self.box(x, y, 1, h, light)
        self.box(x, y + h - 1, w, 1, dark)
        self.box(x + w - 1, y, 1, h, dark)

    def sprite(self, x, y, rows, colours, times=1):
        for dy, row in enumerate(rows):
            for dx, key in enumerate(row):
                if key in colours:
                    self.box(x + dx * times, y + dy * times, times, times, colours[key])

    def png(self):
        out = io.BytesIO()
        self.im.resize((self.w * SCALE, self.h * SCALE), Image.NEAREST).save(out, "PNG")
        return out.getvalue()


def panel(height, accent=STONE_LIGHT, seed="stone"):
    """A slab of cobbled stone with a coloured strip along the top."""
    c = Canvas(W, height)
    rng = seeded(seed)
    for y in range(0, height, 10):
        x = -rng.randrange(18)
        while x < W:
            width = rng.randrange(14, 30)
            shade = mix(STONE, rng.choice((STONE_LIGHT, STONE_DARK)), rng.uniform(0.04, 0.22))
            c.box(x, y, width - 1, 9, shade)
            c.box(x, y, width - 1, 1, mix(shade, STONE_LIGHT, 0.25))
            x += width
    c.box(0, 0, W, 3, accent)
    c.box(0, 3, W, 1, mix(accent, INK, 0.6))
    c.box(0, height - 2, W, 2, STONE_DARK)
    return c


# --- icons ----------------------------------------------------------------------------------------

HEART = [".oo.oo.", "oRRoRRo", "oRwRRRo", "oRRRRRo", ".oRRRo.", "..oRo..", "...o..."]
EYE = ["..ooo..", ".oWWWo.", "oWIIIWo", "oWIPIWo", "oWIIIWo", ".oWWWo.", "..ooo.."]
SKULL = [".ooooo.", "oWWWWWo", "oWPWPWo", "oWWWWWo", ".oWPWo.", ".oWWWo.", "..ooo.."]
TICK = ["......G", ".....GG", "G...GG.", "GG.GG..", ".GGG...", "..G...."]


def icon_row(c, x, y, sprite, value, maximum, full, empty, lost_from=None, lost=None, count=10, times=1):
    """Ten icons filled to value/maximum. Points between value and lost_from show in the lost colours."""
    step = (len(sprite[0]) + 1) * times
    for i in range(count):
        middle = (i + 0.5) / count * maximum
        colours = full if value >= middle or (i == 0 and value > 0) else empty
        if colours is empty and lost_from is not None and lost_from >= middle:
            colours = lost
        c.sprite(x + i * step, y, sprite, colours, times)


def hearts(c, x, y, character, times=1):
    icon_row(
        c, x, y, HEART, character.hitpoints_curr, character.hitpoints_max,
        {"o": INK, "R": RED, "w": (255, 190, 184)}, {"o": INK, "R": (70, 44, 52), "w": (70, 44, 52)},
        times=times,
    )  # fmt: skip


def eyes(c, x, y, value, maximum, state="stable", lost_from=None, times=1):
    white, iris = {
        "stable": ((236, 240, 236), (52, 156, 176)),
        "unstable": ((250, 226, 184), ORANGE),
        "insane": ((250, 188, 180), RED),
    }[state]
    icon_row(
        c, x, y, EYE, value, maximum,
        {"o": INK, "W": white, "I": iris, "P": INK}, {"o": INK, "W": (58, 54, 70), "I": (58, 54, 70), "P": (58, 54, 70)},
        lost_from, {"o": INK, "W": (138, 40, 44), "I": (92, 24, 32), "P": INK},
        times=times,
    )  # fmt: skip


def die(c, x, y, number, colour, size=64):
    """The same d20 as the original hand-drawn SteveBot dice, in whatever colour the roll deserves."""

    def at(px, py):
        return x + round((px - 85) / 1022 * size * 0.88), y + round((py - 50) / 1180 * size)

    top, ur, lr, bottom, ll, ul = at(596, 50), at(1107, 345), at(1107, 935), at(596, 1230), at(85, 935), at(85, 345)
    it, il, ir = at(596, 215), at(245, 850), at(947, 850)
    faces = [
        ((top, ul, it), 0.0), ((top, ur, it), 0.12), ((ul, it, il), 0.1), ((ur, it, ir), 0.3), ((ul, ll, il), 0.24),
        ((ur, lr, ir), 0.46), ((ll, il, bottom), 0.4), ((lr, ir, bottom), 0.6), ((il, ir, bottom), 0.5),
    ]  # fmt: skip
    for points, dark in faces:
        c.d.polygon(points, fill=mix(colour, INK, dark))
    c.d.polygon((it, il, ir), fill=mix(colour, INK, 0.2))
    edge = mix(colour, (255, 255, 255), 0.62)
    for points, _ in faces:
        c.d.line((*points, points[0]), fill=edge)
    c.d.line((top, ur, lr, bottom, ll, ul, top), fill=(255, 255, 255), width=1)
    label = str(number)
    times = 2 if text_width(label, 2) < size * 0.6 else 1
    cx, cy = at(596, 640)
    c.text(cx + 1, cy - 5 * times, label, (255, 255, 255), times, "center")
    if number == 69:
        c.sprite(
            cx - 4, cy + 12, ["YYYYYYYYY", "YKKYYYKKY", "YYYYYYYYY", "YYYYYYYKY", "YYKKKKKYY"], {"Y": GOLD, "K": INK}
        )


def face(character):
    """An 8x8 head. Players get skin and hair, monsters get something worse, bosses worse still."""
    rng = seeded(character.character_name + str(character.id))
    im = Image.new("RGB", (8, 8))
    if character.owner_id == "NPC":
        base = (
            (52, 38, 74)
            if character.boss_phases
            else rng.choice([(92, 148, 74), (120, 128, 132), (84, 122, 120), (138, 112, 86)])
        )
        hair, eye = mix(base, INK, 0.45), (255, 74, 60) if character.boss_phases else INK
        white = (255, 190, 80) if character.boss_phases else mix(base, INK, 0.3)
        mouth = mix(base, INK, 0.7)
    else:
        base = rng.choice([(238, 196, 160), (222, 172, 130), (190, 136, 96), (146, 98, 66), (104, 68, 48)])
        hair = rng.choice([(58, 40, 30), (112, 70, 38), (204, 158, 78), (166, 66, 36), (38, 36, 46), (150, 146, 150)])
        eye = rng.choice([(60, 104, 170), (64, 128, 78), (92, 60, 40), (102, 74, 150)])
        white, mouth = (250, 250, 250), mix(base, (110, 40, 40), 0.55)
    for y in range(8):
        for x in range(8):
            shade = mix(base, INK, rng.uniform(0, 0.1))
            im.putpixel((x, y), shade)
    fringe, sides = rng.choice([(1, 0), (2, 1), (2, 3), (2, 5), (1, 4)])[:2]
    for x in range(8):
        for y in range(8):
            if y < fringe or (x in (0, 7) and y < fringe + sides) or (y == fringe and rng.random() < 0.3):
                im.putpixel((x, y), mix(hair, INK, rng.uniform(0, 0.2)))
    for x, colour in ((1, white), (2, eye), (5, eye), (6, white)):
        im.putpixel((x, 4), colour)
    for x in range(1, 7) if character.boss_phases else range(3, 5) if rng.random() < 0.5 else range(2, 6):
        im.putpixel((x, 6), mouth if not character.boss_phases or x % 2 else (236, 228, 210))
    if character.owner_id != "NPC" and rng.random() < 0.35:
        for x in range(1, 7):
            for y in (6, 7):
                if y == 7 or x in (1, 6):
                    im.putpixel((x, y), hair)
    return im


def portrait(c, x, y, size, character, png=None):
    """A framed head: the uploaded picture if there is one, otherwise a generated face."""
    if png:
        head = Image.open(io.BytesIO(png)).convert("RGB").resize((size, size), Image.LANCZOS)
    else:
        head = face(character).resize((size, size), Image.NEAREST)
    if character.dead:
        head = ImageOps.colorize(head.convert("L"), (20, 18, 26), (150, 144, 156))
    c.box(x - 2, y - 2, size + 4, size + 4, INK)
    c.box(x - 1, y - 1, size + 2, size + 2, STONE_LIGHT)
    c.im.paste(head, (x, y))


def shrink_portrait(data):
    """Turn an upload into a small square PNG. Raises ValueError if it isn't an image."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 50_000_000:
                raise ValueError("image too large")
            im = ImageOps.exif_transpose(im).convert("RGBA")
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError("not an image") from e
    flat = Image.new("RGBA", im.size, STONE_DARK)
    flat.alpha_composite(im)
    out = io.BytesIO()
    ImageOps.fit(flat.convert("RGB"), (192, 192), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def bar(c, x, y, w, h, part, colour, notches=0):
    c.box(x - 1, y - 1, w + 2, h + 2, INK)
    c.box(x, y, w, h, mix(colour, INK, 0.72))
    filled = round(w * min(1, max(0, part)))
    filled = max(filled, 1) if part > 0 else 0
    c.box(x, y, filled, h, colour)
    c.box(x, y, filled, max(1, h // 3), mix(colour, (255, 255, 255), 0.35))
    for i in range(1, notches):
        c.box(x + w * i // notches, y, 1, h, INK)


# --- rolls ----------------------------------------------------------------------------------------


def gauge(c, y, target, result, colour, strict=False):
    """The 1 to 100 line: gold is an ace, green a pass, red a fail, purple a disaster."""
    x, step = 20, 3
    for n in range(1, 101):
        outcome = rules.outcome_of(n, target)
        if strict:
            outcome = rules.PASS if n < target else rules.FAIL
        shade = OUTCOMES[outcome][1]
        c.box(x + (n - 1) * step, y, step, 7, mix(shade, INK, 0.25 if n % 10 else 0.45))
        c.box(x + (n - 1) * step, y, step, 2, shade)
    c.d.rectangle((x - 1, y - 1, x + 300, y + 7), outline=INK)
    at = x + (result - 1) * step + 1
    c.box(at - 2, y - 4, 5, 15, INK)
    c.box(at - 1, y - 3, 3, 13, (255, 255, 255))

    c.text(20, y + 13, "1", MUTED)
    c.text(320, y + 13, "100", MUTED, align="right")
    label = f"needed under {target}" if strict else f"needed {target} or less"
    half = text_width(label) // 2
    c.text(min(294 - half, max(32 + half, x + target * step)), y + 13, label, TEXT, align="center")


def check_card(character, skill, result):
    word, colour = OUTCOMES[result.outcome]
    c = panel(118, colour, character.character_name)
    die(c, 14, 14, result.result, colour)
    c.text(84, 14, fit(f"{character.character_name}", 240), MUTED)
    c.text(84, 28, fit(f"{skill.skill_name} check", 240), TEXT)
    big = 3 if text_width(word, 3) < 240 else 2
    c.text(84, 45, word, colour, big)
    gauge(c, 92, result.target, result.result, colour)
    return c.png()


def stability_card(r):
    ch = r.character
    word, colour = ("HELD ON", GREEN) if r.passed else ("FAILED", RED)
    if r.changed:
        word, colour = MIND[r.state]
    c = panel(143, colour, ch.character_name)
    die(c, 14, 14, r.rolled, colour)
    c.text(84, 14, fit(ch.character_name, 240), MUTED)
    c.text(84, 28, "Stability check", TEXT)
    c.text(84, 45, word, colour, 3)
    eyes(c, 20, 88, r.after, ch.stability_max, r.state, lost_from=r.before, times=2)
    change = f"{r.before} > {r.after}" if r.lost else f"{r.after} / {ch.stability_max}"
    c.text(320, 90, change, colour if r.lost else TEXT, align="right")
    gauge(c, 116, r.before, r.rolled, colour, strict=True)
    return c.png()


def roll_card(who, roll, colour=(86, 134, 236)):
    c = panel(88, colour, who)
    die(c, 14, 14, roll.total, colour)
    c.text(84, 14, fit(who, 240), MUTED)
    c.text(84, 29, fit(roll.text, 240, 2), TEXT, 2)
    for i, line in enumerate(wrap(roll.breakdown, 240, 2)):
        c.text(84, 56 + i * 13, line, MUTED)
    return c.png()


# --- characters -----------------------------------------------------------------------------------


def status_of(ch):
    """The one word that matters most about someone, and its colour."""
    if ch.dead:
        return "DEAD", MUTED
    if ch.hitpoints_curr <= 0:
        return "DOWN", RED
    return MIND["insane" if ch.insane else "unstable" if ch.unstable else "stable"]


def mind(ch):
    return "insane" if ch.insane else "unstable" if ch.unstable else "stable"


def sheet_card(ch, skills, items, png=None):
    skill_rows = -(-len(skills) // 3)
    item_lines = (
        wrap(", ".join(f"{i.quantity} {i.name}" if i.quantity > 1 else i.name for i in items), 300, 3) if items else []
    )
    height = 184 + skill_rows * 15 + (22 + 13 * len(item_lines) if items else 0)
    status, colour = status_of(ch)
    c = panel(height, colour, ch.character_name)

    portrait(c, 16, 16, 64, ch, png)
    times = 2 if text_width(ch.character_name, 2) <= 232 else 1
    c.text(92, 15, fit(ch.character_name, 232, times), TEXT, times)
    c.text(92, 41, status, colour)
    c.text(324, 41, f"SPEED {ch.speed}", MUTED, align="right")
    hearts(c, 92, 57, ch, times=2)
    c.text(324, 59, f"{ch.hitpoints_curr} / {ch.hitpoints_max}", TEXT, align="right")
    eyes(c, 92, 75, ch.stability_curr, ch.stability_max, mind(ch), ch.start_of_day_stability, times=2)
    c.text(324, 77, f"{ch.stability_curr} / {ch.stability_max}", TEXT, align="right")

    part, upcoming = rules.level_progress(ch.xp)
    c.text(16, 97, f"LEVEL {ch.level}", XP_GREEN)
    c.text(324, 97, f"{ch.xp} / {upcoming} XP" if upcoming else f"{ch.xp} XP", MUTED, align="right")
    bar(c, 17, 112, 306, 4, part, XP_GREEN, 18)

    for i, (stat, short) in enumerate(rules.STATS.items()):
        x = 16 + i * 39
        value = getattr(ch, stat)
        c.bevel(x, 124, 36, 32, STONE_DARK, INK, STONE_LIGHT)
        c.text(x + 18, 128, short, MUTED, align="center")
        c.text(x + 18, 141, str(value), TEXT, align="center")

    y = 166
    for i, skill in enumerate(skills):
        x, row = 16 + (i // skill_rows) * 105, y + (i % skill_rows) * 15
        shade = GOLD if skill.pass_level >= 60 else TEXT if skill.pass_level >= 30 else MUTED
        c.text(x, row, fit(skill.skill_name, 88 - text_width(str(skill.pass_level))), shade)
        c.text(x + 91, row, str(skill.pass_level), shade, align="right")
        if skill.passed_prev:
            c.sprite(x + 93, row + 2, TICK, {"G": GREEN})
    if items:
        y += skill_rows * 15 + 4
        c.box(16, y, 308, 1, STONE_LIGHT)
        c.text(16, y + 6, "CARRYING", MUTED)
        for i, line in enumerate(item_lines):
            c.text(16, y + 20 + i * 13, line)
    return c.png()


def party_card(title, characters, portraits):
    c = panel(30 + 48 * len(characters) + 4, GOLD, "party")
    c.text(16, 11, fit(title, 300), GOLD)
    for i, ch in enumerate(characters):
        y = 28 + i * 48
        c.box(12, y, 316, 44, mix(STONE_DARK, INK, 0.3))
        portrait(c, 18, y + 6, 32, ch, portraits.get(ch.id))
        status, colour = status_of(ch)
        c.text(60, y + 5, fit(ch.character_name, 180), MUTED if ch.dead else TEXT)
        right = f"LV {ch.level}"
        c.text(322, y + 5, right, XP_GREEN, align="right")
        if status != "STABLE":
            c.text(322 - text_width(right) - 8, y + 5, status, colour, align="right")
        if ch.dead:
            for n, line in enumerate(wrap(ch.fate or "Gone, but not forgotten", 256, 2)):
                c.text(60, y + 18 + n * 13, line, MUTED)
            continue
        hearts(c, 60, y + 20, ch)
        c.text(144, y + 18, f"{ch.hitpoints_curr}/{ch.hitpoints_max}", MUTED)
        eyes(c, 60, y + 32, ch.stability_curr, ch.stability_max, mind(ch), ch.start_of_day_stability)
        lost, percent = rules.lost_today(ch.start_of_day_stability, ch.stability_curr)
        today = f"{ch.stability_curr}/{ch.stability_max}" + (f"  -{lost} today ({percent:.0f}%)" if lost else "")
        c.text(144, y + 31, today, colour if lost else MUTED)
    return c.png()


# --- combat ---------------------------------------------------------------------------------------


def combat_card(title, order, waiting, turn, round_no, portraits):
    rows = len(order) + len(waiting)
    accent = RED if round_no else GOLD
    c = panel(40 + 26 * rows, accent, "combat")
    c.text(16, 12, fit(title or "Combat", 220, 2), TEXT, 2)
    c.text(324, 16, f"ROUND {round_no}" if round_no else "ROLLING", accent, align="right")
    y = 38
    for entry in [*order, *waiting]:
        rolled = hasattr(entry, "result")
        ch = entry.character if rolled else entry
        current = ch.id == turn
        out = ch.dead or (ch.owner_id == "NPC" and ch.hitpoints_curr <= 0)
        c.box(12, y, 316, 24, mix(accent, INK, 0.55) if current else mix(STONE_DARK, INK, 0.3))
        if current:
            c.box(12, y, 4, 24, accent)
            c.d.polygon(((19, y + 7), (24, y + 12), (19, y + 17)), fill=(255, 255, 255))
        portrait(c, 30, y + 4, 16, ch, portraits.get(ch.id))
        c.text(54, y + 7, fit(ch.character_name, 150), MUTED if out or not rolled else TEXT)
        if out:
            c.sprite(212, y + 9, SKULL, {"o": INK, "W": MUTED, "P": INK})
        elif ch.owner_id != "NPC":
            hearts(c, 208, y + 9, ch)
        elif ch.boss_phases:
            bar(c, 209, y + 10, 78, 5, ch.hitpoints_curr / ch.hitpoints_max, PURPLE, ch.boss_phases)
        c.text(322, y + 7, str(entry.result) if rolled else "...", GOLD if rolled and not out else MUTED, align="right")
        y += 26
    return c.png()


def callout_card(title, rows, portraits):
    """Everyone rolling for the same thing. rows are (character, word or None, colour, number)."""
    c = panel(40 + 26 * len(rows), GOLD, title)
    c.text(16, 12, fit(title, 308, 2), TEXT, 2)
    for i, (ch, word, colour, number) in enumerate(rows):
        y = 38 + 26 * i
        c.box(12, y, 316, 24, mix(STONE_DARK, INK, 0.3))
        portrait(c, 18, y + 4, 16, ch, portraits.get(ch.id))
        c.text(42, y + 7, fit(ch.character_name, 150), TEXT if word else MUTED)
        c.text(292, y + 7, word or "...", colour if word else MUTED, align="right")
        if word:
            c.text(322, y + 7, str(number), TEXT, align="right")
    return c.png()


# --- the world ------------------------------------------------------------------------------------

SKIES = [  # how far gone the world is, top of the sky, horizon, land
    (0.0, (44, 84, 156), (150, 200, 226), (52, 104, 62)),
    (0.3, (46, 48, 112), (232, 150, 112), (44, 74, 58)),
    (0.6, (52, 22, 66), (206, 66, 62), (46, 36, 48)),
    (1.0, (58, 6, 18), (255, 128, 40), (30, 12, 20)),
]


def sky_at(doom):
    for (a, *low), (b, *high) in zip(SKIES, SKIES[1:]):
        if doom <= b:
            return [mix(x, y, (doom - a) / (b - a)) for x, y in zip(low, high)]
    return SKIES[-1][1:]


BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


@cache
def _sky(width, height, top, horizon):
    """A dithered gradient, the way old games had to do it."""
    im = Image.new("RGB", (width, height))
    bands = 9
    colours = [mix(top, horizon, i / (bands - 1)) for i in range(bands)]
    im.putdata(
        [
            colours[min(bands - 1, int(y / height * (bands - 1) + BAYER[y % 4][x % 4] / 16))]
            for y in range(height)
            for x in range(width)
        ]
    )
    return im


def moon(c, cx, cy, size, doom, seed="moon"):
    """A square moon, cracking open as the end gets nearer."""
    rng = seeded(seed)
    pale = mix((236, 234, 216), (255, 142, 92), doom)
    x, y = cx - size // 2, cy - size // 2
    for grow, strength in ((size // 5 + 4, 0.16), (size // 10 + 2, 0.3)):
        glow = Image.new("RGB", (size + 2 * grow, size + 2 * grow), mix(pale, RED, doom))
        c.im.paste(glow, (x - grow, y - grow), Image.new("L", glow.size, int(255 * strength)))
    cell = max(2, size // 8)
    for i in range(0, size, cell):
        for j in range(0, size, cell):
            c.box(
                x + i,
                y + j,
                min(cell, size - i),
                min(cell, size - j),
                mix(pale, (120, 104, 116), rng.choice((0, 0, 0.12, 0.2, 0.42))),
            )
    if doom > 0.35:
        ways = ((1, 1), (-1, 1), (1, -1), (-1, -1), (1, 0), (0, 1), (-1, 0))
        for dx, dy in rng.sample(ways, int(doom * 6)):
            px, py = x + size // 2, y + size // 2
            for _ in range(int(size * doom * 0.9)):
                if not (x <= px < x + size and y <= py < y + size):
                    break
                c.box(px, py, max(1, size // 24), max(1, size // 24), (255, 226, 120))
                px += dx if rng.random() < 0.7 else 0
                py += dy if rng.random() < 0.7 else 0


def landscape(height, doom, seed="world", width=W, moon_scale=1.0, moon_at=None):
    top, horizon, land = sky_at(doom)
    c = Canvas(width, height)
    c.im.paste(_sky(width, height, top, horizon), (0, 0))
    rng = seeded(seed)
    for _ in range(40):
        x, y = rng.randrange(width), rng.randrange(height // 2)
        if rng.random() < 0.25 + doom:
            c.box(x, y, 1, 1, mix(horizon, (255, 255, 255), 0.7))
    size = int((22 + 58 * doom) * moon_scale)
    mx, my = moon_at or (width * 3 // 4, int(height * (0.26 + 0.12 * doom)))
    moon(c, mx, my, size, doom)

    for layer, (depth, tall) in enumerate(((0.62, 30), (0.78, 18))):
        shade = mix(horizon, land, 0.45 + 0.4 * layer)
        h, base = 0.0, int(height * depth)
        for x in range(0, width, 6):
            h = max(-tall / 2, min(tall / 2, h + rng.choice((-6, -3, 0, 0, 3, 6))))
            c.box(x, base + int(h), 6, height, shade)
    ground = height - 16
    level = 0
    for x in range(0, width, 8):
        level = max(-1, min(1, level + rng.choice((-1, 0, 0, 0, 1))))
        y = ground + level * 4
        c.box(x, y, 8, height, mix(land, INK, 0.45))
        c.box(x, y, 8, 3, mix(land, (255, 190, 90), 0.1 + 0.35 * doom))
        if rng.random() < 0.16:
            c.box(x + 3, y - 12, 2, 12, mix((84, 58, 40), INK, 0.3 + 0.4 * doom))
            if doom < 0.75:
                leaves = mix(land, INK, 0.2 + 0.4 * doom)
                c.box(x - 2, y - 20, 12, 9, leaves)
                c.box(x, y - 24, 8, 4, mix(leaves, TEXT, 0.08))
            else:
                c.box(x + 1, y - 14, 2, 3, ORANGE)
                c.box(x + 4, y - 16, 2, 4, GOLD)
    for _ in range(int(70 * max(0, doom - 0.4))):
        c.box(rng.randrange(width), rng.randrange(height), rng.choice((1, 1, 2)), 1, rng.choice((ORANGE, GOLD, RED)))
    return c


def dim(c, y, h, amount=0.55):
    """Darken a band so text on top of a scene can be read."""
    strip = c.im.crop((0, y, c.w, y + h))
    c.im.paste(Image.blend(strip, Image.new("RGB", strip.size, INK), amount), (0, y))


def doom_card(title, now, maximum):
    doom = now / maximum
    c = landscape(150, doom)
    dim(c, 0, 24)
    dim(c, 122, 28, 0.7)
    c.text(12, 8, fit(title, 230), TEXT)
    left = maximum - now
    c.text(328, 8, "IT IS TIME" if not left else f"{left} LEFT", mix(GOLD, RED, doom), align="right")
    size = min(24, (316 - 3 * (maximum - 1)) // maximum)
    x = (W - (size + 3) * maximum + 3) // 2
    for i in range(maximum):
        lit = i < now
        c.box(x - 1, 129, size + 2, 14, INK)
        c.box(x, 130, size, 12, mix(GOLD, RED, i / max(1, maximum - 1)) if lit else (58, 54, 70))
        if lit:
            c.box(x, 130, size, 3, mix(GOLD, (255, 255, 255), 0.5 - 0.4 * i / maximum))
        x += size + 3
    return c.png()


def scene_card(title, subtitle, doom):
    c = landscape(140, doom, title)
    times = next((t for t in (4, 3, 2) if text_width(title, t) <= 316), 1)
    y = 62 - 5 * times
    dim(c, y - 12, 10 * times + (38 if subtitle else 24), 0.45)
    c.text(W // 2, y, fit(title, 320, times), TEXT, times, "center")
    if subtitle:
        c.text(W // 2, y + 10 * times + 9, fit(subtitle, 320), GOLD, align="center")
    return c.png()


def boss_card(boss, phase, doom, png=None):
    c = landscape(150, max(0.62, doom), boss.character_name)
    dim(c, 0, 48, 0.6)
    beaten = boss.dead or boss.hitpoints_curr <= 0
    name = boss.character_name
    times = 2 if text_width(name, 2) <= 316 else 1
    c.text(W // 2, 8, fit(name, 316, times), TEXT, times, "center")
    part = boss.hitpoints_curr / boss.hitpoints_max
    bar(c, 20, 34, 300, 8, part, mix(RED, PURPLE, part), boss.boss_phases)
    portrait(c, W // 2 - 32, 58, 64, boss, png)
    if beaten:
        c.box(0, 82, W, 26, INK)
        c.text(W // 2, 85, "DEFEATED", GOLD, 2, "center")
    elif boss.boss_phases > 1:
        label = f"PHASE {phase} OF {boss.boss_phases}"
        width = text_width(label) + 16
        c.box(W // 2 - width // 2, 128, width, 16, INK)
        c.text(W // 2, 131, label, GOLD, align="center")
    return c.png()


def death_card(character, png=None):
    c = Canvas(W, 142, (74, 14, 20))
    rng = seeded(character.character_name)
    for _ in range(260):
        c.box(
            rng.randrange(W),
            rng.randrange(142),
            rng.choice((4, 8, 12)),
            4,
            mix((74, 14, 20), rng.choice((INK, (120, 22, 26))), 0.35),
        )
    c.text(W // 2, 14, "YOU DIED", TEXT, 4, "center")
    portrait(c, 20, 66, 56, character, png)
    c.text(92, 66, fit(character.character_name, 230, 2) if text_width(character.character_name, 2) <= 230 else fit(character.character_name, 230), GOLD,
           2 if text_width(character.character_name, 2) <= 230 else 1)  # fmt: skip
    for i, line in enumerate(wrap(character.fate, 230, 2)):
        c.text(92, 93 + i * 14, line)
    return c.png()


def credits_card(title, characters, portraits, awards, sessions, days):
    height = 118 + 50 * len(characters) + (30 + 33 * len(awards) if awards else 0) + 46
    c = Canvas(W, height, INK)
    c.im.paste(landscape(100, 1.0, "credits").im, (0, 0))
    rng = seeded(title)
    for _ in range(height // 5):
        c.box(rng.randrange(W), rng.randrange(100, height), 1, 1, mix(INK, TEXT, rng.uniform(0.15, 0.6)))
    dim(c, 24, 58, 0.45)
    c.text(W // 2, 30, "THE END", TEXT, 3, "center")
    c.text(W // 2, 66, fit(title, 316), GOLD, align="center")
    y = 112
    for ch in characters:
        portrait(c, 24, y, 32, ch, portraits.get(ch.id))
        c.text(68, y + 2, fit(ch.character_name, 190), TEXT)
        c.text(316, y + 2, f"LEVEL {ch.level}", XP_GREEN, align="right")
        ending = ch.fate or (
            "Lost to the dark" if ch.dead else "Survived, but not in one piece" if ch.insane else "Survived"
        )
        for n, line in enumerate(wrap(ending, 248, 2)):
            c.text(68, y + 17 + n * 13, line, RED if ch.dead else GREEN)
        y += 50
    if awards:
        c.box(24, y + 2, W - 48, 1, STONE_LIGHT)
        y += 14
        for name, winners, words in awards:
            c.text(24, y, name, GOLD)
            c.text(316, y, words, MUTED, align="right")
            c.text(24, y + 13, fit(" & ".join(winners), 292), TEXT)
            y += 33
        y += 16
    played = f"{sessions} session{'s' * (sessions != 1)}, {days} day{'s' * (days != 1)} survived"
    c.text(W // 2, y + 6, played, MUTED, align="center")
    c.text(W // 2, y + 22, "Thanks for playing", TEXT, align="center")
    return c.png()


def apocalypse(title):
    """The moon comes down. A GIF that plays once."""
    width, height = W, 170
    rng = seeded(title)
    frames, times = [], []
    base = landscape(height, 1.0, "world", moon_scale=0.01).im

    def add(c, ms):
        frames.append(c.im.resize((width * 2, height * 2), Image.NEAREST).quantize(64, dither=Image.Dither.NONE))
        times.append(ms)

    def fresh(image=None, fill=INK):
        c = Canvas(width, height, fill)
        if image:
            c.im.paste(image, (0, 0))
        return c

    for i in range(22):  # falling, faster and faster, while the ground shakes harder
        t = (i / 21) ** 2
        c = fresh()
        shake = int(t * 5)
        c.im.paste(base, (rng.randint(-shake, shake), rng.randint(-shake, shake)))
        moon(c, width // 2, int(-10 + t * (height - 30)), int(40 + 90 * t), 1.0)
        c.box(0, height - 14, width, 14, (30, 12, 20))
        add(c, 90 if i < 12 else 60)

    for colour in ((255, 255, 255), (255, 244, 200), (255, 255, 255)):
        add(fresh(fill=colour), 70)

    rubble = [
        (
            rng.uniform(0, math.tau),
            rng.uniform(2, 13),
            rng.randint(3, 14),
            rng.choice((ORANGE, GOLD, RED, (90, 60, 70), (236, 234, 216))),
        )
        for _ in range(150)
    ]
    for i in range(20):  # everything goes outwards
        t = i / 19
        c = fresh(base)
        c.im = Image.blend(c.im, Image.new("RGB", c.im.size, mix((255, 236, 180), INK, t)), 0.35 + 0.65 * t)
        c.d = ImageDraw.Draw(c.im)
        c.d.fontmode = "1"
        ring = int(30 + t * 260)
        glow = mix((255, 240, 190), INK, t)
        c.d.ellipse(
            (width // 2 - ring, height - 30 - ring // 2, width // 2 + ring, height - 30 + ring // 2),
            outline=glow,
            width=max(1, int(10 * (1 - t))),
        )
        for angle, speed, size, colour in rubble:
            x = width // 2 + math.cos(angle) * speed * i * 2.4
            y = height - 40 + math.sin(angle) * speed * i * 1.6 + i * i * 0.12
            left = max(1, int(size * (1 - t * 0.7)))
            c.box(int(x), int(y), left, left, mix(colour, INK, t * 0.8))
        add(c, 70)

    dust = [(rng.randrange(width), rng.randrange(height)) for _ in range(60)]
    size = next((s for s in (3, 2) if text_width(title, s) <= width - 20), 1)
    for i in range(16):  # and then, quietly, the title
        t = min(1, i / 10)
        c = fresh()
        for n, (x, y) in enumerate(dust):
            c.box(x, (y + i * (1 + n % 2)) % height, 1, 1, mix(INK, ORANGE, 0.5 if n % 3 else 0.9))
        c.text(width // 2, 58, "THE WORLD HAS ENDED", mix(INK, TEXT, t), 2, "center", shadow=False)
        c.text(width // 2, 92, fit(title, width - 20, size), mix(INK, GOLD, t), size, "center", shadow=False)
        add(c, 90)
    times[-1] = 5000

    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=times, disposal=1)
    return out.getvalue()
