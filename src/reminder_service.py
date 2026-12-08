"""Adaptive, local in-app reminder orchestration (FR3).

Reminders are evaluated only when the Streamlit application loads/reruns or
when explicitly refreshed. No operating-system push, email or background worker.
All reminder target and schedule timestamps use timezone-naive Asia/Kuala_Lumpur
local time, consistent with the rest of the application.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Mapping, Sequence

from src.priority_service import rank_tasks
from src.storage import db_connection, rows_to_dicts, utc_stamp
from src.task_service import activity_of

SNOOZE_OPTIONS = (5, 15, 30, 60)
ACTIVE = ('Pending', 'Snoozed')
DONE = ('Acknowledged', 'Dismissed', 'Cancelled')
KINDS = ('Deadline', 'Study session')
DEADLINE_LEADS = {
    'High': (1440, 180, 30),
    'Medium': (180, 30),
    'Low': (30,),
}
# Optional early deadline reminders (one week and three days before), added after the requirement survey
# (December 2026): 91% of respondents wanted a reminder one week before a deadline.
EARLY_DEADLINE_LEADS = (10080, 4320)


def _dt(value: datetime | str) -> datetime:
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace(' ', 'T'))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError('Expected valid local date and time.') from exc
    if dt.tzinfo is not None:
        raise ValueError('Reminder times must be timezone-naive MYT local times.')
    return dt


def _clock(value: str | time) -> time:
    try:
        c = value if isinstance(value, time) else time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError('Expected valid HH:MM time.') from exc
    if c.tzinfo is not None or c.second or c.microsecond:
        raise ValueError('Reminder quiet hours must be HH:MM local time.')
    return c


def is_quiet_hour(now: datetime, settings: Mapping) -> bool:
    """Equal start/end = no quiet hours. Supports overnight quiet windows."""
    current = _dt(now).time()
    start = _clock(settings['quiet_start'])
    end = _clock(settings['quiet_end'])
    if start == end:
        return False
    if start < end:
        return start <= current < end
    return current >= start or current < end


def get_reminder_settings(*, path: str | Path | None = None) -> dict:
    with db_connection(path) as conn:
        return dict(conn.execute('SELECT * FROM reminder_settings WHERE id=1').fetchone())


def set_reminder_settings(*, enabled: bool, quiet_start: str | time,
                          quiet_end: str | time, study_lead_minutes: int,
                          early_deadline_reminders: bool | None = None,
                          path: str | Path | None = None) -> None:
    """Save the reminder settings. ``early_deadline_reminders=None`` keeps the current choice."""
    if type(enabled) is not bool:
        raise ValueError('Reminder enabled must be a boolean.')
    if early_deadline_reminders is not None and type(early_deadline_reminders) is not bool:
        raise ValueError('Early deadline reminders must be a boolean.')
    a, b = _clock(quiet_start), _clock(quiet_end)
    if type(study_lead_minutes) is not int or study_lead_minutes not in SNOOZE_OPTIONS:
        raise ValueError('Study alert lead must be 5, 15, 30 or 60 minutes.')
    with db_connection(path) as conn:
        conn.execute('''UPDATE reminder_settings SET enabled=?,quiet_start=?,quiet_end=?,
                       study_lead_minutes=? WHERE id=1''',
                     (int(enabled),a.strftime('%H:%M'),b.strftime('%H:%M'),study_lead_minutes))
        if early_deadline_reminders is not None:
            conn.execute('UPDATE reminder_settings SET early_deadline_reminders=? WHERE id=1',
                         (int(early_deadline_reminders),))


def _key(kind: str, source_id: int, target: datetime, lead: int | str) -> str:
    raw = f'{kind}|{source_id}|{target.isoformat(timespec="minutes")}|{lead}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _leads(priority: str, responses: Mapping, early: bool = False) -> tuple[int, ...]:
    # Two snoozes across this task's historical notifications -> earlier
    # final notice, allowing extra time to act on urgent work.
    leads = list(DEADLINE_LEADS[priority])
    if int(responses.get('snoozes',0)) >= 2:
        leads[-1] = 60
    # Two dismissals -> reduce nonessential early alerts, without removing
    # the closest deadline reminder.
    if int(responses.get('dismissals',0)) >= 2 and len(leads) > 1:
        leads = leads[1:]
    elif early:
        # Optional early reminders; like other early alerts, they stop after two dismissals.
        leads += EARLY_DEADLINE_LEADS
    return tuple(sorted(set(leads),reverse=True))


def _history(reminders: Sequence[Mapping]) -> dict[int,dict]:
    result: dict[int,dict] = {}
    for item in reminders:
        if item['task_id'] is None:
            continue
        tid = int(item['task_id'])
        stats = result.setdefault(tid, {'snoozes':0,'dismissals':0})
        stats['snoozes'] += int(item.get('snooze_count',0))
        stats['dismissals'] += (item['status'] == 'Dismissed')
    return result


# Wording of deadline reminders follows the task category (an exam is not an assignment).
DEADLINE_NOUNS = {'Assignment': 'assignment', 'Exam': 'exam', 'Project': 'project',
                  'Study': 'study task', 'Personal': 'personal task', 'Other': 'task'}


def _candidate(*, kind: str, task: Mapping, source_id: int, target: datetime,
               lead: int, priority: str, now: datetime, catchup: bool = False) -> dict:
    scheduled = now if catchup else target - timedelta(minutes=lead)
    key = _key(kind,source_id,target,'catchup' if catchup else lead)
    if kind == 'Deadline':
        noun = DEADLINE_NOUNS.get(str(task.get('category') or ''), 'task')
        note = (f'{priority}-priority {noun} deadline is approaching. '
                f'Due {target:%d %b %Y, %I:%M %p} (MYT).')
    else:
        activity = activity_of(task.get('category'), task.get('title'))   # version 1.10
        note = (f'{activity} (academic task) begins {target:%d %b %Y, %I:%M %p} (MYT). '
                'Check your planned work and study preferences.')
    return {'event_key':key,'kind':kind,'task_id':int(task['id']),
            'study_block_id':source_id if kind=='Study session' else None,
            'task_title':task['title'],
            'target_at':target.isoformat(timespec='minutes'),
            'scheduled_at':scheduled.isoformat(timespec='minutes'),
            'lead_minutes':0 if catchup else lead,'priority_level':priority,
            'explanation':note}


def _candidates(tasks: Sequence[Mapping], blocks: Sequence[Mapping],
                reminders: Sequence[Mapping], settings: Mapping, now: datetime) -> list[dict]:
    ranked = rank_tasks(tasks, now=now)
    stats = _history(reminders)
    prior_by_source: dict[tuple[str,int,str],list] = {}
    for r in reminders:
        source_id = r['task_id'] if r['kind']=='Deadline' else r['study_block_id']
        if source_id is not None:
            prior_by_source.setdefault((r['kind'],int(source_id),r['target_at']), []).append(r)
    output = []
    ranked_by_id = {int(t['id']):t for t in ranked if t['status'] != 'Completed'}
    for task in ranked_by_id.values():
        target = _dt(task['deadline'])
        if target <= now:
            continue
        leads = _leads(task['priority_level'],stats.get(int(task['id']),{}),
                       early=bool(settings.get('early_deadline_reminders',0)))
        future = []
        for lead in leads:
            if target-timedelta(minutes=lead) >= now:
                future.append(lead)
                output.append(_candidate(kind='Deadline',task=task,source_id=int(task['id']),
                                         target=target,lead=lead,priority=task['priority_level'],now=now))
        existing = prior_by_source.get(('Deadline',int(task['id']),target.isoformat(timespec='minutes')),[])
        if not future and not existing:
            output.append(_candidate(kind='Deadline',task=task,source_id=int(task['id']),
                                     target=target,lead=0,priority=task['priority_level'],now=now,catchup=True))
    for block in blocks:
        tid = int(block['task_id'])
        task = ranked_by_id.get(tid)
        if task is None:
            continue
        target = _dt(block['start_at'])
        if target <= now or _dt(block['end_at']) <= now:
            continue
        lead = int(settings['study_lead_minutes'])
        old = prior_by_source.get(('Study session',int(block['id']),target.isoformat(timespec='minutes')),[])
        if target-timedelta(minutes=lead) >= now:
            output.append(_candidate(kind='Study session',task=task,source_id=int(block['id']),
                                     target=target,lead=lead,priority=task['priority_level'],now=now))
        elif not old:
            output.append(_candidate(kind='Study session',task=task,source_id=int(block['id']),
                                     target=target,lead=0,priority=task['priority_level'],now=now,catchup=True))
    return output


def sync_reminders(*, now: datetime, path: str | Path | None = None) -> dict:
    """Idempotently insert pending reminders and cancel stale active reminders.

    It never reactivates previously acknowledged/dismissed notifications. An
    edited deadline or study session invalidates only its old pending rows.
    """
    now = _dt(now)
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        tasks = rows_to_dicts(conn.execute('SELECT * FROM tasks').fetchall())
        blocks = rows_to_dicts(conn.execute('SELECT * FROM study_blocks').fetchall())
        stored = rows_to_dicts(conn.execute('SELECT * FROM reminders').fetchall())
        settings = dict(conn.execute('SELECT * FROM reminder_settings WHERE id=1').fetchone())
        active_tasks = {int(t['id']):t for t in tasks if t['status']!='Completed'}
        valid_blocks = {int(b['id']):b for b in blocks}
        cancelled = 0
        for record in stored:
            if record['status'] not in ACTIVE:
                continue
            task = active_tasks.get(record['task_id'])
            target = _dt(record['target_at'])
            invalid = (task is None)
            if record['kind'] == 'Deadline':
                invalid = invalid or (task is not None and _dt(task['deadline']) != target)
                invalid = invalid or (now > target + timedelta(hours=24))
                # early reminders switched off after they were created
                invalid = invalid or (int(record['lead_minutes']) in EARLY_DEADLINE_LEADS
                                      and not settings.get('early_deadline_reminders', 0))
            else:
                block = valid_blocks.get(record['study_block_id'])
                invalid = invalid or block is None or (block is not None and
                    (_dt(block['start_at']) != target or now >= _dt(block['end_at'])))
            if invalid:
                conn.execute('''UPDATE reminders SET status='Cancelled',updated_at=? WHERE id=?''',
                             (utc_stamp(),record['id']))
                cancelled += 1
        # Re-read after cancellation so prior actions and active rows prevent
        # new catch-up events for a target already handled in an earlier run.
        stored = rows_to_dicts(conn.execute('SELECT * FROM reminders').fetchall())
        candidates = _candidates(tasks, blocks, stored, settings, now)
        added = 0
        stamp = utc_stamp()
        for c in candidates:
            cur = conn.execute('''INSERT OR IGNORE INTO reminders
                (event_key,task_id,study_block_id,kind,task_title,target_at,
                scheduled_at,lead_minutes,priority_level,explanation,
                status,created_at,updated_at)
                VALUES (:event_key,:task_id,:study_block_id,:kind,:task_title,:target_at,
                :scheduled_at,:lead_minutes,:priority_level,:explanation,
                'Pending',:created_at,:updated_at)''',{**c,'created_at':stamp,'updated_at':stamp})
            added += cur.rowcount
    return {'created':added,'cancelled':cancelled}


def list_reminders(*, status: str = 'All', path: str | Path | None = None) -> list[dict]:
    allowed = {'All','Pending','Snoozed','Acknowledged','Dismissed','Cancelled'}
    if status not in allowed:
        raise ValueError('Invalid reminder status filter.')
    with db_connection(path) as conn:
        if status == 'All':
            query = 'SELECT * FROM reminders ORDER BY scheduled_at ASC,id ASC'
            return rows_to_dicts(conn.execute(query).fetchall())
        return rows_to_dicts(conn.execute(
            'SELECT * FROM reminders WHERE status=? ORDER BY scheduled_at ASC,id ASC',
            (status,)).fetchall())


def due_reminders(*, now: datetime, path: str | Path | None = None) -> list[dict]:
    now = _dt(now)
    settings = get_reminder_settings(path=path)
    if not settings['enabled'] or is_quiet_hour(now,settings):
        return []
    rows = list_reminders(path=path)
    active = [r for r in rows if r['status'] in ACTIVE
              and _dt(r['scheduled_at']) <= now
              and (r['kind']=='Deadline' and now <= _dt(r['target_at']) + timedelta(hours=24)
                   or r['kind']=='Study session' and now <= _dt(r['target_at']) + timedelta(minutes=15))]
    return sorted(active,key=lambda r:(r['priority_level']!='High',r['priority_level']!='Medium',r['scheduled_at'],r['id']))


def respond_to_reminder(reminder_id: int, *, action: str, now: datetime,
                        snooze_minutes: int | None = None,
                        path: str | Path | None = None) -> None:
    now = _dt(now)
    if action not in ('Acknowledge','Dismiss','Snooze'):
        raise ValueError('Invalid reminder action.')
    if action=='Snooze' and (type(snooze_minutes) is not int or snooze_minutes not in SNOOZE_OPTIONS):
        raise ValueError('Snooze time must be 5, 15, 30 or 60 minutes.')
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        settings=dict(conn.execute('SELECT * FROM reminder_settings WHERE id=1').fetchone())
        if not settings['enabled'] or is_quiet_hour(now,settings):
            raise ValueError('Reminders cannot be handled while disabled or during quiet hours.')
        row=conn.execute('SELECT * FROM reminders WHERE id=?',(reminder_id,)).fetchone()
        if row is None:
            raise LookupError('Reminder not found.')
        if row['status'] not in ACTIVE:
            raise ValueError('Reminder is no longer active.')
        if _dt(row['scheduled_at'])>now:
            raise ValueError('Reminder is not due yet.')
        stamp=utc_stamp()
        if action=='Snooze':
            until=now+timedelta(minutes=snooze_minutes)
            if until>=_dt(row['target_at']):
                raise ValueError('Choose a shorter snooze; the event or deadline occurs sooner.')
            conn.execute('''UPDATE reminders SET status='Snoozed',scheduled_at=?,
                snooze_count=snooze_count+1,responded_at=?,updated_at=? WHERE id=?''',
                (until.isoformat(timespec='minutes'),now.isoformat(timespec='minutes'),stamp,reminder_id))
        else:
            state='Acknowledged' if action=='Acknowledge' else 'Dismissed'
            conn.execute('''UPDATE reminders SET status=?,responded_at=?,updated_at=? WHERE id=?''',
                         (state,now.isoformat(timespec='minutes'),stamp,reminder_id))
