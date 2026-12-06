"""
🏅 ระบบคัดตัวอัตโนมัติ — /tryout-panel /tryout-pass /tryout-fail
สมัคร → ได้ยศ Trialists → สตาฟฟ์กดผ่าน → ถอด Trialists, ใส่ Main Team Players, เข้าทำเนียบนักเตะ, ประกาศผล
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import can_send, find_channel, find_role, is_staff, send, staff_only
from utils.theme import Color, club_name, err, make_embed, ok, trunc, ts


class TryoutError(Exception):
    pass


def _ch_mention(guild, key: str, fallback: str) -> str:
    ch = find_channel(guild, key)
    return ch.mention if ch else f"#{fallback}"


# ═════════════════════ หน้าตา ═════════════════════
STATUS_LINE = {
    "pending": "🟡 **รอพิจารณา**",
    "passed": "🟢 **ผ่านการคัดเลือก**",
    "failed": "🔴 **ไม่ผ่านรอบนี้**",
}


def application_embed(guild, app, member: discord.abc.User | None) -> discord.Embed:
    color = {"pending": Color.PURPLE, "passed": Color.WIN, "failed": Color.MUTED}[app["status"]]
    desc = f"<@{app['user_id']}> ส่งใบสมัครเข้ามาแล้ว!\n> สถานะ: {STATUS_LINE[app['status']]}"
    if app["reviewed_by"]:
        desc += f" โดย <@{app['reviewed_by']}>"
    embed = make_embed(guild, "TRYOUT APPLICATION", title=f"📝  ใบสมัครคัดตัว #{app['id']}",
                       description=desc, color=color)
    embed.add_field(name="🎮  ชื่อในเกม", value=app["ign"] or "—", inline=True)
    embed.add_field(name="📍  ตำแหน่ง", value=app["position"] or "—", inline=True)
    embed.add_field(name="🕘  เวลาว่าง", value=app["availability"] or "—", inline=True)
    embed.add_field(name="🏟️  ประสบการณ์ / ทีมเก่า", value=app["experience"] or "—", inline=False)
    embed.add_field(name="💬  แนะนำตัว", value=app["about"] or "—", inline=False)
    if app["note"]:
        embed.add_field(name="📝  หมายเหตุสตาฟฟ์", value=app["note"], inline=False)
    if member:
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="📅  บัญชีสร้างเมื่อ", value=ts(member.created_at, "R"), inline=True)
    embed.set_footer(text="กดปุ่มด้านล่าง หรือใช้ /tryout-pass, /tryout-fail")
    return embed


def review_view(app_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ReviewButton("pass", app_id))
    view.add_item(ReviewButton("fail", app_id))
    return view


# ═════════════════════ ปุ่ม & ฟอร์ม ═════════════════════
class ApplyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"tryout:apply"):
    def __init__(self):
        super().__init__(discord.ui.Button(label="สมัครคัดตัว", emoji="📝", style=discord.ButtonStyle.success,
                                           custom_id="tryout:apply"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ApplicationModal())


class ApplicationModal(discord.ui.Modal, title="📝 ใบสมัครคัดตัวนักเตะ"):
    ign = discord.ui.TextInput(label="ชื่อในเกม (IGN)", max_length=32, placeholder="เช่น MarkTheBeast")
    position = discord.ui.TextInput(label="ตำแหน่งที่ถนัด", max_length=30, placeholder="เช่น ST, CM, CB, GK")
    availability = discord.ui.TextInput(label="เวลาที่ว่างซ้อม", max_length=100, placeholder="เช่น จ-ศ 20:00-23:00")
    experience = discord.ui.TextInput(label="ประสบการณ์ / ทีมเก่า", style=discord.TextStyle.paragraph,
                                      required=False, max_length=400)
    about = discord.ui.TextInput(label="แนะนำตัวสั้นๆ", style=discord.TextStyle.paragraph,
                                 required=False, max_length=400)

    async def on_submit(self, interaction: discord.Interaction):
        cog: Tryouts = interaction.client.get_cog("Tryouts")
        await cog.handle_application(interaction, self)


class ReviewButton(discord.ui.DynamicItem[discord.ui.Button], template=r"tryout:(?P<act>pass|fail):(?P<aid>\d+)"):
    def __init__(self, act: str, app_id: int):
        style = discord.ButtonStyle.success if act == "pass" else discord.ButtonStyle.danger
        label = "ผ่าน" if act == "pass" else "ไม่ผ่าน"
        emoji = "✅" if act == "pass" else "❌"
        super().__init__(discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"tryout:{act}:{app_id}"))
        self.act, self.app_id = act, app_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(match["act"], int(match["aid"]))

    async def callback(self, interaction: discord.Interaction):
        if not is_staff(interaction.user):
            return await send(interaction, embed=err("เฉพาะสตาฟฟ์เท่านั้นที่ตัดสินผลคัดตัวได้"))
        await interaction.response.send_modal(ReviewModal(self.act, self.app_id))


class ReviewModal(discord.ui.Modal):
    def __init__(self, act: str, app_id: int):
        super().__init__(title="✅ ยืนยันผ่านการคัดตัว" if act == "pass" else "❌ ยืนยันไม่ผ่าน")
        self.act, self.app_id = act, app_id
        if act == "pass":
            self.number = discord.ui.TextInput(label="เบอร์เสื้อ (ไม่บังคับ)", required=False, max_length=2,
                                               placeholder="เช่น 10")
            self.add_item(self.number)
        self.note = discord.ui.TextInput(
            label="คอมเมนต์จากสตาฟฟ์" if act == "pass" else "เหตุผล (ส่งให้ผู้สมัครทาง DM)",
            style=discord.TextStyle.paragraph, required=False, max_length=300)
        self.add_item(self.note)

    async def on_submit(self, interaction: discord.Interaction):
        cog: Tryouts = interaction.client.get_cog("Tryouts")
        app = cog.db.get_application(self.app_id)
        if not app:
            return await send(interaction, embed=err("ไม่พบใบสมัครนี้"))
        try:
            member = interaction.guild.get_member(app["user_id"]) or await interaction.guild.fetch_member(app["user_id"])
        except discord.NotFound:
            return await send(interaction, embed=err("ผู้สมัครออกจากเซิร์ฟเวอร์ไปแล้ว"))
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if self.act == "pass":
                raw = self.number.value.strip()
                number = int(raw) if raw.isdigit() else None
                url = await cog.do_pass(interaction, member, number=number, note=self.note.value or None)
                await send(interaction, embed=ok(f"{member.mention} ผ่านการคัดเลือกแล้ว → {url}"))
            else:
                await cog.do_fail(interaction, member, reason=self.note.value or None, announce=False)
                await send(interaction, embed=ok(f"บันทึกผลไม่ผ่านของ {member.mention} แล้ว (แจ้งทาง DM)"))
        except TryoutError as e:
            await send(interaction, embed=err(str(e)))


# ═════════════════════ COG ═════════════════════
class Tryouts(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        self.bot.add_dynamic_items(ApplyButton, ReviewButton)

    async def cog_unload(self):
        self.bot.remove_dynamic_items(ApplyButton, ReviewButton)

    # ── สมัคร ──
    async def handle_application(self, interaction: discord.Interaction, form: ApplicationModal):
        guild, member = interaction.guild, interaction.user
        main_role = find_role(guild, "main_team")
        if main_role and main_role in member.roles:
            return await send(interaction, embed=err("คุณเป็นนักเตะ Main Team อยู่แล้ว 😄"))
        if self.db.latest_application(guild.id, member.id, status="pending"):
            return await send(interaction, embed=err("คุณมีใบสมัครที่รอพิจารณาอยู่แล้ว รอสตาฟฟ์ติดต่อกลับนะ"))

        await interaction.response.defer(ephemeral=True, thinking=True)
        app_id = self.db.add_application(guild.id, member.id, form.ign.value.strip(), form.position.value.strip(),
                                         form.experience.value.strip(), form.availability.value.strip(),
                                         form.about.value.strip())

        role_note = ""
        trial_role = find_role(guild, "trialist")
        if trial_role:
            try:
                await member.add_roles(trial_role, reason=f"สมัครคัดตัว #{app_id}")
            except discord.Forbidden:
                role_note = "\n⚠️ บอทให้ยศ Trialists ไม่ได้ (ยศบอทต่ำกว่า) — แจ้งสตาฟฟ์ด้วยนะ"

        review_ch = find_channel(guild, "app_review") or find_channel(guild, "apps")
        if can_send(review_ch, guild.me):
            app = self.db.get_application(app_id)
            msg = await review_ch.send(embed=application_embed(guild, app, member), view=review_view(app_id))
            self.db.set_application_message(app_id, review_ch.id, msg.id)

        tryout_ch = find_channel(guild, "tryouts")
        if can_send(tryout_ch, guild.me):
            welcome = make_embed(
                guild, "TRYOUTS", color=Color.PURPLE, title="🏅  มีผู้สมัครคัดตัวใหม่!",
                description=(f"ยินดีต้อนรับ {member.mention} สู่การคัดตัวของ **{club_name(guild)}**\n"
                             f"> 📍 ตำแหน่ง: **{trunc(form.position.value, 30)}**\n"
                             "รอสตาฟฟ์นัดวัน-เวลาคัดตัวในห้องนี้ได้เลย 💪"))
            welcome.set_thumbnail(url=member.display_avatar.url)
            await tryout_ch.send(embed=welcome)

        done = make_embed(guild, "TRYOUTS", color=Color.WIN, title="✅  ส่งใบสมัครเรียบร้อย!",
                          description=(f"คุณได้รับยศ **Trialists** แล้ว\nติดตามนัดคัดตัวที่ "
                                       f"{_ch_mention(guild, 'tryouts', 'tryouts')} และผลที่ "
                                       f"{_ch_mention(guild, 'tryout_results', 'tryout-results')}{role_note}"))
        await send(interaction, embed=done)

    async def _update_app_message(self, guild, app_id: int, member) -> None:
        app = self.db.get_application(app_id)
        if not app or not app["message_id"]:
            return
        channel = guild.get_channel(app["channel_id"])
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.get_partial_message(app["message_id"]).edit(
                    embed=application_embed(guild, app, member), view=None)
            except discord.HTTPException:
                pass

    # ── ผ่าน ──
    async def do_pass(self, interaction: discord.Interaction, member: discord.Member, *,
                      position: str | None = None, number: int | None = None, note: str | None = None) -> str:
        guild = interaction.guild
        main_role = find_role(guild, "main_team")
        trial_role = find_role(guild, "trialist")
        if not main_role:
            raise TryoutError("ไม่พบยศ **Main Team Players** — สร้างยศนี้ หรือใส่ ROLE_MAIN_TEAM ใน .env")
        if number is not None:
            if not 1 <= number <= 99:
                raise TryoutError("เบอร์เสื้อต้องอยู่ระหว่าง 1–99")
            owner = self.db.number_owner(guild.id, number)
            if owner and owner["user_id"] != member.id:
                raise TryoutError(f"เบอร์ {number} เป็นของ <@{owner['user_id']}> แล้ว")

        try:
            if trial_role and trial_role in member.roles:
                await member.remove_roles(trial_role, reason=f"ผ่านคัดตัวโดย {interaction.user}")
            await member.add_roles(main_role, reason=f"ผ่านคัดตัวโดย {interaction.user}")
        except discord.Forbidden:
            raise TryoutError("บอทจัดการยศไม่ได้ — ลากยศของบอทให้อยู่ **สูงกว่า** Main Team Players และ Trialists")

        app = self.db.latest_application(guild.id, member.id)
        position = position or (app["position"] if app else None)
        self.db.upsert_roster(guild.id, member.id, number=number, position=position,
                              ign=app["ign"] if app else None)
        if app and app["status"] == "pending":
            self.db.set_application_status(app["id"], "passed", interaction.user.id, note)
            await self._update_app_message(guild, app["id"], member)

        roster = self.db.get_roster_member(guild.id, member.id)
        embed = make_embed(
            guild, "TRYOUT RESULTS", color=Color.PINK, title="🎉  ผ่านการคัดเลือก!",
            description=(f"ยินดีต้อนรับ {member.mention} สู่ **Main Team** ของ **{club_name(guild)}** 🔥\n"
                         "> จากนี้คือนักเตะตัวจริงของทีมแล้ว ลุยกันเต็มที่!"),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="🎮  ชื่อในเกม", value=roster["ign"] or member.display_name, inline=True)
        embed.add_field(name="📍  ตำแหน่ง", value=roster["position"] or "—", inline=True)
        embed.add_field(name="👕  เบอร์เสื้อ", value=f"#{roster['number']}" if roster["number"] else "—", inline=True)
        embed.add_field(name="🧑‍💼  ผู้คัดเลือก", value=interaction.user.mention, inline=True)
        if note:
            embed.add_field(name="📝  คอมเมนต์จากสตาฟฟ์", value=note, inline=False)
        embed.set_footer(text=f"ทำเนียบนักเตะ  •  สมาชิกคนที่ #{self.db.roster_count(guild.id)}")

        channel = find_channel(guild, "tryout_results")
        if not can_send(channel, guild.me):
            channel = interaction.channel
        msg = await channel.send(content=member.mention, embed=embed)

        try:
            dm = make_embed(guild, "TRYOUT RESULTS", color=Color.PINK, title="🎉  ยินดีด้วย! คุณผ่านการคัดตัวแล้ว",
                            description=f"ตอนนี้คุณเป็นนักเตะ **Main Team** ของ **{club_name(guild)}** แล้ว\n{msg.jump_url}")
            await member.send(embed=dm)
        except discord.HTTPException:
            pass
        return msg.jump_url

    # ── ไม่ผ่าน ──
    async def do_fail(self, interaction: discord.Interaction, member: discord.Member, *,
                      reason: str | None, announce: bool) -> None:
        guild = interaction.guild
        trial_role = find_role(guild, "trialist")
        if trial_role and trial_role in member.roles:
            try:
                await member.remove_roles(trial_role, reason=f"ไม่ผ่านคัดตัว ({interaction.user})")
            except discord.Forbidden:
                raise TryoutError("บอทถอดยศ Trialists ไม่ได้ — เช็กลำดับยศของบอท")

        app = self.db.latest_application(guild.id, member.id)
        if app and app["status"] == "pending":
            self.db.set_application_status(app["id"], "failed", interaction.user.id, reason)
            await self._update_app_message(guild, app["id"], member)

        text = (f"ขอบคุณ {member.mention} ที่มาคัดตัวกับ **{club_name(guild)}** นะ\n"
                "> รอบนี้ยังไม่ผ่าน แต่เราเปิดรับสมัครใหม่เสมอ ฝึกต่อแล้วกลับมาลุยกันอีกครั้ง 💪")
        if announce:
            channel = find_channel(guild, "tryout_results")
            if can_send(channel, guild.me):
                await channel.send(embed=make_embed(guild, "TRYOUT RESULTS", title="📋  ผลการคัดตัว",
                                                    description=text, color=Color.MUTED))
        try:
            dm = make_embed(guild, "TRYOUT RESULTS", title="📋  ผลการคัดตัว", description=text, color=Color.MUTED)
            if reason:
                dm.add_field(name="💬  คำแนะนำจากสตาฟฟ์", value=reason, inline=False)
            await member.send(embed=dm)
        except discord.HTTPException:
            pass

    # ═════════════ คำสั่ง ═════════════
    @app_commands.command(name="tryout-panel", description="🏅 โพสต์ป้ายเปิดรับสมัครคัดตัว พร้อมปุ่มสมัคร")
    @staff_only()
    async def tryout_panel(self, interaction: discord.Interaction):
        guild = interaction.guild
        embed = make_embed(
            guild, "TRYOUTS", color=Color.PURPLE, title="🏅  เปิดรับสมัครคัดตัวนักเตะ",
            description=(
                f"อยากเป็นส่วนหนึ่งของ **{club_name(guild)}** ไหม? กดปุ่มด้านล่างเพื่อกรอกใบสมัครได้เลย!\n\n"
                "**ขั้นตอน**\n"
                "`1` กด **📝 สมัครคัดตัว** แล้วกรอกฟอร์ม\n"
                f"`2` รับยศ **Trialists** อัตโนมัติ → ไปที่ {_ch_mention(guild, 'tryouts', 'tryouts')}\n"
                f"`3` สตาฟฟ์นัดคัดตัว แล้วประกาศผลที่ {_ch_mention(guild, 'tryout_results', 'tryout-results')}\n"
                "`4` ผ่านแล้วได้ยศ **Main Team Players** + ชื่อขึ้นทำเนียบนักเตะ 🎉"
            ),
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.set_footer(text="ใบสมัครจะถูกส่งถึงสตาฟฟ์ทันที")
        view = discord.ui.View(timeout=None)
        view.add_item(ApplyButton())
        await interaction.channel.send(embed=embed, view=view)
        await send(interaction, embed=ok("โพสต์ป้ายรับสมัครแล้ว"))

    @app_commands.command(name="tryout-pass", description="✅ ประกาศผ่านคัดตัว: ถอด Trialists → ใส่ Main Team Players")
    @app_commands.describe(member="ผู้ที่ผ่านการคัดตัว", position="ตำแหน่ง (ไม่ใส่ = ใช้จากใบสมัคร)",
                           number="เบอร์เสื้อ", note="คอมเมนต์จากสตาฟฟ์")
    @staff_only()
    async def tryout_pass(self, interaction: discord.Interaction, member: discord.Member,
                          position: str | None = None, number: Optional[app_commands.Range[int, 1, 99]] = None,
                          note: str | None = None):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            url = await self.do_pass(interaction, member, position=position, number=number, note=note)
        except TryoutError as e:
            return await send(interaction, embed=err(str(e)))
        await send(interaction, embed=ok(f"{member.mention} ผ่านการคัดเลือกแล้ว → {url}"))

    @app_commands.command(name="tryout-fail", description="❌ แจ้งผลไม่ผ่านคัดตัว (ถอดยศ Trialists + DM แจ้ง)")
    @app_commands.describe(member="ผู้สมัคร", reason="เหตุผล/คำแนะนำ (ส่งทาง DM)",
                           announce="ประกาศในห้อง tryout-results ด้วยไหม (ค่าเริ่มต้น: ไม่)")
    @staff_only()
    async def tryout_fail(self, interaction: discord.Interaction, member: discord.Member,
                          reason: str | None = None, announce: bool = False):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.do_fail(interaction, member, reason=reason, announce=announce)
        except TryoutError as e:
            return await send(interaction, embed=err(str(e)))
        await send(interaction, embed=ok(f"บันทึกผลไม่ผ่านของ {member.mention} แล้ว"))


async def setup(bot):
    await bot.add_cog(Tryouts(bot))
