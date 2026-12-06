"""
📈 ระบบบันทึกผลแข่ง & สถิติสโมสร — /result /topscorer /clubstats /history /result-delete
Match results & club stats (Thai / English)
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import can_send, find_channel, lang_option, send, staff_only
from utils.i18n import bi, resolve, tx
from utils.parsing import parse_contributions
from utils.theme import (FORM_ICON, MATCH_TYPES, MEDALS, Color, bar, club_name, err, form_string,
                         guild_icon, make_embed, match_type, ok, outcome, trunc, ts)

TYPE_CHOICES = [app_commands.Choice(name=f"{i} {en} · {th}", value=k) for k, (i, th, en) in MATCH_TYPES.items()]

FILTERS = {  # key: (ไทย, English)
    "all":      ("ทั้งหมด", "All matches"),
    "official": ("🏆 แมตช์ทางการ + ทัวร์นาเมนต์", "🏆 Official + tournaments"),
    "practice": ("🎮 สกริม + กระชับมิตร", "🎮 Scrims + friendlies"),
}
FILTER_CHOICES = [app_commands.Choice(name=f"{en} · {th}", value=k) for k, (th, en) in FILTERS.items()]

BOARD_META = {  # (title ไทย, title EN, unit ไทย, unit EN)
    "goals":   ("👑  ดาวซัลโวสโมสร", "👑  Club top scorers", "ประตู", "goals"),
    "assists": ("🎯  เจ้าแห่งแอสซิสต์", "🎯  Assist leaders", "แอสซิสต์", "assists"),
    "ga":      ("🔥  G+A สูงสุด", "🔥  Most goal contributions (G+A)", "G+A", "G+A"),
    "motm":    ("🏅  ราชา Man of the Match", "🏅  Man of the Match leaders", "MOTM", "MOTM"),
}


def _flt(lang: str, key: str) -> str:
    th, en = FILTERS[key]
    return tx(lang, th, en)


def _contrib_text(d: dict[int, int]) -> str:
    if not d:
        return "—"
    return "\n".join(f"<@{uid}>" + (f"  ×{n}" if n > 1 else "") for uid, n in sorted(d.items(), key=lambda x: -x[1]))


def _form(matches, n: int = 5) -> list[str]:
    """matches เรียงใหม่→เก่า, คืนผลเก่า→ใหม่"""
    return [outcome(m["our_score"], m["their_score"]) for m in matches[:n]][::-1]


def build_result_embed(guild, match, goals, assists, form, author: discord.abc.User,
                       lang: str = "th") -> discord.Embed:
    o = outcome(match["our_score"], match["their_score"])
    headline = {"W": tx(lang, "🏆  ชนะ!", "🏆  Win!"), "D": tx(lang, "🤝  เสมอ", "🤝  Draw"),
                "L": tx(lang, "💔  แพ้", "💔  Loss")}[o]
    color = {"W": Color.WIN, "D": Color.DRAW, "L": Color.LOSS}[o]
    icon, type_name = match_type(match["match_type"], lang)

    lines = [
        f"**{club_name(guild)}**   ⚔️   **{match['opponent']}**",
        f"# {match['our_score']}  -  {match['their_score']}",
        f"> {icon} {type_name}   ·   📅 {ts(match['created_at'], 'D')}",
    ]
    if match["their_score"] == 0:
        lines.append(tx(lang, "> 🧤 **คลีนชีต!** ไม่เสียประตูเลย", "> 🧤 **Clean sheet!** Didn't concede."))

    embed = make_embed(guild, "MATCH RESULT", title=f"{headline}   ·   FULL TIME",
                       description="\n".join(lines), color=color)
    embed.add_field(name=tx(lang, "⚽  ผู้ทำประตู", "⚽  Scorers"), value=_contrib_text(goals), inline=True)
    embed.add_field(name=tx(lang, "🅰️  แอสซิสต์", "🅰️  Assists"), value=_contrib_text(assists), inline=True)
    embed.add_field(name="🏅  MOTM", value=f"<@{match['motm_id']}>" if match["motm_id"] else "—", inline=True)
    if match["note"]:
        embed.add_field(name=tx(lang, "📝  หมายเหตุ", "📝  Notes"), value=match["note"], inline=False)
    embed.add_field(name=tx(lang, "📈  ฟอร์ม 5 นัดล่าสุด", "📈  Last 5 matches"),
                    value=f"{form_string(form)}   ← {tx(lang, 'ล่าสุด', 'latest')}", inline=False)
    if guild_icon(guild):
        embed.set_thumbnail(url=guild_icon(guild))
    embed.set_footer(text=f"Match #{match['id']}  •  " + tx(lang, f"บันทึกโดย {author.display_name}",
                                                            f"Logged by {author.display_name}"),
                     icon_url=author.display_avatar.url)
    return embed


class Results(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    # ═════════════ /result ═════════════
    @app_commands.command(
        name="result",
        description=bi("Log a match result + post the summary card", "บันทึกผลแข่ง + ส่งการ์ดสรุปเข้าห้องผลแข่ง"))
    @app_commands.describe(
        opponent=bi("Opponent team name", "ชื่อทีมคู่แข่ง"),
        our_score=bi("Our goals", "ประตูของเรา"),
        their_score=bi("Opponent goals", "ประตูของคู่แข่ง"),
        match_type=bi("Match type (scrim/friendly go to mt-scrim-result)", "ประเภทแมตช์ (สกริม/กระชับมิตรไปห้อง scrim)"),
        scorers=bi("Tag scorers, e.g. @Mark x2 @Ten", "แท็กคนยิง เช่น @Mark x2 @Ten"),
        assists=bi("Tag assisters, e.g. @Ten @Bas", "แท็กคนจ่าย เช่น @Ten @Bas"),
        motm=bi("Man of the Match (optional)", "Man of the Match (ไม่บังคับ)"),
        note=bi("Notes, e.g. highlights (optional)", "หมายเหตุ เช่น ไฮไลต์ (ไม่บังคับ)"),
    )
    @app_commands.choices(match_type=TYPE_CHOICES)
    @lang_option
    @staff_only()
    async def result(self, interaction: discord.Interaction, opponent: str,
                     our_score: app_commands.Range[int, 0, 99], their_score: app_commands.Range[int, 0, 99],
                     match_type: app_commands.Choice[str], scorers: str | None = None,
                     assists: str | None = None, motm: discord.Member | None = None, note: str | None = None,
                     language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        goals, unknown_g = parse_contributions(scorers)
        assist_map, unknown_a = parse_contributions(assists)
        if sum(goals.values()) > our_score:
            return await send(interaction, embed=err(tx(
                lang,
                f"ใส่คนยิงรวม **{sum(goals.values())}** ลูก แต่สกอร์ทีมเราแค่ **{our_score}** — เช็กอีกทีนะ",
                f"You listed **{sum(goals.values())}** goals but our score is only **{our_score}** — please check.")))
        if sum(assist_map.values()) > our_score:
            return await send(interaction, embed=err(tx(
                lang, "จำนวนแอสซิสต์มากกว่าประตูของทีม", "There are more assists than team goals.")))

        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        mid = self.db.add_match(guild.id, trunc(opponent, 60), our_score, their_score, match_type.value,
                                motm.id if motm else None, trunc(note, 500) if note else None,
                                interaction.user.id, goals, assist_map)
        match = self.db.get_match(guild.id, mid)
        form = _form(self.db.matches(guild.id))
        embed = build_result_embed(guild, match, goals, assist_map, form, interaction.user, lang)

        key = "scrim_results" if match_type.value in ("scrim", "friendly") else "match_results"
        channel = find_channel(guild, key)
        if not can_send(channel, guild.me):
            channel = interaction.channel
        msg = await channel.send(embed=embed)
        self.db.set_match_message(mid, channel.id, msg.id)

        notes = [tx(lang, f"บันทึกผล **Match #{mid}** แล้ว → {msg.jump_url}",
                    f"Saved **Match #{mid}** → {msg.jump_url}")]
        if unknown_g or unknown_a:
            bad = " ".join(unknown_g + unknown_a)
            notes.append(tx(lang,
                            f"⚠️ อ่านไม่ออก (ไม่ได้นับสถิติ): `{bad}` — ต้องแท็ก @ ชื่อนักเตะ",
                            f"⚠️ Couldn't read (not counted): `{bad}` — please @mention the players."))
        if sum(goals.values()) < our_score:
            notes.append(tx(
                lang,
                f"ℹ️ ใส่คนยิง {sum(goals.values())}/{our_score} ลูก (ที่เหลือนับเป็นไม่ระบุ/ทำเข้าประตูตัวเอง)",
                f"ℹ️ Scorers listed: {sum(goals.values())}/{our_score} (the rest count as unassigned / own goals)."))
        await send(interaction, embed=ok("\n".join(notes)))

    # ═════════════ /topscorer ═════════════
    @app_commands.command(
        name="topscorer",
        description=bi("Leaderboard: goals / assists / G+A / MOTM", "อันดับดาวซัลโว / แอสซิสต์ / G+A / MOTM"))
    @app_commands.describe(category=bi("Rank by", "จัดอันดับตาม"),
                           match_filter=bi("Which matches to count", "นับเฉพาะแมตช์ประเภทไหน"))
    @app_commands.choices(
        category=[
            app_commands.Choice(name="⚽ Goals · ประตู", value="goals"),
            app_commands.Choice(name="🅰️ Assists · แอสซิสต์", value="assists"),
            app_commands.Choice(name="🔥 G+A (goals + assists) · ยิง+จ่าย", value="ga"),
            app_commands.Choice(name="🏅 Man of the Match", value="motm"),
        ],
        match_filter=FILTER_CHOICES,
    )
    @lang_option
    async def topscorer(self, interaction: discord.Interaction,
                        category: Optional[app_commands.Choice[str]] = None,
                        match_filter: Optional[app_commands.Choice[str]] = None,
                        language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        cat = category.value if category else "goals"
        flt = match_filter.value if match_filter else "all"
        board = self.db.leaderboard(interaction.guild_id, cat, flt, limit=10)
        t_th, t_en, u_th, u_en = BOARD_META[cat]
        title, unit = tx(lang, t_th, t_en), tx(lang, u_th, u_en)

        if not board:
            return await send(interaction, ephemeral=False, embed=make_embed(
                interaction.guild, "LEADERBOARD", title=title, color=Color.GOLD,
                description=tx(lang, "ยังไม่มีสถิติ — เริ่มบันทึกผลแข่งด้วย `/result` ได้เลย ⚽",
                               "No stats yet — start logging matches with `/result` ⚽")))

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
        embed.set_footer(text=f"{_flt(lang, flt)}  •  " + tx(lang, "อัปเดตอัตโนมัติจาก /result",
                                                              "Auto-updated from /result"))
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /clubstats ═════════════
    @app_commands.command(
        name="clubstats",
        description=bi("Club stats: W-D-L, goals, form, streaks", "สถิติสโมสร ชนะ-เสมอ-แพ้ ประตูได้-เสีย ฟอร์ม"))
    @app_commands.describe(match_filter=bi("Which matches to count", "นับเฉพาะแมตช์ประเภทไหน"))
    @app_commands.choices(match_filter=FILTER_CHOICES)
    @lang_option
    async def clubstats(self, interaction: discord.Interaction,
                        match_filter: Optional[app_commands.Choice[str]] = None,
                        language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        flt = match_filter.value if match_filter else "all"
        guild = interaction.guild
        matches = self.db.matches(guild.id, flt)
        if not matches:
            return await send(interaction, embed=err(tx(
                lang, "ยังไม่มีผลแข่งในหมวดนี้ — ใช้ `/result` เพื่อบันทึก",
                "No results in this category yet — log one with `/result`.")))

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
        streak_text = {
            "W": tx(lang, f"🔥 ชนะติด {streak} นัด", f"🔥 {streak} wins in a row"),
            "D": tx(lang, f"🤝 เสมอติด {streak} นัด", f"🤝 {streak} draws in a row"),
            "L": tx(lang, f"🧊 แพ้ติด {streak} นัด", f"🧊 {streak} losses in a row"),
        }[streak_type]

        wins = [m for m in matches if m["our_score"] > m["their_score"]]
        if wins:
            big = max(wins, key=lambda m: (m["our_score"] - m["their_score"], m["our_score"]))
            biggest = f"{big['our_score']}-{big['their_score']} vs {trunc(big['opponent'], 18)}"
        else:
            biggest = "—"

        rate = w / played * 100
        embed = make_embed(
            guild, "CLUB STATS", title=tx(lang, "📊  สถิติสโมสร", "📊  Club stats"), color=Color.BRAND,
            description=(f"**{club_name(guild)}**  ·  {_flt(lang, flt)}  ·  "
                         + tx(lang, f"ลงเล่น **{played}** นัด", f"**{played}** played")
                         + f"\n\n**{tx(lang, 'อัตราชนะ', 'Win rate')}**  `{bar(w, played, 12)}`  **{rate:.0f}%**"),
        )
        for name, value in ((tx(lang, "✅  ชนะ", "✅  Wins"), w), (tx(lang, "🤝  เสมอ", "🤝  Draws"), d),
                            (tx(lang, "❌  แพ้", "❌  Losses"), l),
                            (tx(lang, "⚽  ยิงได้", "⚽  Scored"), gf), (tx(lang, "🥅  เสีย", "🥅  Conceded"), ga),
                            (tx(lang, "➕  ผลต่าง", "➕  Goal diff"), f"{gf - ga:+d}")):
            embed.add_field(name=name, value=f"```{value}```", inline=True)
        embed.add_field(name=tx(lang, "🧤  คลีนชีต", "🧤  Clean sheets"),
                        value=tx(lang, f"**{clean}** นัด", f"**{clean}**"), inline=True)
        embed.add_field(name=tx(lang, "📌  สตรีคตอนนี้", "📌  Current streak"), value=streak_text, inline=True)
        embed.add_field(name=tx(lang, "💥  ชนะขาดสุด", "💥  Biggest win"), value=biggest, inline=True)
        embed.add_field(name=tx(lang, "📈  ฟอร์ม 5 นัดล่าสุด", "📈  Last 5 matches"),
                        value=f"{form_string(_form(matches))}   ← {tx(lang, 'ล่าสุด', 'latest')}", inline=False)

        top_g = self.db.leaderboard(guild.id, "goals", flt, limit=1)
        top_a = self.db.leaderboard(guild.id, "assists", flt, limit=1)
        embed.add_field(name=tx(lang, "👑  ดาวซัลโว", "👑  Top scorer"),
                        value=(f"<@{top_g[0][0]}> · **{top_g[0][1]}** " + tx(lang, "ลูก", "goals")) if top_g else "—")
        embed.add_field(name=tx(lang, "🎯  จ่ายเยอะสุด", "🎯  Top assister"),
                        value=(f"<@{top_a[0][0]}> · **{top_a[0][2]}** " + tx(lang, "ครั้ง", "assists")) if top_a else "—")
        if guild_icon(guild):
            embed.set_thumbnail(url=guild_icon(guild))
        embed.set_footer(text=tx(lang, "ดูอันดับเต็มได้ที่ /topscorer", "See the full table with /topscorer"))
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /history ═════════════
    @app_commands.command(name="history", description=bi("Last 10 match results", "ผลแข่ง 10 นัดล่าสุดของสโมสร"))
    @app_commands.describe(match_filter=bi("Which matches to show", "แสดงเฉพาะแมตช์ประเภทไหน"))
    @app_commands.choices(match_filter=FILTER_CHOICES)
    @lang_option
    async def history(self, interaction: discord.Interaction,
                      match_filter: Optional[app_commands.Choice[str]] = None,
                      language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        flt = match_filter.value if match_filter else "all"
        matches = self.db.matches(interaction.guild_id, flt, limit=10)
        if not matches:
            return await send(interaction, embed=err(tx(lang, "ยังไม่มีผลแข่ง", "No results yet.")))
        lines = []
        for m in matches:
            o = outcome(m["our_score"], m["their_score"])
            icon = MATCH_TYPES[m["match_type"]][0]
            link = (f" [↗](https://discord.com/channels/{m['guild_id']}/{m['channel_id']}/{m['message_id']})"
                    if m["message_id"] else "")
            lines.append(f"{FORM_ICON[o]} `#{m['id']:>3}`  **{m['our_score']}-{m['their_score']}**  "
                         f"vs {trunc(m['opponent'], 22)}  {icon}  {ts(m['created_at'], 'd')}{link}")
        embed = make_embed(interaction.guild, "MATCH HISTORY",
                           title=tx(lang, "🗂️  ผลแข่งล่าสุด", "🗂️  Recent results"),
                           description="\n".join(lines), color=Color.BRAND)
        embed.set_footer(text=_flt(lang, flt))
        await send(interaction, embed=embed, ephemeral=False)

    # ═════════════ /result-delete ═════════════
    @app_commands.command(
        name="result-delete",
        description=bi("Delete a wrongly logged result (stats are adjusted)", "ลบผลแข่งที่บันทึกผิด (หักสถิติออกด้วย)"))
    @app_commands.describe(match_id=bi("Match # at the bottom of the result card", "เลข Match # ท้ายการ์ดผลแข่ง"))
    @lang_option
    @staff_only()
    async def result_delete(self, interaction: discord.Interaction, match_id: int,
                            language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        match = self.db.get_match(interaction.guild_id, match_id)
        if not match:
            return await send(interaction, embed=err(tx(lang, f"ไม่พบ Match #{match_id}",
                                                        f"Match #{match_id} not found.")))
        self.db.delete_match(match_id)
        if match["channel_id"] and match["message_id"]:
            channel = interaction.guild.get_channel(match["channel_id"])
            if isinstance(channel, discord.TextChannel):
                try:
                    await channel.get_partial_message(match["message_id"]).delete()
                except discord.HTTPException:
                    pass
        info = f"Match #{match_id} ({match['our_score']}-{match['their_score']} vs {match['opponent']})"
        await send(interaction, embed=ok(tx(lang, f"ลบ {info} และหักสถิติออกแล้ว",
                                            f"Deleted {info} and removed its stats.")))


async def setup(bot):
    await bot.add_cog(Results(bot))
