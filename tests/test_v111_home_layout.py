"""Version 1.11: the Home page layout.

- Due reminders are shown on Home with Acknowledge, Snooze (5/15/30/60 min) and Dismiss.
- The assistant has a panel on Home and answers there (no switch to the chatbot page); changes are confirmed there.
  (Version 1.12 moved that panel to the left side of every page; these tests now use it there.)
- Progress sits beside today's schedule; "My tasks" uses the full page width.
- Clicking the day chart opens a larger copy in a pop-up labelled "Today's schedule".
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from evaluation.ui_pages import current_section
from src.reminder_service import due_reminders, list_reminders, set_reminder_settings, sync_reminders
from src.storage import init_db, local_now
from src.task_service import create_task, list_tasks


@pytest.fixture
def home(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'home.sqlite3'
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


def add(db, title, hours, **kw):
    return create_task(title=title, description='', category=kw.get('category', 'Assignment'),
                       deadline=(local_now() + timedelta(hours=hours)).replace(second=0, microsecond=0),
                       estimated_minutes=60, importance=kw.get('importance', 4), difficulty=3, path=db)


def due_reminder(db):
    """A task due in about 18 minutes gives a deadline reminder that is due now (quiet hours switched off)."""
    set_reminder_settings(enabled=True, quiet_start='00:00', quiet_end='00:00', study_lead_minutes=15, path=db)
    add(db, 'Lab sheet', 0.3)
    sync_reminders(now=local_now(), path=db)
    due = due_reminders(now=local_now(), path=db)
    assert due, list_reminders(path=db)
    return due[0]


def button(app, key):
    return next(b for b in app.button if b.key == key)


# ------------------------------------------------------------------------------------------- layout
def test_home_sections_come_in_the_new_order(home):
    db, start = home
    add(db, 'Essay', 48)
    app = start()
    heads = [h.value for h in app.subheader]
    # Version 1.12: the assistant moved to the left panel and the reminders sit under Progress
    order = ["📌 Today's schedule", '📈 Progress', '🔔 Reminders',
             '✅ My tasks — what to work on first']
    assert [h for h in heads if h in order] == order
    assert any('Due in 7 days' in m.value for m in app.markdown)    # the count tiles (labels wrap)


def test_my_tasks_table_is_wider(home):
    db, start = home
    for i in range(9):
        add(db, f'Task {i}', 24 + i)
    app = start()
    table = next(d for d in app.dataframe if 'Category' in d.value.columns)
    assert {'Category', 'Score / 100', 'Deadline (MYT)', 'Priority'} <= set(table.value.columns)
    assert len(table.value) == 8


# ---------------------------------------------------------------------------------------- reminders
def test_home_reminder_can_be_acknowledged(home):
    db, start = home
    item = due_reminder(db)
    app = start()
    assert any('Lab sheet' in m.value for m in app.markdown)
    button(app, f"home_ack_{item['id']}").click().run()
    assert not app.exception
    assert next(r for r in list_reminders(path=db) if r['id'] == item['id'])['status'] == 'Acknowledged'


def test_home_reminder_can_be_snoozed_from_the_pop_over(home):
    db, start = home
    item = due_reminder(db)
    app = start()
    # The deadline is about 18 minutes away, so only the lengths that end before it are offered
    keys = {b.key for b in app.button}
    assert {f"home_snooze_{m}_{item['id']}" for m in (5, 15)} <= keys
    assert not {f"home_snooze_{m}_{item['id']}" for m in (30, 60)} & keys
    button(app, f"home_snooze_5_{item['id']}").click().run()
    assert not app.exception and not app.error
    row = next(r for r in list_reminders(path=db) if r['id'] == item['id'])
    assert row['status'] == 'Snoozed'
    assert datetime.fromisoformat(row['scheduled_at']) > local_now() + timedelta(minutes=3)


def test_home_reminder_can_be_dismissed(home):
    db, start = home
    item = due_reminder(db)
    app = start()
    button(app, f"home_dismiss_{item['id']}").click().run()
    assert next(r for r in list_reminders(path=db) if r['id'] == item['id'])['status'] == 'Dismissed'


# -------------------------------------------------------------------------------------- chat panel
def test_home_question_is_answered_on_home(home):
    db, start = home
    add(db, 'Essay', 48)
    app = start()
    next(t for t in app.text_input if t.key == 'side_question').input('What should I prioritise first?')
    next(b for b in app.button if b.label == 'Ask').click().run()
    assert not app.exception and current_section(app) == '🏠 Home'
    assert any('Essay' in m.value for msg in app.chat_message for m in msg.markdown)


def test_home_quick_question_and_clear(home):
    db, start = home
    add(db, 'Essay', 48)
    app = start()
    button(app, 'side_quick_1_What is due this week?').click().run()
    assert not app.exception and current_section(app) == '🏠 Home'
    assert len(app.session_state['chat_messages']) == 2
    button(app, 'side_chat_clear').click().run()
    assert not app.session_state['chat_messages']


def test_home_change_is_confirmed_on_home(home):
    db, start = home
    app = start()
    next(t for t in app.text_input if t.key == 'side_question').input('I have a Physics quiz next Monday 9am')
    next(b for b in app.button if b.label == 'Ask').click().run()
    assert not list_tasks(path=db)
    assert not any(t.key == 'side_question' for t in app.text_input)     # confirm or cancel first
    confirm = button(app, 'side_confirm')
    assert confirm.label == '✓ Confirm'
    confirm.click().run()
    assert not app.exception and [t['title'] for t in list_tasks(path=db)] == ['Physics quiz']
    assert current_section(app) == '🏠 Home'


def test_home_change_can_be_cancelled(home):
    db, start = home
    app = start()
    next(t for t in app.text_input if t.key == 'side_question').input('I have a Physics quiz next Monday 9am')
    next(b for b in app.button if b.label == 'Ask').click().run()
    button(app, 'side_cancel').click().run()
    assert not list_tasks(path=db)
    assert any(t.key == 'side_question' for t in app.text_input)


def test_chat_is_shared_with_the_chatbot_page(home):
    db, start = home
    add(db, 'Essay', 48)
    app = start()
    next(t for t in app.text_input if t.key == 'side_question').input('What is due this week?')
    next(b for b in app.button if b.label == 'Ask').click().run()
    button(app, 'side_open_chat').click().run()
    assert current_section(app) == '💬 AI Chatbot'
    assert any('Essay' in m.value for msg in app.chat_message for m in msg.markdown)


# ------------------------------------------------------------------------------------ larger chart
def test_home_chart_listens_for_clicks(home):
    db, start = home
    add(db, 'Essay', 48)
    app = start()
    charts = app.get('vega_lite_chart')
    if not charts:
        pytest.skip('no spare time left today, so no chart to click')
    spec = charts[0].proto.spec
    for name in ('pick_area', 'pick_bar', 'pick_due'):
        assert name in spec
    assert any('Click the chart to see it larger' in c.value for c in app.caption)


def _timeline(now):
    from src.calendar_service import day_timeline
    return day_timeline(day=now.date(), now=now)


def test_large_chart_is_labelled_and_taller(home):
    import app as studyflow
    db, _ = home
    now = datetime.combine(date.today(), datetime.min.time()).replace(hour=9)
    add(db, 'Essay', 30)
    timeline = _timeline(now)
    if not timeline['rows']:
        pytest.skip('no rows today')
    small = studyflow.day_chart(timeline, now.date(), now, pickable=True).to_dict()
    big = studyflow.day_chart(timeline, now.date(), now, title="📌 Today's schedule · test").to_dict()
    assert big['title']['text'] == "📌 Today's schedule · test"
    assert big['height'] > small['height']
    assert 'title' not in small
    # Altair may lift layer selections to the top of the chart, so look in both places
    params = [p['name'] for p in small.get('params', [])]
    params += [p['name'] for layer in small['layer'] for p in layer.get('params', [])]
    assert set(studyflow.pick_names()) <= set(params)
    assert not big.get('params') and not any(layer.get('params') for layer in big['layer'])   # not clickable


def test_labels_are_longer_in_the_large_chart():
    import app as studyflow
    name = 'Artificial Intelligence lecture'
    assert studyflow._fit_label(name, 2) == 'Artificia…'
    assert studyflow._fit_label(name, 2, 10) == 'Artificial Intellig…'
    assert studyflow._fit_label(name, 4, 10) == name
