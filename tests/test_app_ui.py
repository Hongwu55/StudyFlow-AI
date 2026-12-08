"""Headless user-interface tests with Streamlit's AppTest (integration of UI, services and SQLite).

Each test points the app at a NEW temporary database through STUDYFLOW_DB, so the
student's real data file is never opened. These tests use the real clock because the
interface itself does; they only assert behaviour that does not depend on the time of day.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip('streamlit')
from streamlit.testing.v1 import AppTest  # noqa: E402

from evaluation.ui_pages import ALL_PAGES, MENU_KEYS, SECTIONS, open_page, open_section  # noqa: E402
from seed_demo import seed  # noqa: E402
from src.reminder_service import list_reminders  # noqa: E402
from src.scheduling_service import list_study_blocks  # noqa: E402
from src.task_service import list_tasks  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / 'app.py')


@pytest.fixture
def ui_db(tmp_path, monkeypatch):
    db = tmp_path / 'ui.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDENT_APP_DB', raising=False)
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    return db


def start(page: str | None = None) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=90)
    app.run()
    assert not app.exception
    if page:
        open_page(app, page)
        assert not app.exception, [e.value for e in app.exception]
    return app


def button(app: AppTest, label: str):
    return next(b for b in app.button if b.label == label)


def chat_texts(app: AppTest) -> list[str]:
    return [m.value for msg in app.chat_message for m in msg.markdown]


def test_every_page_renders_with_demo_data(ui_db):
    seed(path=ui_db)
    app = start()
    assert len(app.menu_button) == 2 and len([b for b in app.button if b.key in MENU_KEYS.values()]) == 4
    for page in ALL_PAGES:                               # all eleven pages
        open_page(app, page)
        assert not app.exception, (page, [e.value for e in app.exception])
        assert app.title, page


def test_home_names_tasks_due_soon_and_charts_today(ui_db):
    """Version 1.9: the tasks behind 'Due in 7 days' are listed, and today is a chart (or a list)."""
    from datetime import timedelta
    from src.storage import local_now
    from src.task_service import create_task
    seed(path=ui_db)
    create_task(title='Version 19 check quiz', description='', category='Assignment',
                deadline=(local_now() + timedelta(days=2)).replace(second=0, microsecond=0),
                estimated_minutes=60, importance=4, difficulty=3, path=ui_db)
    app = start()
    text = ' '.join(m.value for m in app.markdown)
    assert '⏰ Coming up' in text and 'Version 19 check quiz' in text and 'in 2 days' in text
    assert app.segmented_control[0].value == '📊 Chart'
    charts = app.get('vega_lite_chart')
    assert charts or any('Nothing on' in c.value for c in app.caption)
    app.segmented_control[0].set_value('📋 List').run()
    assert not app.exception


def test_empty_database_pages_show_guidance(ui_db):
    app = start()
    for page in SECTIONS:     # each section, including the two overview pages
        open_section(app, page)
        assert not app.exception, page
    for page in ALL_PAGES:
        open_page(app, page)
        assert not app.exception, page


def test_add_task_form_creates_task_and_rejects_blank_title(ui_db):
    app = start('✅ Task Management')
    button(app, 'Save task').click().run()
    assert app.error and not list_tasks(path=ui_db)
    next(t for t in app.text_input if t.label == 'Task title *').input('UI created task')
    button(app, 'Save task').click().run()
    assert [t['title'] for t in list_tasks(path=ui_db)] == ['UI created task']
    assert any('Task saved' in s.value for s in app.success)


def test_generate_and_save_schedule(ui_db):
    seed(path=ui_db)
    app = start('📆 Schedule Recommendations')
    button(app, 'Generate suggested schedule').click().run()
    assert not app.exception
    button(app, 'Save selected academic tasks').click().run()
    assert not app.exception
    assert list_study_blocks(path=ui_db), [e.value for e in app.error]


def test_chatbot_answers_from_data_and_confirms_changes(ui_db):
    seed(path=ui_db)
    app = start('💬 AI Chatbot')
    app.chat_input[0].set_value('What should I prioritise first?').run()
    assert not app.exception
    answer = chat_texts(app)[-1]
    assert 'priorit' in answer.lower() and any(t['title'] in answer for t in list_tasks(path=ui_db))
    before = len(list_tasks(path=ui_db))
    app.chat_input[0].set_value('Add task UI chat task due Friday 5pm').run()
    assert len(list_tasks(path=ui_db)) == before  # nothing saved before confirmation
    button(app, 'Confirm change').click().run()
    assert any(t['title'] == 'UI chat task' for t in list_tasks(path=ui_db))
    assert '✅' in chat_texts(app)[-1]


def test_chat_follow_up_buttons_and_undo(ui_db):
    """Version 1.8: buttons for the next question, and undo of the last confirmed chat change."""
    seed(path=ui_db)
    app = start('💬 AI Chatbot')
    app.chat_input[0].set_value('What is due this week?').run()
    assert not app.exception
    button(app, 'What should I prioritise first?').click().run()           # a follow-up button
    assert 'priorit' in chat_texts(app)[-1].lower()
    before = len(list_tasks(path=ui_db))
    app.chat_input[0].set_value('Add task UI undo task due Friday 5pm').run()
    button(app, 'Confirm change').click().run()
    assert len(list_tasks(path=ui_db)) == before + 1
    button(app, 'Undo the last change').click().run()
    assert any(w.value.startswith('Pending confirmation: undo adding task') for w in app.warning)
    button(app, 'Undo it').click().run()
    assert not app.exception and len(list_tasks(path=ui_db)) == before
    assert chat_texts(app)[-1].startswith('✅ Undone: adding task “UI undo task”')


def test_reminders_are_synchronised_on_start(ui_db):
    seed(path=ui_db)
    start('🔔 Reminder Centre')
    assert list_reminders(path=ui_db)


def test_erase_button_disabled_until_delete_typed(ui_db):
    seed(path=ui_db)
    app = start('⚙️ Preferences & Privacy')
    assert button(app, 'Erase everything').disabled
    next(t for t in app.text_input if t.key == 'erase_confirm').input('DELETE').run()
    button(app, 'Erase everything').click().run()
    assert not list_tasks(path=ui_db)


def test_passcode_gate_blocks_until_unlocked(ui_db, monkeypatch):
    monkeypatch.setenv('STUDYFLOW_PASSCODE', 'cp2-demo-pass')
    app = AppTest.from_file(APP, default_timeout=90)
    app.run()
    assert not app.menu_button  # navigation hidden while locked
    # Form values are committed only when the form is submitted, so no run() in between.
    next(t for t in app.text_input if t.label == 'Passcode').input('wrong')
    button(app, 'Unlock').click().run()
    assert app.error and not app.menu_button
    next(t for t in app.text_input if t.label == 'Passcode').input('cp2-demo-pass')
    button(app, 'Unlock').click().run()
    assert app.menu_button and not app.exception
