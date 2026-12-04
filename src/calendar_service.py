"""Calendar and daily-schedule view model (FR6).

Combines fixed commitments, saved study sessions and open-task deadlines into one
list of calendar items for a date range. Presentation (charts/tables) lives in app.py,
keeping this module independent of Streamlit (NFR6 maintainability).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

from src.event_service import list_events
from src.priority_service import rank_tasks
from src.scheduling_service import list_study_blocks
from src.storage import checked_local
from src.task_service import list_tasks

KIND_ORDER = {'Fixed event': 0, 'Study session': 1, 'Deadline': 2}


def week_start(day: date) -> date:
    """Monday of the week containing ``day``."""
    return day - timedelta(days=day.weekday())


def _segments(start: datetime, end: datetime):
    """Split an interval at midnight so every segment belongs to one calendar day."""
    while start < end:
        boundary = datetime.combine(start.date() + timedelta(days=1), time.min)
        yield start, min(end, boundary)
        start = boundary


def calendar_items(*, start: date, days: int = 7, now: datetime | None = None,
                   path: str | Path | None = None) -> list[dict]:
    now = checked_local(now)
    if type(days) is not int or not 1 <= days <= 31:
        raise ValueError('Calendar range must be 1–31 days.')
    begin = datetime.combine(start, time.min)
    finish = begin + timedelta(days=days)
    items: list[dict] = []
    for event in list_events(path=path):
        a, b = datetime.fromisoformat(event['start_at']), datetime.fromisoformat(event['end_at'])
        for s, e in _segments(max(a, begin), min(b, finish)):
            items.append({'kind': 'Fixed event', 'title': event['title'], 'detail': event['event_type'],
                          'start': s, 'end': e, 'source_id': int(event['id'])})
    for block in list_study_blocks(path=path):
        a, b = datetime.fromisoformat(block['start_at']), datetime.fromisoformat(block['end_at'])
        state = 'Completed task' if block['status'] == 'Completed' else ('Past' if b <= now else 'Planned')
        for s, e in _segments(max(a, begin), min(b, finish)):
            items.append({'kind': 'Study session', 'title': block['task_title'], 'detail': state,
                          'start': s, 'end': e, 'source_id': int(block['id'])})
    for task in rank_tasks(list_tasks(path=path), now=now):
        if task['status'] == 'Completed':
            continue
        due = datetime.fromisoformat(task['deadline'])
        if begin <= due < finish:
            items.append({'kind': 'Deadline', 'title': task['title'],
                          'detail': f"{task['priority_level']} priority",
                          'start': due, 'end': due, 'source_id': int(task['id'])})
    items.sort(key=lambda i: (i['start'], KIND_ORDER[i['kind']], i['title']))
    return items


def day_agenda(items: list[dict], day: date) -> list[dict]:
    return [i for i in items if i['start'].date() == day]
