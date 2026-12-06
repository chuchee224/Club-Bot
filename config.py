"""
ตั้งค่าบอท — แก้ผ่านไฟล์ .env (แนะนำ) หรือแก้ค่าในไฟล์นี้ตรงๆ ก็ได้
"""
import os
from datetime import timedelta, timezone

try:  # python-dotenv เป็นตัวเลือก ถ้าไม่ได้ติดตั้งก็อ่านจาก environment ปกติ
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _int(name: str, default: int = 0) -> int:
    value = os.getenv(name, "").strip()
    try:
        return int(value)
    except ValueError:
        return default


# ───────────────────────── พื้นฐาน ─────────────────────────
TOKEN = os.getenv("DISCORD_TOKEN", "")
GUILD_ID = _int("GUILD_ID")                 # ใส่ไว้จะ sync คำสั่งทันที (ไม่ต้องรอ 1 ชม.)
CLUB_NAME = os.getenv("CLUB_NAME", "").strip()  # ว่าง = ใช้ชื่อเซิร์ฟเวอร์
DB_PATH = os.getenv("DB_PATH", "club.db")
TZ = timezone(timedelta(hours=_int("TZ_OFFSET_HOURS", 7)))  # ไทย = UTC+7

# ───────────────────────── ห้อง ─────────────────────────
# บอทจะหาห้องจาก "ชื่อ" อัตโนมัติ (ตัดอีโมจิ/ขีดคั่นออกก่อน เช่น "📈┃match-results" → "match-results")
# ถ้าอยากระบุตรงๆ ให้ใส่ Channel ID ใน .env
CHANNELS = {
    "tactics":        ("tactics",         _int("CH_TACTICS")),
    "main_team":      ("main-team",       _int("CH_MAIN_TEAM")),
    "match_results":  ("match-results",   _int("CH_MATCH_RESULTS")),
    "scrim_results":  ("mt-scrim-result", _int("CH_SCRIM_RESULTS")),
    "tryouts":        ("tryouts",         _int("CH_TRYOUTS")),
    "tryout_results": ("tryout-results",  _int("CH_TRYOUT_RESULTS")),
    "apps":           ("apps",            _int("CH_APPS")),
    # ห้องที่สตาฟฟ์ใช้ตรวจใบสมัคร (ควรเป็นห้องลับ) — ถ้าไม่มี บอทจะส่งใบสมัครเข้าห้อง apps แทน
    "app_review":     ("app-review",      _int("CH_APP_REVIEW")),
    "scrims":         ("scrims",          _int("CH_SCRIMS")),
}

# ───────────────────────── ยศ ─────────────────────────
ROLES = {
    "trialist":   ("Trialists",         _int("ROLE_TRIALIST")),
    "main_team":  ("Main Team Players", _int("ROLE_MAIN_TEAM")),
    "scrim_ping": ("Scrim Ping",        _int("ROLE_SCRIM_PING")),
}

# ใครมียศที่ "ชื่อมีคำเหล่านี้" (ไม่สนตัวพิมพ์เล็ก/ใหญ่) ถือเป็นสตาฟฟ์ — แอดมินเป็นสตาฟฟ์เสมอ
STAFF_ROLE_KEYWORDS = [
    s.strip().lower()
    for s in os.getenv("STAFF_ROLES", "staff,coach,captain,manager,owner,admin,โค้ช,กัปตัน,สตาฟ").split(",")
    if s.strip()
]

# ───────────────────────── ค่าเริ่มต้นของระบบ ─────────────────────────
SCRIM_REMINDER_MINUTES = _int("SCRIM_REMINDER_MINUTES", 15)
# ภาษาเริ่มต้นของบอท: th หรือ en (ผู้ใช้เปลี่ยนเองได้ด้วย /language หรือเลือก language ในแต่ละคำสั่ง)
DEFAULT_LANG = os.getenv("DEFAULT_LANG", "th").strip().lower()
if DEFAULT_LANG not in ("th", "en"):
    DEFAULT_LANG = "th"

# ไลน์อัพรองรับเฉพาะ 4 / 5 / 7 คน "รวมโกล" (ตัวเลข = จำนวนคนทั้งหมดรวม GK)
LINEUP_SIZES = [4, 5, 7]
LINEUP_FORMATIONS = {
    4: ["2-1", "1-2", "1-1-1"],
    5: ["2-2", "1-2-1", "2-1-1", "1-3", "3-1"],
    7: ["3-2-1", "2-3-1", "3-1-2", "2-2-2", "3-3", "1-3-2", "2-1-2-1"],
}
DEFAULT_FORMATION = {4: "2-1", 5: "2-2", 7: "3-2-1"}
SCRIM_MODES = ["1v1", "2v2", "3v3", "4v4", "5v5", "6v6", "7v7", "8v8", "11v11"]
