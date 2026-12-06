"""
🏋️ ฟีเจอร์เสริม: เช็กชื่อซ้อม / เช็กคนว่าง — /training  (Training RSVP, Thai / English)
นักเตะกด ✅ มา / ❌ ไม่มา / 🤔 ยังไม่แน่ใจ — รายชื่ออัปเดตทันที
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import find_role, is_staff, lang_option, send, staff_only
from utils.i18n import bi, norm, resolve, tx
from utils.parsing import TimeParseError, parse_time
from utils.theme import Color, bar, err, make_embed, trunc, ts

RSVP = {  # (emoji, ไทย, English, สีปุ่ม)
    "yes":   ("✅", "มาแน่นอน", "Going", discord.ButtonStyle.success),
    "maybe": ("🤔", "ยังไม่แน่ใจ", "Maybe", discord.ButtonStyle.secondary),
    "no":    ("❌", "ไม่ว่าง", "Can't make it", discord.ButtonStyle.danger),
}


def _lang(training) -> str:
    return norm(training["lang"])


def build_embed(guild, training, rsvps) -> discord.Embed:
    lang = _lang(training)
    groups = {k: [r for r in rsvps if r["status"] == k] for k in RSVP}
    total = len(rsvps)
    yes = len(groups["yes"])
    closed = bool(training["closed"])

    desc = []
    if training["start_ts"]:
        desc.append(f"🗓️ {ts(training['start_ts'], 'F')}  ({ts(training['start_ts'], 'R')})")
    desc.append(tx(lang, f"📣 นัดโดย <@{training['created_by']}>", f"📣 Called by <@{training['created_by']}>"))
    desc.append(f"\n**{tx(lang, 'มาแล้ว', 'Going')}**  `{bar(yes, max(total, 1), 12)}`  **{yes}** "
                + tx(lang, f"จาก {total} คนที่ตอบ", f"of {total} responses"))
    if closed:
        desc.append(tx(lang, "\n🔒 **ปิดรับเช็กชื่อแล้ว**", "\n🔒 **Check-in closed**"))

    embed = make_embed(guild, "TRAINING", title=f"🏋️  {training['title']}", description="\n".join(desc),
                       color=Color.MUTED if closed else Color.BRAND)
    for key, (emoji, th_l, en_l, _) in RSVP.items():
        people = groups[key]
        value = "\n".join(f"<@{r['user_id']}>" for r in people[:25]) or "—"
        if len(people) > 25:
            value += tx(lang, f"\n…และอีก {len(people) - 25} คน", f"\n…and {len(people) - 25} more")
        embed.add_field(name=f"{emoji}  {tx(lang, th_l, en_l)} ({len(people)})", value=value, inline=True)
    embed.set_footer(text=f"Training #{training['id']}  •  " + tx(lang, "กดปุ่มเพื่อตอบ · กดซ้ำเพื่อยกเลิก",
                                                                  "Press a button to reply · press again to undo"))
    return embed


def build_view(training) -> discord.ui.View:
    lang = _lang(training)
    view = discord.ui.View(timeout=None)
    closed = bool(training["closed"])
    for key, (emoji, th_l, en_l, style) in RSVP.items():
        view.add_item(TrainingButton(training["id"], key, tx(lang, th_l, en_l), emoji, style, disabled=closed))
    if not closed:
        view.add_item(TrainingButton(training["id"], "close", tx(lang, "ปิดรับ", "Close"), "🔒",
                                     discord.ButtonStyle.secondary))
    return view


class TrainingButton(discord.ui.DynamicItem[discord.ui.Button],
                     template=r"train:(?P<tid>\d+):(?P<key>yes|maybe|no|close)"):
    def __init__(self, tid: int, key: str, label: str | None = None, emoji: str | None = None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary, disabled: bool = False):
        super().__init__(discord.ui.Button(label=label, emoji=emoji, style=style, disabled=disabled,
                                           custom_id=f"train:{tid}:{key}"))
        self.tid, self.key = tid, key

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(int(match["tid"]), match["key"])

    async def callback(self, interaction: discord.Interaction):
        db = interaction.client.db
        training = db.get_training(self.tid)
        if not training:
            return await send(interaction, embed=err(tx(resolve(db, interaction), "ไม่พบนัดนี้แล้ว",
                                                        "This session no longer exists.")))
        lang = _lang(training)
        if self.key == "close":
            if not (is_staff(interaction.user) or interaction.user.id == training["created_by"]):
                return await send(interaction, embed=err(tx(lang, "เฉพาะคนนัดหรือสตาฟฟ์เท่านั้น",
                                                            "Only the organiser or staff can do that.")))
            db.close_training(self.tid)
        elif training["closed"]:
            return await send(interaction, embed=err(tx(lang, "ปิดรับเช็กชื่อแล้ว", "Check-in is closed.")))
        else:
            db.set_rsvp(self.tid, interaction.user.id, self.key)
        training = db.get_training(self.tid)
        await interaction.response.edit_message(
            embed=build_embed(interaction.guild, training, db.get_rsvps(self.tid)), view=build_view(training))


class Training(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        self.bot.add_dynamic_items(TrainingButton)

    async def cog_unload(self):
        self.bot.remove_dynamic_items(TrainingButton)

    @app_commands.command(
        name="training",
        description=bi("Schedule training — players RSVP going / maybe / can't", "นัดซ้อม/เช็กชื่อ ให้นักเตะกดว่ามาหรือไม่มา"))
    @app_commands.describe(title=bi("Title, e.g. Set-piece practice", "หัวข้อ เช่น ซ้อมแท็กติกเตะมุม"),
                           time=bi("Time, e.g. 20:00, tomorrow 21:00", "เวลา เช่น 20:00, พรุ่งนี้ 21:00"),
                           ping=bi("Ping the Main Team Players role?", "แท็กยศ Main Team Players ไหม"))
    @lang_option
    @staff_only()
    async def training(self, interaction: discord.Interaction, title: str, time: str | None = None,
                       ping: bool = True, language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        try:
            start = parse_time(time, config.TZ, lang=lang) if time else None
        except TimeParseError as e:
            return await send(interaction, embed=err(str(e)))
        tid = self.db.add_training(interaction.guild_id, interaction.channel_id, trunc(title, 80),
                                   int(start.timestamp()) if start else None, interaction.user.id, lang)
        training = self.db.get_training(tid)
        role = find_role(interaction.guild, "main_team") if ping else None
        await interaction.response.send_message(
            content=f"{role.mention} " + tx(lang, "🏋️ เช็กชื่อซ้อมหน่อย!", "🏋️ Training check-in!") if role else None,
            embed=build_embed(interaction.guild, training, []), view=build_view(training),
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
        msg = await interaction.original_response()
        self.db.set_training_message(tid, msg.id)


async def setup(bot):
    await bot.add_cog(Training(bot))
