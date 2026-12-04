"""Read-only cross-module integrity audit, SUS scoring and real questionnaire analysis.

This module NEVER modifies student records. Synthetic benchmark data lives in a
separate temporary SQLite database. All times use naive MYT timestamps, like the rest
of the application. A passing self-check is not a substitute for usability testing.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, stdev
from typing import Mapping, Sequence

from src.storage import db_connection
from src.task_service import list_tasks, calculate_metrics
from src.event_service import list_events
from src.preference_service import get_preferences
from src.priority_service import rank_tasks
from src.scheduling_service import list_study_blocks
from src.reminder_service import list_reminders

SUS_COLUMNS = tuple(f'SUS{i}' for i in range(1, 11))
EVALUATION_OPTIONAL = (
    'participant_code', 'task_success_pct', 'usefulness_1to5',
    'confidence_before_1to5', 'confidence_after_1to5', 'feedback'
)


def _now(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is not None:
        raise ValueError('Use a timezone-naive local datetime (Asia/Kuala_Lumpur).')
    return value


def sus_score(answers: Sequence[int]) -> float:
    """System Usability Scale: 10 alternating items on a 1–5 Likert scale."""
    if len(answers) != 10 or any(type(v) is not int or v < 1 or v > 5 for v in answers):
        raise ValueError('SUS requires exactly ten integer answers, each from 1 to 5.')
    total = sum((answer - 1) if i % 2 == 0 else (5 - answer)
                for i, answer in enumerate(answers))
    return total * 2.5


def _optional_rating(row: Mapping, name: str, low: float, high: float) -> float | None:
    raw = str(row.get(name) or '').strip()
    if not raw:
        return None
    try:
        v = float(raw)
    except ValueError as e:
        raise ValueError(f'{name} must be a number or blank.') from e
    if not low <= v <= high:
        raise ValueError(f'{name} must be between {low} and {high}.')
    return v


def analyze_sus_responses(rows: Sequence[Mapping]) -> dict:
    """Compute only descriptive aggregates from actual user-submitted responses.

    No personal names or free-text responses appear in the returned summary.
    Requires at least one completed survey, but n<10 must be interpreted cautiously.
    """
    if not rows:
        raise ValueError('No participant responses provided. Do not invent user results.')
    scores = []
    success, usefulness, before, after, paired_differences = [], [], [], [], []
    for idx, row in enumerate(rows, 1):
        try:
            answers = [int(str(row.get(k, '')).strip()) for k in SUS_COLUMNS]
            scores.append(sus_score(answers))
            before_val, after_val = None, None
            for key, bucket, lower, upper in (
                ('task_success_pct', success, 0, 100),
                ('usefulness_1to5', usefulness, 1, 5),
                ('confidence_before_1to5', before, 1, 5),
                ('confidence_after_1to5', after, 1, 5),
            ):
                value = _optional_rating(row, key, lower, upper)
                if value is not None:
                    bucket.append(value)
                if key == 'confidence_before_1to5':
                    before_val = value
                if key == 'confidence_after_1to5':
                    after_val = value
            if before_val is not None and after_val is not None:
                paired_differences.append(after_val - before_val)
        except (ValueError, TypeError) as exc:
            raise ValueError(f'Invalid response in row {idx}: {exc}') from exc
    mean_or_none = lambda values: round(mean(values), 2) if values else None
    return {
        'source': 'ACTUAL USER RESPONSES PROVIDED IN CSV — not synthetic',
        'participants': len(scores),
        'sus_mean': round(mean(scores), 2),
        'sus_median': sorted(scores)[len(scores)//2] if len(scores)%2 else
                      (sorted(scores)[len(scores)//2-1]+sorted(scores)[len(scores)//2])/2,
        'sus_min': min(scores), 'sus_max': max(scores),
        'sus_sample_sd': round(stdev(scores), 2) if len(scores) > 1 else None,
        'task_success_mean_pct': mean_or_none(success),
        'usefulness_mean_1to5': mean_or_none(usefulness),
        'confidence_before_mean_1to5': mean_or_none(before),
        'confidence_after_mean_1to5': mean_or_none(after),
        'confidence_mean_difference': round(mean(paired_differences), 2) if paired_differences else None,
        'confidence_paired_n': len(paired_differences),
        'interpretation_warning': 'Descriptive pilot findings only; do not infer causality or academic-grade improvements.'
    }


def read_only_audit(*, now: datetime, path: str | Path | None = None) -> dict:
    """Safe audit of database/data invariants and integration consistency.

    No reminder syncing, edits, remote model calls or new test records.
    A 'PASS' means the audited invariant held at the instant sampled, NOT that
    the whole system, UI, or learning outcomes were validated.
    """
    now = _now(now)
    tasks = list_tasks(path=path)
    events = list_events(path=path)
    blocks = list_study_blocks(path=path)
    reminders = list_reminders(path=path)
    prefs = get_preferences(path=path)
    scores = rank_tasks(tasks, now=now)
    metrics = calculate_metrics(tasks, now=now)
    issues = []
    checks = []

    def record(key: str, label: str, hits: Sequence[str], message: str = '') -> None:
        checks.append({'test_id':key, 'check':label,
                       'status':'PASS' if not hits else 'FAIL',
                       'issue_count':len(hits), 'detail': message if not hits else '; '.join(hits[:5])})
        issues.extend(f'{key}: {x}' for x in hits)

    with db_connection(path) as conn:
        fk = conn.execute('PRAGMA foreign_key_check').fetchall()
    record('SYS01','Database referential integrity',
           [f'foreign-key violation in {r[0]} row {r[1]}' for r in fk],
           'No foreign-key violations')

    bad_rankings = [f'task #{r["id"]} invalid score or level' for r in scores
                    if r['status'] != 'Completed' and not (
                         isinstance(r['priority_score'], (int, float)) and
                         0 <= r['priority_score'] <= 100 and
                         r['priority_level'] in ('High','Medium','Low'))]
    record('SYS02','Priority score validity',bad_rankings,'All scores 0–100 with valid category')
    bad_status = [f'task #{r["id"]} retained in active prioritization'
                  for r in scores if r['status']=='Completed' and r.get('priority_level') not in ('Completed',)]
    # Existing implementation may rank completed tasks but label them Completed.
    record('SYS03','Completed-task priority category',bad_status,
           'Completed tasks are labelled Completed, not actively prioritized')

    future = [b for b in blocks if datetime.fromisoformat(b['end_at']) > now]
    bad_intervals = []
    for b in future:
        start, end = datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at'])
        deadline = datetime.fromisoformat(b['deadline'])
        if end <= start or end > deadline:
            bad_intervals.append(f'block #{b["id"]} outside deadline/duration')
        if b['status']=='Completed':
            bad_intervals.append(f'block #{b["id"]} belongs to completed task')
        if not (prefs['study_start'] <= start.strftime('%H:%M')
                and end.strftime('%H:%M') <= prefs['study_end'] and start.date()==end.date()):
            bad_intervals.append(f'block #{b["id"]} outside preferences')
        for event in events:
            s, e = datetime.fromisoformat(event['start_at']),datetime.fromisoformat(event['end_at'])
            if start < e and end > s:
                bad_intervals.append(f'block #{b["id"]} conflicts with fixed event #{event["id"]}')
    record('SYS04','Future study blocks respect deadlines, preferences and fixed events',
           bad_intervals, 'No invalid future study blocks found')

    bad_overlap=[]
    buffer=timedelta(minutes=int(prefs['break_minutes']))
    sorted_future=sorted(future,key=lambda b:b['start_at'])
    for idx, b in enumerate(sorted_future):
        a,e=datetime.fromisoformat(b['start_at']),datetime.fromisoformat(b['end_at'])
        for later in sorted_future[idx+1:]:
            c,d=datetime.fromisoformat(later['start_at']),datetime.fromisoformat(later['end_at'])
            if c >= e+buffer:
                break
            if a < d+buffer and e+buffer > c:
                bad_overlap.append(f'block #{b["id"]} and #{later["id"]} overlap required break')
    record('SYS05','Future study block conflict and break check',bad_overlap,
           'No overlap or missing study-break buffers')

    future_minutes=Counter()
    for b in future:
        future_minutes[int(b['task_id'])]+=int((datetime.fromisoformat(b['end_at'])-datetime.fromisoformat(b['start_at'])).total_seconds()//60)
    excess=[f'task #{t["id"]} overbooked' for t in tasks
            if future_minutes[t['id']]>t['estimated_minutes']]
    record('SYS06','Future allocated time does not exceed task estimates',excess,
           'All future task blocks fit the task estimates')

    bad_reminders=[]
    by_task={t['id']:t for t in tasks}
    by_block={b['id']:b for b in blocks}
    for r in reminders:
        if r['status'] not in ('Pending','Snoozed'):
            continue
        related=by_task.get(r['task_id'])
        # Only flag invalid active references; sync_reminders() reconciles these on app start.
        if related is None or related['status']=='Completed':
            bad_reminders.append(f'reminder #{r["id"]} refers to missing/completed task')
        if r['kind']=='Study session' and r['study_block_id'] not in by_block:
            bad_reminders.append(f'reminder #{r["id"]} refers to missing study session')
    record('SYS07','Active reminder references',bad_reminders,
           'Active reminders point to available tasks/sessions')

    return {'audit_time_myt':now.isoformat(timespec='minutes'),
            'scope':'READ-ONLY data integrity snapshot; no UI/API/user effectiveness validation',
            'summary':{**metrics,'fixed_events':len(events),'study_blocks':len(blocks),
                       'reminder_records':len(reminders),
                       'checks_passed':sum(r['status']=='PASS' for r in checks),
                       'checks_total':len(checks)},
            'checks':checks,'issues':issues}
