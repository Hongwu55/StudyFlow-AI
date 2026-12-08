"""Version 1.13: Manage Timetable menu, assistant panel order, Home heading and browser tab title.

- Manage Timetable opens four items: ✅ Task, 📅 Fixed schedule, 📆 Schedule Recommendation and 🗓️ Calendar. Clicking
  Task or Fixed schedule shows its choices on the right (add, or view and manage); choosing one opens that page and
  view and closes the menu.
- The assistant panel: question box at the top, two suggestions under it, answers at the bottom with the newest
  exchange first.
- Home starts with the heading "AI-Powered Student Productivity and Schedule Management System"; the browser tab is
  called "MyAI Schedule".
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import current_section, menu_popover, open_timetable
from src.storage import init_db, local_now
from src.task_service import create_task

APP = Path(__file__).resolve().parents[1] / 'app.py'


@pytest.fixture
def ui(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'v113.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    init_db(db)

    def start():
        app = st_testing.AppTest.from_file(str(APP), default_timeout=90)
        app.run()
        assert not app.exception, [e.value for e in app.exception]
        return app
    return db, start


def add(db, title, days=2):
    return create_task(title=title, description='', category='Assignment',
                       deadline=(local_now() + timedelta(days=days)).replace(second=0, microsecond=0),
                       estimated_minutes=60, importance=3, difficulty=3, path=db)


def menu_keys(app) -> list[str]:
    return [b.key for b in menu_popover(app).button]


def menu_labels(app) -> list[str]:
    return [b.label for b in menu_popover(app).button]


# ------------------------------------------------------------------------------- Manage Timetable menu
def test_timetable_menu_has_four_items(ui):
    _, start = ui
    app = start()
    assert menu_popover(app).proto.popover.label == '🗂️ Manage Timetable'
    assert menu_labels(app) == ['✅ Task ›', '📅 Fixed schedule ›', '📆 Schedule Recommendation', '🗓️ Calendar']
    assert not any('Task Management ›' in label for label in menu_labels(app))      # the v1.12 wording is gone


@pytest.mark.parametrize('item,choices', [
    ('✅ Task', ['➕ Add task', '📋 View and manage tasks']),
    ('📅 Fixed schedule', ['➕ Add class or fixed event', '📆 View and manage']),
])
def test_task_and_fixed_schedule_show_their_choices(ui, item, choices):
    _, start = ui
    app = start()
    open_timetable(app, item)
    assert not app.exception
    assert current_section(app) == '🏠 Home'                       # nothing opened yet
    assert menu_labels(app)[4:] == choices                         # shown next to the four items
    chosen = next(b for b in menu_popover(app).button if b.label.startswith(item))
    assert chosen.proto.type == 'primary'                          # the clicked item is highlighted


@pytest.mark.parametrize('item,choice,page,view', [
    ('✅ Task', 'add', '✅ Task Management', ('task_view', 0)),
    ('✅ Task', 'view', '✅ Task Management', ('task_view', 1)),
    ('📅 Fixed schedule', 'add', '📅 Fixed Schedule', ('event_view', 0)),
    ('📅 Fixed schedule', 'view', '📅 Fixed Schedule', ('event_view', 1)),
    ('📆 Schedule Recommendation', None, '📆 Schedule Recommendations', None),
    ('🗓️ Calendar', None, '🗓️ Weekly Calendar', None),
])
def test_each_choice_opens_its_page_and_closes_the_menu(ui, item, choice, page, view):
    import app as studyflow
    _, start = ui
    app = start()
    open_timetable(app, item, choice)
    assert not app.exception
    assert current_section(app) == '🗂️ Manage Timetable'
    assert next(r for r in app.radio if r.key == 'timetable_view').value == page
    if view:
        key, index = view
        labels = studyflow.TASK_VIEWS if key == 'task_view' else studyflow.EVENT_VIEWS
        assert app.session_state[key] == labels[index]
    popover = menu_popover(app).proto.popover
    assert popover.open is False and popover.type == 'primary'      # closed, and the section is highlighted
    assert len(menu_labels(app)) == 4                               # starts from the four items next time
    assert any(f'Home › 🗂️ Manage Timetable › {page}' == c.value for c in app.caption)


# ---------------------------------------------------------------------------------- assistant panel
def _sidebar_order(app) -> list[str]:
    """The kinds of element in the left panel, top to bottom (a rough outline)."""
    out = []

    def walk(node):
        for child in getattr(node, 'children', {}).values():
            kind = getattr(child, 'type', None)
            key = getattr(child, 'key', None) or ''
            if kind == 'text_input' and key == 'side_question':
                out.append('input')
            elif kind == 'button' and key.startswith(('side_quick', 'side_follow')):
                out.append('suggestion')
            elif kind == 'chat_message':
                out.append('answer')
                continue
            walk(child)
    walk(app.sidebar)
    return out


def test_panel_has_input_then_two_suggestions_then_answers(ui):
    db, start = ui
    add(db, 'Essay')
    app = start()
    assert _sidebar_order(app) == ['input', 'suggestion', 'suggestion']
    next(t for t in app.text_input if t.key == 'side_question').input('What is due this week?')
    next(b for b in app.sidebar.button if b.label == 'Ask').click().run()
    order = _sidebar_order(app)
    assert order[0] == 'input' and order[-1] == 'answer'
    assert order.count('suggestion') <= 2
    assert order.index('answer') > max(i for i, k in enumerate(order) if k != 'answer')


def test_newest_exchange_comes_first(ui):
    db, start = ui
    add(db, 'Essay')
    app = start()
    for question in ('What is due this week?', 'What should I prioritise first?'):
        next(t for t in app.text_input if t.key == 'side_question').input(question)
        next(b for b in app.sidebar.button if b.label == 'Ask').click().run()
    first = app.sidebar.chat_message[0]
    assert first.name == 'user' and first.markdown[0].value == 'What should I prioritise first?'
    assert app.sidebar.chat_message[1].name == 'assistant'


def test_chat_exchanges_groups_and_reverses():
    import app as studyflow
    msgs = [{'role': 'user', 'content': 'a'}, {'role': 'assistant', 'content': 'A'},
            {'role': 'user', 'content': 'b'}, {'role': 'assistant', 'content': 'B'},
            {'role': 'assistant', 'content': 'B2'}]
    groups = studyflow.chat_exchanges(msgs)
    assert [[m['content'] for m in g] for g in groups] == [['b', 'B', 'B2'], ['a', 'A']]
    assert studyflow.chat_exchanges(msgs, limit=1) == [groups[0]]
    assert studyflow.chat_exchanges([{'role': 'assistant', 'content': 'hi'}]) == [[{'role': 'assistant',
                                                                                    'content': 'hi'}]]
    assert len(studyflow.HOME_EXAMPLES) == 2


# ------------------------------------------------------------------------------- heading and tab title
def test_home_heading_and_tab_title(ui):
    import app as studyflow
    _, start = ui
    app = start()
    heading = 'AI-Powered Student Productivity and Schedule Management System'
    assert any(heading in m.value for m in app.markdown)
    assert studyflow.PAGE_TITLE == 'MyAI Schedule'
    assert "set_page_config(page_title=PAGE_TITLE" in APP.read_text(encoding='utf-8')
    assert app.title[0].value == '🏠 Home'
