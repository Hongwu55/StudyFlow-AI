"""Validations and CRUD operations for student academic tasks (FR1).

Every state-changing function accepts an optional ``now`` (naive MYT). The application
passes the real clock; tests and evaluation scripts pass a fixed reference time so that
results are reproducible on any date. (Earlier stages read the wall clock inside these
functions, which made fixed-date tests fail once that date had passed.)
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from src.storage import (checked_local, db_connection, log_activity, rows_to_dicts,
                         utc_stamp)

# 'Personal' was added in version 1.3 so personal activities can be told apart from coursework.
CATEGORIES = ('Assignment', 'Exam', 'Project', 'Study', 'Personal', 'Other')
STATUSES = ('Not started', 'In progress', 'Completed')

# Version 1.10: what a planned academic task is for, shown instead of the old "study session".
DO_ASSIGNMENT, STUDY_REVISE, OTHER_TASK = 'Do assignment', 'Study / revise', 'Other task'
ACTIVITIES = (DO_ASSIGNMENT, STUDY_REVISE, OTHER_TASK)
ACTIVITY_ICONS = {DO_ASSIGNMENT: '📝', STUDY_REVISE: '📖', OTHER_TASK: '📌'}
_REVISE_WORDS = re.compile(r'\b(revis\w*|study|studying|past (year|papers?)|flash ?cards?|memori[sz]\w*)\b', re.I)
_STUDY_WORDS = re.compile(r'\b(revis\w*|study|studying|review\w*|read|reading|prepar\w*|prep|practi[cs]e|'
                          r'past (year|papers?)|flash ?cards?|memori[sz]\w*|exams?|quiz\w*|tests?|midterms?|finals?)\b',
                          re.I)
_WORK_WORDS = re.compile(r'\b(assignments?|essays?|reports?|labs?|projects?|homework|tutorials?|exercises?|'
                         r'questions|worksheets?|drafts?|slides|presentations?|coding|code|write|writing|submit\w*)\b',
                         re.I)


def activity_of(category: str | None, title: str | None) -> str:
    """'Do assignment', 'Study / revise' or 'Other task' for a task's planned time (version 1.10).

    Exam and Study tasks are revision; Assignment and Project tasks are work to hand in, unless the title says it is
    revision ("quiz revision", "study for midterm"); Personal and Other tasks are read from the title.
    """
    title = title or ''
    if category in ('Exam', 'Study'):
        return STUDY_REVISE
    if category in ('Assignment', 'Project'):
        return STUDY_REVISE if _REVISE_WORDS.search(title) else DO_ASSIGNMENT
    if _STUDY_WORDS.search(title):
        return STUDY_REVISE
    return DO_ASSIGNMENT if _WORK_WORDS.search(title) else OTHER_TASK


def activity_label(category: str | None, title: str | None) -> str:
    """'📝 Do assignment' (with its icon)."""
    kind = activity_of(category, title)
    return f'{ACTIVITY_ICONS[kind]} {kind}'


def validate_task(*, title: str, description: str, category: str,
                  deadline: datetime, estimated_minutes: int,
                  importance: int, difficulty: int, status: str) -> dict:
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 150:
        raise ValueError('Task title must contain 1–150 characters.')
    if not isinstance(description, str) or len(description) > 2000:
        raise ValueError('Description cannot exceed 2,000 characters.')
    if category not in CATEGORIES:
        raise ValueError('Select a valid task category.')
    if not isinstance(deadline, datetime) or deadline.tzinfo is not None:
        raise ValueError('Deadline must be a local date and time.')
    if status not in STATUSES:
        raise ValueError('Select a valid task status.')
    for name, value, low, high in (
        ('Estimated duration', estimated_minutes, 15, 1440),
        ('Importance', importance, 1, 5),
        ('Difficulty', difficulty, 1, 5),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f'{name} must be between {low} and {high}.')
    return dict(title=title.strip(), description=description.strip(), category=category,
                deadline=deadline.isoformat(timespec='minutes'),
                estimated_minutes=estimated_minutes, importance=importance,
                difficulty=difficulty, status=status)


def _release_blocks_after(conn, task_id: int, now: datetime) -> dict:
    """A completed task no longer needs planned study time from ``now`` onwards.

    Future sessions are deleted; a session already in progress is shortened so it
    ends at ``now`` (its past part remains as history). Past sessions are kept.
    """
    stamp = now.isoformat(timespec='minutes')
    removed = conn.execute('DELETE FROM study_blocks WHERE task_id=? AND start_at>=?',
                           (task_id, stamp)).rowcount
    trimmed = conn.execute('''UPDATE study_blocks SET end_at=?
                              WHERE task_id=? AND start_at<? AND end_at>?''',
                           (stamp, task_id, stamp, stamp)).rowcount
    return {'removed_blocks': removed, 'trimmed_blocks': trimmed}


def create_task(*, title: str, description: str = '', category: str = 'Assignment',
                deadline: datetime, estimated_minutes: int = 60,
                importance: int = 3, difficulty: int = 3,
                status: str = 'Not started', now: datetime | None = None,
                path: str | Path | None = None) -> int:
    data = validate_task(title=title, description=description, category=category,
                         deadline=deadline, estimated_minutes=estimated_minutes,
                         importance=importance, difficulty=difficulty, status=status)
    now = checked_local(now)
    stamp = utc_stamp(now)
    with db_connection(path) as conn:
        cursor = conn.execute('''INSERT INTO tasks
            (title,description,category,deadline,estimated_minutes,importance,difficulty,
             status,created_at,updated_at,completed_at)
            VALUES (:title,:description,:category,:deadline,:estimated_minutes,:importance,
                    :difficulty,:status,:created_at,:updated_at,:completed_at)''',
            {**data, 'created_at': stamp, 'updated_at': stamp,
             'completed_at': stamp if status == 'Completed' else None})
        task_id = int(cursor.lastrowid)
        log_activity(conn, 'task_created', task_id=task_id, occurred_at=now,
                     detail={'category': category, 'importance': importance,
                             'difficulty': difficulty, 'estimated_minutes': estimated_minutes})
        return task_id


def list_tasks(*, status: str = 'All', search: str = '',
               path: str | Path | None = None) -> list[dict]:
    if status != 'All' and status not in STATUSES:
        raise ValueError('Unknown status filter.')
    statement = 'SELECT * FROM tasks WHERE 1=1'
    params: list[str] = []
    if status != 'All':
        statement += ' AND status=?'
        params.append(status)
    if search.strip():
        statement += ' AND (title LIKE ? OR description LIKE ?)'
        pattern = '%' + search.strip() + '%'
        params.extend([pattern, pattern])
    # Single-quoted literal: double quotes denote identifiers in standard SQL.
    statement += " ORDER BY CASE WHEN status='Completed' THEN 1 ELSE 0 END, deadline ASC, id ASC"
    with db_connection(path) as conn:
        return rows_to_dicts(conn.execute(statement, params).fetchall())


def find_duplicates(title: str, deadline: datetime, *, exclude_id: int | None = None,
                    path: str | Path | None = None) -> list[dict]:
    """Unfinished tasks with the same title (ignoring case and spaces) due on the same day (version 1.3)."""
    if not isinstance(title, str) or not isinstance(deadline, datetime):
        return []
    key = ' '.join(title.split()).lower()
    day = deadline.date().isoformat()
    with db_connection(path) as conn:
        rows = rows_to_dicts(conn.execute("SELECT * FROM tasks WHERE status!='Completed' AND substr(deadline,1,10)=?",
                                          (day,)).fetchall())
    return [r for r in rows if ' '.join(r['title'].split()).lower() == key and r['id'] != exclude_id]


def get_task(task_id: int, *, path: str | Path | None = None) -> dict | None:
    with db_connection(path) as conn:
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        return dict(row) if row else None


def update_task(task_id: int, *, title: str, description: str, category: str,
                deadline: datetime, estimated_minutes: int,
                importance: int, difficulty: int, status: str,
                now: datetime | None = None, path: str | Path | None = None,
                release_conflicting_blocks: bool = False) -> int:
    """Update a task. Returns the number of saved study sessions removed (version 1.4).

    Saved study periods are never invalidated silently: a new deadline before a saved session, or an estimate
    below the saved study time, is refused unless ``release_conflicting_blocks`` is True, in which case the
    sessions that no longer fit (the latest ones first) are removed in the same transaction.
    """
    data = validate_task(title=title, description=description, category=category,
                         deadline=deadline, estimated_minutes=estimated_minutes,
                         importance=importance, difficulty=difficulty, status=status)
    now = checked_local(now)
    removed = 0
    with db_connection(path) as conn:
        old = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if old is None:
            raise LookupError('Task does not exist.')
        if status != 'Completed':
            periods = conn.execute('SELECT id,start_at,end_at FROM study_blocks WHERE task_id=? AND end_at>? '
                                   'ORDER BY start_at', (task_id, now.isoformat(timespec='minutes'))).fetchall()

            def minutes(r) -> int:
                return int((datetime.fromisoformat(r['end_at'])
                            - datetime.fromisoformat(r['start_at'])).total_seconds() / 60)
            too_late = [r for r in periods if datetime.fromisoformat(r['end_at']) > deadline]
            kept = [r for r in periods if r not in too_late]
            drop = list(too_late)
            while kept and sum(minutes(r) for r in kept) > estimated_minutes:
                drop.append(kept.pop())   # remove the latest sessions first
            if drop and not release_conflicting_blocks:
                if too_late:
                    raise ValueError('The new deadline precedes a saved study block. Remove or edit the block '
                                     'first, or tick “Remove planned academic tasks that no longer fit”.')
                raise ValueError('This duration is smaller than saved study time. Remove or edit saved blocks '
                                 'first, or tick “Remove planned academic tasks that no longer fit”.')
            for r in drop:
                conn.execute('DELETE FROM study_blocks WHERE id=?', (r['id'],))
                log_activity(conn, 'block_deleted', task_id=task_id, occurred_at=now,
                             detail={'reason': 'task_edit'})
            removed = len(drop)
        stamp = utc_stamp(now)
        completed_at = (old['completed_at'] or stamp) if status == 'Completed' else None
        conn.execute('''UPDATE tasks SET title=:title,description=:description,category=:category,
            deadline=:deadline,estimated_minutes=:estimated_minutes,importance=:importance,
            difficulty=:difficulty,status=:status,updated_at=:updated_at,
            completed_at=:completed_at WHERE id=:id''',
            {**data, 'updated_at': stamp, 'completed_at': completed_at, 'id': task_id})
        changed = sorted(k for k in data if str(data[k]) != str(old[k]))
        log_activity(conn, 'task_updated', task_id=task_id, occurred_at=now,
                     detail={'changed_fields': changed})
        if status == 'Completed' and old['status'] != 'Completed':
            released = _release_blocks_after(conn, task_id, now)
            log_activity(conn, 'task_completed', task_id=task_id, occurred_at=now,
                         detail={**released, 'on_time': now <= deadline})
        elif status != 'Completed' and old['status'] == 'Completed':
            log_activity(conn, 'task_reopened', task_id=task_id, occurred_at=now)
    return removed


def set_task_status(task_id: int, status: str, *, now: datetime | None = None,
                    path: str | Path | None = None) -> None:
    if status not in STATUSES:
        raise ValueError('Invalid status.')
    now = checked_local(now)
    with db_connection(path) as conn:
        task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if task is None:
            raise LookupError('Task does not exist.')
        stamp = utc_stamp(now)
        completed_at = (task['completed_at'] or stamp) if status == 'Completed' else None
        conn.execute('UPDATE tasks SET status=?,completed_at=?,updated_at=? WHERE id=?',
                     (status, completed_at, stamp, task_id))
        if status == 'Completed' and task['status'] != 'Completed':
            released = _release_blocks_after(conn, task_id, now)
            on_time = now <= datetime.fromisoformat(task['deadline'])
            log_activity(conn, 'task_completed', task_id=task_id, occurred_at=now,
                         detail={**released, 'on_time': on_time})
        elif status != 'Completed' and task['status'] == 'Completed':
            log_activity(conn, 'task_reopened', task_id=task_id, occurred_at=now)


def delete_task(task_id: int, *, now: datetime | None = None,
                path: str | Path | None = None) -> None:
    now = checked_local(now)
    with db_connection(path) as conn:
        row = conn.execute('DELETE FROM tasks WHERE id=?', (task_id,))
        if row.rowcount == 0:
            raise LookupError('Task does not exist.')
        log_activity(conn, 'task_deleted', task_id=task_id, occurred_at=now)


def delete_tasks(task_ids: list[int] | tuple[int, ...], *, now: datetime | None = None,
                 path: str | Path | None = None) -> int:
    """Delete several tasks in one transaction (all or nothing). Returns the number deleted.

    Added after the user evaluation (December 2026), where a participant asked to delete several tasks at once.
    """
    now = checked_local(now)
    ids = list(dict.fromkeys(task_ids))
    if not ids or not all(type(i) is int for i in ids):
        raise ValueError('Choose at least one task to delete.')
    with db_connection(path) as conn:
        marks = ','.join('?' * len(ids))
        found = {r[0] for r in conn.execute(f'SELECT id FROM tasks WHERE id IN ({marks})', ids)}
        if missing := [i for i in ids if i not in found]:
            raise LookupError(f'Task(s) do not exist: {", ".join(map(str, missing))}.')
        conn.execute(f'DELETE FROM tasks WHERE id IN ({marks})', ids)
        for task_id in ids:
            log_activity(conn, 'task_deleted', task_id=task_id, occurred_at=now)
    return len(ids)


def due_soon(tasks: list[dict], *, now: datetime, days: int = 7) -> dict[str, list[dict]]:
    """Version 1.9: the unfinished tasks behind the Home page counts, soonest first:
    {'overdue': [...], 'next_days': [... due from now up to ``days`` days ahead]}."""
    if now.tzinfo is not None:
        raise ValueError('now must be local naive datetime.')
    active = sorted((t for t in tasks if t['status'] != 'Completed'), key=lambda t: (t['deadline'], t['id']))
    return {'overdue': [t for t in active if datetime.fromisoformat(t['deadline']) < now],
            'next_days': [t for t in active
                          if now <= datetime.fromisoformat(t['deadline']) <= now + timedelta(days=days)]}


def calculate_metrics(tasks: list[dict], *, now: datetime) -> dict[str, int]:
    if now.tzinfo is not None:
        raise ValueError('now must be local naive datetime.')
    active = [task for task in tasks if task['status'] != 'Completed']
    soon = due_soon(tasks, now=now)
    overdue, next_week = soon['overdue'], soon['next_days']
    return {'total': len(tasks), 'active': len(active), 'completed': len(tasks) - len(active),
            'overdue': len(overdue), 'due_next_7_days': len(next_week)}
