"""Fixed commitments such as classes; these block future AI schedule slots."""
from datetime import datetime
from pathlib import Path
from src.storage import db_connection, rows_to_dicts

EVENT_TYPES = ('Class', 'Exam', 'Personal', 'Other')


def create_event(*, title: str, event_type: str, start_at: datetime,
                 end_at: datetime, path: str | Path | None = None) -> int:
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 150:
        raise ValueError('Event title must contain 1–150 characters.')
    if event_type not in EVENT_TYPES:
        raise ValueError('Choose a valid event type.')
    if not isinstance(start_at, datetime) or not isinstance(end_at, datetime):
        raise ValueError('Provide valid start and end times.')
    if start_at.tzinfo is not None or end_at.tzinfo is not None or end_at <= start_at:
        raise ValueError('Event end must be later than start (local time).')
    with db_connection(path) as conn:
        # Fixed events are blocked calendar time for the scheduler (FR4).
        overlapping = conn.execute('''SELECT id FROM fixed_events
            WHERE start_at < ? AND end_at > ? LIMIT 1''',
            (end_at.isoformat(timespec='minutes'),start_at.isoformat(timespec='minutes'))).fetchone()
        if overlapping:
            raise ValueError('This time overlaps an existing fixed event.')
        overlapping_study = conn.execute('''SELECT id FROM study_blocks
            WHERE start_at < ? AND end_at > ? LIMIT 1''',
            (end_at.isoformat(timespec='minutes'), start_at.isoformat(timespec='minutes'))).fetchone()
        if overlapping_study:
            raise ValueError('This time overlaps a saved study block. Move or remove the study block first.')
        cursor = conn.execute('''INSERT INTO fixed_events (title,event_type,start_at,end_at)
            VALUES (?,?,?,?)''', (title.strip(), event_type,
                                  start_at.isoformat(timespec='minutes'),
                                  end_at.isoformat(timespec='minutes')))
        return int(cursor.lastrowid)


def list_events(*, path: str | Path | None = None) -> list[dict]:
    with db_connection(path) as conn:
        return rows_to_dicts(conn.execute('SELECT * FROM fixed_events ORDER BY start_at,id').fetchall())


def delete_event(event_id: int, *, path: str | Path | None = None) -> None:
    with db_connection(path) as conn:
        if conn.execute('DELETE FROM fixed_events WHERE id=?',(event_id,)).rowcount == 0:
            raise LookupError('Event not found.')
