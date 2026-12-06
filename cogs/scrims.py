"""
🎮 ระบบหาทีมอุ่นเครื่อง — /scrim
ประกาศ + แท็ก @Scrim Ping → นักเตะกดลงชื่อ → โฮสต์กด "หาคู่ซ้อมได้แล้ว" → CLOSED อัตโนมัติ
มีแจ้งเตือนก่อนเริ่ม และปิดประกาศที่หมดเวลาให้เอง
"""
from __future__ import annotations

import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
from utils.guild import can_send, find_channel, find_role, is_staff, send, staff_only
from utils.parsing import TimeParseError, parse_time
from utils.theme import Color, bar, err, make_embed, ok, trunc, ts

log = logging.getLogger("clubbot.scrims")

STATUS = {
    "open":      (Color.OPEN,   "🟢 **OPEN** — กำลังหาคู่ซ้อม ทีมไหนสนใจทักโฮสต์ได้เลย!"),
    "closed":    (Color.CLOSED, "🔴 **CLOSED** — ได้คู่ซ้อมแล้ว"),
    "cancelled": (Color.MUTED,  "⚫ **CANCELLED** — ยกเลิกแล้ว"),
    "expired":   (Color.MUTED,  "⚪ **EXPIRED** — หมดเวลา ไม่ได้คู่ซ้อม"),
}


def _team_size(mode: str) -> int:
    try:
        return int(mode.lower().split("v")[0])
    except ValueError:
        return 5


def build_embed(guild, scrim, players) -> discord.Embed:
    color, status_text = STATUS[scrim["status"]]
    if scrim["status"] == "closed" and scrim["opponent"]:
        status_text += f": **{scrim['opponent']}**"
    embed = make_embed(guild, "SCRIM FINDER", title=f"🎮  หาทีมอุ่นเครื่อง  ·  {scrim['mode']}",
                       description=f"> {status_text}", color=color)
    embed.add_field(name="🕘  เวลา", value=f"{ts(scrim['start_ts'], 'F')}\n{ts(scrim['start_ts'], 'R')}", inline=True)
    embed.add_field(name="🎯  โหมด", value=f"**{scrim['mode']}**", inline=True)
    embed.add_field(name="📣  โฮสต์", value=f"<@{scrim['host_id']}>", inline=True)
    if scrim["opponent"]:
        embed.add_field(name="⚔️  คู่ซ้อม", value=f"**{scrim['opponent']}**", inline=True)
    if scrim["note"]:
        embed.add_field(name="📝  รายละเอียด", value=scrim["note"], inline=False)

    size = _team_size(scrim["mode"])
    if players:
        rows = []
        for i, p in enumerate(players, 1):
            tag = "" if i <= size else "  *(สำรอง)*"
            rows.append(f"`{i:>2}` <@{p['user_id']}>{tag}")
        roster = "\n".join(rows)
    else:
        roster = "*ยังไม่มี — กด 🙋 พร้อมลงเล่น*"
    embed.add_field(name=f"👥  นักเตะพร้อมลง  `{bar(min(len(players), size), size, size)}`  {len(players)}/{size}",
                    value=roster, inline=False)
    embed.set_footer(text=f"Scrim #{scrim['id']}  •  กด 🙋 เพื่อลงชื่อ / กดซ้ำเพื่อถอนชื่อ")
    return embed


def build_view(scrim) -> discord.ui.View | None:
    if scrim["status"] not in ("open", "closed"):
        return None
    sid = scrim["id"]
    view = discord.ui.View(timeout=None)
    view.add_item(ScrimButton(sid, "join", "พร้อมลงเล่น", "🙋", discord.ButtonStyle.primary))
    if scrim["status"] == "open":
        view.add_item(ScrimButton(sid, "confirm", "หาคู่ซ้อมได้แล้ว", "✅", discord.ButtonStyle.success))
    else:
        view.add_item(ScrimButton(sid, "reopen", "เปิดหาใหม่", "🔓", discord.ButtonStyle.secondary))
    view.add_item(ScrimButton(sid, "cancel", "ยกเลิก", "🗑️", discord.ButtonStyle.danger))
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


class OpponentModal(discord.ui.Modal, title="✅ ได้คู่ซ้อมแล้ว!"):
    opponent = discord.ui.TextInput(label="ชื่อทีมคู่ซ้อม", max_length=50, placeholder="เช่น Tigers FC")

    def __init__(self, sid: int):
        super().__init__()
        self.sid = sid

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
    @app_commands.command(name="scrim", description="🎮 ประกาศหาทีมอุ่นเครื่อง + แท็ก @Scrim Ping")
    @app_commands.describe(time="เวลา เช่น 21:00, พรุ่งนี้ 20:30, 25/12 21:00",
                           mode="โหมดการแข่ง", note="รายละเอียดเพิ่มเติม เช่น แรงค์, เซิร์ฟเวอร์, กติกา")
    @app_commands.choices(mode=[app_commands.Choice(name=m, value=m) for m in config.SCRIM_MODES])
    @staff_only()
    async def scrim(self, interaction: discord.Interaction, time: str,
                    mode: app_commands.Choice[str], note: str | None = None):
        try:
            start = parse_time(time, config.TZ)
        except TimeParseError as e:
            return await send(interaction, embed=err(str(e)))
        if start.timestamp() < _now():
            return await send(interaction, embed=err("เวลานี้ผ่านไปแล้ว"))

        guild = interaction.guild
        channel = find_channel(guild, "scrims")
        if not can_send(channel, guild.me):
            channel = interaction.channel
        sid = self.db.add_scrim(guild.id, channel.id, interaction.user.id, int(start.timestamp()),
                                mode.value, trunc(note, 300) if note else None)
        scrim = self.db.get_scrim(sid)

        role = find_role(guild, "scrim_ping")
        ping = f"{role.mention} " if role else ""
        msg = await channel.send(
            content=f"{ping}📢 หาทีมอุ่นเครื่อง **{mode.value}** เวลา {ts(start, 't')} — ใครว่างกด 🙋 เลย!",
            embed=build_embed(guild, scrim, []), view=build_view(scrim),
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
        self.db.set_scrim_message(sid, msg.id)
        await send(interaction, embed=ok(f"ประกาศหาทีมอุ่นเครื่องแล้ว → {msg.jump_url}"))

    # ═════════════ ปุ่ม ═════════════
    async def handle_button(self, interaction: discord.Interaction, sid: int, act: str):
        scrim = self.db.get_scrim(sid)
        if not scrim or scrim["status"] not in ("open", "closed"):
            return await send(interaction, embed=err("ประกาศนี้ปิดไปแล้ว"))
        user = interaction.user
        is_host = user.id == scrim["host_id"] or is_staff(user)

        if act == "join":
            self.db.toggle_scrim_player(sid, user.id, user.display_name)
            return await self.refresh(interaction, sid)
        if not is_host:
            return await send(interaction, embed=err("เฉพาะโฮสต์หรือสตาฟฟ์เท่านั้น"))
        if act == "confirm":
            return await interaction.response.send_modal(OpponentModal(sid))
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

    # ═════════════ แจ้งเตือน / หมดเวลา ═════════════
    @tasks.loop(minutes=1)
    async def scheduler(self):
        now = _now()
        lead = config.SCRIM_REMINDER_MINUTES * 60
        for scrim in self.db.scrims_needing_reminder(now, lead):
            self.db.mark_scrim_reminded(scrim["id"])
            channel = self.bot.get_channel(scrim["channel_id"])
            if not isinstance(channel, discord.TextChannel):
                continue
            players = self.db.scrim_players(scrim["id"])
            mentions = " ".join({f"<@{scrim['host_id']}>", *(f"<@{p['user_id']}>" for p in players)})
            embed = make_embed(
                channel.guild, "SCRIM FINDER", color=Color.GOLD,
                title=f"⏰  สกริมกำลังจะเริ่ม {ts(scrim['start_ts'], 'R')}!",
                description=(f"⚔️ vs **{scrim['opponent'] or 'คู่ซ้อม'}**  ·  🎯 {scrim['mode']}\n"
                             f"🕘 {ts(scrim['start_ts'], 't')}  — เข้าห้องเตรียมตัวได้เลย 🔥"),
            )
            try:
                await channel.send(content=mentions, embed=embed,
                                   reference=channel.get_partial_message(scrim["message_id"]),
                                   mention_author=False)
            except discord.HTTPException:
                log.warning("ส่งแจ้งเตือนสกริม #%s ไม่ได้", scrim["id"])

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
