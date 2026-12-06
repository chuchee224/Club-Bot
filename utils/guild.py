"""
ตัวช่วยเกี่ยวกับเซิร์ฟเวอร์: หาห้อง/ยศจากชื่อ, เช็กสิทธิ์สตาฟฟ์, ตอบ interaction อย่างปลอดภัย
"""
from __future__ import annotations

import re
from typing import Optional

import discord
from discord import app_commands

import config


def _norm_channel(name: str) -> str:
    # "📈┃match-results" → "match-results"
    name = re.sub(r"[^a-z0-9-]", "", name.lower())
    return re.sub(r"-{2,}", "-", name).strip("-")


def _norm_role(name: str) -> str:
    # "🏅 Trialists" → "trialists"
    name = re.sub(r"[^a-z0-9฀-๿ ]", "", name.lower())
    return re.sub(r"\s+", " ", name).strip()


def find_channel(guild: discord.Guild, key: str) -> discord.TextChannel | None:
    keyword, channel_id = config.CHANNELS[key]
    if channel_id:
        ch = guild.get_channel(channel_id)
        if isinstance(ch, discord.TextChannel):
            return ch
    channels = guild.text_channels
    for ch in channels:  # ตรงเป๊ะก่อน
        if _norm_channel(ch.name) == keyword:
            return ch
    for ch in channels:  # ลงท้ายด้วยคำนี้
        if _norm_channel(ch.name).endswith(keyword):
            return ch
    return None


def find_role(guild: discord.Guild, key: str) -> discord.Role | None:
    name, role_id = config.ROLES[key]
    if role_id:
        role = guild.get_role(role_id)
        if role:
            return role
    target = _norm_role(name)
    for role in guild.roles:
        if _norm_role(role.name) == target:
            return role
    for role in guild.roles:
        if target in _norm_role(role.name):
            return role
    return None


def is_staff(member: discord.abc.User) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    if perms.administrator or perms.manage_guild:
        return True
    return any(
        kw in role.name.lower() for role in member.roles for kw in config.STAFF_ROLE_KEYWORDS
    )


class NotStaff(app_commands.CheckFailure):
    pass


def staff_only():
    """ใส่เหนือคำสั่ง slash เพื่อจำกัดให้สตาฟฟ์ใช้"""

    async def predicate(interaction: discord.Interaction) -> bool:
        if is_staff(interaction.user):
            return True
        raise NotStaff()

    return app_commands.check(predicate)


async def send(
    interaction: discord.Interaction,
    *,
    embed: discord.Embed | None = None,
    content: str | None = None,
    ephemeral: bool = True,
    view: discord.ui.View | None = None,
) -> None:
    """ตอบกลับได้ทั้งตอนที่ยังไม่ตอบและตอบไปแล้ว (defer/followup)"""
    kwargs = {"content": content, "embed": embed, "ephemeral": ephemeral}
    if view is not None:
        kwargs["view"] = view
    if interaction.response.is_done():
        await interaction.followup.send(**kwargs)
    else:
        await interaction.response.send_message(**kwargs)


def can_send(channel: discord.abc.GuildChannel | None, me: discord.Member) -> bool:
    if not isinstance(channel, discord.TextChannel):
        return False
    perms = channel.permissions_for(me)
    return perms.send_messages and perms.embed_links and perms.view_channel


# ───────────────────────── ภาษา / Language ─────────────────────────
LANG_CHOICES = [
    app_commands.Choice(name="🇹🇭 ไทย", value="th"),
    app_commands.Choice(name="🇬🇧 English", value="en"),
]
LangChoice = Optional[app_commands.Choice[str]]


def lang_option(func):
    """ใส่ใต้ @app_commands.describe — เพิ่มตัวเลือก language (ไทย/English) ให้คำสั่ง
    คำสั่งต้องมีพารามิเตอร์ `language: Optional[app_commands.Choice[str]] = None` เป็นตัวสุดท้าย"""
    func = app_commands.describe(language="🌐 ภาษาที่ใช้ตอบ / Response language")(func)
    return app_commands.choices(language=LANG_CHOICES)(func)
