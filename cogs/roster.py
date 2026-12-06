"""
📜 ฟีเจอร์เสริม: ทำเนียบนักเตะ & การ์ดโปรไฟล์ — /roster /roster-set /roster-remove /profile
คลิกขวาที่ชื่อสมาชิก → Apps → "ดูการ์ดนักเตะ" ก็ได้
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import find_role, send, staff_only
from utils.parsing import position_category
from utils.theme import Color, club_name, err, guild_icon, make_embed, ok, trunc, ts

CATEGORY_META = [
    ("GK",    "🧤", "ผู้รักษาประตู"),
    ("DEF",   "🛡️", "กองหลัง"),
    ("MID",   "⚙️", "กองกลาง"),
    ("FWD",   "⚔️", "กองหน้า"),
    ("OTHER", "🧩", "ยังไม่ระบุตำแหน่ง"),
]


def profile_embed(guild: discord.Guild, member: discord.Member, roster, stats: dict) -> discord.Embed:
    num = f"#{roster['number']}  " if roster and roster["number"] else ""
    lines = [member.mention]
    if roster:
        lines.append(f"> 📍 **{roster['position'] or 'ไม่ระบุตำแหน่ง'}**   ·   🎮 {roster['ign'] or member.display_name}")
        lines.append(f"> 📅 เข้าทีมเมื่อ {ts(roster['joined_at'], 'D')} ({ts(roster['joined_at'], 'R')})")
    else:
        lines.append("> ยังไม่อยู่ในทำเนียบนักเตะ")

    color = member.color.value if member.color.value else Color.BRAND
    embed = make_embed(guild, "PLAYER CARD", title=f"👕  {num}{member.display_name}",
                       description="\n".join(lines), color=color)
    embed.set_thumbnail(url=member.display_avatar.url)
    g, a = stats["goals"], stats["assists"]
    for name, value in (("⚽  ประตู", g), ("🅰️  แอสซิสต์", a), ("🔥  G+A", g + a),
                        ("🏅  MOTM", stats["motm"]), ("📊  มีส่วนร่วม", f"{stats['involved']} นัด"),
                        ("👑  อันดับดาวซัลโว", f"#{stats['goal_rank']}" if stats["goal_rank"] else "—")):
        embed.add_field(name=name, value=f"```{value}```", inline=True)
    embed.set_footer(text="สถิตินับจากทุกแมตช์ที่บันทึกด้วย /result")
    return embed


class Roster(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db
        self.ctx_menu = app_commands.ContextMenu(name="ดูการ์ดนักเตะ", callback=self.profile_context)

    async def cog_load(self):
        self.bot.tree.add_command(self.ctx_menu)

    async def cog_unload(self):
        self.bot.tree.remove_command(self.ctx_menu.name, type=self.ctx_menu.type)

    # ═════════════ /roster ═════════════
    @app_commands.command(name="roster", description="📜 ทำเนียบนักเตะ Main Team แยกตามตำแหน่ง")
    async def roster(self, interaction: discord.Interaction):
        guild = interaction.guild
        players = self.db.get_roster(guild.id)
        embed = make_embed(guild, "SQUAD", title="📜  ทำเนียบนักเตะ", color=Color.GOLD,
                           description=f"**{club_name(guild)}**  ·  นักเตะทั้งหมด **{len(players)}** คน")
        if not players:
            embed.description += "\n\nยังไม่มีนักเตะ — ผ่านคัดตัวด้วย `/tryout-pass` หรือเพิ่มเองด้วย `/roster-set`"
        for cat, emoji, label in CATEGORY_META:
            group = [p for p in players if position_category(p["position"]) == cat]
            if not group:
                continue
            rows = []
            for p in group:
                num = f"#{p['number']}" if p["number"] else "—"
                extra = f" · {trunc(p['position'], 12)}" if p["position"] else ""
                ign = f" · *{trunc(p['ign'], 18)}*" if p["ign"] else ""
                rows.append(f"`{num:>3}` <@{p['user_id']}>{extra}{ign}")
            value = "\n".join(rows)
            if len(value) > 1024:
                value = value[:1000].rsplit("\n", 1)[0] + "\n…"
            embed.add_field(name=f"{emoji}  {label} ({len(group)})", value=value, inline=False)
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text="ผ่านคัดตัวแล้วจะถูกเพิ่มอัตโนมัติ  •  แก้ไขด้วย /roster-set")
        await send(interaction, embed=embed, ephemeral=False)

    @app_commands.command(name="roster-set", description="✏️ เพิ่ม/แก้ไขข้อมูลนักเตะในทำเนียบ")
    @app_commands.describe(member="นักเตะ", number="เบอร์เสื้อ", position="ตำแหน่ง เช่น ST, CM, CB, GK",
                           ign="ชื่อในเกม")
    @staff_only()
    async def roster_set(self, interaction: discord.Interaction, member: discord.Member,
                         number: Optional[app_commands.Range[int, 1, 99]] = None,
                         position: str | None = None, ign: str | None = None):
        if number is not None:
            owner = self.db.number_owner(interaction.guild_id, number)
            if owner and owner["user_id"] != member.id:
                return await send(interaction, embed=err(f"เบอร์ {number} เป็นของ <@{owner['user_id']}> แล้ว"))
        self.db.upsert_roster(interaction.guild_id, member.id, number=number,
                              position=trunc(position, 20) if position else None,
                              ign=trunc(ign, 32) if ign else None)
        await send(interaction, embed=ok(f"อัปเดตข้อมูล {member.mention} ในทำเนียบนักเตะแล้ว"))

    @app_commands.command(name="roster-remove", description="🗑️ เอานักเตะออกจากทำเนียบ")
    @app_commands.describe(member="นักเตะ", remove_role="ถอดยศ Main Team Players ด้วยไหม")
    @staff_only()
    async def roster_remove(self, interaction: discord.Interaction, member: discord.Member,
                            remove_role: bool = False):
        removed = self.db.remove_roster(interaction.guild_id, member.id)
        note = ""
        if remove_role:
            role = find_role(interaction.guild, "main_team")
            if role and role in member.roles:
                try:
                    await member.remove_roles(role, reason=f"ออกจากทำเนียบโดย {interaction.user}")
                    note = " และถอดยศ Main Team Players แล้ว"
                except discord.Forbidden:
                    note = " (⚠️ ถอดยศไม่ได้ — เช็กลำดับยศบอท)"
        if not removed and not note:
            return await send(interaction, embed=err(f"{member.mention} ไม่ได้อยู่ในทำเนียบนักเตะ"))
        await send(interaction, embed=ok(f"เอา {member.mention} ออกจากทำเนียบแล้ว{note}"))

    # ═════════════ /profile ═════════════
    @app_commands.command(name="profile", description="🪪 การ์ดนักเตะ: เบอร์ ตำแหน่ง ประตู แอสซิสต์ MOTM")
    @app_commands.describe(member="นักเตะ (ไม่ใส่ = ตัวเอง)")
    async def profile(self, interaction: discord.Interaction, member: discord.Member | None = None):
        await self._send_profile(interaction, member or interaction.user, ephemeral=False)

    async def profile_context(self, interaction: discord.Interaction, member: discord.Member):
        await self._send_profile(interaction, member, ephemeral=True)

    async def _send_profile(self, interaction: discord.Interaction, member: discord.Member, ephemeral: bool):
        roster = self.db.get_roster_member(interaction.guild_id, member.id)
        stats = self.db.player_stats(interaction.guild_id, member.id)
        await send(interaction, embed=profile_embed(interaction.guild, member, roster, stats), ephemeral=ephemeral)


async def setup(bot):
    await bot.add_cog(Roster(bot))
