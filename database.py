"""
ฐานข้อมูล SQLite ไฟล์เดียว (club.db) — ไม่ต้องตั้งเซิร์ฟเวอร์ฐานข้อมูลแยก
สถิติทั้งหมดคำนวณจากตารางผลแข่ง ลบแมตช์ = สถิติถูกหักออกให้อัตโนมัติ
"""
from __future__ import annotations

import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS lineups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER, message_id INTEGER,
    formation TEXT NOT NULL, title TEXT, creator_id INTEGER NOT NULL,
    start_ts INTEGER, locked INTEGER DEFAULT 0, full_notified INTEGER DEFAULT 0,
    created_at INTEGER NOT NULL, lang TEXT DEFAULT 'th'
);
CREATE TABLE IF NOT EXISTS lineup_slots (
    lineup_id INTEGER NOT NULL, idx INTEGER NOT NULL,
    position TEXT NOT NULL, line TEXT NOT NULL,
    user_id INTEGER, user_name TEXT,
    PRIMARY KEY (lineup_id, idx)
);
CREATE TABLE IF NOT EXISTS lineup_bench (
    lineup_id INTEGER NOT NULL, user_id INTEGER NOT NULL, user_name TEXT,
    joined_at INTEGER NOT NULL,
    PRIMARY KEY (lineup_id, user_id)
);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, opponent TEXT NOT NULL,
    our_score INTEGER NOT NULL, their_score INTEGER NOT NULL,
    match_type TEXT NOT NULL, motm_id INTEGER, note TEXT,
    created_by INTEGER NOT NULL, created_at INTEGER NOT NULL,
    channel_id INTEGER, message_id INTEGER
);
CREATE TABLE IF NOT EXISTS match_events (
    match_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('goal', 'assist')), count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS roster (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    number INTEGER, position TEXT, ign TEXT, joined_at INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    ign TEXT, position TEXT, experience TEXT, availability TEXT, about TEXT,
    status TEXT NOT NULL DEFAULT 'pending', reviewed_by INTEGER, note TEXT,
    created_at INTEGER NOT NULL, channel_id INTEGER, message_id INTEGER, lang TEXT DEFAULT 'th'
);
CREATE TABLE IF NOT EXISTS scrims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER, message_id INTEGER,
    host_id INTEGER NOT NULL, start_ts INTEGER NOT NULL, mode TEXT NOT NULL,
    note TEXT, status TEXT NOT NULL DEFAULT 'open', opponent TEXT,
    reminder_sent INTEGER DEFAULT 0, created_at INTEGER NOT NULL, lang TEXT DEFAULT 'th'
);
CREATE TABLE IF NOT EXISTS scrim_players (
    scrim_id INTEGER NOT NULL, user_id INTEGER NOT NULL, user_name TEXT, joined_at INTEGER NOT NULL,
    PRIMARY KEY (scrim_id, user_id)
);
CREATE TABLE IF NOT EXISTS trainings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER, message_id INTEGER,
    title TEXT NOT NULL, start_ts INTEGER, created_by INTEGER NOT NULL,
    closed INTEGER DEFAULT 0, created_at INTEGER NOT NULL, lang TEXT DEFAULT 'th'
);
CREATE TABLE IF NOT EXISTS training_rsvp (
    training_id INTEGER NOT NULL, user_id INTEGER NOT NULL, status TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (training_id, user_id)
);
CREATE TABLE IF NOT EXISTS user_prefs (user_id INTEGER PRIMARY KEY, lang TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS guild_prefs (guild_id INTEGER PRIMARY KEY, lang TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_events_match ON match_events(match_id);
CREATE INDEX IF NOT EXISTS idx_matches_guild ON matches(guild_id);
"""

MATCH_TYPE_FILTERS = {
    "all": None,
    "official": ("league", "cup"),
    "practice": ("scrim", "friendly"),
}


def _now() -> int:
    return int(time.time())


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """club.db เก่าที่ยังไม่มีคอลัมน์ lang → เพิ่มให้เอง (ข้อมูลเดิมเป็นภาษาไทย)"""
        for table in ("lineups", "applications", "scrims", "trainings"):
            cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if "lang" not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN lang TEXT DEFAULT 'th'")

    # ═════════════════════ LANGUAGE ═════════════════════
    def get_user_lang(self, user_id: int) -> str | None:
        r = self._one("SELECT lang FROM user_prefs WHERE user_id = ?", (user_id,))
        return r["lang"] if r else None

    def set_user_lang(self, user_id: int, lang: str) -> None:
        self._exec("INSERT INTO user_prefs (user_id, lang) VALUES (?, ?)"
                   " ON CONFLICT(user_id) DO UPDATE SET lang = excluded.lang", (user_id, lang))

    def get_guild_lang(self, guild_id: int | None) -> str | None:
        if not guild_id:
            return None
        r = self._one("SELECT lang FROM guild_prefs WHERE guild_id = ?", (guild_id,))
        return r["lang"] if r else None

    def set_guild_lang(self, guild_id: int, lang: str) -> None:
        self._exec("INSERT INTO guild_prefs (guild_id, lang) VALUES (?, ?)"
                   " ON CONFLICT(guild_id) DO UPDATE SET lang = excluded.lang", (guild_id, lang))

    # ── ตัวช่วย ──
    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def _one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def _all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    @staticmethod
    def _type_clause(match_filter: str, alias: str = "m") -> tuple[str, tuple]:
        types = MATCH_TYPE_FILTERS.get(match_filter)
        if not types:
            return "", ()
        marks = ",".join("?" * len(types))
        return f" AND {alias}.match_type IN ({marks})", tuple(types)

    # ═════════════════════ LINEUP ═════════════════════
    def create_lineup(self, guild_id, channel_id, formation, title, creator_id, start_ts, slots, lang="th") -> int:
        cur = self._exec(
            "INSERT INTO lineups (guild_id, channel_id, formation, title, creator_id, start_ts, created_at, lang)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, formation, title, creator_id, start_ts, _now(), lang),
        )
        lid = cur.lastrowid
        self.conn.executemany(
            "INSERT INTO lineup_slots (lineup_id, idx, position, line) VALUES (?, ?, ?, ?)",
            [(lid, s.idx, s.position, s.line) for s in slots],
        )
        self.conn.commit()
        return lid

    def set_lineup_message(self, lid: int, message_id: int) -> None:
        self._exec("UPDATE lineups SET message_id = ? WHERE id = ?", (message_id, lid))

    def get_lineup(self, lid: int):
        return self._one("SELECT * FROM lineups WHERE id = ?", (lid,))

    def get_slots(self, lid: int):
        return self._all("SELECT * FROM lineup_slots WHERE lineup_id = ? ORDER BY idx", (lid,))

    def get_bench(self, lid: int):
        return self._all("SELECT * FROM lineup_bench WHERE lineup_id = ? ORDER BY joined_at", (lid,))

    def lineup_remove_user(self, lid: int, user_id: int) -> bool:
        a = self.conn.execute(
            "UPDATE lineup_slots SET user_id = NULL, user_name = NULL WHERE lineup_id = ? AND user_id = ?",
            (lid, user_id),
        ).rowcount
        b = self.conn.execute(
            "DELETE FROM lineup_bench WHERE lineup_id = ? AND user_id = ?", (lid, user_id)
        ).rowcount
        self.conn.commit()
        return bool(a or b)

    def lineup_set_slot(self, lid: int, idx: int, user_id: int, name: str) -> None:
        self.lineup_remove_user(lid, user_id)
        self._exec(
            "UPDATE lineup_slots SET user_id = ?, user_name = ? WHERE lineup_id = ? AND idx = ?",
            (user_id, name, lid, idx),
        )

    def lineup_add_bench(self, lid: int, user_id: int, name: str) -> None:
        self.lineup_remove_user(lid, user_id)
        self._exec(
            "INSERT INTO lineup_bench (lineup_id, user_id, user_name, joined_at) VALUES (?, ?, ?, ?)",
            (lid, user_id, name, _now()),
        )

    def set_lineup_flag(self, lid: int, column: str, value: int) -> None:
        if column not in ("locked", "full_notified"):
            raise ValueError(column)
        self._exec(f"UPDATE lineups SET {column} = ? WHERE id = ?", (value, lid))

    # ═════════════════════ MATCHES ═════════════════════
    def add_match(self, guild_id, opponent, our, their, match_type, motm_id, note, created_by,
                  goals: dict[int, int], assists: dict[int, int]) -> int:
        cur = self._exec(
            "INSERT INTO matches (guild_id, opponent, our_score, their_score, match_type, motm_id, note,"
            " created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, opponent, our, their, match_type, motm_id, note, created_by, _now()),
        )
        mid = cur.lastrowid
        rows = [(mid, uid, "goal", n) for uid, n in goals.items()]
        rows += [(mid, uid, "assist", n) for uid, n in assists.items()]
        self.conn.executemany(
            "INSERT INTO match_events (match_id, user_id, kind, count) VALUES (?, ?, ?, ?)", rows
        )
        self.conn.commit()
        return mid

    def set_match_message(self, mid: int, channel_id: int, message_id: int) -> None:
        self._exec("UPDATE matches SET channel_id = ?, message_id = ? WHERE id = ?", (channel_id, message_id, mid))

    def get_match(self, guild_id: int, mid: int):
        return self._one("SELECT * FROM matches WHERE id = ? AND guild_id = ?", (mid, guild_id))

    def delete_match(self, mid: int) -> None:
        self._exec("DELETE FROM match_events WHERE match_id = ?", (mid,))
        self._exec("DELETE FROM matches WHERE id = ?", (mid,))

    def matches(self, guild_id: int, match_filter: str = "all", limit: int | None = None):
        clause, params = self._type_clause(match_filter)
        sql = f"SELECT * FROM matches m WHERE m.guild_id = ?{clause} ORDER BY m.created_at DESC, m.id DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self._all(sql, (guild_id, *params))

    def leaderboard(self, guild_id: int, category: str, match_filter: str = "all", limit: int = 10):
        """category: goals / assists / ga / motm → [(user_id, goals, assists, motm)]"""
        clause, params = self._type_clause(match_filter)
        rows = self._all(
            f"""
            SELECT e.user_id,
                   SUM(CASE WHEN e.kind = 'goal' THEN e.count ELSE 0 END) AS goals,
                   SUM(CASE WHEN e.kind = 'assist' THEN e.count ELSE 0 END) AS assists
            FROM match_events e JOIN matches m ON m.id = e.match_id
            WHERE m.guild_id = ?{clause}
            GROUP BY e.user_id
            """,
            (guild_id, *params),
        )
        motm_rows = self._all(
            f"SELECT motm_id, COUNT(*) AS n FROM matches m WHERE m.guild_id = ? AND motm_id IS NOT NULL{clause}"
            " GROUP BY motm_id",
            (guild_id, *params),
        )
        stats: dict[int, list[int]] = {}
        for r in rows:
            stats[r["user_id"]] = [r["goals"], r["assists"], 0]
        for r in motm_rows:
            stats.setdefault(r["motm_id"], [0, 0, 0])[2] = r["n"]

        key = {
            "goals":   lambda v: (v[0], v[1]),
            "assists": lambda v: (v[1], v[0]),
            "ga":      lambda v: (v[0] + v[1], v[0]),
            "motm":    lambda v: (v[2], v[0] + v[1]),
        }[category]
        ranked = sorted(stats.items(), key=lambda kv: key(kv[1]), reverse=True)
        ranked = [(uid, *v) for uid, v in ranked if key(v)[0] > 0]
        return ranked[:limit] if limit else ranked

    def player_stats(self, guild_id: int, user_id: int) -> dict:
        r = self._one(
            """
            SELECT COALESCE(SUM(CASE WHEN e.kind = 'goal' THEN e.count END), 0) AS goals,
                   COALESCE(SUM(CASE WHEN e.kind = 'assist' THEN e.count END), 0) AS assists,
                   COUNT(DISTINCT e.match_id) AS involved
            FROM match_events e JOIN matches m ON m.id = e.match_id
            WHERE m.guild_id = ? AND e.user_id = ?
            """,
            (guild_id, user_id),
        )
        motm = self._one(
            "SELECT COUNT(*) AS n FROM matches WHERE guild_id = ? AND motm_id = ?", (guild_id, user_id)
        )["n"]
        board = self.leaderboard(guild_id, "goals", limit=0)
        rank = next((i + 1 for i, row in enumerate(board) if row[0] == user_id), None)
        return {"goals": r["goals"], "assists": r["assists"], "involved": r["involved"],
                "motm": motm, "goal_rank": rank}

    # ═════════════════════ ROSTER ═════════════════════
    def upsert_roster(self, guild_id, user_id, number=None, position=None, ign=None) -> None:
        existing = self.get_roster_member(guild_id, user_id)
        if existing:
            self._exec(
                "UPDATE roster SET number = COALESCE(?, number), position = COALESCE(?, position),"
                " ign = COALESCE(?, ign) WHERE guild_id = ? AND user_id = ?",
                (number, position, ign, guild_id, user_id),
            )
        else:
            self._exec(
                "INSERT INTO roster (guild_id, user_id, number, position, ign, joined_at) VALUES (?, ?, ?, ?, ?, ?)",
                (guild_id, user_id, number, position, ign, _now()),
            )

    def get_roster(self, guild_id: int):
        return self._all("SELECT * FROM roster WHERE guild_id = ? ORDER BY number IS NULL, number, joined_at", (guild_id,))

    def get_roster_member(self, guild_id: int, user_id: int):
        return self._one("SELECT * FROM roster WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    def remove_roster(self, guild_id: int, user_id: int) -> bool:
        return self._exec("DELETE FROM roster WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)).rowcount > 0

    def number_owner(self, guild_id: int, number: int):
        return self._one("SELECT user_id FROM roster WHERE guild_id = ? AND number = ?", (guild_id, number))

    def roster_count(self, guild_id: int) -> int:
        return self._one("SELECT COUNT(*) AS n FROM roster WHERE guild_id = ?", (guild_id,))["n"]

    # ═════════════════════ APPLICATIONS ═════════════════════
    def add_application(self, guild_id, user_id, ign, position, experience, availability, about, lang="th") -> int:
        return self._exec(
            "INSERT INTO applications (guild_id, user_id, ign, position, experience, availability, about, created_at, lang)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, user_id, ign, position, experience, availability, about, _now(), lang),
        ).lastrowid

    def set_application_message(self, app_id: int, channel_id: int, message_id: int) -> None:
        self._exec("UPDATE applications SET channel_id = ?, message_id = ? WHERE id = ?", (channel_id, message_id, app_id))

    def get_application(self, app_id: int):
        return self._one("SELECT * FROM applications WHERE id = ?", (app_id,))

    def latest_application(self, guild_id: int, user_id: int, status: str | None = None):
        sql = "SELECT * FROM applications WHERE guild_id = ? AND user_id = ?"
        params: tuple = (guild_id, user_id)
        if status:
            sql += " AND status = ?"
            params += (status,)
        return self._one(sql + " ORDER BY id DESC LIMIT 1", params)

    def set_application_status(self, app_id: int, status: str, reviewer_id: int, note: str | None) -> None:
        self._exec("UPDATE applications SET status = ?, reviewed_by = ?, note = ? WHERE id = ?",
                   (status, reviewer_id, note, app_id))

    # ═════════════════════ SCRIMS ═════════════════════
    def add_scrim(self, guild_id, channel_id, host_id, start_ts, mode, note, lang="th") -> int:
        return self._exec(
            "INSERT INTO scrims (guild_id, channel_id, host_id, start_ts, mode, note, created_at, lang)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, host_id, start_ts, mode, note, _now(), lang),
        ).lastrowid

    def set_scrim_message(self, sid: int, message_id: int) -> None:
        self._exec("UPDATE scrims SET message_id = ? WHERE id = ?", (message_id, sid))

    def get_scrim(self, sid: int):
        return self._one("SELECT * FROM scrims WHERE id = ?", (sid,))

    def set_scrim_status(self, sid: int, status: str, opponent: str | None = None) -> None:
        self._exec("UPDATE scrims SET status = ?, opponent = COALESCE(?, opponent) WHERE id = ?", (status, opponent, sid))

    def reopen_scrim(self, sid: int) -> None:
        self._exec("UPDATE scrims SET status = 'open', opponent = NULL, reminder_sent = 0 WHERE id = ?", (sid,))

    def scrim_players(self, sid: int):
        return self._all("SELECT * FROM scrim_players WHERE scrim_id = ? ORDER BY joined_at", (sid,))

    def toggle_scrim_player(self, sid: int, user_id: int, name: str) -> bool:
        """คืน True ถ้าเข้าร่วม, False ถ้าถอนตัว"""
        if self._exec("DELETE FROM scrim_players WHERE scrim_id = ? AND user_id = ?", (sid, user_id)).rowcount:
            return False
        self._exec("INSERT INTO scrim_players (scrim_id, user_id, user_name, joined_at) VALUES (?, ?, ?, ?)",
                   (sid, user_id, name, _now()))
        return True

    def scrims_needing_reminder(self, now: int, lead_seconds: int):
        return self._all(
            "SELECT * FROM scrims WHERE status = 'closed' AND reminder_sent = 0 AND start_ts - ? <= ? AND start_ts > ?",
            (now, lead_seconds, now - 600),
        )

    def scrims_to_expire(self, now: int):
        return self._all("SELECT * FROM scrims WHERE status = 'open' AND start_ts < ?", (now,))

    def mark_scrim_reminded(self, sid: int) -> None:
        self._exec("UPDATE scrims SET reminder_sent = 1 WHERE id = ?", (sid,))

    # ═════════════════════ TRAINING ═════════════════════
    def add_training(self, guild_id, channel_id, title, start_ts, created_by, lang="th") -> int:
        return self._exec(
            "INSERT INTO trainings (guild_id, channel_id, title, start_ts, created_by, created_at, lang)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, title, start_ts, created_by, _now(), lang),
        ).lastrowid

    def set_training_message(self, tid: int, message_id: int) -> None:
        self._exec("UPDATE trainings SET message_id = ? WHERE id = ?", (message_id, tid))

    def get_training(self, tid: int):
        return self._one("SELECT * FROM trainings WHERE id = ?", (tid,))

    def close_training(self, tid: int) -> None:
        self._exec("UPDATE trainings SET closed = 1 WHERE id = ?", (tid,))

    def set_rsvp(self, tid: int, user_id: int, status: str) -> str | None:
        """กดซ้ำสถานะเดิม = ยกเลิก → คืนสถานะใหม่ (หรือ None)"""
        cur = self._one("SELECT status FROM training_rsvp WHERE training_id = ? AND user_id = ?", (tid, user_id))
        if cur and cur["status"] == status:
            self._exec("DELETE FROM training_rsvp WHERE training_id = ? AND user_id = ?", (tid, user_id))
            return None
        self._exec(
            "INSERT INTO training_rsvp (training_id, user_id, status, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(training_id, user_id) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at",
            (tid, user_id, status, _now()),
        )
        return status

    def get_rsvps(self, tid: int):
        return self._all("SELECT * FROM training_rsvp WHERE training_id = ? ORDER BY updated_at", (tid,))
