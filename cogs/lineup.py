"""
📋 ระบบจัดแผนการเล่นและเช็กชื่อลงสนาม — /lineup
ปุ่มทุกปุ่มใช้งานได้ต่อแม้บอทรีสตาร์ท (DynamicItem)
"""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import find_role, is_staff, send, staff_only
from utils.parsing import LINE_META, FormationError, TimeParseError, parse_formation, parse_time
from utils.theme import Color, bar, err, make_embed, trunc, ts

LINE_ORDER = ["FWD", "AM", "MID", "DM", "DEF", "GK"]  # บนลงล่าง = หน้าเป้า → ประตูเรา


# ═════════════════════ หน้าตา ═════════════════════
def build_embed(guild: discord.Guild, lineup, slots, bench) -> discord.Embed:
    total = len(slots)
    filled = sum(1 for s in slots if s["user_id"])
    if lineup["locked"]:
        color, status = Color.MUTED, "🔒 ล็อกแล้ว"
    elif filled == total:
        color, status = Color.WIN, "✅ ครบทีม!"
    else:
        color, status = Color.BRAND, "🟢 เปิดจองตำแหน่ง"

    title = f"📋  {lineup['title']}" if lineup["title"] else f"📋  แผนการเล่น {lineup['formation']}"
    desc = [f"**แผน** `{lineup['formation']}`   ·   **สถานะ** {status}"]
    if lineup["start_ts"]:
        desc.append(f"🗓️ {ts(lineup['start_ts'], 'F')}  ({ts(lineup['start_ts'], 'R')})")
    desc.append(f"📣 จัดโดย <@{lineup['creator_id']}>")
    desc.append("")
    desc.append(f"**ความพร้อม**  `{bar(filled, total, total)}`  **{filled}/{total}**")

    embed = make_embed(guild, "LINEUP", title=title, description="\n".join(desc), color=color)

    for line in LINE_ORDER:
        line_slots = [s for s in slots if s["line"] == line]
        if not line_slots:
            continue
        emoji, thai = LINE_META[line]
        rows = []
        for s in line_slots:
            pos = f"`{s['position']:<3}`"
            rows.append(f"🟢 {pos} <@{s['user_id']}>" if s["user_id"] else f"⚪ {pos} ─ *ว่าง*")
        embed.add_field(name=f"{emoji}  {thai}", value="\n".join(rows), inline=False)

    bench_text = "  ·  ".join(f"<@{b['user_id']}>" for b in bench) if bench else "*ยังไม่มี*"
    embed.add_field(name=f"🪑  ตัวสำรอง ({len(bench)})", value=bench_text, inline=False)

    tip = "ไลน์อัพถูกล็อกแล้ว" if lineup["locked"] else "กดปุ่มตำแหน่งเพื่อจอง · กดซ้ำเพื่อยกเลิก"
    embed.set_footer(text=f"Lineup #{lineup['id']}  •  {tip}")
    return embed


def build_view(lineup, slots) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    locked = bool(lineup["locked"])
    lid = lineup["id"]

    outfield = [ln for ln in LINE_ORDER if ln != "GK" and any(s["line"] == ln for s in slots)]
    row_of = {ln: i for i, ln in enumerate(outfield)}
    row_of["GK"] = len(outfield)
    control_row = row_of["GK"] + 1 if len(outfield) <= 3 else row_of["GK"]

    for ln in [*outfield, "GK"]:
        for s in (x for x in slots if x["line"] == ln):
            if s["user_id"]:
                label = f"{s['position']} · {trunc(s['user_name'] or 'ผู้เล่น', 14)}"
                style = discord.ButtonStyle.success
            else:
                label = s["position"]
                style = discord.ButtonStyle.primary if ln == "GK" else discord.ButtonStyle.secondary
            view.add_item(LineupButton(lid, str(s["idx"]), label=label, style=style,
                                       row=row_of[ln], disabled=locked))

    view.add_item(LineupButton(lid, "bench", label="สำรอง", emoji="🪑", row=control_row, disabled=locked))
    view.add_item(LineupButton(lid, "leave", label="ถอนตัว", emoji="🚪", style=discord.ButtonStyle.danger,
                               row=control_row, disabled=locked))
    view.add_item(LineupButton(lid, "lock", label="ปลดล็อก" if locked else "ล็อก",
                               emoji="🔓" if locked else "🔒", row=control_row))
    return view


class LineupButton(discord.ui.DynamicItem[discord.ui.Button], template=r"lu:(?P<lid>\d+):(?P<key>\w+)"):
    def __init__(self, lid: int, key: str, *, label: str | None = None, emoji: str | None = None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary, row: int | None = None,
                 disabled: bool = False):
        super().__init__(discord.ui.Button(label=label, emoji=emoji, style=style, row=row,
                                           disabled=disabled, custom_id=f"lu:{lid}:{key}"))
        self.lid = lid
        self.key = key

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["lid"]), match["key"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog: Lineup = interaction.client.get_cog("Lineup")
        await cog.handle_button(interaction, self.lid, self.key)


# ═════════════════════ คำสั่ง ═════════════════════
class Lineup(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(LineupButton)

    async def cog_unload(self) -> None:
        self.bot.remove_dynamic_items(LineupButton)

    @app_commands.command(name="lineup", description="📋 สร้างแผนการเล่น ให้นักเตะกดจองตำแหน่งเอง")
    @app_commands.describe(
        formation="แผนการเล่น เช่น 3-1-2, 4-3-3, 4-2-3-1",
        title="หัวข้อ (ไม่บังคับ) เช่น นัดชิง vs Tigers",
        time="เวลาแข่ง (ไม่บังคับ) เช่น 21:00, พรุ่งนี้ 20:30, 25/12 21:00",
        ping="แท็กยศ Main Team Players ให้มากดจองไหม",
    )
    @staff_only()
    async def lineup(self, interaction: discord.Interaction, formation: str,
                     title: str | None = None, time: str | None = None, ping: bool = False):
        try:
            formation, slots = parse_formation(formation)
            start = parse_time(time, config.TZ) if time else None
        except (FormationError, TimeParseError) as e:
            return await send(interaction, embed=err(str(e)))

        lid = self.db.create_lineup(
            interaction.guild_id, interaction.channel_id, formation,
            trunc(title, 80) if title else None, interaction.user.id,
            int(start.timestamp()) if start else None, slots,
        )
        lineup = self.db.get_lineup(lid)
        role = find_role(interaction.guild, "main_team") if ping else None
        content = f"{role.mention} 📋 ไลน์อัพใหม่มาแล้ว กดจองตำแหน่งได้เลย!" if role else None

        await interaction.response.send_message(
            content=content,
            embed=build_embed(interaction.guild, lineup, self.db.get_slots(lid), []),
            view=build_view(lineup, self.db.get_slots(lid)),
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
        msg = await interaction.original_response()
        self.db.set_lineup_message(lid, msg.id)

    @lineup.autocomplete("formation")
    async def formation_autocomplete(self, interaction: discord.Interaction, current: str):
        return [app_commands.Choice(name=f"⚽ {f}", value=f)
                for f in config.COMMON_FORMATIONS if current.strip() in f][:25]

    # ── ปุ่ม ──
    async def handle_button(self, interaction: discord.Interaction, lid: int, key: str) -> None:
        lineup = self.db.get_lineup(lid)
        if not lineup:
            return await send(interaction, embed=err("ไม่พบไลน์อัพนี้แล้ว"))

        user = interaction.user
        name = user.display_name
        slots = self.db.get_slots(lid)
        bench = self.db.get_bench(lid)

        if key == "lock":
            if not (is_staff(user) or user.id == lineup["creator_id"]):
                return await send(interaction, embed=err("เฉพาะคนสร้างไลน์อัพหรือสตาฟฟ์เท่านั้นที่ล็อกได้"))
            self.db.set_lineup_flag(lid, "locked", 0 if lineup["locked"] else 1)
        elif lineup["locked"]:
            return await send(interaction, embed=err("ไลน์อัพนี้ถูกล็อกแล้ว ติดต่อโค้ช/กัปตันถ้าต้องการเปลี่ยน"))
        elif key == "leave":
            if not self.db.lineup_remove_user(lid, user.id):
                return await send(interaction, embed=err("คุณยังไม่ได้อยู่ในไลน์อัพนี้"))
        elif key == "bench":
            if any(b["user_id"] == user.id for b in bench):
                self.db.lineup_remove_user(lid, user.id)
            else:
                self.db.lineup_add_bench(lid, user.id, name)
        elif key.isdigit():
            slot = next((s for s in slots if s["idx"] == int(key)), None)
            if slot is None:
                return await send(interaction, embed=err("ไม่พบตำแหน่งนี้"))
            if slot["user_id"] == user.id:
                self.db.lineup_remove_user(lid, user.id)
            elif slot["user_id"]:
                return await send(interaction, embed=err(
                    f"ตำแหน่ง **{slot['position']}** มี <@{slot['user_id']}> จองไว้แล้ว เลือกตำแหน่งอื่นนะ"))
            else:
                self.db.lineup_set_slot(lid, slot["idx"], user.id, name)
        else:
            return await send(interaction, embed=err("ปุ่มนี้ใช้ไม่ได้แล้ว"))

        lineup = self.db.get_lineup(lid)
        slots = self.db.get_slots(lid)
        bench = self.db.get_bench(lid)
        await interaction.response.edit_message(
            embed=build_embed(interaction.guild, lineup, slots, bench), view=build_view(lineup, slots)
        )

        # ครบทีมครั้งแรก → ประกาศเช็กชื่อ
        if all(s["user_id"] for s in slots) and not lineup["full_notified"] and not lineup["locked"]:
            self.db.set_lineup_flag(lid, "full_notified", 1)
            players = "  ".join(f"`{s['position']}` <@{s['user_id']}>" for s in slots)
            done = make_embed(
                interaction.guild, "LINEUP",
                title=f"✅  ไลน์อัพ {lineup['formation']} ครบ {len(slots)} คนแล้ว!",
                description=f"{players}\n\nเตรียมตัวลงสนามได้เลย 🔥",
                color=Color.WIN,
            )
            await interaction.followup.send(embed=done)


async def setup(bot):
    await bot.add_cog(Lineup(bot))
