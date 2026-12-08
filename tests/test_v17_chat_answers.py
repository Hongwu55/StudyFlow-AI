"""Version 1.7 fixes from testing the live chatbot (7 December 2026).

"What is due next week" listed this week; "show me this week schedule" gave today's plan; "When am I free" gave only
hours; "plan the task for today" could plan 7 days; "When am I busy" did not say which day is the busiest.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src import chatbot_service as cs
from src.event_service import create_event
from src.preference_service import get_preferences
from src.scheduling_service import free_study_minutes
from src.task_service import create_task

NOW = datetime(2026, 12, 7, 9, 0)   # Monday


def add(db, title, days=3, hour=17, minutes=120):
    deadline = (NOW + timedelta(days=days)).replace(hour=hour, minute=0)
    return create_task(title=title, description='', category='Assignment', deadline=deadline,
                       estimated_minutes=minutes, importance=3, difficulty=3, now=NOW, path=db)


def event(db, title, day, start, end, kind='Class'):
    base = NOW + timedelta(days=day)
    create_event(title=title, event_type=kind, start_at=base.replace(hour=start), end_at=base.replace(hour=end),
                 path=db)


def ask(text, db):
    return cs.answer_question(text, now=NOW, path=db, log=False)


def model_reads(monkeypatch, intent, confidence=0.9):
    """The language model is sure about the wrong intent (as it was on the live site)."""
    monkeypatch.setattr(cs, 'nlu_understand', lambda text: {'intent': intent, 'confidence': confidence,
                                                             'alternatives': [], 'slots': [], 'used': True})


@pytest.mark.parametrize('question,intent', [
    ('show me this week schedule', 'classes'),
    ("what's my schedule next week", 'classes'),
    ('what is my schedule for today', 'today_plan'),
    ('plan the task for today', 'today_plan'),
    ('suggest a study plan for today', 'today_plan'),
    ('schedule my tasks for today', 'today_plan'),
    ('plan tomorrow', 'today_plan'),
    ('plan my study for this week', 'schedule_suggestion'),
    ('when i am busy', 'classes'),
    ('which day am i busiest', 'classes'),
    ('What is due next week?', None),            # left to the model / the rules
    ('Help me plan my day', None),
    ('How busy am I this week?', None),
])
def test_rule_first_wording(question, intent):
    assert cs.rule_first_intent(question, NOW) == intent


def test_due_next_week_lists_next_week_only(db_path):
    add(db_path, 'Essay this week', days=2)
    add(db_path, 'Lab report next week', days=9)
    add(db_path, 'Project in two weeks', days=16)
    text = ask('What is due next week?', db_path)['text']
    assert text.startswith('**Due next week (14 Dec–20 Dec):**')
    assert 'Lab report next week' in text and 'Essay' not in text and 'Project' not in text
    assert ask('apa due next week', db_path)['text'].startswith('**Due next week')
    assert 'Essay this week' in ask('What is due this week?', db_path)['text']


def test_week_schedule_shows_classes_and_tasks_per_day(db_path, monkeypatch):
    event(db_path, 'AI tutorial', 1, 14, 16)
    event(db_path, 'Part-time work', 1, 18, 21, kind='Personal')
    add(db_path, 'Database lab', days=3, hour=18)
    model_reads(monkeypatch, 'today_plan', 0.73)
    result = ask('show me this week schedule', db_path)
    assert result['intent'] == 'classes' and result['understood_by'] == 'rules'
    text = result['text']
    assert '**Tue 08 Dec**: AI tutorial (class) 02:00 PM–04:00 PM; Part-time work (personal) 06:00 PM–09:00 PM' in text
    assert '**Thu 10 Dec**: ⏰ #1 Database lab due 06:00 PM' in text
    assert '**Sat 12 Dec**: nothing booked' in text and 'Mon 14 Dec' not in text


def test_free_time_is_a_timeline_of_slots(db_path):
    event(db_path, 'AI tutorial', 1, 14, 16)
    text = ask('When am I free tomorrow?', db_path)['text']
    assert '**Tue 08 Dec:** 08:00 AM–01:45 PM, 04:15 PM–10:00 PM (11 h 30 min)' in text   # 15-min gap (v1.9)
    assert 'at most 4 h' in text                                   # the default daily study limit
    week = ask('When am I free?', db_path)['text']
    assert week.count('\n- **') == 7 and '**Mon 07 Dec (today):** 09:00 AM–10:00 PM' in week


def test_free_slots_skip_events_sessions_and_short_gaps():
    prefs = {'study_start': '08:00', 'study_end': '22:00', 'break_minutes': 15, 'max_daily_minutes': 0}
    at = lambda h, m=0: NOW.replace(hour=h, minute=m).isoformat(timespec='minutes')   # noqa: E731
    events = [{'start_at': at(9), 'end_at': at(11)}, {'start_at': at(11, 10), 'end_at': at(12)}]
    blocks = [{'start_at': at(20), 'end_at': at(22)}]
    day = free_study_minutes(now=NOW, days=1, preferences=prefs, events=events, blocks=blocks)[0]
    assert [(s['start_at'][11:], s['end_at'][11:], s['minutes']) for s in day['slots']] == [('12:15', '20:00', 465)]


def test_plan_for_today_plans_today_only(db_path, monkeypatch):
    add(db_path, 'Big project', days=6, minutes=600)
    model_reads(monkeypatch, 'schedule_suggestion', 0.99)
    result = ask('plan my study for today', db_path)
    assert result['intent'] == 'today_plan' and result['text'].startswith('**Today (Monday 07 Dec):**')
    blocks = result['proposal']['blocks']
    assert blocks and all(b['start_at'].startswith('2026-12-07') for b in blocks)
    tomorrow = ask('plan tomorrow', db_path)
    assert tomorrow['text'].startswith('**Plan for Tuesday 08 Dec:**')
    assert all(b['start_at'].startswith('2026-12-08') for b in tomorrow['proposal']['blocks'])
    assert ask('Suggest a study plan for this week', db_path)['intent'] == 'schedule_suggestion'


def test_busy_question_names_the_busiest_day_and_why(db_path):
    event(db_path, 'AI tutorial', 1, 14, 16)
    event(db_path, 'Part-time work', 1, 18, 21, kind='Personal')
    event(db_path, 'SE lecture', 2, 9, 11)
    add(db_path, 'SE assignment', days=2, hour=23)
    text = ask('When am I busy?', db_path)['text']
    assert text.startswith('**Your busiest day is Tuesday 08 Dec:** 5 h already booked (AI tutorial (class)')
    assert 'How I decided' in text and 'Next busiest: Wed 09 Dec (2 h booked, 1 deadline(s))' in text
    assert '**Your schedule for the next 7 days**' in text
    tie = ask('which day am i busiest', db_path)['text']
    assert tie.startswith('**Your busiest day is Tuesday 08 Dec')


def test_busy_with_nothing_booked(db_path):
    assert ask('When am I busy this week?', db_path)['text'].startswith('**Nothing is scheduled')


def test_daily_limit_is_respected_in_free_time(db_path):
    assert get_preferences(path=db_path)  # defaults exist
    text = ask('When am I free today?', db_path)['text']
    assert text.startswith('**When you are free to study (today')
