"""Stage 2: reproducible unit/integration tests for task ranking."""
from datetime import datetime, timedelta, timezone
import copy
import pytest

from src.priority_service import (
    HIGH_THRESHOLD, MEDIUM_THRESHOLD, WEIGHTS, rank_tasks, urgency_from_hours,
)
from src.task_service import create_task, get_task, list_tasks, set_task_status, update_task

NOW = datetime(2026, 11, 23, 10, 0)


def task(task_id=1, hours_to_due=24, importance=3, difficulty=3,
         minutes=120, status='Not started'):
    return dict(
        id=task_id, title=f'Task {task_id}', category='Assignment',
        deadline=(NOW + timedelta(hours=hours_to_due)).isoformat(timespec='minutes'),
        estimated_minutes=minutes, importance=importance,
        difficulty=difficulty, status=status,
    )


def get_score(one_task, others=(), *, now=NOW):
    tasks = [one_task, *others]
    result = rank_tasks(tasks, now=now)
    return next(t for t in result if t['id'] == one_task['id'])


def test_urgency_monotonically_decreases_with_time_left():
    hours = [-24, 0, 1, 24, 36, 48, 72, 96, 168, 360, 720, 1000]
    levels = [urgency_from_hours(hour) for hour in hours]
    assert levels == sorted(levels, reverse=True)
    assert all(0 <= level <= 100 for level in levels)


@pytest.mark.parametrize('hours,expected', [(-2, 100), (0, 100), (24, 100),
                                          (48, 90), (72, 80), (168, 35),
                                          (720, 0), (721, 0)])
def test_urgency_reference_points(hours, expected):
    assert urgency_from_hours(hours) == pytest.approx(expected)


def test_near_deadline_ranks_above_far_when_other_factors_equal():
    near, far = task(1, 2), task(2, 24 * 30)
    ranked = rank_tasks([far, near], now=NOW)
    assert [r['id'] for r in ranked] == [1, 2]
    assert ranked[0]['priority_score'] > ranked[1]['priority_score']


def test_manual_importance_increases_priority():
    low, high = task(1, 40, importance=1), task(2, 40, importance=5)
    assert get_score(high, [low])['priority_score'] > get_score(low, [high])['priority_score']


def test_higher_difficulty_increases_priority_slightly():
    easy, hard = task(1, 30, difficulty=1), task(2, 30, difficulty=5)
    assert get_score(hard, [easy])['priority_score'] > get_score(easy, [hard])['priority_score']


def test_long_task_penalty_is_small():
    short, long = task(1, 72, minutes=15), task(2, 72, minutes=1440)
    difference = get_score(short, [long])['priority_score'] - get_score(long, [short])['priority_score']
    assert 0 <= difference <= 2.1


def test_congestion_from_two_competing_deadlines_increases_score():
    original = task(1, 96)
    far = task(2, 800)
    competing_a, competing_b = task(3, 97), task(4, 94)
    without = get_score(original, [far])
    with_competitors = get_score(original, [far, competing_a, competing_b])
    assert with_competitors['nearby_deadlines'] == 2
    assert without['nearby_deadlines'] == 0
    assert with_competitors['priority_score'] > without['priority_score']


def test_completed_competing_deadline_is_ignored():
    original = task(1, 96)
    done = task(2, 97, status='Completed')
    assert get_score(original, [done])['nearby_deadlines'] == 0


def test_completed_tasks_sorted_last_and_no_score():
    done = task(1, -500, status='Completed')
    open_task = task(2, 200)
    rows = rank_tasks([done, open_task], now=NOW)
    assert rows[0]['id'] == 2
    assert rows[1]['priority_level'] == 'Completed'
    assert rows[1]['priority_score'] is None


def test_score_in_bounds_and_level_matches_threshold():
    tasks = [task(i, h, importance=((i - 1) % 5) + 1,
                  difficulty=((i + 1) % 5) + 1, minutes=15 + 15*i)
             for i, h in enumerate([-200, 0, 12, 50, 72, 168, 500, 700], start=1)]
    for row in rank_tasks(tasks, now=NOW):
        s = row['priority_score']
        assert 0 <= s <= 100
        expected = 'High' if s >= HIGH_THRESHOLD else ('Medium' if s >= MEDIUM_THRESHOLD else 'Low')
        assert row['priority_level'] == expected


def test_ties_sorted_by_earlier_deadline_then_id():
    same_due_older = task(5, 12)
    same_due_newer = task(10, 12)
    result = rank_tasks([same_due_newer, same_due_older], now=NOW)
    assert [x['id'] for x in result] == [5, 10]


def test_rank_does_not_modify_inputs():
    tasks = [task(1), task(2, 100)]
    original = copy.deepcopy(tasks)
    rank_tasks(tasks, now=NOW)
    assert tasks == original


def test_recommendations_are_deterministic():
    tasks = [task(1, 5), task(2, 55), task(3, 250)]
    assert rank_tasks(tasks, now=NOW) == rank_tasks(tasks, now=NOW)


def test_urgency_changes_with_reference_time():
    item = task(1, 120)
    earlier = get_score(item, now=NOW)
    later = get_score(item, now=NOW + timedelta(days=4))
    assert later['priority_score'] > earlier['priority_score']


def test_explanation_contains_relevant_factors():
    row = get_score(task(1, 3, importance=5, difficulty=4))
    assert 'Due in' in row['priority_reason']
    assert 'importance 5/5' in row['priority_reason']
    assert len(row['priority_factors']) == len(WEIGHTS)
    assert row['priority_contributions']['time_required'] <= 0


def test_overdue_reason_and_score():
    row = get_score(task(1, -10, importance=5))
    assert 'Overdue by' in row['priority_reason']
    assert row['priority_level'] == 'High'


def test_timezone_aware_now_is_rejected():
    with pytest.raises(ValueError, match='naive'):
        rank_tasks([task(1)], now=NOW.replace(tzinfo=timezone.utc))


def test_invalid_task_priority_factor_rejected():
    invalid = task(1, importance=8)
    with pytest.raises(ValueError, match='range'):
        rank_tasks([invalid], now=NOW)


def test_db_integration_deadline_edit_changes_ranking(db_path):
    a = create_task(path=db_path, title='Assignment A', deadline=NOW+timedelta(days=9),
                    importance=3, difficulty=3, estimated_minutes=60)
    b = create_task(path=db_path, title='Assignment B', deadline=NOW+timedelta(hours=8),
                    importance=3, difficulty=3, estimated_minutes=60)
    first = rank_tasks(list_tasks(path=db_path), now=NOW)
    assert first[0]['id'] == b
    old = get_task(a, path=db_path)
    update_task(a, path=db_path, title=old['title'], description=old['description'],
                category=old['category'], deadline=NOW+timedelta(hours=2),
                estimated_minutes=old['estimated_minutes'], importance=5,
                difficulty=old['difficulty'], status=old['status'], now=NOW)
    after = rank_tasks(list_tasks(path=db_path), now=NOW)
    assert after[0]['id'] == a
    set_task_status(a, 'Completed', now=NOW, path=db_path)
    last = rank_tasks(list_tasks(path=db_path), now=NOW)
    assert last[0]['id'] == b
    assert last[-1]['priority_level'] == 'Completed'


def test_no_database_migration_required_for_stage2(db_path):
    task_id = create_task(path=db_path, title='Test task', deadline=NOW,
                          importance=3, difficulty=3, estimated_minutes=30)
    original = get_task(task_id, path=db_path)
    assert original['title'] == 'Test task'
    result = rank_tasks(list_tasks(path=db_path), now=NOW)[0]
    assert isinstance(result['priority_score'], float)
    assert 'priority_score' not in original  # derived, not persisted


def test_empty_task_list_is_allowed():
    assert rank_tasks([], now=NOW) == []
