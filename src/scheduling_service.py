"""Personalised, constraint-based study-block recommendation and persistence (FR4).

Time model: timezone-naive Asia/Kuala_Lumpur (MYT) timestamps throughout.
No machine-learning optimiser is claimed. The engine is a deadline-aware greedy
heuristic that consumes the explainable priority scores (FR2) and respects hard
constraints (study window, fixed events, saved sessions plus break buffers,
deadlines, task duration). Three orderings are available:

* ``priority`` – highest priority score first (the original planner behaviour);
* ``deadline`` – earliest deadline first (EDF), priority score as tie-breaker;
* ``auto``     – keep the priority plan unless EDF leaves strictly less required
                 study time unscheduled (used by the application).
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, time, timedelta
from math import ceil
from pathlib import Path
from typing import Mapping, Sequence

from src.priority_service import rank_tasks
from src.task_service import activity_of
from src.storage import (checked_local, db_connection, log_activity, rows_to_dicts,
                         utc_stamp)

STEP_MINUTES = 15
MAX_HORIZON_DAYS = 14
MIN_CHUNK_MINUTES = 15
STRATEGIES = ('priority', 'deadline', 'auto')
STRATEGY_LABELS = {
    'priority': 'Priority-first',
    'deadline': 'Earliest-deadline-first',
}


# Default longest continuous study block offered in the interface and by the chatbot. Lowered from 90 to
# 60 minutes after the requirement survey (December 2026), where 77% preferred sessions of 45-60 minutes.
DEFAULT_BLOCK_MINUTES = 60
# Version 1.4 (feature review by a second reviewer, December 2026):
# * a daily study limit (preference ``max_daily_minutes``, 0 = no limit) so one day is not packed with study;
# * while a daily limit is set, a first pass places at most SPREAD_TASK_MINUTES of one task per day, so long
#   tasks are spread over several days; a second pass fills what is still missing before the deadline;
# * the EXAM_SITTING_MINUTES after an unfinished exam's deadline (the exam time) are kept free of study.
SPREAD_TASK_MINUTES = 120
EXAM_SITTING_MINUTES = 120
# Version 1.9 (developer testing, 8 December 2026): study straight after a class is not realistic (walking back,
# a short rest), so the planner keeps a gap before and after every fixed event (preference ``event_gap_minutes``).
DEFAULT_EVENT_GAP_MINUTES = 15


def event_gap(prefs: Mapping) -> int:
    """Minutes kept free before and after each fixed event (and exam sitting)."""
    value = prefs.get('event_gap_minutes')
    return DEFAULT_EVENT_GAP_MINUTES if value is None else int(value)


def daily_limit(prefs: Mapping) -> int | None:
    """Most planned study minutes per day, or None when there is no limit."""
    value = int(prefs.get('max_daily_minutes') or 0)
    return value if value > 0 else None


def _dt(value) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.replace(' ', 'T'))
        except ValueError as exc:
            raise ValueError('Use valid local timestamps, e.g. 2026-12-01 14:00.') from exc
    else:
        raise ValueError('Provide a valid datetime.')
    if result.tzinfo is not None:
        raise ValueError('Datetime must be local and timezone-naive (MYT).')
    return result


def _clock(value: str) -> time:
    try:
        return time.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError('Invalid study preference clock time.') from exc


def _quarter_ceil(value: datetime) -> datetime:
    midnight = datetime.combine(value.date(), time.min)
    mins = (value - midnight).total_seconds() / 60
    units = (ceil(mins) + STEP_MINUTES - 1) // STEP_MINUTES
    return midnight + timedelta(minutes=units * STEP_MINUTES)


def _period(item: Mapping, start_key: str = 'start_at', end_key: str = 'end_at'):
    return _dt(item[start_key]), _dt(item[end_key])


def _duration_minutes(start: datetime, end: datetime) -> int:
    delta = (end - start).total_seconds() / 60.0
    if delta <= 0 or int(delta) != delta:
        raise ValueError('Study block requires positive whole-minute duration.')
    return int(delta)


def _busy_status(start: datetime, end: datetime, fixed: Sequence[Mapping],
                 study: Sequence[Mapping], break_minutes: int, event_gap_minutes: int = 0) -> bool:
    gap = timedelta(minutes=event_gap_minutes)
    for event in fixed:
        a, b = _period(event)
        if start < b + gap and end > a - gap:
            return True
    buffer = timedelta(minutes=break_minutes)
    for block in study:
        a, b = _period(block)
        if start < b + buffer and end > a - buffer:
            return True
    return False


class _BusyTimeline:
    """Busy time (fixed events, plus study blocks widened by the break buffer) parsed
    once and merged into sorted, disjoint half-open intervals.

    Equivalent to scanning every event and block for each candidate start time, but
    each query is a binary search (CP2 performance fix; results are unchanged).
    """

    def __init__(self, fixed: Sequence[Mapping], study: Sequence[Mapping], break_minutes: int,
                 event_gap_minutes: int = 0):
        self.gap = timedelta(minutes=break_minutes)
        around = timedelta(minutes=event_gap_minutes)
        self.raw = [(a - around, b + around) for a, b in (_period(e) for e in fixed)]
        self.raw += [(a - self.gap, b + self.gap) for a, b in (_period(s) for s in study)]
        self._merge()

    def add_block(self, start: datetime, end: datetime) -> None:
        self.raw.append((start - self.gap, end + self.gap))
        self._merge()

    def _merge(self) -> None:
        merged: list[list[datetime]] = []
        for a, b in sorted(self.raw):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        self.starts = [m[0] for m in merged]
        self.ends = [m[1] for m in merged]

    def status(self, candidate: datetime, limit: datetime):
        """Return (blocked_until, free_until) for a candidate start time."""
        i = bisect_right(self.starts, candidate) - 1
        if i >= 0 and candidate < self.ends[i]:
            return self.ends[i], candidate
        following = self.starts[i + 1] if i + 1 < len(self.starts) else limit
        return None, min(limit, following)


def study_day_set(prefs: Mapping) -> set[int]:
    """Weekdays (0 = Monday) the student studies on; all days when the preference is absent (version 1.3)."""
    raw = str(prefs.get('study_days') or '0123456')
    return {int(c) for c in raw if c in '0123456'} or set(range(7))


def _next_block(*, now: datetime, deadline: datetime, days: int, prefs: Mapping,
                timeline: _BusyTimeline, remaining_minutes: int, max_block_minutes: int,
                day_room=None):
    """Find the earliest legal slot; returns (start, end) or None.

    Only single-day study blocks are generated on a 15-minute grid. A block may be
    shorter than 15 minutes only for the final remainder of a task. ``day_room(day)``
    (optional) gives the study minutes still allowed on that day (version 1.4).
    """
    study_start = _clock(prefs['study_start'])
    study_end = _clock(prefs['study_end'])
    horizon = now + timedelta(days=days)
    end_limit = min(horizon, deadline)
    step = timedelta(minutes=STEP_MINUTES)
    candidate_day = now.date()
    study_days = study_day_set(prefs)
    while candidate_day <= end_limit.date():
        room = day_room(candidate_day) if day_room else remaining_minutes
        if candidate_day.weekday() not in study_days or room < min(MIN_CHUNK_MINUTES, remaining_minutes):
            candidate_day += timedelta(days=1)
            continue
        window_start = datetime.combine(candidate_day, study_start)
        window_end = min(datetime.combine(candidate_day, study_end), end_limit)
        candidate = _quarter_ceil(max(window_start, now))
        while candidate < window_end:
            blocked_until, free_until = timeline.status(candidate, window_end)
            if blocked_until is not None:
                # Every grid point before the end of this busy interval is also busy.
                candidate = max(candidate + step, _quarter_ceil(blocked_until))
                continue
            available = int((free_until - candidate).total_seconds() / 60)
            wanted = min(max_block_minutes, remaining_minutes, available, room)
            if wanted >= MIN_CHUNK_MINUTES or (remaining_minutes < MIN_CHUNK_MINUTES and wanted >= remaining_minutes):
                length = wanted
                if wanted != remaining_minutes:
                    length = (wanted // STEP_MINUTES) * STEP_MINUTES
                if length > 0:
                    return candidate, candidate + timedelta(minutes=length)
            candidate += step
        candidate_day += timedelta(days=1)
    return None


def _allocate(order: Sequence[Mapping], *, now: datetime, days: int, preferences: Mapping,
              events: Sequence[Mapping], existing_blocks: Sequence[Mapping],
              existing_minutes: Mapping[int, int], max_block_minutes: int):
    """Greedy allocation of study blocks in the given task order."""
    timeline = _BusyTimeline(events, existing_blocks, int(preferences['break_minutes']), event_gap(preferences))
    limit = daily_limit(preferences)
    day_used: dict = {}        # planned study minutes per day (saved and proposed)
    task_day_used: dict = {}   # planned minutes per (task, day)
    for block in existing_blocks:
        a, b = _period(block)
        day_used[a.date()] = day_used.get(a.date(), 0) + _duration_minutes(a, b)
        key = (int(block['task_id']), a.date())
        task_day_used[key] = task_day_used.get(key, 0) + _duration_minutes(a, b)
    proposed: list[dict] = []
    unscheduled: list[dict] = []
    for task in order:
        task_id = int(task['id'])
        needed = max(0, int(task['estimated_minutes']) - existing_minutes.get(task_id, 0))
        if needed == 0:
            continue
        deadline = _dt(task['deadline'])
        if deadline <= now:
            unscheduled.append({'task_id': task_id, 'title': task['title'],
                                'remaining_minutes': needed, 'reason': 'Deadline has already passed.'})
            continue
        # With a daily limit, first spread the task (at most SPREAD_TASK_MINUTES of it per day), then fill
        # whatever is still missing before the deadline.
        for spread in ((True, False) if limit else (False,)):
            def room(day, _spread=spread, _tid=task_id):
                left = (limit - day_used.get(day, 0)) if limit else needed
                if _spread:
                    left = min(left, SPREAD_TASK_MINUTES - task_day_used.get((_tid, day), 0))
                return max(0, left)
            while needed > 0:
                slot = _next_block(now=now, deadline=deadline, days=days, prefs=preferences,
                                   timeline=timeline, remaining_minutes=needed,
                                   max_block_minutes=max_block_minutes, day_room=room)
                if slot is None:
                    break
                a, b = slot
                block = {'task_id': task_id, 'task_title': task['title'],
                         'activity': activity_of(task.get('category'), task['title']),
                         'priority_level': task['priority_level'],
                         'priority_score': task['priority_score'],
                         'start_at': a.isoformat(timespec='minutes'),
                         'end_at': b.isoformat(timespec='minutes'),
                         'duration_minutes': _duration_minutes(a, b)}
                proposed.append(block)
                timeline.add_block(a, b)
                needed -= block['duration_minutes']
                day_used[a.date()] = day_used.get(a.date(), 0) + block['duration_minutes']
                task_day_used[(task_id, a.date())] = (task_day_used.get((task_id, a.date()), 0)
                                                      + block['duration_minutes'])
            if needed == 0:
                break
        if needed:
            reason = 'Not enough available study time before deadline or horizon end.'
            if limit:
                reason = ('Not enough available study time before the deadline or horizon end within your daily '
                          f'study limit ({limit // 60} h {limit % 60:02d} min).').replace(' h 00 min', ' h')
            unscheduled.append({'task_id': task_id, 'title': task['title'],
                                'remaining_minutes': needed, 'reason': reason})
    return proposed, unscheduled


def exam_sittings(tasks: Sequence[Mapping], now: datetime) -> list[dict]:
    """Busy periods for unfinished exams: the exam time (deadline) plus EXAM_SITTING_MINUTES (version 1.4)."""
    result = []
    for task in tasks:
        if task.get('category') == 'Exam' and task.get('status') != 'Completed':
            start = _dt(task['deadline'])
            if start + timedelta(minutes=EXAM_SITTING_MINUTES) > now:
                end = start + timedelta(minutes=EXAM_SITTING_MINUTES)
                result.append({'title': f"Exam: {task['title']}", 'start_at': start.isoformat(timespec='minutes'),
                               'end_at': end.isoformat(timespec='minutes')})
    return result


def generate_schedule(*, tasks: Sequence[Mapping], events: Sequence[Mapping],
                      preferences: Mapping, existing_blocks: Sequence[Mapping],
                      now: datetime, days: int = 7, max_block_minutes: int = 90,
                      strategy: str = 'priority') -> dict:
    """Pure scheduling preview (no database writes).

    The heuristic can leave work unscheduled when capacity or deadlines conflict;
    it does not promise a globally optimal schedule.
    """
    now = _dt(now)
    if type(days) is not int or not 1 <= days <= MAX_HORIZON_DAYS:
        raise ValueError('Planning horizon must be 1–14 days.')
    if type(max_block_minutes) is not int or not 15 <= max_block_minutes <= 240:
        raise ValueError('Block length must be 15–240 minutes.')
    if strategy not in STRATEGIES:
        raise ValueError('Strategy must be priority, deadline or auto.')
    if not (0 <= int(preferences['break_minutes']) <= 120 and 0 <= event_gap(preferences) <= 120
            and _clock(preferences['study_start']) < _clock(preferences['study_end'])):
        raise ValueError('Invalid study preferences.')

    open_ranked = [t for t in rank_tasks(tasks, now=now) if t['status'] != 'Completed']
    # Past sessions are historical plans, not evidence of completed work: they do not
    # consume a task's remaining duration, but they stay in `taken` for break safety.
    # Version 1.4: a session the student marked as done does count as completed work.
    existing_minutes: dict[int, int] = {}
    for block in existing_blocks:
        if _dt(block['end_at']) <= now and not block.get('completed_at'):
            continue
        a, b = _period(block)
        existing_minutes[int(block['task_id'])] = (existing_minutes.get(int(block['task_id']), 0)
                                                  + _duration_minutes(a, b))
    events = list(events) + exam_sittings(tasks, now)
    common = dict(now=now, days=days, preferences=preferences, events=events,
                  existing_blocks=existing_blocks, existing_minutes=existing_minutes,
                  max_block_minutes=max_block_minutes)
    plans: dict[str, tuple[list, list]] = {}
    if strategy in ('priority', 'auto'):
        plans['priority'] = _allocate(open_ranked, **common)
    if strategy == 'deadline' or (strategy == 'auto' and plans['priority'][1]):
        edf = sorted(open_ranked, key=lambda t: (t['deadline'], -(t['priority_score'] or 0.0), t['id']))
        plans['deadline'] = _allocate(edf, **common)

    def unscheduled_minutes(name: str) -> int:
        return sum(x['remaining_minutes'] for x in plans[name][1])

    if strategy == 'auto':
        chosen = 'priority'
        if 'deadline' in plans and unscheduled_minutes('deadline') < unscheduled_minutes('priority'):
            chosen = 'deadline'
    else:
        chosen = strategy
    proposed, unscheduled = plans[chosen]
    proposed = sorted(proposed, key=lambda b: (b['start_at'], b['task_id']))
    total_requested = sum(int(t['estimated_minutes'])
                          - min(int(t['estimated_minutes']), existing_minutes.get(int(t['id']), 0))
                          for t in open_ranked)
    allocated = sum(b['duration_minutes'] for b in proposed)
    alternatives = {name: {'allocated_minutes': sum(b['duration_minutes'] for b in plan[0]),
                           'unscheduled_minutes': sum(x['remaining_minutes'] for x in plan[1]),
                           'unscheduled_tasks': len(plan[1])}
                    for name, plan in plans.items()}
    return {'blocks': proposed, 'unscheduled': unscheduled,
            'requested_minutes': total_requested, 'allocated_minutes': allocated,
            'allocation_percent': round(100 * allocated / total_requested, 1) if total_requested else 100.0,
            'days': days, 'now': now.isoformat(timespec='minutes'),
            'strategy': chosen, 'strategy_label': STRATEGY_LABELS[chosen],
            'strategy_requested': strategy, 'alternatives': alternatives}


def free_study_minutes(*, now: datetime, days: int, preferences: Mapping,
                       events: Sequence[Mapping], blocks: Sequence[Mapping]) -> list[dict]:
    """Free minutes per day inside the preferred study window (from ``now``).

    Fixed events and saved study sessions are subtracted; break buffers are not. Version 1.7: each day also lists
    its free ``slots`` ({start_at, end_at, minutes}, at least 15 minutes long), so the chatbot can show when.
    Version 1.9: the gap kept around fixed events (``event_gap``) is not free study time either.
    """
    now = _dt(now)
    if type(days) is not int or not 1 <= days <= MAX_HORIZON_DAYS:
        raise ValueError('Days must be 1–14.')
    study_start, study_end = _clock(preferences['study_start']), _clock(preferences['study_end'])
    around = timedelta(minutes=event_gap(preferences))
    busy = [(a - around, b + around) for a, b in (_period(e) for e in events)] + [_period(b) for b in blocks]
    result = []
    study_days = study_day_set(preferences)
    limit = daily_limit(preferences)
    for offset in range(days):
        day = (now + timedelta(days=offset)).date()
        start = max(datetime.combine(day, study_start), now)
        end = datetime.combine(day, study_end)
        if end <= start or day.weekday() not in study_days:
            result.append({'date': day.isoformat(), 'window_minutes': 0, 'busy_minutes': 0,
                           'free_minutes': 0, 'slots': []})
            continue
        if limit:   # version 1.4: free study time also stays within the daily study limit
            studied = sum(_duration_minutes(*_period(b)) for b in blocks if _period(b)[0].date() == day)
            day_cap = max(0, limit - studied)
        else:
            day_cap = None
        clipped = sorted((max(a, start), min(b, end)) for a, b in busy if a < end and b > start)
        merged: list[list[datetime]] = []
        for a, b in clipped:
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        window = int((end - start).total_seconds() // 60)
        occupied = int(sum((b - a).total_seconds() for a, b in merged) // 60)
        free = window - occupied if day_cap is None else min(window - occupied, day_cap)
        slots, cursor = [], start
        for a, b in merged + [[end, end]]:
            if (a - cursor).total_seconds() >= 15 * 60:
                slots.append({'start_at': cursor.isoformat(timespec='minutes'),
                              'end_at': a.isoformat(timespec='minutes'),
                              'minutes': int((a - cursor).total_seconds() // 60)})
            cursor = max(cursor, b)
        result.append({'date': day.isoformat(), 'window_minutes': window,
                       'busy_minutes': occupied, 'free_minutes': free, 'slots': slots})
    return result


def list_study_blocks(*, path: str | Path | None = None) -> list[dict]:
    with db_connection(path) as conn:
        rows = rows_to_dicts(conn.execute('''SELECT sb.*,t.title AS task_title,t.deadline,t.status,
            t.category AS task_category FROM study_blocks sb JOIN tasks t ON t.id=sb.task_id
            ORDER BY sb.start_at,sb.id''').fetchall())
    for row in rows:      # version 1.10: Do assignment / Study / revise / Other task
        row['activity'] = activity_of(row['task_category'], row['task_title'])
    return rows


def _validated_candidates(conn, blocks: Sequence[Mapping], now: datetime,
                          *, exclude_id: int | None = None):
    now = _dt(now)
    prefs = dict(conn.execute('SELECT * FROM preferences WHERE id=1').fetchone())
    study_start, study_end = _clock(prefs['study_start']), _clock(prefs['study_end'])
    fixed = rows_to_dicts(conn.execute('SELECT * FROM fixed_events').fetchall())
    existing = rows_to_dicts(conn.execute('SELECT * FROM study_blocks WHERE id IS NOT ?', (exclude_id,)).fetchall())
    usage: dict[int, int] = {}
    for b in existing:
        a, e = _period(b)
        if e > now or b.get('completed_at'):
            usage[int(b['task_id'])] = usage.get(int(b['task_id']), 0) + _duration_minutes(a, e)
    added = []
    for block in blocks:
        tid = block.get('task_id')
        if type(tid) is not int or tid < 1:
            raise ValueError('A scheduled block must reference a valid task ID.')
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (tid,)).fetchone()
        if row is None or row['status'] == 'Completed':
            raise ValueError('Study block task is missing or completed. Regenerate your plan.')
        a, b = _period(block)
        minutes = _duration_minutes(a, b)
        if a < now:
            raise ValueError('A saved study block cannot begin in the past. Regenerate your plan.')
        if a.date() != b.date() or not (study_start <= a.time() and b.time() <= study_end):
            raise ValueError('Study blocks must fit within the saved same-day study window.')
        if b > _dt(row['deadline']):
            raise ValueError(f"Study block for '{row['title']}' would extend past its deadline.")
        if _busy_status(a, b, fixed, existing + added, int(prefs['break_minutes']), event_gap(prefs)):
            raise ValueError(f'Study block conflicts with a fixed event (or the {event_gap(prefs)} minutes kept '
                             'free before and after it) or a required study break.')
        usage[tid] = usage.get(tid, 0) + minutes
        if usage[tid] > int(row['estimated_minutes']):
            raise ValueError(f"Study blocks exceed the estimated duration of '{row['title']}'.")
        added.append({'task_id': tid, 'start_at': a.isoformat(timespec='minutes'),
                      'end_at': b.isoformat(timespec='minutes')})
    return added


def save_study_blocks(blocks: Sequence[Mapping], *, now: datetime,
                      path: str | Path | None = None, proposed_count: int | None = None,
                      edited_count: int | None = None) -> int:
    """All-or-nothing transactional acceptance; re-checks current database constraints.

    ``proposed_count``/``edited_count`` (optional) record how many recommendations were
    shown and how many the student edited, so the acceptance rate can be measured.
    """
    if not blocks:
        raise ValueError('Select at least one study block.')
    now = _dt(now)
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        accepted = _validated_candidates(conn, blocks, now)
        for b in accepted:
            conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES(?,?,?,?)',
                         (b['task_id'], b['start_at'], b['end_at'], utc_stamp(now)))
        log_activity(conn, 'schedule_saved', occurred_at=now,
                     detail={'accepted_blocks': len(accepted), 'proposed_blocks': proposed_count,
                             'edited_blocks': edited_count})
    return len(accepted)


def reschedule_study_block(block_id: int, *, start_at: datetime, end_at: datetime,
                           now: datetime, path: str | Path | None = None) -> None:
    now = _dt(now)
    with db_connection(path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        old = conn.execute('SELECT * FROM study_blocks WHERE id=?', (block_id,)).fetchone()
        if old is None:
            raise LookupError('Scheduled block not found.')
        edited = _validated_candidates(conn, [{'task_id': old['task_id'], 'start_at': start_at, 'end_at': end_at}],
                                       now, exclude_id=block_id)[0]
        conn.execute('UPDATE study_blocks SET start_at=?,end_at=? WHERE id=?',
                     (edited['start_at'], edited['end_at'], block_id))
        log_activity(conn, 'block_rescheduled', task_id=int(old['task_id']), occurred_at=now)


def set_block_done(block_id: int, done: bool = True, *, now: datetime | None = None,
                   path: str | Path | None = None) -> None:
    """Mark a saved study session as done (or not done). Done minutes count as completed work (version 1.4)."""
    now = checked_local(now)
    with db_connection(path) as conn:
        row = conn.execute('SELECT task_id,start_at FROM study_blocks WHERE id=?', (block_id,)).fetchone()
        if row is None:
            raise LookupError('Scheduled block not found.')
        conn.execute('UPDATE study_blocks SET completed_at=? WHERE id=?', (utc_stamp(now) if done else None, block_id))
        if done:
            log_activity(conn, 'block_completed', task_id=int(row['task_id']), occurred_at=now)


def done_minutes(blocks: Sequence[Mapping]) -> dict[int, int]:
    """Minutes of sessions marked as done, per task."""
    result: dict[int, int] = {}
    for block in blocks:
        if block.get('completed_at'):
            result[int(block['task_id'])] = result.get(int(block['task_id']), 0) + _duration_minutes(*_period(block))
    return result


def delete_study_block(block_id: int, *, now: datetime | None = None,
                       path: str | Path | None = None) -> None:
    now = checked_local(now)
    with db_connection(path) as conn:
        old = conn.execute('SELECT task_id FROM study_blocks WHERE id=?', (block_id,)).fetchone()
        if old is None or conn.execute('DELETE FROM study_blocks WHERE id=?', (block_id,)).rowcount == 0:
            raise LookupError('Scheduled block not found.')
        log_activity(conn, 'block_deleted', task_id=int(old['task_id']), occurred_at=now)


def check_block_move(block_id: int, *, start_at: datetime, end_at: datetime, now: datetime,
                     path: str | Path | None = None) -> None:
    """Version 1.8: raise ValueError if a saved session cannot move there (the same checks as moving it; read only)."""
    with db_connection(path) as conn:
        old = conn.execute('SELECT * FROM study_blocks WHERE id=?', (block_id,)).fetchone()
        if old is None:
            raise LookupError('Scheduled block not found.')
        _validated_candidates(conn, [{'task_id': old['task_id'], 'start_at': start_at, 'end_at': end_at}],
                              _dt(now), exclude_id=block_id)


def log_study_time(task_id: int, minutes: int, *, now: datetime, path: str | Path | None = None) -> int:
    """Version 1.8: record study done outside a saved session ("I studied 1 hour on the essay") as a finished
    session that ends now, so the planner counts it as studied. Returns the new session id."""
    now = checked_local(now)
    if type(minutes) is not int or not 5 <= minutes <= 720:
        raise ValueError('Study time must be between 5 minutes and 12 hours.')
    start = now - timedelta(minutes=minutes)
    with db_connection(path) as conn:
        row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
        if row is None:
            raise LookupError('Task does not exist.')
        cursor = conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at,completed_at) '
                              'VALUES(?,?,?,?,?)', (task_id, start.isoformat(timespec='minutes'),
                                                    now.isoformat(timespec='minutes'), utc_stamp(now),
                                                    utc_stamp(now)))
        log_activity(conn, 'block_completed', task_id=task_id, occurred_at=now, detail={'logged_minutes': minutes})
        return int(cursor.lastrowid)
