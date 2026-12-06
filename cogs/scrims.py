"""
🎮 ระบบหาทีมอุ่นเครื่อง — /scrim  (Scrim finder, Thai / English)
ประกาศ + แท็ก @Scrim Ping → นักเตะกดลงชื่อ → โฮสต์กด "หาคู่ซ้อมได้แล้ว" → CLOSED อัตโนมัติ
มีแจ้งเตือนก่อนเริ่ม และปิดประกาศที่หมดเวลาให้เอง
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
from utils.guild import can_send, find_channel, find_role, is_staff, lang_option, send, staff_only
from utils.i18n import bi, norm, resolve, tx
from utils.parsing import TimeParseError, parse_time
from utils.theme import Color, bar, err, make_embed, ok, trunc, ts

log = logging.getLogger("clubbot.scrims")

STATUS = {  # (สี, ไทย, English)
    "open":      (Color.OPEN,   "🟢 **OPEN** — กำลังหาคู่ซ้อม ทีมไหนสนใจทักโฮสต์ได้เลย!",
                                "🟢 **OPEN** — looking for an opponent. Interested teams, DM the host!"),
    "closed":    (Color.CLOSED, "🔴 **CLOSED** — ได้คู่ซ้อมแล้ว", "🔴 **CLOSED** — opponent found"),
    "cancelled": (Color.MUTED,  "⚫ **CANCELLED** — ยกเลิกแล้ว", "⚫ **CANCELLED**"),
    "expired":   (Color.MUTED,  "⚪ **EXPIRED** — หมดเวลา ไม่ได้คู่ซ้อม", "⚪ **EXPIRED** — time ran out, no opponent found"),
}


def _lang(scrim) -> str:
    return norm(scrim["lang"])


def _team_size(mode: str) -> int:
    try:
        return int(mode.lower().split("v")[0])
    except ValueError:
        return 5


def build_embed(guild, scrim, players) -> discord.Embed:
    lang = _lang(scrim)
    color, th_s, en_s = STATUS[scrim["status"]]
    status_text = tx(lang, th_s, en_s)
    if scrim["status"] == "closed" and scrim["opponent"]:
        status_text += f": **{scrim['opponent']}**"
    embed = make_embed(guild, "SCRIM FINDER",
                       title=tx(lang, f"🎮  หาทีมอุ่นเครื่อง  ·  {scrim['mode']}", f"🎮  Scrim finder  ·  {scrim['mode']}"),
                       description=f"> {status_text}", color=color)
    embed.add_field(name=tx(lang, "🕘  เวลา", "🕘  Time"),
                    value=f"{ts(scrim['start_ts'], 'F')}\n{ts(scrim['start_ts'], 'R')}", inline=True)
    embed.add_field(name=tx(lang, "🎯  โหมด", "🎯  Mode"), value=f"**{scrim['mode']}**", inline=True)
    embed.add_field(name=tx(lang, "📣  โฮสต์", "📣  Host"), value=f"<@{scrim['host_id']}>", inline=True)
    if scrim["opponent"]:
        embed.add_field(name=tx(lang, "⚔️  คู่ซ้อม", "⚔️  Opponent"), value=f"**{scrim['opponent']}**", inline=True)
    if scrim["note"]:
        embed.add_field(name=tx(lang, "📝  รายละเอียด", "📝  Details"), value=scrim["note"], inline=False)

    size = _team_size(scrim["mode"])
    if players:
        rows = []
        for i, p in enumerate(players, 1):
            tag = "" if i <= size else tx(lang, "  *(สำรอง)*", "  *(sub)*")
            rows.append(f"`{i:>2}` <@{p['user_id']}>{tag}")
        roster = "\n".join(rows)
    else:
        roster = tx(lang, "*ยังไม่มี — กด 🙋 พร้อมลงเล่น*", "*Nobody yet — press 🙋 Ready to play*")
    embed.add_field(
        name=f"{tx(lang, '👥  นักเตะพร้อมลง', '👥  Players ready')}  `{bar(min(len(players), size), size, size)}`  {len(players)}/{size}",
        value=roster, inline=False)
    embed.set_footer(text=f"Scrim #{scrim['id']}  •  " + tx(lang, "กด 🙋 เพื่อลงชื่อ / กดซ้ำเพื่อถอนชื่อ",
                                                           "Press 🙋 to join / press again to withdraw"))
    return embed


def build_view(scrim) -> discord.ui.View | None:
    if scrim["status"] not in ("open", "closed"):
        return None
    lang = _lang(scrim)
    sid = scrim["id"]
    view = discord.ui.View(timeout=None)
    view.add_item(ScrimButton(sid, "join", tx(lang, "พร้อมลงเล่น", "Ready to play"), "🙋", discord.ButtonStyle.primary))
    if scrim["status"] == "open":
        view.add_item(ScrimButton(sid, "confirm", tx(lang, "หาคู่ซ้อมได้แล้ว", "Opponent found"), "✅",
                                  discord.ButtonStyle.success))
    else:
        view.add_item(ScrimButton(sid, "reopen", tx(lang, "เปิดหาใหม่", "Reopen"), "🔓", discord.ButtonStyle.secondary))
    view.add_item(ScrimButton(sid, "cancel", tx(lang, "ยกเลิก", "Cancel"), "🗑️", discord.ButtonStyle.danger))
    return view


class ScrimButton(discord.ui.DynamicItem[discord.ui.Button],
                  template=r"scrim:(?P<sid>\d+):(?P<act>join|confirm|reopen|cancel)"):
    def __init__(self, sid: int, act: str, label: str | None = None, emoji: str | None = None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary):
        super().__init__(discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"scrim:{sid}:{act}"))
        self.sid, self.act = sid, act

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(int(match["sid"]), match["act"])

    async def callback(self, interaction: discord.Interaction):
        cog: Scrims = interaction.client.get_cog("Scrims")
        await cog.handle_button(interaction, self.sid, self.act)


class OpponentModal(discord.ui.Modal):
    def __init__(self, sid: int, lang: str = "th"):
        super().__init__(title=tx(lang, "✅ ได้คู่ซ้อมแล้ว!", "✅ Opponent found!"))
        self.sid = sid
        self.opponent = discord.ui.TextInput(label=tx(lang, "ชื่อทีมคู่ซ้อม", "Opponent team name"), max_length=50,
                                             placeholder=tx(lang, "เช่น Tigers FC", "e.g. Tigers FC"))
        self.add_item(self.opponent)

    async def on_submit(self, interaction: discord.Interaction):
        cog: Scrims = interaction.client.get_cog("Scrims")
        cog.db.set_scrim_status(self.sid, "closed", self.opponent.value.strip())
        await cog.refresh(interaction, self.sid)


class Scrims(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        self.bot.add_dynamic_items(ScrimButton)
        self.scheduler.start()

    async def cog_unload(self):
        self.bot.remove_dynamic_items(ScrimButton)
        self.scheduler.cancel()

    # ═════════════ /scrim ═════════════
    @app_commands.command(
        name="scrim",
        description=bi("Post a scrim request + ping @Scrim Ping", "ประกาศหาทีมอุ่นเครื่อง + แท็ก @Scrim Ping"))
    @app_commands.describe(time=bi("Time, e.g. 21:00, tomorrow 20:30, 25/12 21:00", "เวลา เช่น 21:00, พรุ่งนี้ 20:30"),
                           mode=bi("Match mode", "โหมดการแข่ง"),
                           note=bi("Extra details: rank, server, rules", "รายละเอียดเพิ่มเติม เช่น แรงค์ เซิร์ฟเวอร์ กติกา"))
    @app_commands.choices(mode=[app_commands.Choice(name=m, value=m) for m in config.SCRIM_MODES])
    @lang_option
    @staff_only()
    async def scrim(self, interaction: discord.Interaction, time: str,
                    mode: app_commands.Choice[str], note: str | None = None,
                    language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        try:
            start = parse_time(time, config.TZ, lang=lang)
        except TimeParseError as e:
            return await send(interaction, embed=err(str(e)))
        if start.timestamp() < _now():
            return await send(interaction, embed=err(tx(lang, "เวลานี้ผ่านไปแล้ว", "That time has already passed.")))

        guild = interaction.guild
        channel = find_channel(guild, "scrims")
        if not can_send(channel, guild.me):
            channel = interaction.channel
        sid = self.db.add_scrim(guild.id, channel.id, interaction.user.id, int(start.timestamp()),
                                mode.value, trunc(note, 300) if note else None, lang)
        scrim = self.db.get_scrim(sid)

        role = find_role(guild, "scrim_ping")
        ping = f"{role.mention} " if role else ""
        msg = await channel.send(
            content=ping + tx(lang, f"📢 หาทีมอุ่นเครื่อง **{mode.value}** เวลา {ts(start, 't')} — ใครว่างกด 🙋 เลย!",
                              f"📢 Scrim wanted: **{mode.value}** at {ts(start, 't')} — free? Press 🙋!"),
            embed=build_embed(guild, scrim, []), view=build_view(scrim),
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
        self.db.set_scrim_message(sid, msg.id)
        await send(interaction, embed=ok(tx(lang, f"ประกาศหาทีมอุ่นเครื่องแล้ว → {msg.jump_url}",
                                            f"Scrim request posted → {msg.jump_url}")))

    # ═════════════ ปุ่ม / Buttons ═════════════
    async def handle_button(self, interaction: discord.Interaction, sid: int, act: str):
        scrim = self.db.get_scrim(sid)
        if not scrim or scrim["status"] not in ("open", "closed"):
            return await send(interaction, embed=err(tx(resolve(self.db, interaction),
                                                        "ประกาศนี้ปิดไปแล้ว", "This scrim post is closed.")))
        lang = _lang(scrim)
        user = interaction.user
        is_host = user.id == scrim["host_id"] or is_staff(user)

        if act == "join":
            self.db.toggle_scrim_player(sid, user.id, user.display_name)
            return await self.refresh(interaction, sid)
        if not is_host:
            return await send(interaction, embed=err(tx(lang, "เฉพาะโฮสต์หรือสตาฟฟ์เท่านั้น",
                                                        "Only the host or staff can do that.")))
        if act == "confirm":
            return await interaction.response.send_modal(OpponentModal(sid, lang))
        if act == "reopen":
            self.db.reopen_scrim(sid)
        elif act == "cancel":
            self.db.set_scrim_status(sid, "cancelled")
        await self.refresh(interaction, sid)

    async def refresh(self, interaction: discord.Interaction, sid: int):
        scrim = self.db.get_scrim(sid)
        players = self.db.scrim_players(sid)
        await interaction.response.edit_message(embed=build_embed(interaction.guild, scrim, players),
                                                view=build_view(scrim))

    # ═════════════ แจ้งเตือน / หมดเวลา / Reminders & expiry ═════════════
    @tasks.loop(minutes=1)
    async def scheduler(self):
        now = _now()
        lead = config.SCRIM_REMINDER_MINUTES * 60
        for scrim in self.db.scrims_needing_reminder(now, lead):
            self.db.mark_scrim_reminded(scrim["id"])
            channel = self.bot.get_channel(scrim["channel_id"])
            if not isinstance(channel, discord.TextChannel):
                continue
            lang = _lang(scrim)
            players = self.db.scrim_players(scrim["id"])
            mentions = " ".join({f"<@{scrim['host_id']}>", *(f"<@{p['user_id']}>" for p in players)})
            opp = scrim["opponent"] or tx(lang, "คู่ซ้อม", "opponent")
            embed = make_embed(
                channel.guild, "SCRIM FINDER", color=Color.GOLD,
                title=tx(lang, f"⏰  สกริมกำลังจะเริ่ม {ts(scrim['start_ts'], 'R')}!",
                         f"⏰  Scrim starts {ts(scrim['start_ts'], 'R')}!"),
                description=(f"⚔️ vs **{opp}**  ·  🎯 {scrim['mode']}\n"
                             f"🕘 {ts(scrim['start_ts'], 't')}  — "
                             + tx(lang, "เข้าห้องเตรียมตัวได้เลย 🔥", "get ready, join the lobby 🔥")),
            )
            try:
                await channel.send(content=mentions, embed=embed,
                                   reference=channel.get_partial_message(scrim["message_id"]),
                                   mention_author=False)
            except discord.HTTPException:
                log.warning("ส่งแจ้งเตือนสกริม #%s ไม่ได้ / couldn't send scrim reminder #%s", scrim["id"], scrim["id"])

        for scrim in self.db.scrims_to_expire(now):
            self.db.set_scrim_status(scrim["id"], "expired")
            await self._edit_message(self.db.get_scrim(scrim["id"]))

    @scheduler.before_loop
    async def _wait_ready(self):
        await self.bot.wait_until_ready()

    async def _edit_message(self, scrim):
        guild = self.bot.get_guild(scrim["guild_id"])
        channel = self.bot.get_channel(scrim["channel_id"])
        if not guild or not isinstance(channel, discord.TextChannel) or not scrim["message_id"]:
            return
        try:
            await channel.get_partial_message(scrim["message_id"]).edit(
                embed=build_embed(guild, scrim, self.db.scrim_players(scrim["id"])), view=build_view(scrim))
        except discord.HTTPException:
            pass


def _now() -> int:
    return int(time.time())


async def setup(bot):
    await bot.add_cog(Scrims(bot))
