"""Explainable intelligent task prioritisation (FR2).

This is a *deterministic, knowledge-based weighted scoring model*, not a trained ML
model. All task deadlines and ``now`` values use local naive MYT time. Scores are
recomputed from current task data, so no extra database columns are needed.

See docs/ALGORITHMS.md for the formula, assumptions and limitations.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from typing import Mapping, Sequence

# Explicit, inspectable design choices. The sum is not forced to one because
# time_required is a small *penalty*, not another positive benefit.
WEIGHTS = {
    'urgency': 0.55,
    'importance': 0.25,
    'deadline_congestion': 0.12,
    'difficulty': 0.08,
    'time_required': -0.02,
}
HIGH_THRESHOLD = 55.0
MEDIUM_THRESHOLD = 30.0
CONGESTION_WINDOW_HOURS = 48
MAX_NEARBY_DEADLINES = 5


def _local_naive(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is not None:
        raise ValueError('Use a local naive datetime for priority calculation.')
    return value


def _deadline(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError('Task has an invalid ISO deadline.') from exc
    return _local_naive(parsed)


def urgency_from_hours(hours_left: float) -> float:
    """Return urgency 0..100, decreasing with time to deadline.

    Buckets are intentionally understandable rather than black-box ML.
    Overdue / <=24h: 100; 48h: 90; 72h: 80; 7d: 35; 30d: 0.
    """
    if hours_left <= 24.0:
        return 100.0
    if hours_left <= 48.0:
        return 100.0 - (hours_left - 24.0) * (10.0 / 24.0)
    if hours_left <= 72.0:
        return 90.0 - (hours_left - 48.0) * (10.0 / 24.0)
    if hours_left <= 168.0:
        return 80.0 - (hours_left - 72.0) * (45.0 / 96.0)
    if hours_left <= 720.0:
        return 35.0 * (720.0 - hours_left) / (720.0 - 168.0)
    return 0.0


def _details_for_task(task: Mapping, tasks: Sequence[Mapping], now: datetime,
                      *, open_deadlines: Sequence[datetime] | None = None) -> dict:
    deadline = _deadline(task['deadline'])
    hours_left = (deadline - now).total_seconds() / 3600.0

    # Only other incomplete tasks contribute, and only when their deadline
    # is within 48 hours either side of this task's deadline.
    if open_deadlines is None:
        competing = sum(
            1 for other in tasks
            if other['id'] != task['id']
            and other['status'] != 'Completed'
            and abs((_deadline(other['deadline']) - deadline).total_seconds())
            <= CONGESTION_WINDOW_HOURS * 3600.0
        )
    else:
        # Same count in O(log n): binary search in the sorted deadlines of all open
        # tasks (inclusive ±48 h window), minus the task itself (CP2 performance fix).
        window = timedelta(hours=CONGESTION_WINDOW_HOURS)
        competing = (bisect_right(open_deadlines, deadline + window)
                     - bisect_left(open_deadlines, deadline - window) - 1)

    importance = int(task['importance'])
    difficulty = int(task['difficulty'])
    minutes = int(task['estimated_minutes'])
    if not 1 <= importance <= 5 or not 1 <= difficulty <= 5 or not 15 <= minutes <= 1440:
        raise ValueError('Task importance/difficulty/duration is out of allowed range.')

    factors = {
        'urgency': urgency_from_hours(hours_left),
        'importance': (importance - 1) / 4.0 * 100.0,
        'deadline_congestion': min(competing, MAX_NEARBY_DEADLINES) / MAX_NEARBY_DEADLINES * 100.0,
        'difficulty': (difficulty - 1) / 4.0 * 100.0,
        'time_required': (minutes - 15) / (1440 - 15) * 100.0,
    }
    contributions = {key: factors[key] * WEIGHTS[key] for key in WEIGHTS}
    score = max(0.0, min(100.0, sum(contributions.values())))
    level = ('High' if score >= HIGH_THRESHOLD
             else 'Medium' if score >= MEDIUM_THRESHOLD else 'Low')
    if hours_left < 0:
        due_text = f"Overdue by {abs(hours_left):.1f} hours"
    elif hours_left < 1:
        due_text = 'Due in less than 1 hour'
    else:
        due_text = f'Due in {hours_left:.1f} hours'
    description = (
        f"{due_text}; importance {importance}/5; difficulty {difficulty}/5; "
        f"{competing} other open deadline(s) within ±48 hours; "
        f"estimated {minutes} minutes."
    )
    return {
        'priority_score': round(score, 1),
        'priority_level': level,
        'priority_reason': description,
        'priority_factors': {k: round(v, 1) for k, v in factors.items()},
        'priority_contributions': {k: round(v, 2) for k, v in contributions.items()},
        'nearby_deadlines': competing,
    }


def rank_tasks(tasks: Sequence[Mapping], *, now: datetime) -> list[dict]:
    """Sort open tasks by descending score; completed tasks always appear last.

    Does not alter the input records, does not touch the DB, and is deterministic
    for the same tasks and reference time. Ties: earlier deadline, then task ID.
    """
    _local_naive(now)
    records = [dict(t) for t in tasks]
    open_deadlines = sorted(_deadline(t['deadline']) for t in records if t['status'] != 'Completed')
    enriched: list[dict] = []
    for task in records:
        if task['status'] == 'Completed':
            enriched.append({
                **task, 'priority_score': None, 'priority_level': 'Completed',
                'priority_reason': 'Completed tasks are excluded from active recommendations.',
                'priority_factors': {}, 'priority_contributions': {}, 'nearby_deadlines': 0,
            })
        else:
            enriched.append({**task, **_details_for_task(task, records, now, open_deadlines=open_deadlines)})
    enriched.sort(key=lambda t: (
        t['status'] == 'Completed',
        -(t['priority_score'] if t['priority_score'] is not None else -1.0),
        t['deadline'], t['id'],
    ))
    return enriched
