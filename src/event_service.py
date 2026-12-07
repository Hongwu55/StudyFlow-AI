"""Fixed commitments such as classes; these block future AI schedule slots."""
from datetime import datetime
from pathlib import Path
from src.storage import db_connection, rows_to_dicts

EVENT_TYPES = ('Class', 'Exam', 'Personal', 'Other')


def _clock(value: str) -> str:
    moment = datetime.fromisoformat(value)
    return f'{moment:%a %d %b, %I:%M %p}'


def _validate(title, event_type, start_at, end_at) -> None:
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 150:
        raise ValueError('Event title must contain 1–150 characters.')
    if event_type not in EVENT_TYPES:
        raise ValueError('Choose a valid event type.')
    if not isinstance(start_at, datetime) or not isinstance(end_at, datetime):
        raise ValueError('Provide valid start and end times.')
    if start_at.tzinfo is not None or end_at.tzinfo is not None or end_at <= start_at:
        raise ValueError('Event end must be later than start (local time).')


def _check_conflicts(conn, start_at: datetime, end_at: datetime, exclude_id: int | None = None) -> None:
    """Refuse overlaps and say exactly what clashes (version 1.3: the message names the other item)."""
    window = (end_at.isoformat(timespec='minutes'), start_at.isoformat(timespec='minutes'), exclude_id or -1)
    # Fixed events are blocked calendar time for the scheduler (FR4).
    clash = conn.execute('''SELECT title,start_at,end_at FROM fixed_events
        WHERE start_at < ? AND end_at > ? AND id != ? ORDER BY start_at LIMIT 1''', window).fetchone()
    if clash:
        raise ValueError(f'This time overlaps an existing fixed event: “{clash["title"]}” '
                         f'{_clock(clash["start_at"])}–{datetime.fromisoformat(clash["end_at"]):%I:%M %p}. '
                         'Choose another time or edit that event.')
    study = conn.execute('''SELECT t.title,b.start_at,b.end_at FROM study_blocks b JOIN tasks t ON t.id=b.task_id
        WHERE b.start_at < ? AND b.end_at > ? ORDER BY b.start_at LIMIT 1''', window[:2]).fetchone()
    if study:
        raise ValueError(f'This time overlaps a saved study block for “{study["title"]}” '
                         f'{_clock(study["start_at"])}–{datetime.fromisoformat(study["end_at"]):%I:%M %p}. '
                         'Move or remove the study block first (Schedule Recommendations).')


def create_event(*, title: str, event_type: str, start_at: datetime,
                 end_at: datetime, path: str | Path | None = None) -> int:
    _validate(title, event_type, start_at, end_at)
    with db_connection(path) as conn:
        _check_conflicts(conn, start_at, end_at)
        cursor = conn.execute('''INSERT INTO fixed_events (title,event_type,start_at,end_at)
            VALUES (?,?,?,?)''', (title.strip(), event_type,
                                  start_at.isoformat(timespec='minutes'),
                                  end_at.isoformat(timespec='minutes')))
        return int(cursor.lastrowid)


def update_event(event_id: int, *, title: str, event_type: str, start_at: datetime,
                 end_at: datetime, path: str | Path | None = None) -> None:
    """Edit a fixed event (version 1.3). The same overlap checks apply, ignoring the event itself."""
    _validate(title, event_type, start_at, end_at)
    with db_connection(path) as conn:
        if conn.execute('SELECT 1 FROM fixed_events WHERE id=?', (event_id,)).fetchone() is None:
            raise LookupError('Event not found.')
        _check_conflicts(conn, start_at, end_at, exclude_id=event_id)
        conn.execute('UPDATE fixed_events SET title=?,event_type=?,start_at=?,end_at=? WHERE id=?',
                     (title.strip(), event_type, start_at.isoformat(timespec='minutes'),
                      end_at.isoformat(timespec='minutes'), event_id))


def list_events(*, path: str | Path | None = None) -> list[dict]:
    with db_connection(path) as conn:
        return rows_to_dicts(conn.execute('SELECT * FROM fixed_events ORDER BY start_at,id').fetchall())


def delete_event(event_id: int, *, path: str | Path | None = None) -> None:
    with db_connection(path) as conn:
        if conn.execute('DELETE FROM fixed_events WHERE id=?',(event_id,)).rowcount == 0:
            raise LookupError('Event not found.')


def find_conflict(start_at: datetime, end_at: datetime, *, path: str | Path | None = None) -> str | None:
    """Version 1.8: what this period clashes with (read only), or None."""
    with db_connection(path) as conn:
        try:
            _check_conflicts(conn, start_at, end_at)
        except ValueError as exc:
            return str(exc)
    return None


def create_events(events: list[dict], *, path: str | Path | None = None) -> list[int]:
    """Version 1.8: add several fixed events in one transaction (all or nothing), e.g. a weekly class added from
    the chatbot. Each item has title, event_type, start_at and end_at (datetimes)."""
    if not events:
        raise ValueError('There is no event to add.')
    for e in events:
        _validate(e['title'], e['event_type'], e['start_at'], e['end_at'])
    ids = []
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        for e in events:
            _check_conflicts(conn, e['start_at'], e['end_at'])
            cursor = conn.execute('INSERT INTO fixed_events (title,event_type,start_at,end_at) VALUES (?,?,?,?)',
                                  (e['title'].strip(), e['event_type'], e['start_at'].isoformat(timespec='minutes'),
                                   e['end_at'].isoformat(timespec='minutes')))
            ids.append(int(cursor.lastrowid))
    return ids


def delete_events(event_ids: list[int], *, path: str | Path | None = None) -> int:
    """Version 1.8: delete several fixed events in one transaction (all or nothing)."""
    ids = list(dict.fromkeys(event_ids))
    if not ids or not all(type(i) is int for i in ids):
        raise ValueError('Choose at least one event to delete.')
    with db_connection(path) as conn:
        marks = ','.join('?' * len(ids))
        if conn.execute(f'SELECT COUNT(*) FROM fixed_events WHERE id IN ({marks})', ids).fetchone()[0] != len(ids):
            raise LookupError('An event was already deleted. Please ask again.')
        conn.execute(f'DELETE FROM fixed_events WHERE id IN ({marks})', ids)
    return len(ids)
