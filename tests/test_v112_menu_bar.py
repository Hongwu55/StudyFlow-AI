"""Version 1.12: menu bar at the top, assistant in the left panel.

- The page menu is a bar at the top of every page. Manage Timetable and Technical are drop-downs; the old Home quick
  actions (Add task, Plan study, Add class, My week) are in the Manage Timetable drop-down (reworked in version 1.13).
- The left panel holds only the assistant (on every page except the full 💬 AI Chatbot page).
- Home reminders sit under Progress.
- The test tasks and the feedback questionnaire link are gone; "Load sample demo records" is in 🛠️ Explainability (called Technical before v1.15).
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import MENU_KEYS, SECTIONS, current_section, menu_popover, open_section
from src.event_service import list_events
from src.storage import init_db, local_now
from src.task_service import create_task, list_tasks


@pytest.fixture
def ui(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'menu.sqlite3'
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


def add(db, title, days=2):
    return create_task(title=title, description='', category='Assignment',
                       deadline=(local_now() + timedelta(days=days)).replace(second=0, microsecond=0),
                       estimated_minutes=60, importance=3, difficulty=3, path=db)


def radio(app, key):
    return next(r for r in app.radio if r.key == key)


# ---------------------------------------------------------------------------------------- menu bar
def test_menu_bar_has_every_section_in_the_main_area(ui):
    _, start = ui
    app = start()
    labels = {w.key: w.label for w in app.main.get('button') + app.main.get('menu_button')}
    labels[MENU_KEYS['🗂️ Manage Timetable']] = menu_popover(app).proto.popover.label     # a pop-over (v1.13)
    assert [labels[MENU_KEYS[s]] for s in SECTIONS] == list(SECTIONS)
    assert not app.sidebar.radio                         # no menu in the left panel any more
    assert {m.key for m in app.menu_button} == {'menu_technical'}


# Version 1.13 changed the Manage Timetable drop-down; its tests are in tests/test_v113_timetable_menu.py.


def test_technical_drop_down_and_plain_sections(ui):
    _, start = ui
    app = start()
    app.menu_button(key='menu_technical').click('🔬 Evaluation Centre').run()
    assert not app.exception and 'Evaluation' in app.title[0].value
    app.button(key='menu_reminders').click().run()
    assert current_section(app) == '🔔 Reminder Centre' and not app.exception
    app.button(key='menu_home').click().run()
    assert app.title[0].value == '🏠 Home'


def test_quick_action_row_is_gone_from_home(ui):
    _, start = ui
    labels = {b.label for b in start().button}
    assert not {'➕ Add task', '📆 Plan study', '📅 Add class', '🗓️ My week'} & labels


# ----------------------------------------------------------------------------------- left panel
def test_left_panel_holds_only_the_assistant(ui):
    _, start = ui
    app = start()
    assert [h.value for h in app.sidebar.header] == ['💬 StudyFlow assistant']
    side_buttons = {b.label for b in app.sidebar.button}
    assert {'Help me plan my day', 'Open full chat →'} <= side_buttons
    assert 'Load sample demo records' not in side_buttons
    side_text = ' '.join(e.value for e in app.sidebar.expander) if app.sidebar.expander else ''
    assert 'Test tasks' not in side_text
    assert not any('questionnaire' in str(getattr(e, 'label', '')) for e in app.sidebar.get('link_button'))


def test_assistant_answers_on_any_page(ui):
    db, start = ui
    add(db, 'Essay')
    app = start()
    open_section(app, '🔔 Reminder Centre')
    next(t for t in app.text_input if t.key == 'side_question').input('What is due this week?')
    next(b for b in app.sidebar.button if b.label == 'Ask').click().run()
    assert not app.exception and current_section(app) == '🔔 Reminder Centre'
    assert any('Essay' in m.value for msg in app.sidebar.chat_message for m in msg.markdown)


def test_full_chat_page_has_no_second_copy_in_the_panel(ui):
    _, start = ui
    app = start()
    open_section(app, '💬 AI Chatbot')
    assert not any(t.key == 'side_question' for t in app.text_input)
    assert any('full chat is open' in c.value for c in app.sidebar.caption)


# -------------------------------------------------------------------------------------- Technical
def test_demo_records_load_from_technical(ui):
    db, start = ui
    app = start()
    open_section(app, '🛠️ Explainability')
    assert any('Sample demo records' in m.value for m in app.markdown)
    assert any('version' in c.value for c in app.caption)
    app.button(key='load_demo').click().run()
    assert not app.exception and list_tasks(path=db) and list_events(path=db)


def test_public_banner_no_longer_points_to_the_sidebar():
    source = (Path(__file__).resolve().parents[1] / 'app.py').read_text(encoding='utf-8')
    assert 'are in the sidebar' not in source and 'listed in the sidebar' not in source
    assert 'Give feedback (questionnaire)' not in source and 'Test tasks (T1' not in source
