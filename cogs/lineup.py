"""
📋 ระบบจัดแผนการเล่นและเช็กชื่อลงสนาม — /lineup  (Lineup & squad check-in)
รองรับเฉพาะ 4 / 5 / 7 คน "รวมโกล" · ปุ่มทุกปุ่มใช้งานได้ต่อแม้บอทรีสตาร์ท (DynamicItem)
Only 4 / 5 / 7-a-side (GK included). Buttons survive bot restarts.
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils.guild import find_role, is_staff, lang_option, send, staff_only
from utils.i18n import bi, norm, resolve, tx
from utils.parsing import LINE_META, FormationError, TimeParseError, parse_formation, parse_time
from utils.theme import Color, bar, err, make_embed, trunc, ts

LINE_ORDER = ["FWD", "AM", "MID", "DM", "DEF", "GK"]  # บนลงล่าง = หน้าเป้า → ประตูเรา

SIZE_CHOICES = [
    app_commands.Choice(name=f"{n} คน รวมโกล · {n}-a-side (incl. GK)", value=n) for n in config.LINEUP_SIZES
]


def _lang(lineup) -> str:
    return norm(lineup["lang"])


# ═════════════════════ หน้าตา / Look ═════════════════════
def build_embed(guild: discord.Guild, lineup, slots, bench) -> discord.Embed:
    lang = _lang(lineup)
    total = len(slots)
    filled = sum(1 for s in slots if s["user_id"])
    if lineup["locked"]:
        color, status = Color.MUTED, tx(lang, "🔒 ล็อกแล้ว", "🔒 Locked")
    elif filled == total:
        color, status = Color.WIN, tx(lang, "✅ ครบทีม!", "✅ Squad full!")
    else:
        color, status = Color.BRAND, tx(lang, "🟢 เปิดจองตำแหน่ง", "🟢 Open for booking")

    title = (f"📋  {lineup['title']}" if lineup["title"]
             else tx(lang, f"📋  แผนการเล่น {lineup['formation']}", f"📋  Lineup {lineup['formation']}"))
    size_label = tx(lang, f"{total} คน (รวมโกล)", f"{total}-a-side (incl. GK)")
    desc = [f"**{tx(lang, 'แผน', 'Formation')}** `{lineup['formation']}`   ·   {size_label}   ·   "
            f"**{tx(lang, 'สถานะ', 'Status')}** {status}"]
    if lineup["start_ts"]:
        desc.append(f"🗓️ {ts(lineup['start_ts'], 'F')}  ({ts(lineup['start_ts'], 'R')})")
    desc.append(tx(lang, f"📣 จัดโดย <@{lineup['creator_id']}>", f"📣 Hosted by <@{lineup['creator_id']}>"))
    desc.append("")
    desc.append(f"**{tx(lang, 'ความพร้อม', 'Ready')}**  `{bar(filled, total, total)}`  **{filled}/{total}**")

    embed = make_embed(guild, "LINEUP", title=title, description="\n".join(desc), color=color)

    for line in LINE_ORDER:
        line_slots = [s for s in slots if s["line"] == line]
        if not line_slots:
            continue
        emoji, th_name, en_name = LINE_META[line]
        rows = []
        for s in line_slots:
            pos = f"`{s['position']:<3}`"
            rows.append(f"🟢 {pos} <@{s['user_id']}>" if s["user_id"]
                        else f"⚪ {pos} ─ *{tx(lang, 'ว่าง', 'open')}*")
        embed.add_field(name=f"{emoji}  {tx(lang, th_name, en_name)}", value="\n".join(rows), inline=False)

    bench_text = ("  ·  ".join(f"<@{b['user_id']}>" for b in bench) if bench
                  else f"*{tx(lang, 'ยังไม่มี', 'none yet')}*")
    embed.add_field(name=tx(lang, f"🪑  ตัวสำรอง ({len(bench)})", f"🪑  Bench ({len(bench)})"),
                    value=bench_text, inline=False)

    tip = (tx(lang, "ไลน์อัพถูกล็อกแล้ว", "Lineup is locked") if lineup["locked"]
           else tx(lang, "กดปุ่มตำแหน่งเพื่อจอง · กดซ้ำเพื่อยกเลิก", "Tap a position to book · tap again to cancel"))
    embed.set_footer(text=f"Lineup #{lineup['id']}  •  {tip}")
    return embed


def build_view(lineup, slots) -> discord.ui.View:
    lang = _lang(lineup)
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
                label = f"{s['position']} · {trunc(s['user_name'] or tx(lang, 'ผู้เล่น', 'Player'), 14)}"
                style = discord.ButtonStyle.success
            else:
                label = s["position"]
                style = discord.ButtonStyle.primary if ln == "GK" else discord.ButtonStyle.secondary
            view.add_item(LineupButton(lid, str(s["idx"]), label=label, style=style,
                                       row=row_of[ln], disabled=locked))

    view.add_item(LineupButton(lid, "bench", label=tx(lang, "สำรอง", "Bench"), emoji="🪑",
                               row=control_row, disabled=locked))
    view.add_item(LineupButton(lid, "leave", label=tx(lang, "ถอนตัว", "Leave"), emoji="🚪",
                               style=discord.ButtonStyle.danger, row=control_row, disabled=locked))
    view.add_item(LineupButton(
        lid, "lock",
        label=tx(lang, "ปลดล็อก", "Unlock") if locked else tx(lang, "ล็อก", "Lock"),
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


# ═════════════════════ คำสั่ง / Commands ═════════════════════
class Lineup(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(LineupButton)

    async def cog_unload(self) -> None:
        self.bot.remove_dynamic_items(LineupButton)

    @app_commands.command(
        name="lineup",
        description=bi("Create a 4/5/7-a-side lineup players can book", "สร้างไลน์อัพ 4/5/7 คน ให้นักเตะกดจอง"))
    @app_commands.describe(
        size=bi("Players incl. GK: 4, 5 or 7", "จำนวนคนรวมโกล: 4, 5 หรือ 7"),
        formation=bi("e.g. 2-2, 3-2-1 (blank = default)", "แผน เช่น 2-2, 3-2-1 (ว่าง = ค่าเริ่มต้น)"),
        title=bi("Title, e.g. Final vs Tigers (optional)", "หัวข้อ เช่น นัดชิง vs Tigers (ไม่บังคับ)"),
        time=bi("Kick-off, e.g. 21:00, tomorrow 20:30, 25/12 21:00", "เวลาแข่ง เช่น 21:00, พรุ่งนี้ 20:30"),
        ping=bi("Ping the Main Team Players role?", "แท็กยศ Main Team Players ไหม"),
    )
    @app_commands.choices(size=SIZE_CHOICES)
    @lang_option
    @staff_only()
    async def lineup(self, interaction: discord.Interaction, size: app_commands.Choice[int],
                     formation: str | None = None, title: str | None = None, time: str | None = None,
                     ping: bool = False, language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        try:
            formation, slots = parse_formation(formation or config.DEFAULT_FORMATION[size.value],
                                               size.value, lang)
            start = parse_time(time, config.TZ, lang=lang) if time else None
        except (FormationError, TimeParseError) as e:
            return await send(interaction, embed=err(str(e)))

        lid = self.db.create_lineup(
            interaction.guild_id, interaction.channel_id, formation,
            trunc(title, 80) if title else None, interaction.user.id,
            int(start.timestamp()) if start else None, slots, lang,
        )
        lineup = self.db.get_lineup(lid)
        role = find_role(interaction.guild, "main_team") if ping else None
        content = (f"{role.mention} " + tx(lang, "📋 ไลน์อัพใหม่มาแล้ว กดจองตำแหน่งได้เลย!",
                                           "📋 New lineup is up — book your position!")) if role else None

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
        try:
            picked = int(getattr(interaction.namespace, "size", None))
        except (TypeError, ValueError):
            picked = None
        sizes = [picked] if picked in config.LINEUP_FORMATIONS else list(config.LINEUP_FORMATIONS)
        out = []
        for n in sizes:
            for f in config.LINEUP_FORMATIONS[n]:
                if current.strip() in f:
                    out.append(app_commands.Choice(name=f"⚽ {f}  ({n})", value=f))
        return out[:25]

    # ── ปุ่ม / Buttons ──
    async def handle_button(self, interaction: discord.Interaction, lid: int, key: str) -> None:
        lineup = self.db.get_lineup(lid)
        if not lineup:
            return await send(interaction, embed=err(tx(resolve(self.db, interaction),
                                                        "ไม่พบไลน์อัพนี้แล้ว", "This lineup no longer exists.")))
        lang = _lang(lineup)
        user = interaction.user
        name = user.display_name
        slots = self.db.get_slots(lid)
        bench = self.db.get_bench(lid)

        if key == "lock":
            if not (is_staff(user) or user.id == lineup["creator_id"]):
                return await send(interaction, embed=err(tx(
                    lang, "เฉพาะคนสร้างไลน์อัพหรือสตาฟฟ์เท่านั้นที่ล็อกได้",
                    "Only the lineup creator or staff can lock it.")))
            self.db.set_lineup_flag(lid, "locked", 0 if lineup["locked"] else 1)
        elif lineup["locked"]:
            return await send(interaction, embed=err(tx(
                lang, "ไลน์อัพนี้ถูกล็อกแล้ว ติดต่อโค้ช/กัปตันถ้าต้องการเปลี่ยน",
                "This lineup is locked. Ask the coach/captain if you need a change.")))
        elif key == "leave":
            if not self.db.lineup_remove_user(lid, user.id):
                return await send(interaction, embed=err(tx(
                    lang, "คุณยังไม่ได้อยู่ในไลน์อัพนี้", "You're not in this lineup.")))
        elif key == "bench":
            if any(b["user_id"] == user.id for b in bench):
                self.db.lineup_remove_user(lid, user.id)
            else:
                self.db.lineup_add_bench(lid, user.id, name)
        elif key.isdigit():
            slot = next((s for s in slots if s["idx"] == int(key)), None)
            if slot is None:
                return await send(interaction, embed=err(tx(lang, "ไม่พบตำแหน่งนี้", "Position not found.")))
            if slot["user_id"] == user.id:
                self.db.lineup_remove_user(lid, user.id)
            elif slot["user_id"]:
                return await send(interaction, embed=err(tx(
                    lang,
                    f"ตำแหน่ง **{slot['position']}** มี <@{slot['user_id']}> จองไว้แล้ว เลือกตำแหน่งอื่นนะ",
                    f"**{slot['position']}** is already taken by <@{slot['user_id']}> — pick another spot.")))
            else:
                self.db.lineup_set_slot(lid, slot["idx"], user.id, name)
        else:
            return await send(interaction, embed=err(tx(lang, "ปุ่มนี้ใช้ไม่ได้แล้ว", "This button is no longer valid.")))

        lineup = self.db.get_lineup(lid)
        slots = self.db.get_slots(lid)
        bench = self.db.get_bench(lid)
        await interaction.response.edit_message(
            embed=build_embed(interaction.guild, lineup, slots, bench), view=build_view(lineup, slots)
        )

        # ครบทีมครั้งแรก → ประกาศเช็กชื่อ / squad full for the first time → announce
        if all(s["user_id"] for s in slots) and not lineup["full_notified"] and not lineup["locked"]:
            self.db.set_lineup_flag(lid, "full_notified", 1)
            players = "  ".join(f"`{s['position']}` <@{s['user_id']}>" for s in slots)
            done = make_embed(
                interaction.guild, "LINEUP",
                title=tx(lang, f"✅  ไลน์อัพ {lineup['formation']} ครบ {len(slots)} คนแล้ว!",
                         f"✅  Lineup {lineup['formation']} is full — {len(slots)} players!"),
                description=f"{players}\n\n" + tx(lang, "เตรียมตัวลงสนามได้เลย 🔥", "Get ready for kick-off 🔥"),
                color=Color.WIN,
            )
            await interaction.followup.send(embed=done)


async def setup(bot):
    await bot.add_cog(Lineup(bot))
