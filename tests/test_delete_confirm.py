"""Version 1.6: delete by ticking table rows, then confirm in a pop-up (tasks, saved study sessions, fixed events)."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import open_page
from src.event_service import create_event, list_events
from src.scheduling_service import list_study_blocks
from src.storage import db_connection, init_db
from src.task_service import create_task, list_tasks, set_task_status


@pytest.fixture
def ui(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'ui.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    init_db(db)

    def start(page: str):
        app = st_testing.AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=90)
        app.run()
        open_page(app, page)
        assert not app.exception, [e.value for e in app.exception]
        return app
    return db, start


def add_task(db, title, status='Not started'):
    tid = create_task(title=title, description='', category='Assignment',
                      deadline=datetime.now().replace(second=0, microsecond=0) + timedelta(days=3),
                      estimated_minutes=60, importance=3, difficulty=3, path=db)
    if status != 'Not started':
        set_task_status(tid, status, path=db)
    return tid


def tick(app, table: str, column: str, wanted):
    """Tick the rows of a table whose ``column`` value passes ``wanted`` (like clicking their tick-boxes)."""
    frame = next(d for d in app.dataframe if d.key and d.key.startswith(f'{table}_'))
    rows = [i for i, value in enumerate(frame.value[column]) if wanted(value)]
    app.session_state[frame.key] = {'selection': {'rows': rows, 'columns': []}}
    app.run()
    assert not app.exception, [e.value for e in app.exception]
    return rows


def button(app, label):
    return next(b for b in app.button if b.label == label)


def text(app) -> str:
    return '\n'.join(m.value for m in app.markdown)


def open_manage_tasks(start):
    app = start('✅ Task Management')
    view = next(r for r in app.radio if r.key == 'task_view')
    view.set_value(view.options[1]).run()
    return app, view


def test_delete_button_is_disabled_until_rows_are_ticked(ui):
    db, start = ui
    add_task(db, 'Essay')
    app, _ = open_manage_tasks(start)
    assert button(app, '🗑️ Delete selected tasks').disabled
    assert not any(b.label == 'I understand deletion is permanent' for b in app.checkbox)   # old flow is gone


def test_ticked_tasks_are_deleted_only_after_confirming_in_the_pop_up(ui):
    db, start = ui
    for title in ('Essay', 'Lab report', 'Quiz revision'):
        add_task(db, title)
    app, view = open_manage_tasks(start)
    tick(app, 'task_table', 'Task', lambda t: t in ('Essay', 'Quiz revision'))
    button(app, '🗑️ Delete 2 selected task(s)').click().run()
    shown = text(app)
    assert 'Are you sure you want to delete?' in shown
    assert 'The selected 2 tasks will be deleted permanently.' in shown
    assert 'Essay' in shown and 'Quiz revision' in shown and 'Lab report' not in shown
    assert len(list_tasks(path=db)) == 3                       # nothing deleted before confirming
    button(app, '🗑️ Yes, delete').click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert [t['title'] for t in list_tasks(path=db)] == ['Lab report']
    assert any('2 tasks deleted' in s.value for s in app.success)
    assert next(r for r in app.radio if r.key == 'task_view').value == view.options[1]   # stays on the list


def test_cancel_in_the_pop_up_keeps_the_tasks(ui):
    db, start = ui
    for title in ('Essay', 'Lab report'):
        add_task(db, title)
    app, _ = open_manage_tasks(start)
    tick(app, 'task_table', 'Task', lambda t: t == 'Essay')
    button(app, '🗑️ Delete 1 selected task(s)').click().run()
    assert 'The selected 1 task will be deleted permanently.' in text(app)
    button(app, 'Cancel').click().run()
    assert not app.exception and len(list_tasks(path=db)) == 2
    assert not any(b.label == '🗑️ Yes, delete' for b in app.button)   # the pop-up closed


def test_completed_tasks_can_be_ticked_for_delete_but_not_marked_again(ui):
    db, start = ui
    add_task(db, 'Essay')
    add_task(db, 'Old quiz', status='Completed')
    app, _ = open_manage_tasks(start)
    tick(app, 'task_table', 'Task', lambda t: True)
    assert button(app, '✓ Mark 1 selected task(s) completed')       # only the unfinished one
    button(app, '🗑️ Delete 2 selected task(s)').click().run()
    button(app, '🗑️ Yes, delete').click().run()
    assert not app.exception and not list_tasks(path=db)


def test_marking_ticked_tasks_completed_still_works(ui):
    db, start = ui
    add_task(db, 'Essay')
    add_task(db, 'Lab report')
    app, _ = open_manage_tasks(start)
    tick(app, 'task_table', 'Task', lambda t: True)
    button(app, '✓ Mark 2 selected task(s) completed').click().run()
    assert not app.exception and {t['status'] for t in list_tasks(path=db)} == {'Completed'}


def test_ticked_fixed_events_are_deleted_after_confirming(ui):
    db, start = ui
    base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    for i in range(3):
        create_event(title=f'Lecture {i}', event_type='Class', start_at=base + timedelta(days=i),
                     end_at=base + timedelta(days=i, hours=1), path=db)
    app = start('📅 Fixed Schedule')
    view = next(r for r in app.radio if r.key == 'event_view')
    view.set_value(view.options[1]).run()
    tick(app, 'event_table', 'Event', lambda e: e != 'Lecture 1')
    button(app, '🗑️ Delete 2 selected fixed event(s)').click().run()
    assert 'The selected 2 fixed events will be deleted permanently.' in text(app)
    button(app, '🗑️ Yes, delete').click().run()
    assert not app.exception
    assert [e['title'] for e in list_events(path=db)] == ['Lecture 1']
    assert any('2 fixed events deleted' in s.value for s in app.success)


def test_ticked_study_sessions_are_deleted_after_confirming(ui):
    db, start = ui
    tid = add_task(db, 'Essay')
    day = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=2)
    with db_connection(db) as conn:
        for h in (0, 2):
            conn.execute('INSERT INTO study_blocks(task_id,start_at,end_at,created_at) VALUES (?,?,?,?)',
                         (tid, (day + timedelta(hours=h)).isoformat(timespec='minutes'),
                          (day + timedelta(hours=h + 1)).isoformat(timespec='minutes'), '2026-12-01T00:00:00Z'))
    app = start('📆 Schedule Recommendations')
    tick(app, 'block_table', 'Task', lambda t: True)
    button(app, '🗑️ Delete 2 selected study session(s)').click().run()
    assert 'The selected 2 study sessions will be deleted permanently.' in text(app)
    button(app, '🗑️ Yes, delete').click().run()
    assert not app.exception and not list_study_blocks(path=db)
    assert any('2 study sessions deleted' in s.value for s in app.success)
