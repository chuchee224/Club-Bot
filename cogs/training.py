"""
🏋️ ฟีเจอร์เสริม: เช็กชื่อซ้อม / เช็กคนว่าง — /training
นักเตะกด ✅ มา / ❌ ไม่มา / 🤔 ยังไม่แน่ใจ — รายชื่ออัปเดตทันที
"""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import find_role, is_staff, send, staff_only
from utils.parsing import TimeParseError, parse_time
from utils.theme import Color, bar, err, make_embed, trunc, ts

RSVP = {
    "yes":   ("✅", "มาแน่นอน", discord.ButtonStyle.success),
    "maybe": ("🤔", "ยังไม่แน่ใจ", discord.ButtonStyle.secondary),
    "no":    ("❌", "ไม่ว่าง", discord.ButtonStyle.danger),
}


def build_embed(guild, training, rsvps) -> discord.Embed:
    groups = {k: [r for r in rsvps if r["status"] == k] for k in RSVP}
    total = len(rsvps)
    yes = len(groups["yes"])
    closed = bool(training["closed"])

    desc = []
    if training["start_ts"]:
        desc.append(f"🗓️ {ts(training['start_ts'], 'F')}  ({ts(training['start_ts'], 'R')})")
    desc.append(f"📣 นัดโดย <@{training['created_by']}>")
    desc.append(f"\n**มาแล้ว**  `{bar(yes, max(total, 1), 12)}`  **{yes}** จาก {total} คนที่ตอบ")
    if closed:
        desc.append("\n🔒 **ปิดรับเช็กชื่อแล้ว**")

    embed = make_embed(guild, "TRAINING", title=f"🏋️  {training['title']}", description="\n".join(desc),
                       color=Color.MUTED if closed else Color.BRAND)
    for key, (emoji, label, _) in RSVP.items():
        people = groups[key]
        value = "\n".join(f"<@{r['user_id']}>" for r in people[:25]) or "—"
        if len(people) > 25:
            value += f"\n…และอีก {len(people) - 25} คน"
        embed.add_field(name=f"{emoji}  {label} ({len(people)})", value=value, inline=True)
    embed.set_footer(text=f"Training #{training['id']}  •  กดปุ่มเพื่อตอบ · กดซ้ำเพื่อยกเลิก")
    return embed


def build_view(training) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    closed = bool(training["closed"])
    for key, (emoji, label, style) in RSVP.items():
        view.add_item(TrainingButton(training["id"], key, label, emoji, style, disabled=closed))
    if not closed:
        view.add_item(TrainingButton(training["id"], "close", "ปิดรับ", "🔒", discord.ButtonStyle.secondary))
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
            return await send(interaction, embed=err("ไม่พบนัดนี้แล้ว"))
        if self.key == "close":
            if not (is_staff(interaction.user) or interaction.user.id == training["created_by"]):
                return await send(interaction, embed=err("เฉพาะคนนัดหรือสตาฟฟ์เท่านั้น"))
            db.close_training(self.tid)
        elif training["closed"]:
            return await send(interaction, embed=err("ปิดรับเช็กชื่อแล้ว"))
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

    @app_commands.command(name="training", description="🏋️ นัดซ้อม/เช็กชื่อ ให้นักเตะกดว่ามาหรือไม่มา")
    @app_commands.describe(title="หัวข้อ เช่น ซ้อมแท็กติกเตะมุม", time="เวลา เช่น 20:00, พรุ่งนี้ 21:00",
                           ping="แท็กยศ Main Team Players ไหม")
    @staff_only()
    async def training(self, interaction: discord.Interaction, title: str, time: str | None = None,
                       ping: bool = True):
        try:
            start = parse_time(time, config.TZ) if time else None
        except TimeParseError as e:
            return await send(interaction, embed=err(str(e)))
        tid = self.db.add_training(interaction.guild_id, interaction.channel_id, trunc(title, 80),
                                   int(start.timestamp()) if start else None, interaction.user.id)
        training = self.db.get_training(tid)
        role = find_role(interaction.guild, "main_team") if ping else None
        await interaction.response.send_message(
            content=f"{role.mention} 🏋️ เช็กชื่อซ้อมหน่อย!" if role else None,
            embed=build_embed(interaction.guild, training, []), view=build_view(training),
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
        msg = await interaction.original_response()
        self.db.set_training_message(tid, msg.id)


async def setup(bot):
    await bot.add_cog(Training(bot))
