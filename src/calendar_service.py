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
        state = ('Done' if block.get('completed_at') else 'Completed task' if block['status'] == 'Completed'
                 else ('Past' if b <= now else 'Planned'))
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


# ------------------------------------------------------------------ calendar file (version 1.4)
MYT_OFFSET = timedelta(hours=8)   # Malaysia has no daylight saving time


def _ics_time(moment: datetime) -> str:
    return (moment - MYT_OFFSET).strftime('%Y%m%dT%H%M%SZ')


def _ics_text(text: str) -> str:
    return (text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
            .replace('\r', ' ').replace('\n', '\\n'))


def _fold(line: str) -> list[str]:
    """Fold a content line to at most 75 octets (RFC 5545)."""
    out, current = [], ''
    for ch in line:
        limit = 75 if not out else 74
        if len((current + ch).encode('utf-8')) > limit:
            out.append(current)
            current = ch
        else:
            current += ch
    out.append(current)
    return [out[0]] + [' ' + part for part in out[1:]]


def ics_export(*, now: datetime | None = None, days: int = 60, path: str | Path | None = None) -> str:
    """iCalendar file with upcoming fixed events, saved study sessions and deadlines (the next ``days`` days).

    Importing it into Google Calendar, Outlook or a phone calendar gives the student alerts even when
    StudyFlow is closed: 15 minutes before each study session and one day and one hour before each deadline.
    """
    now = checked_local(now)
    items = calendar_items(start=now.date(), days=min(days, 31), now=now, path=path)
    if days > 31:
        items += calendar_items(start=now.date() + timedelta(days=31), days=min(days - 31, 31), now=now, path=path)
    stamp = _ics_time(now)
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//StudyFlow AI//Study planner//EN', 'CALSCALE:GREGORIAN',
             'METHOD:PUBLISH', 'X-WR-CALNAME:StudyFlow AI']
    seen = set()
    for item in items:
        if item['end'] < now and item['kind'] != 'Deadline' or item['kind'] == 'Deadline' and item['start'] < now:
            continue
        key = (item['kind'], item['source_id'], item['start'])
        if key in seen:
            continue
        seen.add(key)
        if item['kind'] == 'Deadline':
            summary, start, end = f"Due: {item['title']}", item['start'] - timedelta(minutes=15), item['start']
            alarms = (('-P1D', 'Due tomorrow'), ('-PT1H', 'Due in one hour'))
        elif item['kind'] == 'Study session':
            summary, start, end = f"Study: {item['title']}", item['start'], item['end']
            alarms = (('-PT15M', 'Study session in 15 minutes'),)
        else:
            summary, start, end = item['title'], item['start'], item['end']
            alarms = ()
        uid = f"{item['kind'].replace(' ', '-').lower()}-{item['source_id']}-{item['start']:%Y%m%d%H%M}@studyflow-ai"
        lines += ['BEGIN:VEVENT', f'UID:{uid}', f'DTSTAMP:{stamp}', f'DTSTART:{_ics_time(start)}',
                  f'DTEND:{_ics_time(end)}', f'SUMMARY:{_ics_text(summary)}',
                  f"DESCRIPTION:{_ics_text(item['kind'] + ' · ' + item['detail'] + ' · from StudyFlow AI')}"]
        for trigger, text in alarms:
            lines += ['BEGIN:VALARM', 'ACTION:DISPLAY', f'TRIGGER:{trigger}', f'DESCRIPTION:{_ics_text(text)}',
                      'END:VALARM']
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(part for line in lines for part in _fold(line)) + '\r\n'
