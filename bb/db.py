from __future__ import annotations

import html
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bb.adapters.base import Announcement, Deadline, GradeItem
from bb.changes import Change, diff_deadline, diff_grade

BB_DIR = Path.home() / ".bb"


def search_tokens(query: str | None) -> list[str]:
    """Split a search into lowercase letter runs and digit runs: 'Quiz#5' → ['quiz', '5']."""
    return re.findall(r"[^\W\d_]+|\d+", (query or "").lower())


MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS deadlines (
    id TEXT PRIMARY KEY,
    course TEXT NOT NULL,
    title TEXT NOT NULL,
    due_at TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    notified_at TEXT
);
CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    synced_at TEXT NOT NULL,
    source TEXT NOT NULL,
    items_new INTEGER DEFAULT 0,
    items_updated INTEGER DEFAULT 0,
    error TEXT
);
INSERT OR IGNORE INTO schema_version VALUES (1);
"""

MIGRATION_2 = """
CREATE TABLE IF NOT EXISTS announcements (
    id TEXT PRIMARY KEY,
    course TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    posted_at TEXT NOT NULL,
    read_at TEXT
);
CREATE TABLE IF NOT EXISTS grades (
    id TEXT PRIMARY KEY,
    course TEXT NOT NULL,
    item TEXT NOT NULL,
    score REAL,
    out_of REAL,
    status TEXT NOT NULL,
    notified_at TEXT
);
INSERT OR IGNORE INTO schema_version VALUES (2);
"""

MIGRATION_3 = """
CREATE TABLE IF NOT EXISTS notification_log (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    type     TEXT NOT NULL,
    sent_at  TEXT NOT NULL
);
INSERT OR IGNORE INTO schema_version VALUES (3);
"""

MIGRATION_4 = """
CREATE TABLE IF NOT EXISTS course_map (
    course_code  TEXT PRIMARY KEY,
    bb_id        TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
INSERT OR IGNORE INTO schema_version VALUES (4);
"""

MIGRATION_5 = """
CREATE TABLE IF NOT EXISTS downloads (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    course       TEXT NOT NULL,
    filename     TEXT NOT NULL,
    path         TEXT NOT NULL,
    size_bytes   INTEGER,
    downloaded_at TEXT NOT NULL,
    UNIQUE(course, filename)
);
INSERT OR IGNORE INTO schema_version VALUES (5);
"""

MIGRATION_6 = """
CREATE TABLE IF NOT EXISTS change_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    detected_at     TEXT NOT NULL,
    course          TEXT NOT NULL,
    item_type       TEXT NOT NULL,
    item_id         TEXT NOT NULL,
    title           TEXT NOT NULL,
    change_type     TEXT NOT NULL,
    field           TEXT NOT NULL,
    old_value       TEXT,
    new_value       TEXT,
    acknowledged_at TEXT
);
INSERT OR IGNORE INTO schema_version VALUES (6);
"""

MIGRATION_7 = """
ALTER TABLE downloads ADD COLUMN url TEXT;
INSERT OR IGNORE INTO schema_version VALUES (7);
"""

MIGRATIONS: dict[int, str] = {
    1: MIGRATION_1,
    2: MIGRATION_2,
    3: MIGRATION_3,
    4: MIGRATION_4,
    5: MIGRATION_5,
    6: MIGRATION_6,
    7: MIGRATION_7,
}


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        # Resolve BB_DIR at call time (not import time) so tests can patch bb.db.BB_DIR
        resolved = Path(path).expanduser() if path else BB_DIR / "bb.db"
        self._path = resolved
        self._conn = sqlite3.connect(str(self._path))
        self._conn.execute("PRAGMA journal_mode=WAL")

    def setup(self) -> None:
        """Run all pending migrations using executescript() for multi-statement SQL."""
        try:
            row = self._conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            current = row[0] if row[0] is not None else 0
        except sqlite3.OperationalError:
            current = 0

        for version in sorted(MIGRATIONS):
            if version <= current:
                continue
            try:
                self._conn.executescript(MIGRATIONS[version])
            except sqlite3.OperationalError as exc:
                # ALTER ... ADD COLUMN isn't idempotent. Another process may have added the
                # column between our version read and now, or an earlier run crashed after
                # the ALTER but before recording the version: either way it's applied.
                if version == 7 and "duplicate column name" in str(exc):
                    self._conn.execute("INSERT OR IGNORE INTO schema_version VALUES (7)")
                    self._conn.commit()
                    continue
                raise

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Deadline CRUD
    # ------------------------------------------------------------------

    def upsert_deadline(self, d: Deadline) -> bool:
        """Insert or update a deadline. Returns True if the record is new."""
        due_str = d.due_at.isoformat()
        created_str = datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO deadlines (id, course, title, due_at, source, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (d.id, d.course, d.title, due_str, d.source, created_str),
        )
        is_new = cur.rowcount > 0
        if not is_new:
            old = self._conn.execute(
                "SELECT due_at FROM deadlines WHERE id=?", (d.id,)
            ).fetchone()
            if old is not None:
                for ch in diff_deadline(old[0], d):
                    self._record_change(ch)
            self._conn.execute(
                "UPDATE deadlines SET title=?, due_at=?, source=? WHERE id=?",
                (d.title, due_str, d.source, d.id),
            )
        self._conn.commit()
        return is_new

    # ------------------------------------------------------------------
    # Announcement CRUD
    # ------------------------------------------------------------------

    def upsert_announcement(self, a: Announcement) -> bool:
        """Insert or update an announcement. Returns True if the record is new."""
        posted_str = a.posted_at.isoformat()
        read_str = a.read_at.isoformat() if a.read_at else None
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO announcements (id, course, title, body, posted_at, read_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (a.id, a.course, a.title, a.body, posted_str, read_str),
        )
        is_new = cur.rowcount > 0
        if not is_new:
            self._conn.execute(
                "UPDATE announcements SET title=?, body=?, posted_at=? WHERE id=?",
                (a.title, a.body, posted_str, a.id),
            )
        self._conn.commit()
        return is_new

    # ------------------------------------------------------------------
    # Grade CRUD
    # ------------------------------------------------------------------

    def upsert_grade(self, g: GradeItem) -> bool:
        """Insert or update a grade item. Returns True if the record is new."""
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO grades (id, course, item, score, out_of, status)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (g.id, g.course, g.item, g.score, g.out_of, g.status),
        )
        is_new = cur.rowcount > 0
        if not is_new:
            old = self._conn.execute(
                "SELECT score, status FROM grades WHERE id=?", (g.id,)
            ).fetchone()
            if old is not None:
                for ch in diff_grade(old[0], old[1], g):
                    self._record_change(ch)
            self._conn.execute(
                "UPDATE grades SET item=?, score=?, out_of=?, status=? WHERE id=?",
                (g.item, g.score, g.out_of, g.status, g.id),
            )
        self._conn.commit()
        return is_new

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def get_upcoming_deadlines(
        self, days: int = 7, include_overdue: bool = False
    ) -> list[Deadline]:
        """Return deadlines within the next `days` days, sorted by due_at ascending."""
        now = datetime.now(timezone.utc)
        # Look back 8 hours so deadlines that passed earlier today remain
        # visible (handles UTC/local timezone offset for North American users).
        lower = (now - timedelta(days=1)) if include_overdue else (now - timedelta(hours=8))
        upper = now + timedelta(days=days)
        rows = self._conn.execute(
            "SELECT id, course, title, due_at, source FROM deadlines"
            " WHERE due_at >= ? AND due_at <= ? ORDER BY due_at ASC",
            (lower.isoformat(), upper.isoformat()),
        ).fetchall()
        return [
            Deadline(
                id=r[0],
                course=r[1],
                title=r[2],
                due_at=datetime.fromisoformat(r[3]),
                source=r[4],
            )
            for r in rows
        ]

    def count_unread_announcements(self) -> int:
        return self._conn.execute(
            "SELECT COUNT(*) FROM announcements WHERE read_at IS NULL"
        ).fetchone()[0]

    def get_recent_announcements(
        self,
        limit: int = 20,
        unread_only: bool = False,
        course: str | None = None,
        query: str | None = None,
    ) -> list[Announcement]:
        """Return the most recent announcements, newest first. Filters run before LIMIT.

        query keeps only announcements whose title or body holds every keyword
        ('quiz5' and 'Quiz #5' both become quiz + 5); title matches sort first.
        """
        clauses: list[str] = []
        params: list[object] = []
        if unread_only:
            clauses.append("read_at IS NULL")
        if course:
            clauses.append("UPPER(course) = UPPER(?)")
            params.append(course)
        patterns = [f"%{t}%" for t in search_tokens(query)]
        for p in patterns:
            clauses.append("(title LIKE ? OR body LIKE ?)")
            params += [p, p]
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        order = "posted_at DESC"
        if patterns:  # a bare "0 DESC" would be read as a column number, so only when needed
            order = " + ".join(["(title LIKE ?)"] * len(patterns)) + " DESC, " + order
        rows = self._conn.execute(
            "SELECT id, course, title, body, posted_at, read_at FROM announcements"
            f"{where} ORDER BY {order} LIMIT ?",
            (*params, *patterns, limit),
        ).fetchall()
        return [
            Announcement(
                id=r[0],
                course=r[1],
                title=r[2],
                # Rows synced before entity decoding read back clean (no tag strip:
                # a decoded '&lt;T&gt;' is real text like List<T>).
                body=" ".join(html.unescape(r[3] or "").split()),
                posted_at=datetime.fromisoformat(r[4]),
                read_at=datetime.fromisoformat(r[5]) if r[5] else None,
            )
            for r in rows
        ]

    def mark_announcements_read(self, ids: list[str]) -> None:
        """Set read_at=now on the given announcements (already-read rows keep their time)."""
        if not ids:
            return
        now = datetime.now(timezone.utc).isoformat()
        self._conn.executemany(
            "UPDATE announcements SET read_at=? WHERE id=? AND read_at IS NULL",
            [(now, i) for i in ids],
        )
        self._conn.commit()

    # ------------------------------------------------------------------
    # Sync log
    # ------------------------------------------------------------------

    def log_sync(
        self,
        source: str,
        items_new: int,
        items_updated: int,
        error: str | None = None,
    ) -> None:
        """Record a sync event in sync_log."""
        self._conn.execute(
            "INSERT INTO sync_log (synced_at, source, items_new, items_updated, error)"
            " VALUES (?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), source, items_new, items_updated, error),
        )
        self._conn.commit()

    # ------------------------------------------------------------------
    # Notification cooldown
    # ------------------------------------------------------------------

    def was_notified_recently(self, ntype: str, within_hours: int = 24) -> bool:
        """Return True if a notification of this type was sent within N hours."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=within_hours)).isoformat()
        try:
            row = self._conn.execute(
                "SELECT 1 FROM notification_log WHERE type=? AND sent_at >= ? LIMIT 1",
                (ntype, cutoff),
            ).fetchone()
        except sqlite3.OperationalError:
            return False
        return row is not None

    def log_notification(self, ntype: str) -> None:
        """Record that a notification of this type was sent now."""
        self._conn.execute(
            "INSERT INTO notification_log (type, sent_at) VALUES (?, ?)",
            (ntype, datetime.now(timezone.utc).isoformat()),
        )
        self._conn.commit()

    # ------------------------------------------------------------------
    # Course map
    # ------------------------------------------------------------------

    def upsert_course_map(
        self,
        course_code: str,
        bb_id: str,
        display_name: str = "",
    ) -> None:
        """Save or update course_code → bb_id mapping."""
        self._conn.execute(
            """INSERT INTO course_map (course_code, bb_id, display_name, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(course_code) DO UPDATE SET
                   bb_id=excluded.bb_id,
                   display_name=excluded.display_name,
                   updated_at=excluded.updated_at""",
            (course_code.upper(), bb_id, display_name, datetime.now(timezone.utc).isoformat()),
        )
        self._conn.commit()

    def get_course_bb_id(self, course_code: str) -> str | None:
        """Return Blackboard internal ID for a course code, or None if not found."""
        row = self._conn.execute(
            "SELECT bb_id FROM course_map WHERE course_code = ?",
            (course_code.upper(),),
        ).fetchone()
        return row[0] if row else None

    # ------------------------------------------------------------------
    # Downloads
    # ------------------------------------------------------------------

    def record_download(
        self,
        course: str,
        filename: str,
        path: str,
        size_bytes: int | None,
        url: str | None = None,
    ) -> None:
        """Upsert download record. course stored as UPPER(course).

        Preserves row id on re-download. url is the source download_url (dedup key).
        """
        self._conn.execute(
            "INSERT INTO downloads (course, filename, path, size_bytes, downloaded_at, url)"
            " VALUES (UPPER(?), ?, ?, ?, ?, ?)"
            " ON CONFLICT(course, filename) DO UPDATE SET"
            "   path=excluded.path,"
            "   size_bytes=excluded.size_bytes,"
            "   downloaded_at=excluded.downloaded_at,"
            "   url=excluded.url",
            (course, filename, path, size_bytes, datetime.now(timezone.utc).isoformat(), url),
        )
        self._conn.commit()

    def download_by_url(self, course: str, url: str) -> tuple[str, str] | None:
        """(filename, path) of the newest download of `url` for course, or None."""
        return self._conn.execute(
            "SELECT filename, path FROM downloads WHERE course = UPPER(?) AND url = ?"
            " ORDER BY id DESC LIMIT 1",
            (course, url),
        ).fetchone()

    def download_url_for_file(self, course: str, filename: str) -> str | None:
        """The url a stored filename was downloaded from (None if unknown)."""
        row = self._conn.execute(
            "SELECT url FROM downloads WHERE course = UPPER(?) AND filename = ?",
            (course, filename),
        ).fetchone()
        return row[0] if row else None

    def set_download_url(self, course: str, filename: str, url: str) -> bool:
        """Backfill the url of a legacy (pre-migration-7) row; True if such a row was updated."""
        cur = self._conn.execute(
            "UPDATE downloads SET url = ? WHERE course = UPPER(?) AND filename = ? AND url IS NULL",
            (url, course, filename),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def get_downloads(self, course: str | None = None) -> list[dict]:
        """Return downloads, optionally filtered by course (case-insensitive)."""
        if course:
            rows = self._conn.execute(
                "SELECT course, filename, path, size_bytes, downloaded_at"
                " FROM downloads WHERE UPPER(course) = UPPER(?)"
                " ORDER BY downloaded_at DESC",
                (course,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT course, filename, path, size_bytes, downloaded_at"
                " FROM downloads ORDER BY downloaded_at DESC"
            ).fetchall()
        return [
            {
                "course": r[0],
                "filename": r[1],
                "path": r[2],
                "size_bytes": r[3],
                "downloaded_at": r[4],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Change log
    # ------------------------------------------------------------------

    def _record_change(self, ch: Change) -> None:
        """Insert a change_log row. Does NOT commit — caller's txn commits."""
        self._conn.execute(
            "INSERT INTO change_log (detected_at, course, item_type, item_id,"
            " title, change_type, field, old_value, new_value)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ch.detected_at, ch.course, ch.item_type, ch.item_id, ch.title,
             ch.change_type, ch.field, ch.old_value, ch.new_value),
        )

    def get_changes(
        self,
        days: int | None = None,
        course: str | None = None,
        unacknowledged_only: bool = False,
        since: str | None = None,
    ) -> list[Change]:
        """Return change_log rows as Change objects, newest first."""
        clauses: list[str] = []
        params: list[object] = []
        if since is not None:
            clauses.append("detected_at >= ?")
            params.append(since)
        if days is not None:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            clauses.append("detected_at >= ?")
            params.append(cutoff)
        if course is not None:
            clauses.append("UPPER(course) = ?")
            params.append(course.upper())
        if unacknowledged_only:
            clauses.append("acknowledged_at IS NULL")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._conn.execute(
            "SELECT id, detected_at, course, item_type, item_id, title,"
            " change_type, field, old_value, new_value FROM change_log"
            f"{where} ORDER BY detected_at DESC, id DESC",
            params,
        ).fetchall()
        return [
            Change(
                id=r[0], detected_at=r[1], course=r[2], item_type=r[3],
                item_id=r[4], title=r[5], change_type=r[6], field=r[7],
                old_value=r[8], new_value=r[9],
            )
            for r in rows
        ]

    def acknowledge_changes(self, ids: list[int]) -> None:
        """Mark the given change_log rows as seen (acknowledged_at = now)."""
        if not ids:
            return
        now = datetime.now(timezone.utc).isoformat()
        self._conn.executemany(
            "UPDATE change_log SET acknowledged_at=? WHERE id=?",
            [(now, i) for i in ids],
        )
        self._conn.commit()
