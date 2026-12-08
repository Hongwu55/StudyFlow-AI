"""Version 1.10: planned time is called an "academic task" and says what it is for ("Do assignment" or
"Study / revise"), free time on the day chart is "Spare time".

All tests use temporary databases and fixed reference times.
"""
from __future__ import annotations

from datetime import date, datetime, time

import pytest

from src.calendar_service import calendar_items, day_timeline, ics_export
from src.chatbot_service import answer_question
from src.event_service import list_events
from src.preference_service import get_preferences, set_preferences
from src.reminder_service import list_reminders, sync_reminders
from src.scheduling_service import generate_schedule, list_study_blocks, save_study_blocks
from src.task_service import (ACTIVITIES, DO_ASSIGNMENT, OTHER_TASK, STUDY_REVISE, activity_label, activity_of,
                              create_task, list_tasks)

NOW = datetime(2026, 12, 7, 8, 0)   # Monday


def add(db, title, category, deadline=datetime(2026, 12, 9, 17), minutes=60):
    return create_task(title=title, description='', category=category, deadline=deadline, estimated_minutes=minutes,
                       importance=4, difficulty=3, now=NOW, path=db)


@pytest.mark.parametrize('category, title, expected', [
    ('Assignment', 'Software Engineering assignment', DO_ASSIGNMENT),
    ('Assignment', 'Statistics tutorial questions', DO_ASSIGNMENT),
    ('Project', 'Capstone report chapter 4', DO_ASSIGNMENT),
    ('Assignment', 'Prepare for presentation', DO_ASSIGNMENT),
    ('Assignment', 'Unit test cases', DO_ASSIGNMENT),
    ('Assignment', 'Database quiz revision', STUDY_REVISE),
    ('Project', 'Study the API docs', STUDY_REVISE),
    ('Exam', 'Artificial Intelligence final exam', STUDY_REVISE),
    ('Exam', 'Accounting quiz', STUDY_REVISE),
    ('Study', 'Read research paper on scheduling', STUDY_REVISE),
    ('Other', 'Prepare for midterm', STUDY_REVISE),
    ('Other', 'Write essay', DO_ASSIGNMENT),
    ('Personal', 'Gym', OTHER_TASK),
    ('Other', 'Club meeting', OTHER_TASK),
    (None, None, OTHER_TASK),
])
def test_activity_of_reads_the_category_then_the_title(category, title, expected):
    assert activity_of(category, title) == expected
    assert expected in ACTIVITIES


def test_activity_label_has_an_icon():
    assert activity_label('Assignment', 'Lab report') == '📝 Do assignment'
    assert activity_label('Exam', 'Midterm') == '📖 Study / revise'
    assert activity_label('Personal', 'Gym') == '📌 Other task'


def test_suggested_and_saved_blocks_carry_their_activity(db_path):
    add(db_path, 'Lab report', 'Assignment')
    add(db_path, 'Midterm', 'Exam', deadline=datetime(2026, 12, 10, 9))
    plan = generate_schedule(tasks=list_tasks(path=db_path), events=list_events(path=db_path),
                             preferences=get_preferences(path=db_path), existing_blocks=[], now=NOW)
    by_title = {b['task_title']: b['activity'] for b in plan['blocks']}
    assert by_title == {'Lab report': DO_ASSIGNMENT, 'Midterm': STUDY_REVISE}
    save_study_blocks([{k: b[k] for k in ('task_id', 'start_at', 'end_at')} for b in plan['blocks']], now=NOW,
                      path=db_path)
    saved = list_study_blocks(path=db_path)
    assert {b['task_title']: b['activity'] for b in saved} == by_title
    assert {b['task_category'] for b in saved} == {'Assignment', 'Exam'}


def test_calendar_timeline_and_calendar_file_use_the_new_names(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, path=db_path)
    lab = add(db_path, 'Lab report', 'Assignment')
    exam = add(db_path, 'Midterm', 'Exam', deadline=datetime(2026, 12, 10, 9))
    save_study_blocks([{'task_id': lab, 'start_at': datetime(2026, 12, 7, 9), 'end_at': datetime(2026, 12, 7, 10)},
                       {'task_id': exam, 'start_at': datetime(2026, 12, 7, 11), 'end_at': datetime(2026, 12, 7, 12)}],
                      now=NOW, path=db_path)
    items = [i for i in calendar_items(start=NOW.date(), days=1, now=NOW, path=db_path) if i['kind'] == 'Academic task']
    assert [(i['title'], i['activity']) for i in items] == [('Lab report', DO_ASSIGNMENT), ('Midterm', STUDY_REVISE)]
    lanes = [r['lane'] for r in day_timeline(day=date(2026, 12, 7), now=NOW, path=db_path)['rows']]
    assert DO_ASSIGNMENT in lanes and STUDY_REVISE in lanes and 'Spare time' in lanes
    assert 'Study session' not in lanes and 'Free to study' not in lanes
    ics = ics_export(now=NOW, path=db_path)
    assert 'SUMMARY:Do assignment: Lab report' in ics and 'SUMMARY:Study / revise: Midterm' in ics
    assert 'UID:study-session-' in ics          # same UIDs as before, so re-importing does not duplicate


def test_reminder_and_chat_answers_name_the_activity(db_path):
    exam = add(db_path, 'Midterm', 'Exam', deadline=datetime(2026, 12, 10, 9))
    save_study_blocks([{'task_id': exam, 'start_at': datetime(2026, 12, 7, 19),
                        'end_at': datetime(2026, 12, 7, 20)}], now=NOW, path=db_path)
    sync_reminders(now=NOW, path=db_path)
    notes = [r['explanation'] for r in list_reminders(path=db_path) if r['kind'] == 'Study session']
    assert notes and all(n.startswith('Study / revise (academic task) begins') for n in notes)
    text = answer_question('What are my saved study sessions?', now=NOW, path=db_path)['text']
    assert text.startswith('**Saved upcoming academic tasks:**') and '📖 Study / revise: Midterm' in text
    today = answer_question("What's my plan for today?", now=NOW, path=db_path)['text']
    assert 'Academic tasks: 📖 Study / revise: Midterm' in today
    free = answer_question('When am I free today?', now=NOW, path=db_path)['text']
    assert free.startswith('**Your spare time (today')
