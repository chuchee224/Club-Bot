"""
🛠️ คำสั่งทั่วไป — /help /setup-check
"""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import can_send, find_channel, find_role, send, staff_only
from utils.theme import Color, club_name, guild_icon, make_embed

HELP_SECTIONS = [
    ("📋  ไลน์อัพ & เช็กชื่อลงสนาม",
     "`/lineup` สร้างแผน เช่น `3-1-2` `4-3-3` ให้นักเตะกดจองตำแหน่งเอง 🔒"),
    ("📈  ผลแข่ง & สถิติสโมสร",
     "`/result` บันทึกผล + การ์ดสรุปส่งเข้าห้องผลแข่ง 🔒\n"
     "`/topscorer` อันดับดาวซัลโว / แอสซิสต์ / G+A / MOTM\n"
     "`/clubstats` ชนะ-เสมอ-แพ้ ประตู ฟอร์ม สตรีค\n"
     "`/history` ผล 10 นัดล่าสุด  ·  `/result-delete` ลบผลที่ผิด 🔒"),
    ("🏅  คัดตัวนักเตะ",
     "`/tryout-panel` โพสต์ป้ายรับสมัครพร้อมปุ่ม 🔒\n"
     "`/tryout-pass` ผ่าน → ถอด Trialists ใส่ Main Team Players 🔒\n"
     "`/tryout-fail` ไม่ผ่าน → ถอดยศ + DM แจ้ง 🔒"),
    ("🎮  หาทีมอุ่นเครื่อง",
     "`/scrim` ประกาศหาคู่ซ้อม + แท็ก @Scrim Ping, มีปุ่มปิดเป็น CLOSED และแจ้งเตือนก่อนเริ่ม 🔒"),
    ("🏋️  เช็กชื่อซ้อม",
     "`/training` นัดซ้อม ให้นักเตะกด มา / ไม่แน่ใจ / ไม่ว่าง 🔒"),
    ("📜  นักเตะ",
     "`/roster` ทำเนียบนักเตะ  ·  `/profile` การ์ดนักเตะ\n"
     "`/roster-set` `/roster-remove` แก้ทำเนียบ 🔒\n"
     "คลิกขวาที่ชื่อ → Apps → **ดูการ์ดนักเตะ**"),
]


class General(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="help", description="📖 คู่มือคำสั่งทั้งหมดของบอทสโมสร")
    async def help(self, interaction: discord.Interaction):
        guild = interaction.guild
        embed = make_embed(guild, "HELP", title="⚽  คู่มือบอทสโมสร", color=Color.BRAND,
                           description=f"ทุกอย่างที่ **{club_name(guild)}** ใช้จัดการทีม อยู่ในคำสั่งเดียว\n"
                                       "🔒 = เฉพาะสตาฟฟ์ / โค้ช / กัปตัน")
        for name, value in HELP_SECTIONS:
            embed.add_field(name=name, value=value, inline=False)
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text="แอดมิน: ใช้ /setup-check เพื่อตรวจว่าบอทเจอห้องและยศครบ")
        await send(interaction, embed=embed)

    @app_commands.command(name="setup-check", description="🛠️ ตรวจว่าบอทเจอห้อง/ยศ และมีสิทธิ์ครบไหม")
    @staff_only()
    async def setup_check(self, interaction: discord.Interaction):
        guild = interaction.guild
        me = guild.me
        problems = 0

        ch_lines = []
        for key, (keyword, _) in config.CHANNELS.items():
            ch = find_channel(guild, key)
            if ch is None:
                optional = key == "app_review"
                ch_lines.append(f"{'➖' if optional else '❌'} `{keyword}` — ไม่พบ{' (ไม่บังคับ)' if optional else ''}")
                problems += 0 if optional else 1
            elif not can_send(ch, me):
                ch_lines.append(f"⚠️ {ch.mention} — บอทส่งข้อความ/Embed ไม่ได้")
                problems += 1
            else:
                ch_lines.append(f"✅ {ch.mention}")

        role_lines = []
        for key, (name, _) in config.ROLES.items():
            role = find_role(guild, key)
            if role is None:
                role_lines.append(f"❌ `{name}` — ไม่พบ")
                problems += 1
            elif role >= me.top_role:
                role_lines.append(f"⚠️ {role.mention} — อยู่สูงกว่ายศบอท (ลากยศบอทขึ้นไปเหนือยศนี้)")
                problems += 1
            else:
                role_lines.append(f"✅ {role.mention}")

        perm_lines = []
        for perm, label in (("manage_roles", "Manage Roles"), ("embed_links", "Embed Links"),
                            ("send_messages", "Send Messages"), ("mention_everyone", "Mention roles")):
            has = getattr(me.guild_permissions, perm)
            perm_lines.append(f"{'✅' if has else '❌'} {label}")
            if not has and perm != "mention_everyone":
                problems += 1

        color = Color.WIN if problems == 0 else Color.DRAW
        summary = "พร้อมใช้งานครบทุกระบบ 🎉" if problems == 0 else f"พบ **{problems}** จุดที่ต้องแก้"
        embed = make_embed(guild, "SETUP CHECK", title="🛠️  ตรวจการตั้งค่า", description=summary, color=color)
        embed.add_field(name="📺  ห้อง", value="\n".join(ch_lines), inline=False)
        embed.add_field(name="🎭  ยศ", value="\n".join(role_lines), inline=True)
        embed.add_field(name="🔑  สิทธิ์บอท", value="\n".join(perm_lines), inline=True)
        embed.set_footer(text="ชื่อห้อง/ยศไม่ตรง? ใส่ ID ในไฟล์ .env ได้เลย")
        await send(interaction, embed=embed)


async def setup(bot):
    await bot.add_cog(General(bot))
