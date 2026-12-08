"""Version 1.9: a gap kept free around classes and fixed events, the tasks behind the Home page
"due in 7 days" count, and the timeline of one day (Home page chart and calendar daily agenda).

All tests use temporary databases and fixed reference times.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from src.calendar_service import TIMELINE_LANES, day_timeline
from src.data_service import reset_all_data
from src.event_service import create_event, list_events
from src.preference_service import get_preferences, set_preferences
from src.scheduling_service import (event_gap, free_study_minutes, generate_schedule, list_study_blocks,
                                    save_study_blocks)
from src.storage import db_connection
from src.task_service import create_task, due_soon, list_tasks, set_task_status

NOW = datetime(2026, 12, 1, 8, 0)   # Tuesday


def add(db, title, deadline, minutes=60, importance=3):
    return create_task(title=title, description='', category='Assignment', deadline=deadline,
                       estimated_minutes=minutes, importance=importance, difficulty=3, now=NOW, path=db)


def plan(db, **kwargs):
    return generate_schedule(tasks=list_tasks(path=db), events=list_events(path=db),
                             preferences=get_preferences(path=db), existing_blocks=list_study_blocks(path=db),
                             now=NOW, **kwargs)


def slots(db):
    day = free_study_minutes(now=NOW, days=1, preferences=get_preferences(path=db), events=list_events(path=db),
                             blocks=list_study_blocks(path=db))[0]
    return [(s['start_at'][-5:], s['end_at'][-5:]) for s in day['slots']]


# ------------------------------------------------------------------ gap around fixed events
def test_default_gap_is_15_minutes_and_saved_with_preferences(db_path):
    assert get_preferences(path=db_path)['event_gap_minutes'] == 15
    assert event_gap(get_preferences(path=db_path)) == 15
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, event_gap_minutes=30, path=db_path)
    assert get_preferences(path=db_path)['event_gap_minutes'] == 30
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, path=db_path)   # None keeps it
    assert get_preferences(path=db_path)['event_gap_minutes'] == 30
    reset_all_data(confirmation='DELETE', path=db_path)
    assert get_preferences(path=db_path)['event_gap_minutes'] == 15


@pytest.mark.parametrize('bad', [-1, 121, 2.5, True, '15'])
def test_gap_outside_0_to_120_is_rejected(db_path, bad):
    with pytest.raises(ValueError, match='gap'):
        set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, event_gap_minutes=bad,
                        path=db_path)


def test_database_rejects_a_gap_out_of_range(db_path):
    with pytest.raises(Exception):
        with db_connection(db_path) as conn:
            conn.execute('UPDATE preferences SET event_gap_minutes=500 WHERE id=1')


def test_free_time_leaves_the_gap_before_and_after_a_class(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, path=db_path)
    create_event(title='Lecture', event_type='Class', start_at=datetime(2026, 12, 1, 12),
                 end_at=datetime(2026, 12, 1, 13), path=db_path)
    assert slots(db_path) == [('09:00', '11:45'), ('13:15', '17:00')]
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, event_gap_minutes=0, path=db_path)
    assert slots(db_path) == [('09:00', '12:00'), ('13:00', '17:00')]


def test_planner_does_not_end_a_session_right_before_a_class(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=0, path=db_path)
    create_event(title='Lab', event_type='Class', start_at=datetime(2026, 12, 1, 10),
                 end_at=datetime(2026, 12, 1, 12), path=db_path)
    add(db_path, 'Essay', datetime(2026, 12, 2, 17), minutes=60)
    blocks = plan(db_path)['blocks']
    for b in blocks:
        start, end = datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at'])
        assert end <= datetime(2026, 12, 1, 9, 45) or start >= datetime(2026, 12, 1, 12, 15)
    assert sum(b['duration_minutes'] for b in blocks) == 60


def test_saving_a_session_inside_the_gap_is_refused(db_path):
    tid = add(db_path, 'Essay', datetime(2026, 12, 3, 17))
    create_event(title='Lecture', event_type='Class', start_at=datetime(2026, 12, 1, 14),
                 end_at=datetime(2026, 12, 1, 16), path=db_path)
    with pytest.raises(ValueError, match='15 minutes kept free'):
        save_study_blocks([{'task_id': tid, 'start_at': datetime(2026, 12, 1, 16, 5),
                            'end_at': datetime(2026, 12, 1, 17, 5)}], now=NOW, path=db_path)
    save_study_blocks([{'task_id': tid, 'start_at': datetime(2026, 12, 1, 16, 15),
                        'end_at': datetime(2026, 12, 1, 17, 15)}], now=NOW, path=db_path)
    assert len(list_study_blocks(path=db_path)) == 1


# ------------------------------------------------------------------ tasks behind "due in 7 days"
def test_due_soon_lists_overdue_and_next_7_days_in_deadline_order(db_path):
    late = add(db_path, 'Late lab', datetime(2026, 12, 2, 9))
    soon_b = add(db_path, 'Quiz', datetime(2026, 12, 6, 9))
    soon_a = add(db_path, 'Essay', datetime(2026, 12, 3, 17))
    add(db_path, 'Far away', datetime(2026, 12, 20, 9))
    done = add(db_path, 'Done one', datetime(2026, 12, 4, 9))
    set_task_status(done, 'Completed', now=NOW, path=db_path)
    later = NOW + timedelta(days=1, hours=2)          # 2 Dec 10:00: the lab is now overdue
    soon = due_soon(list_tasks(path=db_path), now=later)
    assert [t['id'] for t in soon['overdue']] == [late]
    assert [t['id'] for t in soon['next_days']] == [soon_a, soon_b]


def test_due_soon_rejects_aware_times():
    from datetime import timezone
    with pytest.raises(ValueError):
        due_soon([], now=datetime(2026, 12, 1, tzinfo=timezone.utc))


# ------------------------------------------------------------------ timeline of one day
def test_day_timeline_has_events_sessions_deadlines_and_free_time(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, path=db_path)
    create_event(title='Lecture', event_type='Class', start_at=datetime(2026, 12, 1, 12),
                 end_at=datetime(2026, 12, 1, 13), path=db_path)
    tid = add(db_path, 'Essay', datetime(2026, 12, 1, 23, 0))
    save_study_blocks([{'task_id': tid, 'start_at': datetime(2026, 12, 1, 9),
                        'end_at': datetime(2026, 12, 1, 10)}], now=NOW, path=db_path)
    timeline = day_timeline(day=date(2026, 12, 1), now=NOW, path=db_path)
    lanes = {r['lane'] for r in timeline['rows']}
    assert lanes == {'Class / event', 'Do assignment', 'Spare time', 'Deadline'}
    assert set(TIMELINE_LANES) == lanes | {'Study / revise', 'Other task'}
    free = [(r['start'].strftime('%H:%M'), r['end'].strftime('%H:%M')) for r in timeline['rows']
            if r['lane'] == 'Spare time']
    assert free == [('10:00', '11:45'), ('13:15', '17:00')]
    assert timeline['open_minutes'] == 105 + 225
    assert timeline['free_minutes'] == 240 - 60          # the default 4-hour daily limit minus the saved session
    assert timeline['study_start'] == '09:00' and timeline['study_end'] == '17:00'
    assert [r['start'] for r in timeline['rows']] == sorted(r['start'] for r in timeline['rows'])


def test_day_timeline_free_time_starts_from_now_and_is_empty_for_past_days(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, path=db_path)
    afternoon = datetime(2026, 12, 1, 15, 0)
    today = day_timeline(day=afternoon.date(), now=afternoon, path=db_path)
    assert [(r['start'].hour, r['end'].hour) for r in today['rows']] == [(15, 17)]
    past = day_timeline(day=date(2026, 11, 30), now=afternoon, path=db_path)
    assert past['rows'] == [] and past['free_minutes'] == 0
