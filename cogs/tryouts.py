"""
🏅 ระบบคัดตัวอัตโนมัติ — /tryout-panel /tryout-pass /tryout-fail  (Automated tryouts, Thai / English)
สมัคร → ได้ยศ Trialists → สตาฟฟ์กดผ่าน → ถอด Trialists, ใส่ Main Team Players, เข้าทำเนียบนักเตะ, ประกาศผล
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from utils.guild import can_send, find_channel, find_role, is_staff, lang_option, send, staff_only
from utils.i18n import bi, norm, resolve, tx
from utils.theme import Color, club_name, err, make_embed, ok, trunc, ts


class TryoutError(Exception):
    pass


def _ch_mention(guild, key: str, fallback: str) -> str:
    ch = find_channel(guild, key)
    return ch.mention if ch else f"#{fallback}"


# ═════════════════════ หน้าตา / Look ═════════════════════
STATUS_LINE = {  # (ไทย, English)
    "pending": ("🟡 **รอพิจารณา**", "🟡 **Pending review**"),
    "passed": ("🟢 **ผ่านการคัดเลือก**", "🟢 **Passed**"),
    "failed": ("🔴 **ไม่ผ่านรอบนี้**", "🔴 **Not passed this round**"),
}


def application_embed(guild, app, member: discord.abc.User | None, lang: str = "th") -> discord.Embed:
    color = {"pending": Color.PURPLE, "passed": Color.WIN, "failed": Color.MUTED}[app["status"]]
    th_s, en_s = STATUS_LINE[app["status"]]
    desc = (tx(lang, f"<@{app['user_id']}> ส่งใบสมัครเข้ามาแล้ว!", f"<@{app['user_id']}> submitted an application!")
            + f"\n> {tx(lang, 'สถานะ', 'Status')}: {tx(lang, th_s, en_s)}")
    if app["reviewed_by"]:
        desc += tx(lang, f" โดย <@{app['reviewed_by']}>", f" by <@{app['reviewed_by']}>")
    embed = make_embed(guild, "TRYOUT APPLICATION",
                       title=tx(lang, f"📝  ใบสมัครคัดตัว #{app['id']}", f"📝  Tryout application #{app['id']}"),
                       description=desc, color=color)
    embed.add_field(name=tx(lang, "🎮  ชื่อในเกม", "🎮  In-game name"), value=app["ign"] or "—", inline=True)
    embed.add_field(name=tx(lang, "📍  ตำแหน่ง", "📍  Position"), value=app["position"] or "—", inline=True)
    embed.add_field(name=tx(lang, "🕘  เวลาว่าง", "🕘  Availability"), value=app["availability"] or "—", inline=True)
    embed.add_field(name=tx(lang, "🏟️  ประสบการณ์ / ทีมเก่า", "🏟️  Experience / previous teams"),
                    value=app["experience"] or "—", inline=False)
    embed.add_field(name=tx(lang, "💬  แนะนำตัว", "💬  About me"), value=app["about"] or "—", inline=False)
    if app["note"]:
        embed.add_field(name=tx(lang, "📝  หมายเหตุสตาฟฟ์", "📝  Staff note"), value=app["note"], inline=False)
    if member:
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name=tx(lang, "📅  บัญชีสร้างเมื่อ", "📅  Account created"),
                        value=ts(member.created_at, "R"), inline=True)
    embed.set_footer(text=tx(lang, "กดปุ่มด้านล่าง หรือใช้ /tryout-pass, /tryout-fail",
                             "Use the buttons below, or /tryout-pass, /tryout-fail"))
    return embed


def review_view(app_id: int, lang: str = "th") -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ReviewButton("pass", app_id, lang))
    view.add_item(ReviewButton("fail", app_id, lang))
    return view


# ═════════════════════ ปุ่ม & ฟอร์ม / Buttons & forms ═════════════════════
class ApplyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"tryout:apply(?::(?P<lang>th|en))?"):
    """custom_id = tryout:apply:th / tryout:apply:en (ป้ายเก่า tryout:apply ก็ยังใช้ได้)"""

    def __init__(self, lang: str | None = None):
        label = tx(lang, "สมัครคัดตัว", "Apply for tryouts")
        cid = f"tryout:apply:{lang}" if lang else "tryout:apply"
        super().__init__(discord.ui.Button(label=label, emoji="📝", style=discord.ButtonStyle.success, custom_id=cid))
        self.lang = lang

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(match["lang"])

    async def callback(self, interaction: discord.Interaction):
        lang = self.lang or resolve(interaction.client.db, interaction)
        await interaction.response.send_modal(ApplicationModal(lang))


class ApplicationModal(discord.ui.Modal):
    def __init__(self, lang: str):
        super().__init__(title=tx(lang, "📝 ใบสมัครคัดตัวนักเตะ", "📝 Tryout application"))
        self.lang = lang
        self.ign = discord.ui.TextInput(label=tx(lang, "ชื่อในเกม (IGN)", "In-game name (IGN)"), max_length=32,
                                        placeholder=tx(lang, "เช่น MarkTheBeast", "e.g. MarkTheBeast"))
        self.position = discord.ui.TextInput(label=tx(lang, "ตำแหน่งที่ถนัด", "Preferred position"), max_length=30,
                                             placeholder=tx(lang, "เช่น ST, CM, CB, GK", "e.g. ST, CM, CB, GK"))
        self.availability = discord.ui.TextInput(
            label=tx(lang, "เวลาที่ว่างซ้อม", "Availability for training"), max_length=100,
            placeholder=tx(lang, "เช่น จ-ศ 20:00-23:00", "e.g. Mon–Fri 20:00-23:00"))
        self.experience = discord.ui.TextInput(
            label=tx(lang, "ประสบการณ์ / ทีมเก่า", "Experience / previous teams"),
            style=discord.TextStyle.paragraph, required=False, max_length=400)
        self.about = discord.ui.TextInput(
            label=tx(lang, "แนะนำตัวสั้นๆ", "Short introduction"),
            style=discord.TextStyle.paragraph, required=False, max_length=400)
        for item in (self.ign, self.position, self.availability, self.experience, self.about):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        cog: Tryouts = interaction.client.get_cog("Tryouts")
        await cog.handle_application(interaction, self)


class ReviewButton(discord.ui.DynamicItem[discord.ui.Button], template=r"tryout:(?P<act>pass|fail):(?P<aid>\d+)"):
    def __init__(self, act: str, app_id: int, lang: str = "th"):
        style = discord.ButtonStyle.success if act == "pass" else discord.ButtonStyle.danger
        label = tx(lang, "ผ่าน", "Pass") if act == "pass" else tx(lang, "ไม่ผ่าน", "Fail")
        emoji = "✅" if act == "pass" else "❌"
        super().__init__(discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"tryout:{act}:{app_id}"))
        self.act, self.app_id = act, app_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(match["act"], int(match["aid"]))

    async def callback(self, interaction: discord.Interaction):
        lang = resolve(interaction.client.db, interaction)
        if not is_staff(interaction.user):
            return await send(interaction, embed=err(tx(
                lang, "เฉพาะสตาฟฟ์เท่านั้นที่ตัดสินผลคัดตัวได้", "Only staff can decide tryout results.")))
        await interaction.response.send_modal(ReviewModal(self.act, self.app_id, lang))


class ReviewModal(discord.ui.Modal):
    def __init__(self, act: str, app_id: int, lang: str = "th"):
        super().__init__(title=(tx(lang, "✅ ยืนยันผ่านการคัดตัว", "✅ Confirm: passed") if act == "pass"
                                else tx(lang, "❌ ยืนยันไม่ผ่าน", "❌ Confirm: not passed")))
        self.act, self.app_id, self.lang = act, app_id, lang
        if act == "pass":
            self.number = discord.ui.TextInput(label=tx(lang, "เบอร์เสื้อ (ไม่บังคับ)", "Shirt number (optional)"),
                                               required=False, max_length=2,
                                               placeholder=tx(lang, "เช่น 10", "e.g. 10"))
            self.add_item(self.number)
        self.note = discord.ui.TextInput(
            label=(tx(lang, "คอมเมนต์จากสตาฟฟ์", "Staff comment") if act == "pass"
                   else tx(lang, "เหตุผล (ส่งให้ผู้สมัครทาง DM)", "Reason (sent to the applicant by DM)")),
            style=discord.TextStyle.paragraph, required=False, max_length=300)
        self.add_item(self.note)

    async def on_submit(self, interaction: discord.Interaction):
        lang = self.lang
        cog: Tryouts = interaction.client.get_cog("Tryouts")
        app = cog.db.get_application(self.app_id)
        if not app:
            return await send(interaction, embed=err(tx(lang, "ไม่พบใบสมัครนี้", "Application not found.")))
        try:
            member = interaction.guild.get_member(app["user_id"]) or await interaction.guild.fetch_member(app["user_id"])
        except discord.NotFound:
            return await send(interaction, embed=err(tx(lang, "ผู้สมัครออกจากเซิร์ฟเวอร์ไปแล้ว",
                                                        "The applicant has left the server.")))
        await interaction.response.defer(ephemeral=True, thinking=True)
        applicant_lang = norm(app["lang"])  # ประกาศ/DM ใช้ภาษาที่ผู้สมัครเลือกตอนกดสมัคร
        try:
            if self.act == "pass":
                raw = self.number.value.strip()
                number = int(raw) if raw.isdigit() else None
                url = await cog.do_pass(interaction, member, lang=applicant_lang, number=number,
                                        note=self.note.value or None)
                await send(interaction, embed=ok(tx(lang, f"{member.mention} ผ่านการคัดเลือกแล้ว → {url}",
                                                    f"{member.mention} passed the tryout → {url}")))
            else:
                await cog.do_fail(interaction, member, lang=applicant_lang, reason=self.note.value or None,
                                  announce=False)
                await send(interaction, embed=ok(tx(
                    lang, f"บันทึกผลไม่ผ่านของ {member.mention} แล้ว (แจ้งทาง DM)",
                    f"Recorded {member.mention} as not passed (notified by DM).")))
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

    # ── สมัคร / Apply ──
    async def handle_application(self, interaction: discord.Interaction, form: ApplicationModal):
        lang = form.lang
        guild, member = interaction.guild, interaction.user
        main_role = find_role(guild, "main_team")
        if main_role and main_role in member.roles:
            return await send(interaction, embed=err(tx(lang, "คุณเป็นนักเตะ Main Team อยู่แล้ว 😄",
                                                        "You're already a Main Team player 😄")))
        if self.db.latest_application(guild.id, member.id, status="pending"):
            return await send(interaction, embed=err(tx(
                lang, "คุณมีใบสมัครที่รอพิจารณาอยู่แล้ว รอสตาฟฟ์ติดต่อกลับนะ",
                "You already have a pending application — staff will get back to you.")))

        await interaction.response.defer(ephemeral=True, thinking=True)
        app_id = self.db.add_application(guild.id, member.id, form.ign.value.strip(), form.position.value.strip(),
                                         form.experience.value.strip(), form.availability.value.strip(),
                                         form.about.value.strip(), lang)

        role_note = ""
        trial_role = find_role(guild, "trialist")
        if trial_role:
            try:
                await member.add_roles(trial_role, reason=tx(lang, f"สมัครคัดตัว #{app_id}", f"Tryout application #{app_id}"))
            except discord.Forbidden:
                role_note = tx(lang, "\n⚠️ บอทให้ยศ Trialists ไม่ได้ (ยศบอทต่ำกว่า) — แจ้งสตาฟฟ์ด้วยนะ",
                               "\n⚠️ The bot couldn't give you the Trialists role (its role is lower) — please tell staff.")

        review_ch = find_channel(guild, "app_review") or find_channel(guild, "apps")
        if can_send(review_ch, guild.me):
            app = self.db.get_application(app_id)
            msg = await review_ch.send(embed=application_embed(guild, app, member, lang),
                                       view=review_view(app_id, lang))
            self.db.set_application_message(app_id, review_ch.id, msg.id)

        tryout_ch = find_channel(guild, "tryouts")
        if can_send(tryout_ch, guild.me):
            welcome = make_embed(
                guild, "TRYOUTS", color=Color.PURPLE,
                title=tx(lang, "🏅  มีผู้สมัครคัดตัวใหม่!", "🏅  New tryout applicant!"),
                description=tx(
                    lang,
                    f"ยินดีต้อนรับ {member.mention} สู่การคัดตัวของ **{club_name(guild)}**\n"
                    f"> 📍 ตำแหน่ง: **{trunc(form.position.value, 30)}**\n"
                    "รอสตาฟฟ์นัดวัน-เวลาคัดตัวในห้องนี้ได้เลย 💪",
                    f"Welcome {member.mention} to the **{club_name(guild)}** tryouts!\n"
                    f"> 📍 Position: **{trunc(form.position.value, 30)}**\n"
                    "Staff will schedule your tryout in this channel 💪"))
            welcome.set_thumbnail(url=member.display_avatar.url)
            await tryout_ch.send(embed=welcome)

        done = make_embed(
            guild, "TRYOUTS", color=Color.WIN, title=tx(lang, "✅  ส่งใบสมัครเรียบร้อย!", "✅  Application sent!"),
            description=tx(
                lang,
                f"คุณได้รับยศ **Trialists** แล้ว\nติดตามนัดคัดตัวที่ {_ch_mention(guild, 'tryouts', 'tryouts')} "
                f"และผลที่ {_ch_mention(guild, 'tryout_results', 'tryout-results')}{role_note}",
                f"You've been given the **Trialists** role.\nFollow tryout schedules in "
                f"{_ch_mention(guild, 'tryouts', 'tryouts')} and results in "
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
                    embed=application_embed(guild, app, member, norm(app["lang"])), view=None)
            except discord.HTTPException:
                pass

    # ── ผ่าน / Pass ──
    async def do_pass(self, interaction: discord.Interaction, member: discord.Member, *, lang: str = "th",
                      position: str | None = None, number: int | None = None, note: str | None = None) -> str:
        guild = interaction.guild
        main_role = find_role(guild, "main_team")
        trial_role = find_role(guild, "trialist")
        if not main_role:
            raise TryoutError(tx(lang, "ไม่พบยศ **Main Team Players** — สร้างยศนี้ หรือใส่ ROLE_MAIN_TEAM ใน .env",
                                 "Role **Main Team Players** not found — create it or set ROLE_MAIN_TEAM in .env"))
        if number is not None:
            if not 1 <= number <= 99:
                raise TryoutError(tx(lang, "เบอร์เสื้อต้องอยู่ระหว่าง 1–99", "Shirt number must be between 1 and 99."))
            owner = self.db.number_owner(guild.id, number)
            if owner and owner["user_id"] != member.id:
                raise TryoutError(tx(lang, f"เบอร์ {number} เป็นของ <@{owner['user_id']}> แล้ว",
                                     f"Number {number} already belongs to <@{owner['user_id']}>."))

        reason = tx(lang, f"ผ่านคัดตัวโดย {interaction.user}", f"Passed tryout (by {interaction.user})")
        try:
            if trial_role and trial_role in member.roles:
                await member.remove_roles(trial_role, reason=reason)
            await member.add_roles(main_role, reason=reason)
        except discord.Forbidden:
            raise TryoutError(tx(lang,
                                 "บอทจัดการยศไม่ได้ — ลากยศของบอทให้อยู่ **สูงกว่า** Main Team Players และ Trialists",
                                 "The bot can't manage roles — move the bot's role **above** Main Team Players and Trialists."))

        app = self.db.latest_application(guild.id, member.id)
        position = position or (app["position"] if app else None)
        self.db.upsert_roster(guild.id, member.id, number=number, position=position,
                              ign=app["ign"] if app else None)
        if app and app["status"] == "pending":
            self.db.set_application_status(app["id"], "passed", interaction.user.id, note)
            await self._update_app_message(guild, app["id"], member)

        roster = self.db.get_roster_member(guild.id, member.id)
        embed = make_embed(
            guild, "TRYOUT RESULTS", color=Color.PINK, title=tx(lang, "🎉  ผ่านการคัดเลือก!", "🎉  Tryout passed!"),
            description=tx(
                lang,
                f"ยินดีต้อนรับ {member.mention} สู่ **Main Team** ของ **{club_name(guild)}** 🔥\n"
                "> จากนี้คือนักเตะตัวจริงของทีมแล้ว ลุยกันเต็มที่!",
                f"Welcome {member.mention} to the **{club_name(guild)}** **Main Team** 🔥\n"
                "> You're now a first-team player — give it everything!"),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name=tx(lang, "🎮  ชื่อในเกม", "🎮  In-game name"),
                        value=roster["ign"] or member.display_name, inline=True)
        embed.add_field(name=tx(lang, "📍  ตำแหน่ง", "📍  Position"), value=roster["position"] or "—", inline=True)
        embed.add_field(name=tx(lang, "👕  เบอร์เสื้อ", "👕  Shirt number"),
                        value=f"#{roster['number']}" if roster["number"] else "—", inline=True)
        embed.add_field(name=tx(lang, "🧑‍💼  ผู้คัดเลือก", "🧑‍💼  Reviewed by"), value=interaction.user.mention, inline=True)
        if note:
            embed.add_field(name=tx(lang, "📝  คอมเมนต์จากสตาฟฟ์", "📝  Staff comment"), value=note, inline=False)
        embed.set_footer(text=tx(lang, f"ทำเนียบนักเตะ  •  สมาชิกคนที่ #{self.db.roster_count(guild.id)}",
                                 f"Squad roster  •  member #{self.db.roster_count(guild.id)}"))

        channel = find_channel(guild, "tryout_results")
        if not can_send(channel, guild.me):
            channel = interaction.channel
        msg = await channel.send(content=member.mention, embed=embed)

        try:
            dm = make_embed(
                guild, "TRYOUT RESULTS", color=Color.PINK,
                title=tx(lang, "🎉  ยินดีด้วย! คุณผ่านการคัดตัวแล้ว", "🎉  Congratulations! You passed the tryout"),
                description=tx(lang, f"ตอนนี้คุณเป็นนักเตะ **Main Team** ของ **{club_name(guild)}** แล้ว\n{msg.jump_url}",
                               f"You're now a **Main Team** player at **{club_name(guild)}**.\n{msg.jump_url}"))
            await member.send(embed=dm)
        except discord.HTTPException:
            pass
        return msg.jump_url

    # ── ไม่ผ่าน / Fail ──
    async def do_fail(self, interaction: discord.Interaction, member: discord.Member, *, lang: str = "th",
                      reason: str | None, announce: bool) -> None:
        guild = interaction.guild
        trial_role = find_role(guild, "trialist")
        if trial_role and trial_role in member.roles:
            try:
                await member.remove_roles(trial_role, reason=tx(lang, f"ไม่ผ่านคัดตัว ({interaction.user})",
                                                                 f"Failed tryout ({interaction.user})"))
            except discord.Forbidden:
                raise TryoutError(tx(lang, "บอทถอดยศ Trialists ไม่ได้ — เช็กลำดับยศของบอท",
                                     "The bot can't remove the Trialists role — check the bot's role order."))

        app = self.db.latest_application(guild.id, member.id)
        if app and app["status"] == "pending":
            self.db.set_application_status(app["id"], "failed", interaction.user.id, reason)
            await self._update_app_message(guild, app["id"], member)

        title = tx(lang, "📋  ผลการคัดตัว", "📋  Tryout result")
        text = tx(
            lang,
            f"ขอบคุณ {member.mention} ที่มาคัดตัวกับ **{club_name(guild)}** นะ\n"
            "> รอบนี้ยังไม่ผ่าน แต่เราเปิดรับสมัครใหม่เสมอ ฝึกต่อแล้วกลับมาลุยกันอีกครั้ง 💪",
            f"Thanks {member.mention} for trying out with **{club_name(guild)}**.\n"
            "> You didn't make it this round, but applications are always open — keep practising and come back! 💪")
        if announce:
            channel = find_channel(guild, "tryout_results")
            if can_send(channel, guild.me):
                await channel.send(embed=make_embed(guild, "TRYOUT RESULTS", title=title,
                                                    description=text, color=Color.MUTED))
        try:
            dm = make_embed(guild, "TRYOUT RESULTS", title=title, description=text, color=Color.MUTED)
            if reason:
                dm.add_field(name=tx(lang, "💬  คำแนะนำจากสตาฟฟ์", "💬  Feedback from staff"), value=reason, inline=False)
            await member.send(embed=dm)
        except discord.HTTPException:
            pass

    # ═════════════ คำสั่ง / Commands ═════════════
    @app_commands.command(
        name="tryout-panel",
        description=bi("Post the tryout sign-up panel with an Apply button", "โพสต์ป้ายเปิดรับสมัครคัดตัว พร้อมปุ่มสมัคร"))
    @lang_option
    @staff_only()
    async def tryout_panel(self, interaction: discord.Interaction,
                           language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)  # ป้ายนี้และฟอร์มสมัครจะใช้ภาษานี้
        guild = interaction.guild
        embed = make_embed(
            guild, "TRYOUTS", color=Color.PURPLE,
            title=tx(lang, "🏅  เปิดรับสมัครคัดตัวนักเตะ", "🏅  Player tryouts are open"),
            description=tx(
                lang,
                f"อยากเป็นส่วนหนึ่งของ **{club_name(guild)}** ไหม? กดปุ่มด้านล่างเพื่อกรอกใบสมัครได้เลย!\n\n"
                "**ขั้นตอน**\n"
                "`1` กด **📝 สมัครคัดตัว** แล้วกรอกฟอร์ม\n"
                f"`2` รับยศ **Trialists** อัตโนมัติ → ไปที่ {_ch_mention(guild, 'tryouts', 'tryouts')}\n"
                f"`3` สตาฟฟ์นัดคัดตัว แล้วประกาศผลที่ {_ch_mention(guild, 'tryout_results', 'tryout-results')}\n"
                "`4` ผ่านแล้วได้ยศ **Main Team Players** + ชื่อขึ้นทำเนียบนักเตะ 🎉",
                f"Want to be part of **{club_name(guild)}**? Press the button below to fill in your application!\n\n"
                "**How it works**\n"
                "`1` Press **📝 Apply for tryouts** and fill in the form\n"
                f"`2` Get the **Trialists** role automatically → head to {_ch_mention(guild, 'tryouts', 'tryouts')}\n"
                f"`3` Staff schedule your tryout and post results in {_ch_mention(guild, 'tryout_results', 'tryout-results')}\n"
                "`4` Pass and you get **Main Team Players** + a spot on the squad roster 🎉"),
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.set_footer(text=tx(lang, "ใบสมัครจะถูกส่งถึงสตาฟฟ์ทันที", "Applications go straight to staff"))
        view = discord.ui.View(timeout=None)
        view.add_item(ApplyButton(lang))
        await interaction.channel.send(embed=embed, view=view)
        await send(interaction, embed=ok(tx(lang, "โพสต์ป้ายรับสมัครแล้ว", "Tryout panel posted.")))

    @app_commands.command(
        name="tryout-pass",
        description=bi("Pass a tryout (Trialists → Main Team)", "ประกาศผ่านคัดตัว (Trialists → Main Team)"))
    @app_commands.describe(member=bi("Player who passed", "ผู้ที่ผ่านการคัดตัว"),
                           position=bi("Position (blank = from application)", "ตำแหน่ง (ไม่ใส่ = ใช้จากใบสมัคร)"),
                           number=bi("Shirt number", "เบอร์เสื้อ"),
                           note=bi("Staff comment", "คอมเมนต์จากสตาฟฟ์"))
    @lang_option
    @staff_only()
    async def tryout_pass(self, interaction: discord.Interaction, member: discord.Member,
                          position: str | None = None, number: Optional[app_commands.Range[int, 1, 99]] = None,
                          note: str | None = None, language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            url = await self.do_pass(interaction, member, lang=lang, position=position, number=number, note=note)
        except TryoutError as e:
            return await send(interaction, embed=err(str(e)))
        await send(interaction, embed=ok(tx(lang, f"{member.mention} ผ่านการคัดเลือกแล้ว → {url}",
                                            f"{member.mention} passed the tryout → {url}")))

    @app_commands.command(
        name="tryout-fail",
        description=bi("Record a failed tryout (remove Trialists + DM)", "แจ้งผลไม่ผ่านคัดตัว (ถอดยศ Trialists + DM)"))
    @app_commands.describe(member=bi("Applicant", "ผู้สมัคร"),
                           reason=bi("Reason / feedback (sent by DM)", "เหตุผล/คำแนะนำ (ส่งทาง DM)"),
                           announce=bi("Announce in tryout-results? (default: no)", "ประกาศใน tryout-results ไหม (ค่าเริ่มต้น: ไม่)"))
    @lang_option
    @staff_only()
    async def tryout_fail(self, interaction: discord.Interaction, member: discord.Member,
                          reason: str | None = None, announce: bool = False,
                          language: Optional[app_commands.Choice[str]] = None):
        lang = resolve(self.db, interaction, language)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.do_fail(interaction, member, lang=lang, reason=reason, announce=announce)
        except TryoutError as e:
            return await send(interaction, embed=err(str(e)))
        await send(interaction, embed=ok(tx(lang, f"บันทึกผลไม่ผ่านของ {member.mention} แล้ว",
                                            f"Recorded {member.mention} as not passed.")))


async def setup(bot):
    await bot.add_cog(Tryouts(bot))
