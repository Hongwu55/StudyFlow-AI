"""Changes made after the user evaluation and the requirement survey (December 2026).

- Several tasks can be deleted at once, and the task page no longer jumps back to "Add task" after a change.
- The offline chatbot understands the example questions written by participants.
- Optional deadline reminders one week and three days before; a 60-minute default study block.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import open_page
from src.chatbot_service import SCORE_EXPLANATION, answer_question, classify_intent
from src.event_service import create_event
from src.reminder_service import (EARLY_DEADLINE_LEADS, get_reminder_settings, list_reminders,
                                  set_reminder_settings, sync_reminders)
from src.scheduling_service import DEFAULT_BLOCK_MINUTES
from src.storage import db_connection, init_db, list_activity
from src.task_service import create_task, delete_tasks, list_tasks

NOW = datetime(2026, 12, 7, 9, 0)   # a Monday


def add(path, title, *, days=3.0, minutes=90, importance=3):
    return create_task(title=title, description='', category='Assignment',
                       deadline=NOW + timedelta(days=days), estimated_minutes=minutes,
                       importance=importance, difficulty=3, now=NOW, path=path)


# ------------------------------------------------------------------ deleting several tasks
def test_delete_tasks_removes_all_chosen_tasks_and_logs_each(db_path):
    a, b, c = add(db_path, 'Essay'), add(db_path, 'Lab report'), add(db_path, 'Quiz revision')
    assert delete_tasks([a, c, a], now=NOW, path=db_path) == 2
    assert [t['id'] for t in list_tasks(path=db_path)] == [b]
    assert sorted(e['task_id'] for e in list_activity(event_type='task_deleted', path=db_path)) == [a, c]


def test_delete_tasks_is_all_or_nothing(db_path):
    a = add(db_path, 'Essay')
    with pytest.raises(LookupError):
        delete_tasks([a, 999], now=NOW, path=db_path)
    assert len(list_tasks(path=db_path)) == 1
    with pytest.raises(ValueError):
        delete_tasks([], now=NOW, path=db_path)
    with pytest.raises(ValueError):
        delete_tasks(['1'], now=NOW, path=db_path)


# ------------------------------------------------------------- participants' chatbot questions
@pytest.mark.parametrize('question,intent', [
    ('Why should I do this task first?', 'priority'),
    ('Explain to me why this task is more important than others.', 'priority'),
    ('Why is Statistics tutorial ranked lower?', 'priority'),
    ('Is it possible to complete the task within the allocated time?', 'feasibility'),
    ('Can I finish all my tasks in time?', 'feasibility'),
    ('What is due at specific date', 'deadlines'),
    ('What is due on 10 December?', 'deadlines'),
    ('Show me today activity', 'today_plan'),
    ('What time I am free', 'free_time'),
])
def test_participant_questions_are_classified(question, intent):
    assert classify_intent(question) == intent


def ask(question, db):
    return answer_question(question, now=NOW, path=db, log=False)


def test_due_on_a_specific_date(db_path):
    add(db_path, 'Database lab', days=3)            # Thursday 10 December
    add(db_path, 'Capstone chapter', days=6)
    text = ask('What is due on 10 December?', db_path)['text']
    assert 'Thursday 10 December 2026' in text and 'Database lab' in text and 'Capstone' not in text
    assert 'Nothing unfinished is due' in ask('What is due on 11 December?', db_path)['text']
    generic = ask('What is due at specific date', db_path)['text']
    assert generic.startswith('Tell me the date') and 'Capstone chapter' in generic


def test_why_a_named_task_ranks_lower_explains_both_and_the_score(db_path):
    add(db_path, 'Software Engineering assignment', days=1, importance=5)
    add(db_path, 'Statistics tutorial questions', days=5, importance=2)
    text = ask('Why is Statistics tutorial questions ranked lower?', db_path)['text']
    assert 'is ranked 2 of 2' in text and 'Software Engineering assignment ranks above it' in text
    assert SCORE_EXPLANATION in text


def test_feasibility_yes_no_and_overdue(db_path):
    add(db_path, 'Short essay', days=2, minutes=60)
    result = ask('Can I finish all my tasks in time?', db_path)
    assert result['intent'] == 'feasibility' and result['text'].startswith('**Yes.**')
    add(db_path, 'Huge project', days=1, minutes=1440)      # far more than one day of study hours
    text = ask('Is it possible to complete the Huge project in time?', db_path)['text']
    assert 'Huge project' in text and '**not fully**' in text
    create_task(title='Old reading', description='', category='Study', deadline=NOW - timedelta(hours=5),
                estimated_minutes=30, importance=2, difficulty=1, now=NOW - timedelta(days=2), path=db_path)
    assert ask('Can I finish all my tasks in time?', db_path)['text'].startswith('**1 task(s) already overdue:** #3 Old reading')  # version 1.4: overdue first


def test_today_answer_lists_classes(db_path):
    create_event(title='Software Engineering lecture', event_type='Class',
                 start_at=NOW.replace(hour=10), end_at=NOW.replace(hour=12), path=db_path)
    result = ask('Show me today activity', db_path)
    assert result['intent'] == 'today_plan' and 'Software Engineering lecture 10:00 AM' in result['text']


# ------------------------------------------------------------------- early deadline reminders
def leads(db):
    return {r['lead_minutes'] for r in list_reminders(path=db) if r['kind'] == 'Deadline'
            and r['status'] == 'Pending'}


def test_early_reminders_are_off_by_default_and_optional(db_path):
    add(db_path, 'Capstone chapter', days=10, importance=5)
    assert get_reminder_settings(path=db_path)['early_deadline_reminders'] == 0
    sync_reminders(now=NOW, path=db_path)
    assert not leads(db_path) & set(EARLY_DEADLINE_LEADS)
    set_reminder_settings(enabled=True, quiet_start='22:00', quiet_end='08:00', study_lead_minutes=15,
                          early_deadline_reminders=True, path=db_path)
    sync_reminders(now=NOW, path=db_path)
    assert set(EARLY_DEADLINE_LEADS) <= leads(db_path)
    # saving other settings without the new argument keeps the choice
    set_reminder_settings(enabled=True, quiet_start='23:00', quiet_end='07:00', study_lead_minutes=30,
                          path=db_path)
    assert get_reminder_settings(path=db_path)['early_deadline_reminders'] == 1
    set_reminder_settings(enabled=True, quiet_start='22:00', quiet_end='08:00', study_lead_minutes=15,
                          early_deadline_reminders=False, path=db_path)
    result = sync_reminders(now=NOW, path=db_path)
    assert result['cancelled'] == 2 and not leads(db_path) & set(EARLY_DEADLINE_LEADS)
    with pytest.raises(ValueError):
        set_reminder_settings(enabled=True, quiet_start='22:00', quiet_end='08:00', study_lead_minutes=15,
                              early_deadline_reminders='yes', path=db_path)


def test_early_reminders_only_when_still_in_the_future(db_path):
    set_reminder_settings(enabled=True, quiet_start='22:00', quiet_end='08:00', study_lead_minutes=15,
                          early_deadline_reminders=True, path=db_path)
    add(db_path, 'Quiz', days=5, importance=5)        # one week before has passed; three days has not
    sync_reminders(now=NOW, path=db_path)
    assert 4320 in leads(db_path) and 10080 not in leads(db_path)


def test_older_database_gains_the_setting(tmp_path):
    db = tmp_path / 'old.sqlite3'
    init_db(db)
    with db_connection(db) as conn:
        conn.execute('ALTER TABLE reminder_settings DROP COLUMN early_deadline_reminders')
    init_db(db)
    assert get_reminder_settings(path=db)['early_deadline_reminders'] == 0


def test_default_study_block_is_60_minutes():
    assert DEFAULT_BLOCK_MINUTES == 60


# --------------------------------------------------------------------------- user interface
def test_task_page_stays_on_manage_view_and_deletes_several_tasks(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'ui.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    init_db(db)
    for title in ('Essay', 'Lab report', 'Quiz revision'):
        create_task(title=title, description='', category='Assignment',
                    deadline=datetime.now().replace(microsecond=0) + timedelta(days=3),
                    estimated_minutes=60, importance=3, difficulty=3, path=db)
    app = st_testing.AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=90)
    app.run()
    open_page(app, '✅ Task Management')
    view = next(r for r in app.radio if r.key == 'task_view')
    view.set_value(view.options[1]).run()
    # Version 1.6: tick the rows, then confirm in the pop-up (more cases in tests/test_delete_confirm.py)
    table = next(d for d in app.dataframe if d.key and d.key.startswith('task_table_'))
    app.session_state[table.key] = {'selection': {'rows': [i for i, t in enumerate(table.value['Task'])
                                                           if t in ('Essay', 'Quiz revision')], 'columns': []}}
    app.run()
    next(b for b in app.button if b.label == '🗑️ Delete 2 selected task(s)').click().run()
    next(b for b in app.button if b.label == '🗑️ Yes, delete').click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert [t['title'] for t in list_tasks(path=db)] == ['Lab report']
    assert next(r for r in app.radio if r.key == 'task_view').value == view.options[1]
    assert any('2 tasks deleted' in s.value for s in app.success)
