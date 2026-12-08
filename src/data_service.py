"""User control over personal data (CP1 section 3.11: data minimisation and user control).

* ``export_all_data`` returns every stored record as JSON-serialisable data.
* ``reset_all_data`` permanently erases tasks, events, study sessions, reminders and the
  activity log and restores default preferences. It requires the exact word DELETE.
Table names come from a fixed constant tuple, never from user input.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from src.storage import TIME_ZONE, checked_local, db_connection, log_activity, rows_to_dicts

EXPORT_TABLES = ('tasks', 'fixed_events', 'study_blocks', 'reminders', 'preferences',
                 'reminder_settings', 'activity_log')
ERASE_ORDER = ('reminders', 'study_blocks', 'tasks', 'fixed_events', 'activity_log')


def export_all_data(*, now: datetime | None = None, path: str | Path | None = None) -> dict:
    now = checked_local(now)
    with db_connection(path) as conn:
        tables = {name: rows_to_dicts(conn.execute(f'SELECT * FROM {name} ORDER BY id').fetchall())
                  for name in EXPORT_TABLES}
        log_activity(conn, 'data_exported', occurred_at=now,
                     detail={'records': sum(len(v) for v in tables.values())})
    return {'application': 'StudyFlow AI', 'exported_at_myt': now.isoformat(timespec='minutes'),
            'timezone': TIME_ZONE, 'tables': tables}


def reset_all_data(*, confirmation: str, path: str | Path | None = None) -> dict:
    if confirmation != 'DELETE':
        raise ValueError('Type DELETE (in capital letters) to confirm permanent erasure.')
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        counts = {name: conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in ERASE_ORDER}
        for name in ERASE_ORDER:
            conn.execute(f'DELETE FROM {name}')
        conn.execute("UPDATE preferences SET study_start='08:00',study_end='22:00',break_minutes=15,study_days='0123456',max_daily_minutes=240,event_gap_minutes=15 WHERE id=1")
        conn.execute("""UPDATE reminder_settings SET enabled=1,quiet_start='22:00',quiet_end='08:00',
                        study_lead_minutes=15 WHERE id=1""")
        conn.execute('DELETE FROM sqlite_sequence WHERE name IN (?,?,?,?,?)', ERASE_ORDER)
    return counts
