"""Productivity-effectiveness indicators (RO3; CP1 Table 5 "Effectiveness").

Indicators are derived only from the student's own local records and the
non-sensitive activity log. They describe how the prototype is being used
(completion, on-time rate, plan coverage, recommendation acceptance, reminder
responses, chatbot response time). They are NOT evidence of improved grades and
should be interpreted together with the user study (SUS and feedback).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

from src.event_service import list_events
from src.reminder_service import list_reminders
from src.scheduling_service import list_study_blocks
from src.storage import checked_local, list_activity, stamp_to_local
from src.task_service import list_tasks


def _pct(numerator: float, denominator: float) -> float | None:
    return round(100.0 * numerator / denominator, 1) if denominator else None


def _minutes(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() // 60))


def productivity_insights(*, now: datetime | None = None, days: int = 7,
                          path: str | Path | None = None) -> dict:
    now = checked_local(now)
    if type(days) is not int or not 1 <= days <= 31:
        raise ValueError('Insight window must be 1–31 days.')
    tasks = list_tasks(path=path)
    blocks = list_study_blocks(path=path)
    events = list_events(path=path)
    reminders = list_reminders(path=path)
    activity = list_activity(path=path)
    horizon = now + timedelta(days=days)

    completed = [t for t in tasks if t['status'] == 'Completed']
    timed = [(t, stamp_to_local(t['completed_at'])) for t in completed if t['completed_at']]
    on_time = [t for t, done in timed if done <= datetime.fromisoformat(t['deadline'])]
    open_tasks = [t for t in tasks if t['status'] != 'Completed']
    overdue = [t for t in open_tasks if datetime.fromisoformat(t['deadline']) < now]
    due_soon = [t for t in open_tasks if now <= datetime.fromisoformat(t['deadline']) <= horizon]

    future_by_task: dict[int, int] = {}
    daily: dict[str, dict] = {}
    for offset in range(days):
        day = (now + timedelta(days=offset)).date().isoformat()
        daily[day] = {'date': day, 'planned_minutes': 0, 'fixed_event_minutes': 0, 'deadlines': 0}
    for b in blocks:
        start, end = datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at'])
        if end <= now or b['status'] == 'Completed':
            continue
        future_by_task[int(b['task_id'])] = future_by_task.get(int(b['task_id']), 0) + _minutes(max(start, now), end)
        key = start.date().isoformat()
        if key in daily:
            daily[key]['planned_minutes'] += _minutes(max(start, now), end)
    for e in events:
        start, end = datetime.fromisoformat(e['start_at']), datetime.fromisoformat(e['end_at'])
        key = start.date().isoformat()
        if end > now and key in daily:
            daily[key]['fixed_event_minutes'] += _minutes(max(start, now), end)
    for t in due_soon:
        key = datetime.fromisoformat(t['deadline']).date().isoformat()
        if key in daily:
            daily[key]['deadlines'] += 1

    workload = sum(int(t['estimated_minutes']) for t in due_soon)
    covered = sum(min(future_by_task.get(int(t['id']), 0), int(t['estimated_minutes'])) for t in due_soon)

    conflicts = 0
    for b in blocks:
        start, end = datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at'])
        if end <= now:
            continue
        for e in events:
            if start < datetime.fromisoformat(e['end_at']) and end > datetime.fromisoformat(e['start_at']):
                conflicts += 1

    saved = [a for a in activity if a['event_type'] == 'schedule_saved'
             and isinstance(a['detail'].get('proposed_blocks'), int)]
    proposed_total = sum(a['detail']['proposed_blocks'] for a in saved)
    accepted_total = sum(int(a['detail'].get('accepted_blocks') or 0) for a in saved)
    edited_total = sum(int(a['detail'].get('edited_blocks') or 0) for a in saved)

    acknowledged = sum(r['status'] == 'Acknowledged' for r in reminders)
    dismissed = sum(r['status'] == 'Dismissed' for r in reminders)
    snoozes = sum(int(r['snooze_count']) for r in reminders)

    chats = [a for a in activity if a['event_type'] == 'chat_answered']
    chat_ms = [float(a['detail'].get('elapsed_ms', 0)) for a in chats]
    failures = sum(a['detail'].get('mode') == 'offline_fallback' for a in chats)
    live_attempts = sum(a['detail'].get('mode') in ('llm', 'offline_fallback') for a in chats)

    return {
        'reference_time_myt': now.isoformat(timespec='minutes'),
        'window_days': days,
        'tasks': {
            'total': len(tasks), 'open': len(open_tasks), 'completed': len(completed),
            'overdue_open': len(overdue), 'due_in_window': len(due_soon),
            'completion_rate_pct': _pct(len(completed), len(tasks)),
            'on_time_completion_rate_pct': _pct(len(on_time), len(timed)),
        },
        'planning': {
            'workload_due_in_window_minutes': workload,
            'planned_minutes_for_that_workload': covered,
            'plan_coverage_pct': _pct(covered, workload),
            'future_schedule_conflicts': conflicts,
            'schedules_generated': sum(a['event_type'] == 'schedule_generated' for a in activity),
            'plans_saved': len(saved),   # version 1.4
            'sessions_marked_done': sum(a['event_type'] == 'block_completed' for a in activity),
            'recommended_blocks_shown': proposed_total,
            'recommended_blocks_accepted': accepted_total,
            'recommended_blocks_edited_before_saving': edited_total,
            'recommendation_acceptance_rate_pct': _pct(accepted_total, proposed_total),
            'sessions_rescheduled': sum(a['event_type'] == 'block_rescheduled' for a in activity),
            'sessions_deleted': sum(a['event_type'] == 'block_deleted' for a in activity),
        },
        'reminders': {
            'acknowledged': acknowledged, 'dismissed': dismissed, 'snoozes': snoozes,
            'pending': sum(r['status'] in ('Pending', 'Snoozed') for r in reminders),
            'acceptance_rate_pct': _pct(acknowledged, acknowledged + dismissed),
        },
        'chatbot': {
            'questions_answered': len(chats),
            'mean_response_ms': round(mean(chat_ms), 2) if chat_ms else None,
            'live_llm_answers': sum(a['detail'].get('mode') == 'llm' for a in chats),
            'live_failure_rate_pct': _pct(failures, live_attempts),
        },
        'daily': list(daily.values()),
        'note': 'Descriptive usage indicators from local data; not evidence of academic outcomes.',
    }
