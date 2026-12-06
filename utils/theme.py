"""
ธีมกลางของ embed ทุกอัน — สี, หัว embed, แถบความคืบหน้า, ไอคอน
แก้สีที่นี่ที่เดียว ทั้งบอทเปลี่ยนตาม
"""
from __future__ import annotations

from datetime import datetime

import discord

import config


class Color:
    BRAND = 0x3B82F6     # น้ำเงินสโมสร
    GOLD = 0xF5B301      # ทอง (สถิติ/ดาวซัลโว)
    WIN = 0x22C55E       # เขียว
    DRAW = 0xEAB308      # เหลือง
    LOSS = 0xEF4444      # แดง
    OPEN = 0x22C55E
    CLOSED = 0xEF4444
    MUTED = 0x6B7280     # เทา (ล็อก/ยกเลิก)
    PURPLE = 0x8B5CF6    # คัดตัว
    PINK = 0xEC4899      # ประกาศผลผ่าน


DIV = "━━━━━━━━━━━━━━━━━━━━━━"
ZWS = "​"
MEDALS = ["🥇", "🥈", "🥉"]
FORM_ICON = {"W": "🟩", "D": "🟨", "L": "🟥"}
RESULT_TEXT = {"W": "ชนะ", "D": "เสมอ", "L": "แพ้"}

MATCH_TYPES = {   # (icon, ไทย, English)
    "league":   ("🏆", "แมตช์ทางการ", "Official match"),
    "cup":      ("🏅", "ทัวร์นาเมนต์", "Tournament"),
    "friendly": ("🤝", "กระชับมิตร", "Friendly"),
    "scrim":    ("🎮", "สกริม", "Scrim"),
}


def match_type(key: str, lang: str = "th") -> tuple[str, str]:
    """→ (icon, ชื่อตามภาษา)"""
    icon, th_name, en_name = MATCH_TYPES[key]
    return icon, (en_name if lang == "en" else th_name)


def club_name(guild: discord.Guild | None) -> str:
    return config.CLUB_NAME or (guild.name if guild else "Club")


def guild_icon(guild: discord.Guild | None) -> str | None:
    return guild.icon.url if guild and guild.icon else None


def make_embed(
    guild: discord.Guild | None,
    section: str,
    *,
    title: str | None = None,
    description: str | None = None,
    color: int = Color.BRAND,
    timestamp: bool = True,
) -> discord.Embed:
    """embed มาตรฐานของบอท: หัวเป็นชื่อสโมสร • ชื่อระบบ พร้อมไอคอนเซิร์ฟเวอร์"""
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow() if timestamp else None,
    )
    embed.set_author(name=f"{club_name(guild).upper()}  •  {section}", icon_url=guild_icon(guild))
    return embed


def bar(value: float, total: float, length: int = 10) -> str:
    """แถบความคืบหน้า ▰▰▰▰▱▱▱▱▱▱"""
    if total <= 0:
        filled = 0
    else:
        filled = round(max(0.0, min(1.0, value / total)) * length)
    return "▰" * filled + "▱" * (length - filled)


def ts(dt: datetime | int | float, style: str = "F") -> str:
    """เวลาแบบ Discord — แสดงตามโซนเวลาของคนที่ดูอัตโนมัติ"""
    unix = int(dt.timestamp()) if isinstance(dt, datetime) else int(dt)
    return f"<t:{unix}:{style}>"


def form_string(results: list[str]) -> str:
    return " ".join(FORM_ICON[r] for r in results) if results else "—"


def outcome(our: int, their: int) -> str:
    return "W" if our > their else "L" if our < their else "D"


def trunc(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ───────────────────────── embed สั้นสำหรับตอบกลับ ─────────────────────────
def ok(message: str) -> discord.Embed:
    return discord.Embed(description=f"✅  {message}", color=Color.WIN)


def err(message: str) -> discord.Embed:
    return discord.Embed(description=f"⛔  {message}", color=Color.LOSS)


def info(message: str) -> discord.Embed:
    return discord.Embed(description=f"ℹ️  {message}", color=Color.BRAND)
