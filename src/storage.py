"""Persistence layer for StudyFlow AI (single-user, local SQLite prototype).

* Every SQL statement uses parameter placeholders; SQL text is never built from user input.
* Deadlines, fixed events and planned study blocks are stored as timezone-naive ISO
  timestamps in the student's local time (Asia/Kuala_Lumpur, MYT).
* Audit stamps (created_at / updated_at / completed_at) are UTC ISO-8601 strings.
* The activity log stores non-sensitive interaction events (CP1 section 3.5.4) that are
  used for productivity-effectiveness indicators. It never stores chat text.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TIME_ZONE = 'Asia/Kuala_Lumpur'
DATA_DIR = Path(__file__).resolve().parents[1] / 'data'
DEFAULT_DB = DATA_DIR / 'studyflow.sqlite3'

ACTIVITY_TYPES = (
    'task_created', 'task_updated', 'task_completed', 'task_reopened', 'task_deleted',
    'schedule_generated', 'schedule_saved', 'block_rescheduled', 'block_deleted', 'block_completed',
    'chat_answered', 'data_exported',
)


def local_now() -> datetime:
    """Current wall-clock time in MYT as a timezone-naive datetime."""
    return datetime.now(ZoneInfo(TIME_ZONE)).replace(tzinfo=None)


def checked_local(value: datetime | None) -> datetime:
    """Return ``value`` (or the current MYT time) after validating it is naive."""
    if value is None:
        return local_now()
    if not isinstance(value, datetime) or value.tzinfo is not None:
        raise ValueError('Use a timezone-naive local datetime (Asia/Kuala_Lumpur).')
    return value


_path_resolver = None  # optional callable returning the database path (public test deployment)


def set_database_resolver(resolver) -> None:
    """Route every default connection through ``resolver()`` (``None`` restores the normal path).

    The public test deployment uses this to give each visitor a private, temporary database
    (see ``src/public_mode.py``). Calls that pass an explicit ``path`` are not affected.
    """
    global _path_resolver
    _path_resolver = resolver


def database_path() -> Path:
    if _path_resolver is not None:
        return Path(_path_resolver())
    raw = os.environ.get('STUDYFLOW_DB') or os.environ.get('STUDENT_APP_DB') or str(DEFAULT_DB)
    return Path(raw).expanduser()


@contextmanager
def db_connection(path: str | Path | None = None):
    db = Path(path) if path is not None else database_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(path: str | Path | None = None) -> None:
    with db_connection(path) as conn:
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 150),
            description TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL,
            deadline TEXT NOT NULL,
            estimated_minutes INTEGER NOT NULL CHECK(estimated_minutes BETWEEN 15 AND 1440),
            importance INTEGER NOT NULL CHECK(importance BETWEEN 1 AND 5),
            difficulty INTEGER NOT NULL CHECK(difficulty BETWEEN 1 AND 5),
            status TEXT NOT NULL DEFAULT 'Not started'
                CHECK(status IN ('Not started','In progress','Completed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_tasks_deadline ON tasks(deadline);
        CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
        CREATE TABLE IF NOT EXISTS fixed_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 150),
            event_type TEXT NOT NULL,
            start_at TEXT NOT NULL,
            end_at TEXT NOT NULL,
            CHECK(end_at > start_at)
        );
        CREATE INDEX IF NOT EXISTS idx_events_start ON fixed_events(start_at);
        CREATE TABLE IF NOT EXISTS preferences (
            id INTEGER PRIMARY KEY CHECK(id=1),
            study_start TEXT NOT NULL DEFAULT '08:00',
            study_end TEXT NOT NULL DEFAULT '22:00',
            break_minutes INTEGER NOT NULL DEFAULT 15
                CHECK(break_minutes BETWEEN 0 AND 120)
        );
        INSERT OR IGNORE INTO preferences(id,study_start,study_end,break_minutes)
        VALUES (1,'08:00','22:00',15);
        CREATE TABLE IF NOT EXISTS study_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            start_at TEXT NOT NULL,
            end_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK(end_at > start_at)
        );
        CREATE INDEX IF NOT EXISTS idx_study_blocks_start ON study_blocks(start_at);
        CREATE INDEX IF NOT EXISTS idx_study_blocks_task ON study_blocks(task_id);
        CREATE TABLE IF NOT EXISTS reminder_settings (
            id INTEGER PRIMARY KEY CHECK(id=1),
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            quiet_start TEXT NOT NULL DEFAULT '22:00',
            quiet_end TEXT NOT NULL DEFAULT '08:00',
            study_lead_minutes INTEGER NOT NULL DEFAULT 15
                CHECK(study_lead_minutes IN (5,15,30,60))
        );
        INSERT OR IGNORE INTO reminder_settings
            (id,enabled,quiet_start,quiet_end,study_lead_minutes)
        VALUES (1,1,'22:00','08:00',15);
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_key TEXT NOT NULL UNIQUE,
            task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
            study_block_id INTEGER REFERENCES study_blocks(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK(kind IN ('Deadline','Study session')),
            task_title TEXT NOT NULL,
            target_at TEXT NOT NULL,
            scheduled_at TEXT NOT NULL,
            lead_minutes INTEGER NOT NULL,
            priority_level TEXT NOT NULL,
            explanation TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending'
                CHECK(status IN ('Pending','Snoozed','Acknowledged','Dismissed','Cancelled')),
            snooze_count INTEGER NOT NULL DEFAULT 0,
            responded_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status,scheduled_at);
        CREATE INDEX IF NOT EXISTS idx_reminders_task ON reminders(task_id,target_at);
        CREATE INDEX IF NOT EXISTS idx_reminders_block ON reminders(study_block_id,target_at);
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            task_id INTEGER,
            detail TEXT NOT NULL DEFAULT '{}',
            occurred_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_activity_type ON activity_log(event_type,occurred_at);
        ''')
        # Added after the requirement survey (December 2026): optional reminders one week and three days
        # before every deadline. Older databases gain the column with the feature switched off.
        columns = {row[1] for row in conn.execute('PRAGMA table_info(reminder_settings)')}
        if 'early_deadline_reminders' not in columns:
            conn.execute('ALTER TABLE reminder_settings ADD COLUMN early_deadline_reminders INTEGER NOT NULL '
                         'DEFAULT 0 CHECK(early_deadline_reminders IN (0,1))')
        # Version 1.3: the days of the week the student wants to study (0 = Monday ... 6 = Sunday).
        columns = {row[1] for row in conn.execute('PRAGMA table_info(preferences)')}
        if 'study_days' not in columns:
            conn.execute("ALTER TABLE preferences ADD COLUMN study_days TEXT NOT NULL DEFAULT '0123456'")
        # Version 1.4: the most study time the planner may place on one day (0 = no limit), so a plan does not
        # pack five or more hours into one evening.
        if 'max_daily_minutes' not in columns:
            conn.execute('ALTER TABLE preferences ADD COLUMN max_daily_minutes INTEGER NOT NULL DEFAULT 240 '
                         'CHECK(max_daily_minutes BETWEEN 0 AND 1440)')
        # Version 1.9: minutes kept free before and after each fixed event (time to get to and from a class).
        if 'event_gap_minutes' not in columns:
            conn.execute('ALTER TABLE preferences ADD COLUMN event_gap_minutes INTEGER NOT NULL DEFAULT 15 '
                         'CHECK(event_gap_minutes BETWEEN 0 AND 120)')
        # Version 1.4: a saved study session can be marked as done; its minutes then count as completed work.
        columns = {row[1] for row in conn.execute('PRAGMA table_info(study_blocks)')}
        if 'completed_at' not in columns:
            conn.execute('ALTER TABLE study_blocks ADD COLUMN completed_at TEXT')


def utc_stamp(at: datetime | None = None) -> str:
    """UTC audit stamp. ``at`` (optional) is a naive MYT time, e.g. an injected clock."""
    if at is None:
        moment = datetime.now(timezone.utc)
    else:
        moment = checked_local(at).replace(tzinfo=ZoneInfo(TIME_ZONE)).astimezone(timezone.utc)
    return moment.isoformat(timespec='seconds')


def stamp_to_local(stamp: str | None) -> datetime | None:
    """Convert a stored UTC audit stamp back to naive MYT (None stays None)."""
    if not stamp:
        return None
    value = datetime.fromisoformat(stamp)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo(TIME_ZONE)).replace(tzinfo=None)


def rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def log_activity(conn: sqlite3.Connection, event_type: str, *, task_id: int | None = None,
                 detail: dict | None = None, occurred_at: datetime | None = None) -> None:
    """Append one interaction event inside the caller's transaction."""
    if event_type not in ACTIVITY_TYPES:
        raise ValueError(f'Unknown activity type: {event_type}')
    payload = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
    when = checked_local(occurred_at).isoformat(timespec='minutes')
    conn.execute('INSERT INTO activity_log(event_type,task_id,detail,occurred_at) VALUES (?,?,?,?)',
                 (event_type, task_id, payload, when))


def record_activity(event_type: str, *, task_id: int | None = None, detail: dict | None = None,
                    occurred_at: datetime | None = None, path: str | Path | None = None) -> None:
    with db_connection(path) as conn:
        log_activity(conn, event_type, task_id=task_id, detail=detail, occurred_at=occurred_at)


def list_activity(*, event_type: str | None = None, path: str | Path | None = None) -> list[dict]:
    with db_connection(path) as conn:
        if event_type is None:
            rows = conn.execute('SELECT * FROM activity_log ORDER BY occurred_at,id').fetchall()
        else:
            rows = conn.execute('SELECT * FROM activity_log WHERE event_type=? ORDER BY occurred_at,id',
                                (event_type,)).fetchall()
    result = rows_to_dicts(rows)
    for row in result:
        row['detail'] = json.loads(row['detail'] or '{}')
    return result
