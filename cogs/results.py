"""
📈 ระบบบันทึกผลแข่ง & สถิติสโมสร — /result /topscorer /clubstats /history /result-delete
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import can_send, find_channel, send, staff_only
from utils.parsing import parse_contributions
from utils.theme import (FORM_ICON, MATCH_TYPES, MEDALS, Color, bar, club_name, err, form_string,
                         guild_icon, make_embed, ok, outcome, trunc, ts)

TYPE_CHOICES = [app_commands.Choice(name=f"{i} {n}", value=k) for k, (i, n) in MATCH_TYPES.items()]
FILTER_CHOICES = [
    app_commands.Choice(name="ทั้งหมด", value="all"),
    app_commands.Choice(name="🏆 แมตช์ทางการ + ทัวร์นาเมนต์", value="official"),
    app_commands.Choice(name="🎮 สกริม + กระชับมิตร", value="practice"),
]
FILTER_LABEL = {c.value: c.name for c in FILTER_CHOICES}
BOARD_META = {
    "goals":   ("👑  ดาวซัลโวสโมสร", "ประตู"),
    "assists": ("🎯  เจ้าแห่งแอสซิสต์", "แอสซิสต์"),
    "ga":      ("🔥  G+A สูงสุด", "G+A"),
    "motm":    ("🏅  ราชา Man of the Match", "MOTM"),
}


def _contrib_text(d: dict[int, int]) -> str:
    if not d:
        return "—"
    return "\n".join(f"<@{uid}>" + (f"  ×{n}" if n > 1 else "") for uid, n in sorted(d.items(), key=lambda x: -x[1]))


def _form(matches, n: int = 5) -> list[str]:
    """matches เรียงใหม่→เก่า, คืนผลเก่า→ใหม่"""
    return [outcome(m["our_score"], m["their_score"]) for m in matches[:n]][::-1]


def build_result_embed(guild, match, goals, assists, form, author: discord.abc.User) -> discord.Embed:
    o = outcome(match["our_score"], match["their_score"])
    headline = {"W": "🏆  ชนะ!", "D": "🤝  เสมอ", "L": "💔  แพ้"}[o]
    color = {"W": Color.WIN, "D": Color.DRAW, "L": Color.LOSS}[o]
    icon, type_name = MATCH_TYPES[match["match_type"]]

    lines = [
        f"**{club_name(guild)}**   ⚔️   **{match['opponent']}**",
        f"# {match['our_score']}  -  {match['their_score']}",
        f"> {icon} {type_name}   ·   📅 {ts(match['created_at'], 'D')}",
    ]
    if match["their_score"] == 0:
        lines.append("> 🧤 **คลีนชีต!** ไม่เสียประตูเลย")

    embed = make_embed(guild, "MATCH RESULT", title=f"{headline}   ·   FULL TIME",
                       description="\n".join(lines), color=color)
    embed.add_field(name="⚽  ผู้ทำประตู", value=_contrib_text(goals), inline=True)
    embed.add_field(name="🅰️  แอสซิสต์", value=_contrib_text(assists), inline=True)
    embed.add_field(name="🏅  MOTM", value=f"<@{match['motm_id']}>" if match["motm_id"] else "—", inline=True)
    if match["note"]:
        embed.add_field(name="📝  หมายเหตุ", value=match["note"], inline=False)
    embed.add_field(name="📈  ฟอร์ม 5 นัดล่าสุด", value=f"{form_string(form)}   ← ล่าสุด", inline=False)
    if guild_icon(guild):
        embed.set_thumbnail(url=guild_icon(guild))
    embed.set_footer(text=f"Match #{match['id']}  •  บันทึกโดย {author.display_name}",
                     icon_url=author.display_avatar.url)
    return embed


class Results(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    # ═════════════ /result ═════════════
    @app_commands.command(name="result", description="📈 บันทึกผลแข่ง + สร้างการ์ดสรุปผลส่งเข้าห้องผลแข่ง")
    @app_commands.describe(
        opponent="ชื่อทีมคู่แข่ง",
        our_score="ประตูของเรา",
        their_score="ประตูของคู่แข่ง",
        match_type="ประเภทแมตช์ (สกริม/กระชับมิตร จะไปห้อง mt-scrim-result)",
        scorers="แท็กคนยิง เช่น @Mark x2 @Ten  (ยิงหลายลูกใส่ x2, x3)",
        assists="แท็กคนจ่าย เช่น @Ten @Bas",
        motm="Man of the Match (ไม่บังคับ)",
        note="หมายเหตุ เช่น ไฮไลต์/สนาม (ไม่บังคับ)",
    )
    @app_commands.choices(match_type=TYPE_CHOICES)
    @staff_only()
    async def result(self, interaction: discord.Interaction, opponent: str,
                     our_score: app_commands.Range[int, 0, 99], their_score: app_commands.Range[int, 0, 99],
                     match_type: app_commands.Choice[str], scorers: str | None = None,
                     assists: str | None = None, motm: discord.Member | None = None, note: str | None = None):
        goals, unknown_g = parse_contributions(scorers)
        assist_map, unknown_a = parse_contributions(assists)
        if sum(goals.values()) > our_score:
            return await send(interaction, embed=err(
                f"ใส่คนยิงรวม **{sum(goals.values())}** ลูก แต่สกอร์ทีมเราแค่ **{our_score}** — เช็กอีกทีนะ"))
        if sum(assist_map.values()) > our_score:
            return await send(interaction, embed=err("จำนวนแอสซิสต์มากกว่าประตูของทีม"))

        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        mid = self.db.add_match(guild.id, trunc(opponent, 60), our_score, their_score, match_type.value,
                                motm.id if motm else None, trunc(note, 500) if note else None,
                                interaction.user.id, goals, assist_map)
        match = self.db.get_match(guild.id, mid)
        form = _form(self.db.matches(guild.id))
        embed = build_result_embed(guild, match, goals, assist_map, form, interaction.user)

        key = "scrim_results" if match_type.value in ("scrim", "friendly") else "match_results"
        channel = find_channel(guild, key)
        if not can_send(channel, guild.me):
            channel = interaction.channel
        msg = await channel.send(embed=embed)
        self.db.set_match_message(mid, channel.id, msg.id)

        notes = [f"บันทึกผล **Match #{mid}** แล้ว → {msg.jump_url}"]
        if unknown_g or unknown_a:
            notes.append(f"⚠️ อ่านไม่ออก (ไม่ได้นับสถิติ): `{' '.join(unknown_g + unknown_a)}` — ต้องแท็ก @ ชื่อนักเตะ")
        if sum(goals.values()) < our_score:
            notes.append(f"ℹ️ ใส่คนยิง {sum(goals.values())}/{our_score} ลูก (ที่เหลือนับเป็นไม่ระบุ/ทำเข้าประตูตัวเอง)")
        await send(interaction, embed=ok("\n".join(notes)))

    # ═════════════ /topscorer ═════════════
    @app_commands.command(name="topscorer", description="👑 อันดับดาวซัลโว / แอสซิสต์ / G+A / MOTM ของสโมสร")
    @app_commands.describe(category="จัดอันดับตาม", match_filter="นับเฉพาะแมตช์ประเภทไหน")
    @app_commands.choices(
        category=[
            app_commands.Choice(name="⚽ ประตู", value="goals"),
            app_commands.Choice(name="🅰️ แอสซิสต์", value="assists"),
            app_commands.Choice(name="🔥 G+A (ยิง+จ่าย)", value="ga"),
            app_commands.Choice(name="🏅 Man of the Match", value="motm"),
        ],
        match_filter=FILTER_CHOICES,
    )
    async def topscorer(self, interaction: discord.Interaction,
                        category: Optional[app_commands.Choice[str]] = None,
                        match_filter: Optional[app_commands.Choice[str]] = None):
        cat = category.value if category else "goals"
        flt = match_filter.value if match_filter else "all"
        board = self.db.leaderboard(interaction.guild_id, cat, flt, limit=10)
        title, unit = BOARD_META[cat]

        if not board:
            return await send(interaction, ephemeral=False, embed=make_embed(
                interaction.guild, "LEADERBOARD", title=title, color=Color.GOLD,
                description="ยังไม่มีสถิติ — เริ่มบันทึกผลแข่งด้วย `/result` ได้เลย ⚽"))

        def main_value(row):
            _, g, a, m = row
            return {"goals": g, "assists": a, "ga": g + a, "motm": m}[cat]

        top = main_value(board[0])
        lines = []
        for i, row in enumerate(board):
            uid, g, a, m = row
            rank = MEDALS[i] if i < 3 else f"`#{i + 1}`"
            lines.append(f"{rank} <@{uid}>   **{main_value(row)}** {unit}")
            lines.append(f"┗ `{bar(main_value(row), top, 8)}`  ⚽ {g}  ·  🅰️ {a}  ·  🏅 {m}")

        embed = make_embed(interaction.guild, "LEADERBOARD", title=title, color=Color.GOLD,
                           description="\n".join(lines))
        try:
            leader = await interaction.guild.fetch_member(board[0][0])
            embed.set_thumbnail(url=leader.display_avatar.url)
        except discord.HTTPException:
            pass
        embed.set_footer(text=f"{FILTER_LABEL[flt]}  •  อัปเดตอัตโนมัติจาก /result")
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /clubstats ═════════════
    @app_commands.command(name="clubstats", description="📊 สถิติรวมของสโมสร ชนะ-เสมอ-แพ้ ประตูได้-เสีย ฟอร์ม")
    @app_commands.describe(match_filter="นับเฉพาะแมตช์ประเภทไหน")
    @app_commands.choices(match_filter=FILTER_CHOICES)
    async def clubstats(self, interaction: discord.Interaction, match_filter: Optional[app_commands.Choice[str]] = None):
        flt = match_filter.value if match_filter else "all"
        guild = interaction.guild
        matches = self.db.matches(guild.id, flt)
        if not matches:
            return await send(interaction, embed=err("ยังไม่มีผลแข่งในหมวดนี้ — ใช้ `/result` เพื่อบันทึก"))

        results = [outcome(m["our_score"], m["their_score"]) for m in matches]  # ใหม่ → เก่า
        played = len(matches)
        w, d, l = results.count("W"), results.count("D"), results.count("L")
        gf = sum(m["our_score"] for m in matches)
        ga = sum(m["their_score"] for m in matches)
        clean = sum(1 for m in matches if m["their_score"] == 0)

        streak_type, streak = results[0], 0
        for r in results:
            if r != streak_type:
                break
            streak += 1
        streak_text = {"W": f"🔥 ชนะติด {streak} นัด", "D": f"🤝 เสมอติด {streak} นัด",
                       "L": f"🧊 แพ้ติด {streak} นัด"}[streak_type]

        wins = [m for m in matches if m["our_score"] > m["their_score"]]
        if wins:
            big = max(wins, key=lambda m: (m["our_score"] - m["their_score"], m["our_score"]))
            biggest = f"{big['our_score']}-{big['their_score']} vs {trunc(big['opponent'], 18)}"
        else:
            biggest = "—"

        rate = w / played * 100
        embed = make_embed(
            guild, "CLUB STATS", title="📊  สถิติสโมสร", color=Color.BRAND,
            description=(f"**{club_name(guild)}**  ·  {FILTER_LABEL[flt]}  ·  ลงเล่น **{played}** นัด\n\n"
                         f"**อัตราชนะ**  `{bar(w, played, 12)}`  **{rate:.0f}%**"),
        )
        for name, value in (("✅  ชนะ", w), ("🤝  เสมอ", d), ("❌  แพ้", l),
                            ("⚽  ยิงได้", gf), ("🥅  เสีย", ga), ("➕  ผลต่าง", f"{gf - ga:+d}")):
            embed.add_field(name=name, value=f"```{value}```", inline=True)
        embed.add_field(name="🧤  คลีนชีต", value=f"**{clean}** นัด", inline=True)
        embed.add_field(name="📌  สตรีคตอนนี้", value=streak_text, inline=True)
        embed.add_field(name="💥  ชนะขาดสุด", value=biggest, inline=True)
        embed.add_field(name="📈  ฟอร์ม 5 นัดล่าสุด", value=f"{form_string(_form(matches))}   ← ล่าสุด", inline=False)

        top_g = self.db.leaderboard(guild.id, "goals", flt, limit=1)
        top_a = self.db.leaderboard(guild.id, "assists", flt, limit=1)
        embed.add_field(name="👑  ดาวซัลโว", value=f"<@{top_g[0][0]}> · **{top_g[0][1]}** ลูก" if top_g else "—")
        embed.add_field(name="🎯  จ่ายเยอะสุด", value=f"<@{top_a[0][0]}> · **{top_a[0][2]}** ครั้ง" if top_a else "—")
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text="ดูอันดับเต็มได้ที่ /topscorer")
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /history ═════════════
    @app_commands.command(name="history", description="🗂️ ผลแข่ง 10 นัดล่าสุดของสโมสร")
    @app_commands.choices(match_filter=FILTER_CHOICES)
    async def history(self, interaction: discord.Interaction, match_filter: Optional[app_commands.Choice[str]] = None):
        flt = match_filter.value if match_filter else "all"
        matches = self.db.matches(interaction.guild_id, flt, limit=10)
        if not matches:
            return await send(interaction, embed=err("ยังไม่มีผลแข่ง"))
        lines = []
        for m in matches:
            o = outcome(m["our_score"], m["their_score"])
            icon = MATCH_TYPES[m["match_type"]][0]
            link = (f" [↗](https://discord.com/channels/{m['guild_id']}/{m['channel_id']}/{m['message_id']})"
                    if m["message_id"] else "")
            lines.append(f"{FORM_ICON[o]} `#{m['id']:>3}`  **{m['our_score']}-{m['their_score']}**  "
                         f"vs {trunc(m['opponent'], 22)}  {icon}  {ts(m['created_at'], 'd')}{link}")
        embed = make_embed(interaction.guild, "MATCH HISTORY", title="🗂️  ผลแข่งล่าสุด",
                           description="\n".join(lines), color=Color.BRAND)
        embed.set_footer(text=FILTER_LABEL[flt])
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /result-delete ═════════════
    @app_commands.command(name="result-delete", description="🗑️ ลบผลแข่งที่บันทึกผิด (สถิติจะถูกหักออกด้วย)")
    @app_commands.describe(match_id="เลข Match # ที่อยู่ท้ายการ์ดผลแข่ง")
    @staff_only()
    async def result_delete(self, interaction: discord.Interaction, match_id: int):
        match = self.db.get_match(interaction.guild_id, match_id)
        if not match:
            return await send(interaction, embed=err(f"ไม่พบ Match #{match_id}"))
        self.db.delete_match(match_id)
        if match["channel_id"] and match["message_id"]:
            channel = interaction.guild.get_channel(match["channel_id"])
            if isinstance(channel, discord.TextChannel):
                try:
                    await channel.get_partial_message(match["message_id"]).delete()
                except discord.HTTPException:
                    pass
        await send(interaction, embed=ok(
            f"ลบ Match #{match_id} ({match['our_score']}-{match['their_score']} vs {match['opponent']}) "
            "และหักสถิติออกแล้ว"))


async def setup(bot):
    await bot.add_cog(Results(bot))
