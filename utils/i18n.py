"""
🌐 ระบบสองภาษา ไทย / English (ไม่พึ่ง discord — ทดสอบแยกได้)

    tx(lang, "ข้อความไทย", "English text")   → เลือกข้อความตามภาษา
    resolve(db, interaction, choice)         → ภาษาที่ใช้ตอบ
        ลำดับ: ตัวเลือก language ในคำสั่ง  >  ค่าที่ผู้ใช้ตั้งด้วย /language
               >  ค่าของเซิร์ฟเวอร์ (/language scope:server)  >  DEFAULT_LANG ใน .env
"""
from __future__ import annotations

import config

LANGS = ("th", "en")


def norm(lang: str | None) -> str:
    return lang if lang in LANGS else config.DEFAULT_LANG


def tx(lang: str | None, th: str, en: str) -> str:
    return en if lang == "en" else th


def bi(en: str, th: str, limit: int = 100) -> str:
    """ข้อความสองภาษาสำหรับคำอธิบายคำสั่ง/ตัวเลือก (Discord จำกัด 100 ตัวอักษร)"""
    s = f"{en} · {th}"
    return s if len(s) <= limit else s[: limit - 1] + "…"


def resolve(db, interaction, choice=None) -> str:
    """choice = ค่าจากพารามิเตอร์ language (app_commands.Choice หรือ 'th'/'en') หรือ None"""
    if choice is not None:
        return norm(getattr(choice, "value", choice))
    user = getattr(interaction, "user", None)
    lang = db.get_user_lang(user.id) if user else None
    return norm(lang or db.get_guild_lang(getattr(interaction, "guild_id", None)))
