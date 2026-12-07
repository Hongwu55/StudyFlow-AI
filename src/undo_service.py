"""Version 1.8: undo the last change made from the chatbot.

Before a confirmed chat change runs, the rows it can touch are copied (the task, all its study sessions, and any
fixed events). After it runs they are copied again. Undo puts the first copy back, but only if the rows still look
exactly like the second copy, so a later edit on another page is never overwritten.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping

from src.storage import db_connection


def _row(conn, table: str, row_id: int) -> dict | None:
    found = conn.execute(f'SELECT * FROM {table} WHERE id=?', (row_id,)).fetchone()
    return dict(found) if found else None


def capture(*, task_ids: Iterable[int] = (), event_ids: Iterable[int] = (),
            path: str | Path | None = None) -> dict:
    """Copy the given tasks (with all their study sessions) and fixed events."""
    task_ids, event_ids = sorted({int(i) for i in task_ids}), sorted({int(i) for i in event_ids})
    with db_connection(path) as conn:
        return {
            'tasks': {tid: _row(conn, 'tasks', tid) for tid in task_ids},
            'task_blocks': {tid: [dict(r) for r in conn.execute(
                'SELECT * FROM study_blocks WHERE task_id=? ORDER BY id', (tid,)).fetchall()] for tid in task_ids},
            'events': {eid: _row(conn, 'fixed_events', eid) for eid in event_ids},
        }


def _put(conn, table: str, row: Mapping) -> None:
    columns = list(row)
    if conn.execute(f'SELECT 1 FROM {table} WHERE id=?', (row['id'],)).fetchone():
        sets = ','.join(f'{c}=?' for c in columns if c != 'id')
        conn.execute(f'UPDATE {table} SET {sets} WHERE id=?',
                     [row[c] for c in columns if c != 'id'] + [row['id']])
    else:
        conn.execute(f"INSERT INTO {table}({','.join(columns)}) VALUES ({','.join('?' * len(columns))})",
                     [row[c] for c in columns])


def undo(change: Mapping, *, path: str | Path | None = None) -> str:
    """Restore ``change['before']``. Raises ValueError when the data changed again since."""
    before, after = change['before'], change['after']
    current = capture(task_ids=before['tasks'], event_ids=before['events'], path=path)
    if current != after:
        raise ValueError('That data was changed again after this change (for example on another page), so it '
                         'cannot be undone safely. Nothing was changed. Edit it on the Task Management, Fixed '
                         'Schedule or Schedule Recommendations page instead.')
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        for tid, row in before['tasks'].items():
            if row is None:
                conn.execute('DELETE FROM tasks WHERE id=?', (tid,))          # its sessions go with it
                continue
            _put(conn, 'tasks', row)
            conn.execute('DELETE FROM study_blocks WHERE task_id=?', (tid,))
            for block in before['task_blocks'].get(tid, []):
                _put(conn, 'study_blocks', block)
            # Reminders cancelled by the change are made again by the next reminder check.
            conn.execute("DELETE FROM reminders WHERE status='Cancelled' AND task_id=?", (tid,))
            if after['tasks'].get(tid) is None:
                conn.execute('DELETE FROM reminders WHERE task_id IS NULL AND task_title=?', (row['title'],))
        for eid, row in before['events'].items():
            if row is None:
                conn.execute('DELETE FROM fixed_events WHERE id=?', (eid,))
            else:
                _put(conn, 'fixed_events', row)
    return f"Undone: {change['label']}. Everything is back as it was before."
