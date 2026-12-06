"""
📜 ฟีเจอร์เสริม: ทำเนียบนักเตะ & การ์ดโปรไฟล์ — /roster /roster-set /roster-remove /profile
Squad roster & player cards (Thai / English)
คลิกขวาที่ชื่อสมาชิก → Apps → "ดูการ์ดนักเตะ · Player Card" ก็ได้ (ใช้ภาษาที่ตั้งไว้ด้วย /language)
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import find_role, lang_option, send, staff_only
from utils.i18n import bi, resolve, tx
from utils.parsing import position_category
from utils.theme import Color, club_name, err, guild_icon, make_embed, ok, trunc, ts

CATEGORY_META = [  # (key, emoji, ไทย, English)
    ("GK",    "🧤", "ผู้รักษาประตู", "Goalkeepers"),
    ("DEF",   "🛡️", "กองหลัง", "Defenders"),
    ("MID",   "⚙️", "กองกลาง", "Midfielders"),
    ("FWD",   "⚔️", "กองหน้า", "Forwards"),
    ("OTHER", "🧩", "ยังไม่ระบุตำแหน่ง", "No position set"),
]


def profile_embed(guild: discord.Guild, member: discord.Member, roster, stats: dict,
                  lang: str = "th") -> discord.Embed:
    num = f"#{roster['number']}  " if roster and roster["number"] else ""
    lines = [member.mention]
    if roster:
        lines.append(f"> 📍 **{roster['position'] or tx(lang, 'ไม่ระบุตำแหน่ง', 'No position set')}**   ·   "
                     f"🎮 {roster['ign'] or member.display_name}")
        lines.append(tx(lang, f"> 📅 เข้าทีมเมื่อ {ts(roster['joined_at'], 'D')} ({ts(roster['joined_at'], 'R')})",
                        f"> 📅 Joined {ts(roster['joined_at'], 'D')} ({ts(roster['joined_at'], 'R')})"))
    else:
        lines.append(tx(lang, "> ยังไม่อยู่ในทำเนียบนักเตะ", "> Not on the squad roster yet"))

    color = member.color.value if member.color.value else Color.BRAND
    embed = make_embed(guild, "PLAYER CARD", title=f"👕  {num}{member.display_name}",
                       description="\n".join(lines), color=color)
    embed.set_thumbnail(url=member.display_avatar.url)
    g, a = stats["goals"], stats["assists"]
    for name, value in ((tx(lang, "⚽  ประตู", "⚽  Goals"), g), (tx(lang, "🅰️  แอสซิสต์", "🅰️  Assists"), a),
                        ("🔥  G+A", g + a), ("🏅  MOTM", stats["motm"]),
                        (tx(lang, "📊  มีส่วนร่วม", "📊  Involved in"),
                         tx(lang, f"{stats['involved']} นัด", f"{stats['involved']} matches")),
                        (tx(lang, "👑  อันดับดาวซัลโว", "👑  Scorer rank"),
                         f"#{stats['goal_rank']}" if stats["goal_rank"] else "—")):
        embed.add_field(name=name, value=f"```{value}```", inline=True)
    embed.set_footer(text=tx(lang, "สถิตินับจากทุกแมตช์ที่บันทึกด้วย /result",
                             "Stats come from every match logged with /result"))
    return embed


class Roster(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db
        self.ctx_menu = app_commands.ContextMenu(name="ดูการ์ดนักเตะ · Player Card", callback=self.profile_context)

    async def cog_load(self):
        self.bot.tree.add_command(self.ctx_menu)

    async def cog_unload(self):
        self.bot.tree.remove_command(self.ctx_menu.name, type=self.ctx_menu.type)

    # ═════════════ /roster ═════════════
    @app_commands.command(name="roster", description=bi("Main Team squad roster by position", "ทำเนียบนักเตะ Main Team แยกตามตำแหน่ง"))
    @lang_option
    async def roster(self, interaction: discord.Interaction,
                     language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        guild = interaction.guild
        players = self.db.get_roster(guild.id)
        embed = make_embed(guild, "SQUAD", title=tx(lang, "📜  ทำเนียบนักเตะ", "📜  Squad roster"), color=Color.GOLD,
                           description=f"**{club_name(guild)}**  ·  "
                                       + tx(lang, f"นักเตะทั้งหมด **{len(players)}** คน",
                                            f"**{len(players)}** players in total"))
        if not players:
            embed.description += tx(
                lang, "\n\nยังไม่มีนักเตะ — ผ่านคัดตัวด้วย `/tryout-pass` หรือเพิ่มเองด้วย `/roster-set`",
                "\n\nNo players yet — pass someone with `/tryout-pass` or add them with `/roster-set`")
        for cat, emoji, th_l, en_l in CATEGORY_META:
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
            embed.add_field(name=f"{emoji}  {tx(lang, th_l, en_l)} ({len(group)})", value=value, inline=False)
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text=tx(lang, "ผ่านคัดตัวแล้วจะถูกเพิ่มอัตโนมัติ  •  แก้ไขด้วย /roster-set",
                                 "Players who pass tryouts are added automatically  •  edit with /roster-set"))
        await send(interaction, embed=embed, ephemeral=False)

    @app_commands.command(name="roster-set", description=bi("Add / edit a player on the roster", "เพิ่ม/แก้ไขข้อมูลนักเตะในทำเนียบ"))
    @app_commands.describe(member=bi("Player", "นักเตะ"), number=bi("Shirt number", "เบอร์เสื้อ"),
                           position=bi("Position, e.g. ST, CM, CB, GK", "ตำแหน่ง เช่น ST, CM, CB, GK"),
                           ign=bi("In-game name", "ชื่อในเกม"))
    @lang_option
    @staff_only()
    async def roster_set(self, interaction: discord.Interaction, member: discord.Member,
                         number: Optional[app_commands.Range[int, 1, 99]] = None,
                         position: str | None = None, ign: str | None = None,
                         language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        if number is not None:
            owner = self.db.number_owner(interaction.guild_id, number)
            if owner and owner["user_id"] != member.id:
                return await send(interaction, embed=err(tx(
                    lang, f"เบอร์ {number} เป็นของ <@{owner['user_id']}> แล้ว",
                    f"Number {number} already belongs to <@{owner['user_id']}>.")))
        self.db.upsert_roster(interaction.guild_id, member.id, number=number,
                              position=trunc(position, 20) if position else None,
                              ign=trunc(ign, 32) if ign else None)
        await send(interaction, embed=ok(tx(lang, f"อัปเดตข้อมูล {member.mention} ในทำเนียบนักเตะแล้ว",
                                            f"Updated {member.mention} on the squad roster.")))

    @app_commands.command(name="roster-remove", description=bi("Remove a player from the roster", "เอานักเตะออกจากทำเนียบ"))
    @app_commands.describe(member=bi("Player", "นักเตะ"),
                           remove_role=bi("Also remove the Main Team Players role?", "ถอดยศ Main Team Players ด้วยไหม"))
    @lang_option
    @staff_only()
    async def roster_remove(self, interaction: discord.Interaction, member: discord.Member,
                            remove_role: bool = False, language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        removed = self.db.remove_roster(interaction.guild_id, member.id)
        note = ""
        if remove_role:
            role = find_role(interaction.guild, "main_team")
            if role and role in member.roles:
                try:
                    await member.remove_roles(role, reason=tx(lang, f"ออกจากทำเนียบโดย {interaction.user}",
                                                              f"Removed from roster by {interaction.user}"))
                    note = tx(lang, " และถอดยศ Main Team Players แล้ว", " and removed the Main Team Players role")
                except discord.Forbidden:
                    note = tx(lang, " (⚠️ ถอดยศไม่ได้ — เช็กลำดับยศบอท)",
                              " (⚠️ couldn't remove the role — check the bot's role order)")
        if not removed and not note:
            return await send(interaction, embed=err(tx(lang, f"{member.mention} ไม่ได้อยู่ในทำเนียบนักเตะ",
                                                        f"{member.mention} isn't on the squad roster.")))
        await send(interaction, embed=ok(tx(lang, f"เอา {member.mention} ออกจากทำเนียบแล้ว{note}",
                                            f"Removed {member.mention} from the roster{note}.")))

    # ═════════════ /profile ═════════════
    @app_commands.command(name="profile", description=bi("Player card: number, position, goals, assists, MOTM", "การ์ดนักเตะ: เบอร์ ตำแหน่ง ประตู แอสซิสต์ MOTM"))
    @app_commands.describe(member=bi("Player (blank = yourself)", "นักเตะ (ไม่ใส่ = ตัวเอง)"))
    @lang_option
    async def profile(self, interaction: discord.Interaction, member: discord.Member | None = None,
                      language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        await self._send_profile(interaction, member or interaction.user, ephemeral=False, lang=lang)

    async def profile_context(self, interaction: discord.Interaction, member: discord.Member):
        await self._send_profile(interaction, member, ephemeral=True, lang=resolve(self.db, interaction))

    async def _send_profile(self, interaction: discord.Interaction, member: discord.Member, ephemeral: bool,
                            lang: str):
        roster = self.db.get_roster_member(interaction.guild_id, member.id)
        stats = self.db.player_stats(interaction.guild_id, member.id)
        await send(interaction, embed=profile_embed(interaction.guild, member, roster, stats, lang),
                   ephemeral=ephemeral)


async def setup(bot):
    await bot.add_cog(Roster(bot))
