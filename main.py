"""
⚽ Football Club Bot — จุดเริ่มต้นของบอท
รัน:  python main.py
"""
from __future__ import annotations

import logging
import traceback

import discord
from discord import app_commands
from discord.ext import commands

import config
from database import Database
from utils.guild import NotStaff, send
from utils.i18n import resolve, tx
from utils.theme import err

log = logging.getLogger("clubbot")

EXTENSIONS = [
    "cogs.lineup",
    "cogs.results",
    "cogs.tryouts",
    "cogs.scrims",
    "cogs.training",
    "cogs.roster",
    "cogs.general",
]


class ClubTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=err(tx(config.DEFAULT_LANG, "ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้น",
                             "Use this command inside a server.")), ephemeral=True)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if interaction.guild is None:  # interaction_check ตอบไปแล้ว / already answered
            return
        # ภาษา: ตัวเลือก language ที่พิมพ์ในคำสั่งนี้ > ค่าที่ผู้ใช้ตั้ง > ค่าของเซิร์ฟเวอร์
        typed = getattr(interaction.namespace, "language", None)
        lang = resolve(self.client.db, interaction, typed)
        if isinstance(error, NotStaff):
            msg = tx(lang, "คำสั่งนี้สำหรับ **สตาฟฟ์ / โค้ช / กัปตัน** เท่านั้น",
                     "This command is for **staff / coach / captain** only.")
        elif isinstance(error, app_commands.CommandOnCooldown):
            msg = tx(lang, f"ใจเย็นๆ ลองใหม่ในอีก {error.retry_after:.0f} วินาที",
                     f"Slow down — try again in {error.retry_after:.0f}s.")
        elif isinstance(error, app_commands.BotMissingPermissions):
            msg = tx(lang, "บอทขาดสิทธิ์: ", "The bot is missing permissions: ") + ", ".join(error.missing_permissions)
        elif isinstance(error, app_commands.CommandInvokeError) and isinstance(error.original, discord.Forbidden):
            msg = tx(lang, "บอทไม่มีสิทธิ์ทำสิ่งนี้ — เช็กว่ายศของบอทอยู่ **สูงกว่า** ยศที่จะให้/ถอด และมีสิทธิ์ Manage Roles",
                     "The bot isn't allowed to do that — make sure its role is **above** the roles it gives/removes "
                     "and that it has Manage Roles.")
        else:
            log.error("Command error: %s", "".join(traceback.format_exception(error)))
            msg = tx(lang, "เกิดข้อผิดพลาดที่ไม่คาดคิด ลองใหม่อีกครั้ง หรือแจ้งแอดมิน",
                     "Something unexpected went wrong. Try again or tell an admin.")
        try:
            await send(interaction, embed=err(msg))
        except discord.HTTPException:
            pass


class ClubBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()  # ไม่ต้องเปิด privileged intent ใดๆ
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            tree_cls=ClubTree,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=True, users=True),
        )
        self.db = Database(config.DB_PATH)

    async def setup_hook(self) -> None:
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        if config.GUILD_ID:
            guild = discord.Object(id=config.GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Synced %d commands to guild %s", len(synced), config.GUILD_ID)
        else:
            synced = await self.tree.sync()
            log.info("Synced %d global commands (อาจใช้เวลาสูงสุด 1 ชม. กว่าจะขึ้น)", len(synced))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="⚽ /help"))


def main() -> None:
    if not config.TOKEN:
        raise SystemExit("❌ ยังไม่ได้ใส่ DISCORD_TOKEN ในไฟล์ .env")
    discord.utils.setup_logging(level=logging.INFO)
    ClubBot().run(config.TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
