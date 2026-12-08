"""Version 1.3: changes made after the feature-review checklist (December 2026).

- The chatbot understands statements ("I have an exam next week"), moves deadlines after confirmation,
  asks which task and when if that is missing, answers time-allocation and "I cannot finish" questions,
  and gives one concrete next step.
- Duplicate and past-deadline protection, a Personal category, editable fixed events with conflict
  messages that name the clash, study days and study-time presets.
- Dashboard quick actions, task filters and re-planning of missed study sessions in the interface.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import current_section, open_page, open_timetable
from src.chatbot_service import (answer_question, classify_intent, confirm_action, infer_category,
                                 propose_move_action, task_from_history)
from src.event_service import create_event, list_events, update_event
from src.preference_service import STUDY_PRESETS, get_preferences, set_preferences
from src.scheduling_service import free_study_minutes, generate_schedule, list_study_blocks, save_study_blocks
from src.storage import db_connection, init_db
from src.task_service import CATEGORIES, create_task, find_duplicates, get_task, list_tasks

NOW = datetime(2026, 12, 7, 9, 0)   # a Monday


def add(path, title, *, days=3.0, minutes=60, importance=3, category='Assignment'):
    return create_task(title=title, description='', category=category, deadline=NOW + timedelta(days=days),
                       estimated_minutes=minutes, importance=importance, difficulty=3, now=NOW, path=path)


def ask(question, db, history=()):
    return answer_question(question, now=NOW, path=db, history=history, log=False)


@pytest.fixture
def three(db_path):
    return [add(db_path, 'Software Engineering assignment', days=2),
            add(db_path, 'Statistics tutorial', days=4),
            add(db_path, 'Database lab report', days=5)]


# --------------------------------------------------------- the reviewer's chatbot test prompts
@pytest.mark.parametrize('prompt,intent,mode', [
    ('Help me plan my day.', 'today_plan', 'offline'),
    ('I have three assignments due this week.', 'new_commitment', 'clarify'),
    ('How much time should I allocate to studying?', 'workload', 'offline'),
    ('I cannot complete my task today.', 'cannot_finish', 'offline'),
    ('I have an examination next week.', 'new_commitment', 'clarify'),
    ('Create a study schedule for me.', 'schedule_suggestion', 'offline'),
    ('Move my task.', 'update_deadline', 'clarify'),
    ('What is the capital of Japan?', 'fallback', 'offline'),
])
def test_review_prompts_get_a_specific_answer(three, db_path, prompt, intent, mode):
    result = ask(prompt, db_path)
    assert (result['intent'], result['mode']) == (intent, mode), result['text']


def test_plan_my_day_suggests_blocks_for_today(three, db_path):
    text = ask('Help me plan my day.', db_path)['text']
    assert 'Today (Monday 07 Dec)' in text and 'Suggested for today (not saved)' in text


def test_statement_with_count_compares_with_stored_tasks(three, db_path):
    text = ask('I have four assignments due this week.', db_path)['text']
    assert 'I have 3 assignment(s) stored for this week' in text and '1 may be missing' in text
    assert 'Add assignment' in text and not list_tasks(path=db_path)[3:]


def test_exam_next_week_looks_at_next_calendar_week(three, db_path):
    add(db_path, 'Networks final exam', days=8, category='Exam')        # Tuesday 15 December
    text = ask('I have an examination next week.', db_path)['text']
    assert 'next week (14 Dec–20 Dec)' in text and 'Networks final exam' in text
    assert 'Statistics' not in text


def test_named_statement_with_date_becomes_a_confirmable_task(db_path):
    result = ask('I have a Database Systems exam on Monday 9am', db_path)
    assert result['mode'] == 'confirmation'
    proposal = result['proposal']
    assert (proposal['title'], proposal['category'], proposal['deadline']) == (
        'Database Systems exam', 'Exam', '2026-12-14T09:00')
    assert not list_tasks(path=db_path)          # nothing saved before the click


@pytest.mark.parametrize('text', ['I have finished my assignment', 'I have to submit my report tomorrow',
                                  'I have free time today'])
def test_other_sentences_starting_with_i_have_are_not_statements(db_path, text):
    assert ask(text, db_path)['intent'] != 'new_commitment'


# ------------------------------------------------------------------------ moving deadlines
def test_move_without_details_asks_which_task_and_when(three, db_path):
    text = ask('Move my task.', db_path)['text']
    assert text.startswith('Which task should I move, and to when?') and 'Statistics tutorial' in text
    text = ask('Postpone the Statistics tutorial', db_path)['text']
    assert text.startswith('When should **#2 Statistics tutorial** be due?')


def test_move_task_changes_deadline_only_after_confirmation(three, db_path):
    result = ask('Move task #2 to Friday 5pm', db_path)
    assert result['mode'] == 'confirmation' and 'from Fri 11 Dec 2026, 09:00 AM' in result['text']
    assert get_task(2, path=db_path)['deadline'] == '2026-12-11T09:00'
    message = confirm_action(result['proposal'], now=NOW, path=db_path)
    assert get_task(2, path=db_path)['deadline'] == '2026-12-11T17:00' and 'now due' in message
    with pytest.raises(ValueError, match='changed since'):
        confirm_action(result['proposal'], now=NOW, path=db_path)       # stale proposal


def test_move_it_uses_the_task_last_mentioned(three, db_path):
    history = [{'role': 'user', 'content': 'Tell me about #3'},
               {'role': 'assistant', 'content': '**#3 Database lab report** — Assignment ...'}]
    result = ask('Move it to 20 December 10am', db_path, history)
    assert result['proposal']['task_id'] == 3 and result['proposal']['deadline'] == '2026-12-20T10:00'
    assert task_from_history([], list_tasks(path=db_path)) is None


def test_move_refuses_past_dates_unknown_tasks_and_redirects_sessions(three, db_path):
    assert 'already passed' in ask('Move task #1 to 1 December 2026', db_path)['text']
    assert 'not one of your unfinished tasks' in ask('Move task #99 to Friday', db_path)['text']
    assert 'Saved academic tasks' in ask('Move my study session', db_path)['text']
    assert propose_move_action('Change my study hours', now=NOW, path=db_path) is None
    assert propose_move_action('Remove task #1', now=NOW, path=db_path) is None


# ----------------------------------------------------------------- other new chatbot answers
def test_workload_answer_uses_estimates_and_free_time(three, db_path):
    text = ask('How much time should I allocate to studying?', db_path)['text']
    assert text.startswith('**Suggested study time: about') and 'Software Engineering assignment: 1 h still' in text
    assert 'free study time a day' in text


def test_cannot_finish_explains_replanning_and_extension(three, db_path):
    text = ask('I cannot finish the Statistics tutorial today', db_path)['text']
    assert '**#2 Statistics tutorial**' in text and 'next free slot' in text
    assert 'not counted as done' in text and 'Move task #2 to <new date>' in text


def test_priority_answer_ends_with_a_next_step(three, db_path):
    result = ask('Help me organise', db_path)
    assert result['intent'] == 'priority' and '**Next step:** study #1 Software Engineering assignment' in result['text']


def test_out_of_scope_question_is_politely_declined(db_path):
    text = ask('What is the capital of Japan?', db_path)['text']
    assert text.startswith('Sorry, that is outside what I can help with') and 'Tokyo' not in text


# --------------------------------------------------------------- duplicates and categories
def test_duplicate_detection_ignores_case_spacing_and_time(three, db_path):
    due = NOW + timedelta(days=4, hours=8)
    assert [t['id'] for t in find_duplicates('  statistics   TUTORIAL ', due, path=db_path)] == [2]
    assert not find_duplicates('Statistics tutorial', due + timedelta(days=1), path=db_path)
    assert not find_duplicates('Statistics tutorial', due, exclude_id=2, path=db_path)
    text = ask('Add task Statistics tutorial due Friday 9am', db_path)['text']
    assert 'already have task #2' in text


def test_personal_category(db_path):
    assert 'Personal' in CATEGORIES
    assert infer_category('Part-time shift at the cafe') == 'Personal'
    assert infer_category('examination revision') == 'Exam'
    tid = add(db_path, 'Gym', category='Personal')
    assert get_task(tid, path=db_path)['category'] == 'Personal'


# ---------------------------------------------------------------------------- fixed events
def test_event_conflicts_name_the_other_item(db_path):
    lecture = create_event(title='Software Engineering lecture', event_type='Class',
                           start_at=NOW.replace(hour=10), end_at=NOW.replace(hour=12), path=db_path)
    with pytest.raises(ValueError, match='“Software Engineering lecture” Mon 07 Dec, 10:00 AM–12:00 PM'):
        create_event(title='Assignment work', event_type='Other', start_at=NOW.replace(hour=11),
                     end_at=NOW.replace(hour=13), path=db_path)
    tid = add(db_path, 'Essay', days=2)
    save_study_blocks([{'task_id': tid, 'start_at': '2026-12-07 14:00', 'end_at': '2026-12-07 15:00'}],
                      now=NOW, path=db_path)
    with pytest.raises(ValueError, match='saved study block for “Essay”'):
        update_event(lecture, title='Software Engineering lecture', event_type='Class',
                     start_at=NOW.replace(hour=14), end_at=NOW.replace(hour=16), path=db_path)


def test_event_can_be_edited_without_clashing_with_itself(db_path):
    eid = create_event(title='Lecture', event_type='Class', start_at=NOW.replace(hour=10),
                       end_at=NOW.replace(hour=12), path=db_path)
    update_event(eid, title='Moved lecture', event_type='Exam', start_at=NOW.replace(hour=11),
                 end_at=NOW.replace(hour=13), path=db_path)
    event = list_events(path=db_path)[0]
    assert (event['title'], event['event_type'], event['start_at']) == ('Moved lecture', 'Exam', '2026-12-07T11:00')
    with pytest.raises(LookupError):
        update_event(999, title='x', event_type='Class', start_at=NOW, end_at=NOW + timedelta(hours=1), path=db_path)


# ------------------------------------------------------------------ study days and presets
def test_study_days_limit_planning_and_free_time(db_path):
    set_preferences(study_start=time(9), study_end=time(17), break_minutes=15, study_days='01234', path=db_path)
    prefs = get_preferences(path=db_path)
    assert prefs['study_days'] == '01234'
    add(db_path, 'Long project', days=10, minutes=1200)
    plan = generate_schedule(tasks=list_tasks(path=db_path), events=[], preferences=prefs, existing_blocks=[],
                             now=NOW, days=14, max_block_minutes=60)
    assert plan['blocks'] and all(datetime.fromisoformat(b['start_at']).weekday() < 5 for b in plan['blocks'])
    free = {d['date']: d['free_minutes'] for d in free_study_minutes(now=NOW, days=7, preferences=prefs,
                                                                      events=[], blocks=[])}
    assert free['2026-12-12'] == free['2026-12-13'] == 0 and free['2026-12-08'] == 240  # 8 h window, version 1.4 daily limit of 4 h
    # saving times without days keeps the days; an empty choice is refused
    set_preferences(study_start=time(8), study_end=time(18), break_minutes=10, path=db_path)
    assert get_preferences(path=db_path)['study_days'] == '01234'
    for bad in ('', '017', '00', 3):
        with pytest.raises(ValueError):
            set_preferences(study_start=time(8), study_end=time(18), break_minutes=10, study_days=bad, path=db_path)


def test_presets_are_valid_windows():
    assert len(STUDY_PRESETS) == 4 and all(a < b for a, b in STUDY_PRESETS.values())


def test_older_database_gains_study_days(tmp_path):
    db = tmp_path / 'old.sqlite3'
    init_db(db)
    with db_connection(db) as conn:
        conn.execute('ALTER TABLE preferences DROP COLUMN study_days')
    init_db(db)
    assert get_preferences(path=db)['study_days'] == '0123456'


# --------------------------------------------------------------------------- user interface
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


def real_add(db, title, days, **kw):
    return create_task(title=title, description='', category=kw.get('category', 'Assignment'),
                       deadline=datetime.now().replace(second=0, microsecond=0) + timedelta(days=days),
                       estimated_minutes=60, importance=kw.get('importance', 3), difficulty=3, path=db)


def test_dashboard_quick_action_opens_add_task(ui):
    db, start = ui
    app = start()
    assert any('Getting started' in e.label for e in app.expander)
    # Version 1.12: the quick actions moved into the menu bar (version 1.13: Manage Timetable › Task › Add task)
    open_timetable(app, '✅ Task', 'add')
    assert current_section(app) == '🗂️ Manage Timetable'
    assert next(r for r in app.radio if r.key == 'timetable_view').value == '✅ Task Management'
    assert next(r for r in app.radio if r.key == 'task_view').value.startswith('➕')


def test_dashboard_question_is_answered_on_home(ui):
    # Version 1.11: the answer appears in the assistant panel on Home (it used to open the chatbot page)
    db, start = ui
    real_add(db, 'Essay', 2)
    app = start()
    next(t for t in app.text_input if t.key == 'side_question').input('What should I prioritise first?')
    next(b for b in app.button if b.label == 'Ask').click().run()
    assert not app.exception and current_section(app) == '🏠 Home'
    assert any('Essay' in m.value for msg in app.chat_message for m in msg.markdown)


def test_task_form_refuses_past_deadline_and_duplicate_unless_confirmed(ui):
    db, start = ui
    app = start()
    open_page(app, '✅ Task Management')
    next(t for t in app.text_input if t.label == 'Task title *').input('Old quiz')
    next(d for d in app.date_input if d.label == 'Deadline date *').set_value(datetime.now().date() - timedelta(days=1))
    next(b for b in app.button if b.label == 'Save task').click().run()
    assert any('already passed' in e.value for e in app.error) and not list_tasks(path=db)
    real_add(db, 'Essay', 2)
    due = datetime.fromisoformat(list_tasks(path=db)[0]['deadline'])
    next(t for t in app.text_input if t.label == 'Task title *').input('essay')
    next(d for d in app.date_input if d.label == 'Deadline date *').set_value(due.date())
    next(b for b in app.button if b.label == 'Save task').click().run()
    assert any('You already have task' in e.value for e in app.error) and len(list_tasks(path=db)) == 1
    next(t for t in app.text_input if t.label == 'Task title *').input('essay')
    next(d for d in app.date_input if d.label == 'Deadline date *').set_value(due.date())
    next(c for c in app.checkbox if c.label.startswith('Save anyway')).check()
    next(b for b in app.button if b.label == 'Save task').click().run()
    assert len(list_tasks(path=db)) == 2


def test_task_filters_by_priority_and_due_window(ui):
    db, start = ui
    real_add(db, 'Urgent essay', 0.5, importance=5)
    real_add(db, 'Far reading', 20, importance=1)
    app = start()
    open_page(app, '✅ Task Management')
    view = next(r for r in app.radio if r.key == 'task_view')
    view.set_value(view.options[1]).run()
    next(s for s in app.selectbox if s.label == 'Due').set_value('Later than 7 days').run()
    table = app.dataframe[0].value
    assert list(table['Task']) == ['Far reading'] and table['Status'][0] == '🔵 Upcoming'
    next(s for s in app.selectbox if s.label == 'Due').set_value('Any time').run()
    next(s for s in app.selectbox if s.label == 'Priority').set_value('High').run()
    assert list(app.dataframe[0].value['Task']) == ['Urgent essay']


def test_missed_session_can_be_replanned(ui):
    db, start = ui
    tid = real_add(db, 'Lab report', 3)
    past = datetime.now().replace(second=0, microsecond=0) - timedelta(hours=3)
    with db_connection(db) as conn:
        conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES (?,?,?,?)',
                     (tid, past.isoformat(timespec='minutes'),
                      (past + timedelta(hours=1)).isoformat(timespec='minutes'), '2026-12-01T00:00:00Z'))
    app = start()
    assert any(b.label == '🔁 Re-plan missed work' for b in app.button)
    open_page(app, '📆 Schedule Recommendations')
    assert any('missed or past academic task' in w.value for w in app.warning)
    next(b for b in app.button if b.label == '🔁 Re-plan missed work').click().run()
    assert not app.exception and any(b.label == 'Save selected academic tasks' for b in app.button) or \
        any('No more academic tasks' in i.value for i in app.info)
    assert len(list_study_blocks(path=db)) == 1        # the new plan is only a preview until saved


def test_chat_move_confirmed_in_the_interface(ui):
    db, start = ui
    tid = real_add(db, 'Essay', 2)
    app = start()
    open_page(app, '💬 AI Chatbot')
    app.chat_input[0].set_value('Move my task.').run()
    assert 'Which task should I move' in [m.value for msg in app.chat_message for m in msg.markdown][-1] or \
        'When should' in [m.value for msg in app.chat_message for m in msg.markdown][-1]
    new_day = (datetime.now() + timedelta(days=5)).date()
    app.chat_input[0].set_value(f'Move task #{tid} to {new_day:%d %B} 10am').run()
    next(b for b in app.button if b.label == 'Confirm change').click().run()
    assert get_task(tid, path=db)['deadline'] == f'{new_day.isoformat()}T10:00'
