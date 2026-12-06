"""Version 1.4: changes made after the external AI review of the public test version (December 2026).

- A daily study limit (4 hours by default) and spreading of long tasks over several days.
- Exams keep the two hours after the exam time free; study sessions can be marked done.
- Editing a task can release saved sessions that no longer fit; a calendar file (.ics) export.
- The chatbot answers "What classes do I have tomorrow?", understands "I finished <task>",
  offers to save a suggested plan, reads "next Friday" as the Friday of next week and names
  overdue tasks first.
- Interface: navigation order, rolling 7-day calendar, grouped reminders and the daily-limit setting.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import open_page
from src.calendar_service import calendar_items, ics_export
from src.chatbot_service import answer_question, classify_intent, confirm_action, parse_due
from src.event_service import create_event
from src.preference_service import DEFAULT_DAILY_MINUTES, get_preferences, set_preferences
from src.scheduling_service import (done_minutes, generate_schedule, list_study_blocks, save_study_blocks,
                                    set_block_done)
from src.storage import db_connection, init_db
from src.task_service import create_task, get_task, list_tasks, update_task

NOW = datetime(2026, 12, 7, 9, 0)   # a Monday


def add(path, title, *, days=3.0, minutes=60, importance=3, category='Assignment', deadline=None):
    return create_task(title=title, description='', category=category,
                       deadline=deadline or NOW + timedelta(days=days), estimated_minutes=minutes,
                       importance=importance, difficulty=3, now=NOW, path=path)


def ask(question, db, history=()):
    return answer_question(question, now=NOW, path=db, history=history, log=False)


def plan(db, days=7):
    return generate_schedule(tasks=list_tasks(path=db), events=[], preferences=get_preferences(path=db),
                             existing_blocks=list_study_blocks(path=db), now=NOW, days=days,
                             max_block_minutes=60, strategy='auto')


def per_day(blocks):
    totals = defaultdict(int)
    for b in blocks:
        totals[b['start_at'][:10]] += b['duration_minutes']
    return totals


def wide_hours(db, limit=None):
    set_preferences(study_start=time(8), study_end=time(22), break_minutes=0, max_daily_minutes=limit, path=db)


# ------------------------------------------------------------------ daily limit and spreading
def test_default_daily_limit_is_four_hours(db_path):
    assert get_preferences(path=db_path)['max_daily_minutes'] == DEFAULT_DAILY_MINUTES == 240


def test_long_task_is_spread_and_no_day_exceeds_the_limit(db_path):
    wide_hours(db_path)
    add(db_path, 'Capstone report', days=5, minutes=600)
    result = plan(db_path)
    totals = per_day(result['blocks'])
    assert sum(totals.values()) == 600 and not result['unscheduled']
    assert max(totals.values()) <= 240 and len(totals) >= 3


def test_no_limit_packs_the_first_day(db_path):
    wide_hours(db_path, limit=0)
    add(db_path, 'Capstone report', days=5, minutes=600)
    assert max(per_day(plan(db_path)['blocks']).values()) > 240


def test_daily_limit_validation_and_none_keeps_saved_value(db_path):
    with pytest.raises(ValueError, match='daily study limit'):
        set_preferences(study_start=time(8), study_end=time(22), break_minutes=0, max_daily_minutes=15, path=db_path)
    wide_hours(db_path, limit=180)
    wide_hours(db_path, limit=None)
    assert get_preferences(path=db_path)['max_daily_minutes'] == 180


def test_limit_too_small_reports_the_reason(db_path):
    wide_hours(db_path, limit=60)
    add(db_path, 'Big essay', days=1, minutes=300)
    result = plan(db_path)
    assert result['unscheduled'] and 'daily' in result['unscheduled'][0]['reason'].lower()


# ------------------------------------------------------------------ exams and done sessions
def test_two_hours_after_an_exam_are_kept_free(db_path):
    wide_hours(db_path, limit=0)
    exam_at = datetime.combine(NOW.date() + timedelta(days=1), time(10))
    add(db_path, 'Algorithms exam', category='Exam', deadline=exam_at, minutes=30)
    add(db_path, 'Long assignment', days=3, minutes=900)
    for b in plan(db_path)['blocks']:
        start, end = datetime.fromisoformat(b['start_at']), datetime.fromisoformat(b['end_at'])
        assert not (start < exam_at + timedelta(hours=2) and end > exam_at), b


def test_done_session_counts_as_studied(db_path):
    wide_hours(db_path)
    tid = add(db_path, 'Lab report', days=3, minutes=60)
    past = NOW - timedelta(hours=3)
    with db_connection(db_path) as conn:
        conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES (?,?,?,?)',
                     (tid, past.isoformat(timespec='minutes'), (past + timedelta(hours=1)).isoformat(timespec='minutes'),
                      '2026-12-07T00:00:00Z'))
    block = list_study_blocks(path=db_path)[0]
    assert plan(db_path)['allocated_minutes'] == 60           # a missed session is not counted
    set_block_done(block['id'], True, now=NOW, path=db_path)
    assert done_minutes(list_study_blocks(path=db_path)) == {tid: 60}
    assert plan(db_path)['allocated_minutes'] == 0 and not plan(db_path)['unscheduled']
    assert calendar_items(start=past.date(), days=1, now=NOW, path=db_path)[0]['detail'] == 'Done'
    set_block_done(block['id'], False, now=NOW, path=db_path)
    assert plan(db_path)['allocated_minutes'] == 60


# ------------------------------------------------------------------ editing a planned task
def test_earlier_deadline_needs_release_of_saved_sessions(db_path):
    wide_hours(db_path)
    tid = add(db_path, 'Essay', days=4, minutes=120)
    later = datetime.combine(NOW.date() + timedelta(days=3), time(14))
    save_study_blocks([{'task_id': tid, 'start_at': later.isoformat(timespec='minutes'),
                        'end_at': (later + timedelta(hours=1)).isoformat(timespec='minutes')}], now=NOW, path=db_path)
    task = get_task(tid, path=db_path)
    fields = dict(title=task['title'], description='', category=task['category'],
                  deadline=NOW + timedelta(days=1), estimated_minutes=120, importance=3, difficulty=3,
                  status='Not started', now=NOW, path=db_path)
    with pytest.raises(ValueError, match='Remove saved study sessions that no longer fit'):
        update_task(tid, **fields)
    assert update_task(tid, **fields, release_conflicting_blocks=True) == 1
    assert not list_study_blocks(path=db_path)


# ------------------------------------------------------------------ calendar file
def test_calendar_file_has_sessions_deadlines_and_alarms(db_path):
    wide_hours(db_path)
    tid = add(db_path, 'Database lab, part 2', days=2)
    start = NOW + timedelta(hours=1)
    save_study_blocks([{'task_id': tid, 'start_at': start.isoformat(timespec='minutes'),
                        'end_at': (start + timedelta(hours=1)).isoformat(timespec='minutes')}], now=NOW, path=db_path)
    create_event(title='Software Engineering lecture', event_type='Class', start_at=NOW + timedelta(days=1),
                 end_at=NOW + timedelta(days=1, hours=2), path=db_path)
    text = ics_export(now=NOW, path=db_path)
    assert text.startswith('BEGIN:VCALENDAR\r\n') and text.endswith('END:VCALENDAR\r\n')
    assert 'SUMMARY:Study: Database lab\\, part 2' in text and 'DTSTART:20261207T020000Z' in text
    assert 'SUMMARY:Due: Database lab\\, part 2' in text and 'TRIGGER:-P1D' in text and 'TRIGGER:-PT15M' in text
    assert 'SUMMARY:Software Engineering lecture' in text
    assert all(len(line.encode()) <= 75 for line in text.split('\r\n'))


# ------------------------------------------------------------------ chatbot
@pytest.mark.parametrize('question,intent', [
    ('What classes do I have tomorrow?', 'classes'),
    ('When am I busy this week?', 'classes'),
    ('What do I have on Wednesday?', 'classes'),
    ('What is due tomorrow?', 'deadlines'),
    ('What do I have to do today?', 'deadlines'),      # not the timetable
    ('Why is Statistics tutorial ranked lower?', 'priority'),
    ('How much free time do I have?', 'free_time'),
])
def test_classes_intent(question, intent):
    assert classify_intent(question) == intent


def test_classes_answer_lists_tomorrow_only(db_path):
    tomorrow = NOW + timedelta(days=1)
    create_event(title='AI tutorial', event_type='Class', start_at=tomorrow.replace(hour=14),
                 end_at=tomorrow.replace(hour=16), path=db_path)
    create_event(title='Statistics lecture', event_type='Class', start_at=NOW.replace(hour=11) + timedelta(days=2),
                 end_at=NOW.replace(hour=12) + timedelta(days=2), path=db_path)
    text = ask('What classes do I have tomorrow?', db_path)['text']
    assert 'Tue 08 Dec' in text and 'AI tutorial (class) 02:00 PM–04:00 PM' in text
    assert 'Statistics lecture' not in text
    week = ask('When am I busy this week?', db_path)['text']
    assert 'AI tutorial' in week and 'Statistics lecture' in week
    free = ask('What classes do I have on Sunday?', db_path)['text']
    assert free.startswith('**Nothing is scheduled')


def test_finished_task_by_name_needs_confirmation(db_path):
    tid = add(db_path, 'Statistics tutorial questions', days=2)
    result = ask('I finished the statistics tutorial questions', db_path)
    assert result['mode'] == 'confirmation' and result['proposal']['task_id'] == tid
    assert get_task(tid, path=db_path)['status'] != 'Completed'
    confirm_action(result['proposal'], now=NOW, path=db_path)
    assert get_task(tid, path=db_path)['status'] == 'Completed'


def test_vague_finished_message_asks_which_task(db_path):
    add(db_path, 'Database lab exercise', days=2)
    result = ask('I finished my task', db_path)
    assert result['mode'] == 'clarify' and 'Database lab exercise' in result['text']


def test_plan_suggestion_can_be_saved_from_the_chat(db_path):
    wide_hours(db_path)
    add(db_path, 'Software Engineering assignment', days=3, minutes=120)
    result = ask('Suggest a study plan', db_path)
    offer = result['proposal']
    assert result['mode'] == 'offline' and offer['action'] == 'save_blocks' and offer['count'] >= 1
    assert 'Save these' in result['text'] and not list_study_blocks(path=db_path)
    assert confirm_action(offer, now=NOW, path=db_path).startswith(f"Saved {offer['count']} study block")
    assert len(list_study_blocks(path=db_path)) == offer['count']


def test_next_weekday_means_next_calendar_week():
    assert parse_due('next Friday', NOW).date().isoformat() == '2026-12-18'
    assert parse_due('Friday', NOW).date().isoformat() == '2026-12-11'
    sunday = datetime(2026, 12, 6, 9)
    assert parse_due('next Wednesday', sunday).date().isoformat() == '2026-12-09'


def test_priority_list_marks_overdue(db_path):
    add(db_path, 'Old reading', days=-1)
    add(db_path, 'New essay', days=3)
    assert '**overdue**' in ask('What should I prioritise first?', db_path)['text']


def test_exam_confirmation_explains_the_kept_free_time(db_path):
    text = ask('Add exam Algorithms final due Friday 9am', db_path)['text']
    assert 'two hours after it are kept free' in text


# ------------------------------------------------------------------ interface
@pytest.fixture
def ui(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'ui.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    init_db(db)

    def start():
        app = st_testing.AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=90)
        app.run()
        assert not app.exception, [e.value for e in app.exception]
        return app
    return db, start


def test_menu_has_six_sections_with_technical_last(ui):
    _, start = ui
    options = list(start().sidebar.radio[0].options)
    assert options == ['🏠 Home', '🗂️ Manage Timetable', '💬 AI Chatbot', '🔔 Reminder Centre',
                       '⚙️ Preferences & Privacy', '🛠️ Technical']


def test_manage_timetable_overview_opens_each_feature_and_home_button_returns(ui):
    db, start = ui
    add(db, 'Essay', days=2)
    app = start()
    app.sidebar.radio[0].set_value('🗂️ Manage Timetable').run()
    assert not app.exception and app.title[0].value == '🗂️ Manage Timetable'
    assert any('1** open task(s)' in m.value for m in app.markdown)       # live details on the cards
    next(b for b in app.button if b.label == 'Open Weekly Calendar →').click().run()
    assert app.title[0].value == '🗓️ Weekly calendar'
    assert next(r for r in app.radio if r.key == 'timetable_view').value == '🗓️ Weekly Calendar'
    next(b for b in app.button if b.label == '⬅ 🗂️ Manage Timetable').click().run()
    assert app.title[0].value == '🗂️ Manage Timetable'
    next(b for b in app.button if b.label == '🏠 Home').click().run()
    assert app.sidebar.radio[0].value == '🏠 Home' and app.title[0].value == '🏠 Home'
    assert not any(b.label == '🏠 Home' for b in app.button)               # no Home button on Home itself


def test_technical_section_holds_priority_and_evaluation(ui):
    _, start = ui
    app = start()
    app.sidebar.radio[0].set_value('🛠️ Technical').run()
    labels = [b.label for b in app.button]
    assert {'Open Priority Recommendations →', 'Open Productivity Insights →', 'Open Evaluation Centre →'} <= set(labels)
    next(b for b in app.button if b.label == 'Open Evaluation Centre →').click().run()
    assert not app.exception and 'Evaluation' in app.title[0].value


def test_calendar_page_offers_the_calendar_file_and_rolling_week(ui):
    _, start = ui
    app = start()
    open_page(app, '🗓️ Weekly Calendar')
    assert not app.exception
    labels = [b.label for b in app.button]
    assert '◀ Previous 7 days' in labels and 'Next 7 days ▶' in labels
    assert any('calendar file' in m.value.lower() for m in app.markdown)


def test_daily_limit_is_saved_from_preferences(ui):
    db, start = ui
    app = start()
    open_page(app, '⚙️ Preferences & Privacy')
    next(n for n in app.number_input if n.label.startswith('Most study per day')).set_value(2.5)
    next(b for b in app.button if b.label == 'Save preferences').click().run()
    assert not app.exception and get_preferences(path=db)['max_daily_minutes'] == 150


def test_weekday_repeat_creates_both_days(ui):
    db, start = ui
    app = start()
    open_page(app, '📅 Fixed Schedule')
    next(t for t in app.text_input if t.label == 'Event title *').input('Maths lecture')
    first = next(d for d in app.date_input if d.label.startswith('Event date'))
    monday = datetime.now().date() + timedelta(days=7 - datetime.now().weekday())
    first.set_value(monday)
    next(m for m in app.multiselect if m.label.startswith('Also on')).select('Wed')
    next(n for n in app.number_input if n.label.startswith('Repeat weekly')).set_value(2)
    next(b for b in app.button if b.label == 'Save fixed event').click().run()
    from src.event_service import list_events
    days = sorted(e['start_at'][:10] for e in list_events(path=db))
    assert len(days) == 4 and [datetime.fromisoformat(d).weekday() for d in days] == [0, 2, 0, 2]


def test_several_fixed_events_can_be_deleted_at_once(ui):
    db, start = ui
    base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    for i in range(3):
        create_event(title=f'Lecture {i}', event_type='Class', start_at=base + timedelta(days=i),
                     end_at=base + timedelta(days=i, hours=1), path=db)
    app = start()
    open_page(app, '📅 Fixed Schedule')
    view = next(r for r in app.radio if r.key == 'event_view')
    view.set_value(view.options[1]).run()
    next(b for b in app.button if b.label == 'Select all shown').click().run()
    next(c for c in app.checkbox if c.label == 'I understand deletion is permanent').check().run()
    next(b for b in app.button if b.label == 'Delete 3 fixed event(s)').click().run()
    from src.event_service import list_events
    assert not app.exception and not list_events(path=db)


def test_several_study_sessions_can_be_deleted_at_once(ui):
    db, start = ui
    tid = create_task(title='Essay', description='', category='Assignment',
                      deadline=datetime.now().replace(second=0, microsecond=0) + timedelta(days=5),
                      estimated_minutes=180, importance=3, difficulty=3, path=db)
    day = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=2)
    with db_connection(db) as conn:
        for h in (0, 2):
            conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES (?,?,?,?)',
                         (tid, (day + timedelta(hours=h)).isoformat(timespec='minutes'),
                          (day + timedelta(hours=h + 1)).isoformat(timespec='minutes'), '2026-12-01T00:00:00Z'))
    app = start()
    open_page(app, '📆 Schedule Recommendations')
    next(b for b in app.button if b.label == 'Select all shown').click().run()
    next(c for c in app.checkbox if c.label == 'I understand deletion is permanent').check().run()
    next(b for b in app.button if b.label == 'Delete 2 study session(s)').click().run()
    assert not app.exception and not list_study_blocks(path=db)
    assert any('2 study session(s) deleted' in s.value for s in app.success)


def test_chat_answers_appear_in_the_chat_box(ui):
    _, start = ui
    app = start()
    open_page(app, '💬 AI Chatbot')
    app.chat_input[0].set_value('What is due this week?').run()
    assert not app.exception and app.chat_message        # the answer is shown in the chat box
