"""Calendar and daily-schedule view model (FR6).

Combines fixed commitments, saved academic tasks (planned time; "study sessions" before version 1.10) and
open-task deadlines into one
list of calendar items for a date range. Presentation (charts/tables) lives in app.py,
keeping this module independent of Streamlit (NFR6 maintainability).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

from src.event_service import list_events
from src.preference_service import get_preferences
from src.priority_service import rank_tasks
from src.scheduling_service import free_study_minutes, list_study_blocks
from src.storage import checked_local
from src.task_service import DO_ASSIGNMENT, OTHER_TASK, STUDY_REVISE, list_tasks

ACADEMIC_TASK = 'Academic task'      # version 1.10: was 'Study session'
KIND_ORDER = {'Fixed event': 0, ACADEMIC_TASK: 1, 'Deadline': 2}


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
            items.append({'kind': ACADEMIC_TASK, 'activity': block['activity'], 'title': block['task_title'],
                          'detail': state, 'start': s, 'end': e, 'source_id': int(block['id'])})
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


# ------------------------------------------------------------- one-day timeline chart (version 1.9)
# Version 1.10: academic tasks get a lane per activity (Do assignment, Study / revise, Other task) and the free time
# left is called "Spare time".
SPARE_TIME = 'Spare time'
TIMELINE_LANES = ('Class / event', DO_ASSIGNMENT, STUDY_REVISE, OTHER_TASK, SPARE_TIME, 'Deadline')


def _lane_of(item: dict) -> str:
    if item['kind'] == ACADEMIC_TASK:
        return item['activity']
    return 'Class / event' if item['kind'] == 'Fixed event' else 'Deadline'


def day_timeline(*, day: date, now: datetime | None = None, path: str | Path | None = None) -> dict:
    """Rows for the timeline chart of one day: classes and fixed events, saved academic tasks (one lane per activity),
    deadlines and the spare time that is left (from now on, within the study hours, outside the gap kept around
    classes).

    Returns {'rows': [{lane, title, detail, start, end}], 'study_start', 'study_end', 'free_minutes', 'open_minutes'}:
    ``open_minutes`` adds up the free slots; ``free_minutes`` can be less because it also keeps the daily study limit.
    """
    now = checked_local(now)
    rows = [{'lane': _lane_of(i), 'title': i['title'], 'detail': i['detail'], 'start': i['start'],
             'end': i['end']} for i in day_agenda(calendar_items(start=day, days=1, now=now, path=path), day)]
    prefs = get_preferences(path=path)
    free_minutes = open_minutes = 0
    ahead = (day - now.date()).days
    if 0 <= ahead < 14:
        free = free_study_minutes(now=now, days=ahead + 1, preferences=prefs, events=list_events(path=path),
                                  blocks=list_study_blocks(path=path))[ahead]
        free_minutes = free['free_minutes']
        open_minutes = sum(slot['minutes'] for slot in free['slots'])
        for slot in free['slots']:
            rows.append({'lane': SPARE_TIME, 'title': SPARE_TIME, 'detail': f"{slot['minutes']} min",
                         'start': datetime.fromisoformat(slot['start_at']),
                         'end': datetime.fromisoformat(slot['end_at'])})
    rows.sort(key=lambda r: (r['start'], TIMELINE_LANES.index(r['lane'])))
    return {'rows': rows, 'study_start': prefs['study_start'], 'study_end': prefs['study_end'],
            'free_minutes': free_minutes, 'open_minutes': open_minutes}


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
    """iCalendar file with upcoming fixed events, saved academic tasks and deadlines (the next ``days`` days).

    Importing it into Google Calendar, Outlook or a phone calendar gives the student alerts even when
    StudyFlow is closed: 15 minutes before each academic task and one day and one hour before each deadline.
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
        elif item['kind'] == ACADEMIC_TASK:   # version 1.10: "Do assignment: ..." or "Study / revise: ..."
            summary, start, end = f"{item['activity']}: {item['title']}", item['start'], item['end']
            alarms = (('-PT15M', f"{item['activity']} in 15 minutes"),)
        else:
            summary, start, end = item['title'], item['start'], item['end']
            alarms = ()
        kind = 'study-session' if item['kind'] == ACADEMIC_TASK else item['kind'].replace(' ', '-').lower()
        uid = f"{kind}-{item['source_id']}-{item['start']:%Y%m%d%H%M}@studyflow-ai"
        lines += ['BEGIN:VEVENT', f'UID:{uid}', f'DTSTAMP:{stamp}', f'DTSTART:{_ics_time(start)}',
                  f'DTEND:{_ics_time(end)}', f'SUMMARY:{_ics_text(summary)}',
                  f"DESCRIPTION:{_ics_text(item['kind'] + ' · ' + item['detail'] + ' · from StudyFlow AI')}"]
        for trigger, text in alarms:
            lines += ['BEGIN:VALARM', 'ACTION:DISPLAY', f'TRIGGER:{trigger}', f'DESCRIPTION:{_ics_text(text)}',
                      'END:VALARM']
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(part for line in lines for part in _fold(line)) + '\r\n'
