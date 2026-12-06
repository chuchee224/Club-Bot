"""
ฟังก์ชันแปลงข้อความล้วนๆ (ไม่พึ่ง discord) — ทดสอบแยกได้
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

# ───────────────────────── แผนการเล่น ─────────────────────────
_POS_NAMES = {
    "DEF": {1: ["CB"], 2: ["LCB", "RCB"], 3: ["LCB", "CB", "RCB"],
            4: ["LB", "LCB", "RCB", "RB"], 5: ["LWB", "LCB", "CB", "RCB", "RWB"]},
    "DM":  {1: ["CDM"], 2: ["LDM", "RDM"], 3: ["LDM", "CDM", "RDM"],
            4: ["LM", "LDM", "RDM", "RM"], 5: ["LM", "LDM", "CDM", "RDM", "RM"]},
    "MID": {1: ["CM"], 2: ["LCM", "RCM"], 3: ["LCM", "CM", "RCM"],
            4: ["LM", "LCM", "RCM", "RM"], 5: ["LM", "LCM", "CM", "RCM", "RM"]},
    "AM":  {1: ["CAM"], 2: ["LAM", "RAM"], 3: ["LAM", "CAM", "RAM"],
            4: ["LW", "LAM", "RAM", "RW"], 5: ["LW", "LAM", "CAM", "RAM", "RW"]},
    "FWD": {1: ["ST"], 2: ["LS", "RS"], 3: ["LW", "ST", "RW"],
            4: ["LW", "LS", "RS", "RW"], 5: ["LW", "LS", "ST", "RS", "RW"]},
}

# หมวดที่ใช้โชว์ใน embed (บนลงล่าง = หน้าไปหลัง)
LINE_META = {
    "FWD": ("⚔️", "กองหน้า"),
    "AM":  ("🎯", "กองกลางตัวรุก"),
    "MID": ("⚙️", "กองกลาง"),
    "DM":  ("🧱", "กองกลางตัวรับ"),
    "DEF": ("🛡️", "กองหลัง"),
    "GK":  ("🧤", "ผู้รักษาประตู"),
}


@dataclass
class Slot:
    idx: int
    position: str   # เช่น LB, ST
    line: str       # GK / DEF / DM / MID / AM / FWD


class FormationError(ValueError):
    pass


def parse_formation(text: str) -> tuple[str, list[Slot]]:
    """'4-3-3' → ('4-3-3', [Slot GK, Slot LB, ...]) — เรียงจาก GK ไปกองหน้า"""
    cleaned = re.sub(r"\s+", "", text).replace("–", "-").replace("—", "-")
    if not re.fullmatch(r"\d(-\d){1,3}", cleaned):
        raise FormationError("รูปแบบไม่ถูกต้อง ต้องเป็นเลขคั่นด้วยขีด เช่น `3-1-2`, `4-3-3`, `4-2-3-1` (2–4 แถว)")
    parts = [int(p) for p in cleaned.split("-")]
    if any(p < 1 or p > 5 for p in parts):
        raise FormationError("แต่ละแถวต้องมี 1–5 คน")
    if sum(parts) > 10:
        raise FormationError("ผู้เล่นในสนาม (ไม่รวม GK) ต้องไม่เกิน 10 คน")

    if len(parts) == 2:
        lines = ["DEF", "FWD"]
    elif len(parts) == 3:
        lines = ["DEF", "MID", "FWD"]
    else:
        lines = ["DEF", "DM", "AM", "FWD"]

    slots = [Slot(0, "GK", "GK")]
    for count, line in zip(parts, lines):
        for name in _POS_NAMES[line][count]:
            slots.append(Slot(len(slots), name, line))
    return cleaned, slots


# ───────────────────────── คนยิง / คนจ่าย ─────────────────────────
_MENTION_RE = re.compile(r"<@!?(\d+)>\s*(?:[x×*]\s*(\d{1,2})|\(\s*(\d{1,2})\s*\))?", re.IGNORECASE)


def parse_contributions(text: str | None) -> tuple[dict[int, int], list[str]]:
    """'@A x2, @B' → ({A: 2, B: 1}, []) — คืนข้อความที่อ่านไม่ออกไว้แจ้งเตือนด้วย"""
    if not text:
        return {}, []
    counts: dict[int, int] = {}
    for m in _MENTION_RE.finditer(text):
        uid = int(m.group(1))
        n = int(m.group(2) or m.group(3) or 1)
        counts[uid] = counts.get(uid, 0) + max(n, 1)
    leftover = _MENTION_RE.sub(" ", text)
    unknown = [t for t in re.split(r"[,\s]+", leftover) if t and t not in {"-", "/", "และ", "and", "&"}]
    return counts, unknown


# ───────────────────────── เวลา ─────────────────────────
class TimeParseError(ValueError):
    pass


def parse_time(text: str, tz: tzinfo, now: datetime | None = None) -> datetime:
    """
    รองรับ: '21:00', '21.00', '2100', '21', '21:00 น.', '9pm',
            'พรุ่งนี้ 21:00', '25/12 21:00', '21:00 25/12/2026'
    ถ้าไม่ระบุวันและเวลานั้นผ่านไปแล้ว → นับเป็นพรุ่งนี้
    """
    now = (now or datetime.now(tz)).astimezone(tz)
    s = text.strip().lower().replace("น.", "").replace("โมง", "").strip()

    day_offset = 0
    for word, off in (("มะรืน", 2), ("พรุ่งนี้", 1), ("tomorrow", 1), ("วันนี้", 0), ("today", 0)):
        if word in s:
            day_offset = off
            s = s.replace(word, " ")
            break

    date_part = None
    dm = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", s)
    if dm:
        date_part = dm
        s = s[: dm.start()] + " " + s[dm.end():]

    s = s.strip()
    tm = (re.fullmatch(r"(\d{1,2})\s*[:.]\s*(\d{2})\s*(am|pm)?", s)
          or re.fullmatch(r"(\d{1,2})(\d{2})", s)
          or re.fullmatch(r"(\d{1,2})\s*(am|pm)?", s))
    if not tm:
        raise TimeParseError("อ่านเวลาไม่ออก ลองพิมพ์แบบ `21:00`, `พรุ่งนี้ 20:30` หรือ `25/12 21:00`")

    groups = tm.groups()
    hour = int(groups[0])
    minute = int(groups[1]) if len(groups) > 1 and groups[1] and groups[1].isdigit() else 0
    ampm = next((g for g in groups if g in ("am", "pm")), None)
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise TimeParseError("ชั่วโมงต้องอยู่ระหว่าง 0–23 และนาที 0–59")

    if date_part:
        day, month = int(date_part.group(1)), int(date_part.group(2))
        year = date_part.group(3)
        year = int(year) + (2000 if year and len(year) == 2 else 0) if year else now.year
        try:
            result = datetime(year, month, day, hour, minute, tzinfo=tz)
        except ValueError as exc:
            raise TimeParseError("วันที่ไม่ถูกต้อง") from exc
        if not date_part.group(3) and result < now - timedelta(days=1):
            result = result.replace(year=year + 1)  # พิมพ์ 01/01 ตอนปลายปี = ปีหน้า
        return result

    result = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=day_offset)
    if day_offset == 0 and result < now:
        result += timedelta(days=1)
    return result


# ───────────────────────── ตำแหน่ง → หมวด ─────────────────────────
_CATEGORY_KEYWORDS = {
    "GK":  ["gk", "goal", "keeper", "โกล", "ผู้รักษา"],
    "DEF": ["cb", "lb", "rb", "wb", "lcb", "rcb", "lwb", "rwb", "def", "back",
            "กองหลัง", "แบ็ค", "เซนเตอร์"],
    "MID": ["cm", "dm", "am", "cdm", "cam", "lcm", "rcm", "ldm", "rdm", "lam", "ram",
            "mid", "lm", "rm", "กองกลาง", "มิด"],
    "FWD": ["st", "cf", "ls", "rs", "ss", "lw", "rw", "fw", "fwd", "striker", "wing", "forward",
            "กองหน้า", "ปีก", "หน้าเป้า"],
}


def position_category(position: str | None) -> str:
    """แปลงตำแหน่งแบบพิมพ์อิสระ เป็น GK / DEF / MID / FWD / OTHER"""
    if not position:
        return "OTHER"
    p = position.lower()
    tokens = re.findall(r"[a-z]+|[฀-๿]+", p)
    for cat, keys in _CATEGORY_KEYWORDS.items():
        for key in keys:
            if key in tokens or (len(key) > 3 and key in p):
                return cat
    return "OTHER"
