"""
🛠️ คำสั่งทั่วไป — /help /setup-check /language  (General commands, Thai / English)
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import LANG_CHOICES, can_send, find_channel, find_role, is_staff, lang_option, send, staff_only
from utils.i18n import bi, resolve, tx
from utils.theme import Color, club_name, err, guild_icon, make_embed, ok

# (หัวข้อ ไทย, หัวข้อ EN, เนื้อหา ไทย, เนื้อหา EN)
HELP_SECTIONS = [
    ("📋  ไลน์อัพ & เช็กชื่อลงสนาม", "📋  Lineups & squad check-in",
     "`/lineup` สร้างแผน 4 / 5 / 7 คน (รวมโกล) เช่น `2-2` `3-2-1` ให้นักเตะกดจองตำแหน่งเอง 🔒",
     "`/lineup` builds a 4 / 5 / 7-a-side (GK included) plan like `2-2` or `3-2-1`; players book their own spot 🔒"),
    ("📈  ผลแข่ง & สถิติสโมสร", "📈  Results & club stats",
     "`/result` บันทึกผล + การ์ดสรุปส่งเข้าห้องผลแข่ง 🔒\n"
     "`/topscorer` อันดับดาวซัลโว / แอสซิสต์ / G+A / MOTM\n"
     "`/clubstats` ชนะ-เสมอ-แพ้ ประตู ฟอร์ม สตรีค\n"
     "`/history` ผล 10 นัดล่าสุด  ·  `/result-delete` ลบผลที่ผิด 🔒",
     "`/result` logs a result + posts a summary card to the results channel 🔒\n"
     "`/topscorer` leaderboard: goals / assists / G+A / MOTM\n"
     "`/clubstats` W-D-L, goals, form, streaks\n"
     "`/history` last 10 results  ·  `/result-delete` remove a wrong result 🔒"),
    ("🏅  คัดตัวนักเตะ", "🏅  Player tryouts",
     "`/tryout-panel` โพสต์ป้ายรับสมัครพร้อมปุ่ม 🔒\n"
     "`/tryout-pass` ผ่าน → ถอด Trialists ใส่ Main Team Players 🔒\n"
     "`/tryout-fail` ไม่ผ่าน → ถอดยศ + DM แจ้ง 🔒",
     "`/tryout-panel` posts the sign-up panel with a button 🔒\n"
     "`/tryout-pass` passed → remove Trialists, add Main Team Players 🔒\n"
     "`/tryout-fail` not passed → remove role + DM the applicant 🔒"),
    ("🎮  หาทีมอุ่นเครื่อง", "🎮  Scrim finder",
     "`/scrim` ประกาศหาคู่ซ้อม + แท็ก @Scrim Ping, มีปุ่มปิดเป็น CLOSED และแจ้งเตือนก่อนเริ่ม 🔒",
     "`/scrim` posts a scrim request + pings @Scrim Ping; a button marks it CLOSED and players get a reminder 🔒"),
    ("🏋️  เช็กชื่อซ้อม", "🏋️  Training check-in",
     "`/training` นัดซ้อม ให้นักเตะกด มา / ไม่แน่ใจ / ไม่ว่าง 🔒",
     "`/training` schedules training; players reply going / maybe / can't 🔒"),
    ("📜  นักเตะ", "📜  Players",
     "`/roster` ทำเนียบนักเตะ  ·  `/profile` การ์ดนักเตะ\n"
     "`/roster-set` `/roster-remove` แก้ทำเนียบ 🔒\n"
     "คลิกขวาที่ชื่อ → Apps → **ดูการ์ดนักเตะ**",
     "`/roster` squad roster  ·  `/profile` player card\n"
     "`/roster-set` `/roster-remove` edit the roster 🔒\n"
     "Right-click a name → Apps → **Player Card**"),
    ("🌐  ภาษา", "🌐  Language",
     "ทุกคำสั่งมีตัวเลือก `language` (ไทย / English) · ตั้งภาษาเริ่มต้นของคุณด้วย `/language`\n"
     "สตาฟฟ์ตั้งภาษาของทั้งเซิร์ฟเวอร์ได้ด้วย `/language scope:Server`",
     "Every command has a `language` option (ไทย / English) · set your own default with `/language`\n"
     "Staff can set the server default with `/language scope:Server`"),
]


class General(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    @app_commands.command(name="help", description=bi("Guide to all club bot commands", "คู่มือคำสั่งทั้งหมดของบอทสโมสร"))
    @lang_option
    async def help(self, interaction: discord.Interaction, language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        guild = interaction.guild
        embed = make_embed(
            guild, "HELP", title=tx(lang, "⚽  คู่มือบอทสโมสร", "⚽  Club bot guide"), color=Color.BRAND,
            description=tx(lang,
                           f"ทุกอย่างที่ **{club_name(guild)}** ใช้จัดการทีม อยู่ในคำสั่งเดียว\n"
                           "🔒 = เฉพาะสตาฟฟ์ / โค้ช / กัปตัน",
                           f"Everything **{club_name(guild)}** uses to run the team, in one place.\n"
                           "🔒 = staff / coach / captain only"))
        for th_n, en_n, th_v, en_v in HELP_SECTIONS:
            embed.add_field(name=tx(lang, th_n, en_n), value=tx(lang, th_v, en_v), inline=False)
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text=tx(lang, "แอดมิน: ใช้ /setup-check เพื่อตรวจว่าบอทเจอห้องและยศครบ",
                                 "Admins: run /setup-check to verify the bot can find all channels and roles"))
        await send(interaction, embed=embed)

    @app_commands.command(name="language", description=bi("Set the bot's default language (ไทย / English)", "ตั้งภาษาเริ่มต้นของบอท"))
    @app_commands.describe(language=bi("Language", "ภาษา"),
                           scope=bi("Just me (default) or the whole server (staff)", "แค่ฉัน (ค่าเริ่มต้น) หรือทั้งเซิร์ฟเวอร์ (สตาฟฟ์)"))
    @app_commands.choices(language=LANG_CHOICES, scope=[
        app_commands.Choice(name="👤 Me · ฉัน", value="me"),
        app_commands.Choice(name="🏠 Server · ทั้งเซิร์ฟเวอร์ (staff)", value="server"),
    ])
    async def language(self, interaction: discord.Interaction, language: app_commands.Choice[str],
                       scope: Optional[app_commands.Choice[str]] = None):
        lang = language.value
        if scope and scope.value == "server":
            if not is_staff(interaction.user):
                return await send(interaction, embed=err(tx(
                    lang, "คำสั่งนี้สำหรับ **สตาฟฟ์ / โค้ช / กัปตัน** เท่านั้น",
                    "Only **staff / coach / captain** can set the server language.")))
            self.db.set_guild_lang(interaction.guild_id, lang)
            msg = tx(lang, "ตั้งภาษาเริ่มต้นของเซิร์ฟเวอร์เป็น **ไทย** แล้ว (คนที่ตั้งภาษาเองไว้จะใช้ภาษาของตัวเอง)",
                     "Server default language set to **English** (members with their own setting keep it).")
        else:
            self.db.set_user_lang(interaction.user.id, lang)
            msg = tx(lang, "ตั้งภาษาของคุณเป็น **ไทย** แล้ว", "Your language is now **English**.")
        await send(interaction, embed=ok(msg))

    @app_commands.command(name="setup-check", description=bi("Check the bot can see channels/roles and has permissions", "ตรวจว่าบอทเจอห้อง/ยศ และมีสิทธิ์ครบไหม"))
    @lang_option
    @staff_only()
    async def setup_check(self, interaction: discord.Interaction,
                          language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        guild = interaction.guild
        me = guild.me
        problems = 0

        ch_lines = []
        for key, (keyword, _) in config.CHANNELS.items():
            ch = find_channel(guild, key)
            if ch is None:
                optional = key == "app_review"
                note = tx(lang, " (ไม่บังคับ)", " (optional)") if optional else ""
                ch_lines.append(f"{'➖' if optional else '❌'} `{keyword}` — {tx(lang, 'ไม่พบ', 'not found')}{note}")
                problems += 0 if optional else 1
            elif not can_send(ch, me):
                ch_lines.append(f"⚠️ {ch.mention} — " + tx(lang, "บอทส่งข้อความ/Embed ไม่ได้",
                                                           "the bot can't send messages/embeds here"))
                problems += 1
            else:
                ch_lines.append(f"✅ {ch.mention}")

        role_lines = []
        for key, (name, _) in config.ROLES.items():
            role = find_role(guild, key)
            if role is None:
                role_lines.append(f"❌ `{name}` — {tx(lang, 'ไม่พบ', 'not found')}")
                problems += 1
            elif role >= me.top_role:
                role_lines.append(f"⚠️ {role.mention} — " + tx(
                    lang, "อยู่สูงกว่ายศบอท (ลากยศบอทขึ้นไปเหนือยศนี้)",
                    "is above the bot's role (drag the bot's role above it)"))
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
        summary = (tx(lang, "พร้อมใช้งานครบทุกระบบ 🎉", "Everything is ready 🎉") if problems == 0
                   else tx(lang, f"พบ **{problems}** จุดที่ต้องแก้", f"Found **{problems}** thing(s) to fix"))
        embed = make_embed(guild, "SETUP CHECK", title=tx(lang, "🛠️  ตรวจการตั้งค่า", "🛠️  Setup check"),
                           description=summary, color=color)
        embed.add_field(name=tx(lang, "📺  ห้อง", "📺  Channels"), value="\n".join(ch_lines), inline=False)
        embed.add_field(name=tx(lang, "🎭  ยศ", "🎭  Roles"), value="\n".join(role_lines), inline=True)
        embed.add_field(name=tx(lang, "🔑  สิทธิ์บอท", "🔑  Bot permissions"), value="\n".join(perm_lines), inline=True)
        embed.set_footer(text=tx(lang, "ชื่อห้อง/ยศไม่ตรง? ใส่ ID ในไฟล์ .env ได้เลย",
                                 "Names don't match? Put the IDs in your .env file"))
        await send(interaction, embed=embed)


async def setup(bot):
    await bot.add_cog(General(bot))
