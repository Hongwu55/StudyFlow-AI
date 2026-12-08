"""Version 1.14: a chatbot "help" that answers what was asked, and the system's name as the big title of Home.

- Plain "help" (or "menu", "what can you do?") gives an overview that starts with the student's own numbers.
- A help request about one topic ("help with classes", "how do I snooze a reminder") gives a short guide to it.
- A greeting, thank-you or goodbye gets a fitting reply (they used to get "outside what I can help with").
- "help me add <a complete task>" is still a change request; "help me plan my day" is still a day plan.
- "AI-Powered Student Productivity and Schedule Management System" is the big title of Home; "🏠 Home" is smaller.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

import src.chatbot_service as cs
from src.event_service import create_event
from src.storage import init_db
from src.task_service import create_task

NOW = datetime(2026, 12, 8, 13, 0)
APP = Path(__file__).resolve().parents[1] / 'app.py'


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / 'help.sqlite3'
    init_db(path)
    monkeypatch.setattr(cs, 'nlu_understand', lambda text: None)       # the rules only
    return path


def add(db, title, days, **kw):
    return create_task(title=title, description='', category=kw.get('category', 'Assignment'),
                       deadline=NOW + timedelta(days=days), estimated_minutes=60, importance=3, difficulty=3,
                       path=db)


def ask(question, db, **kw):
    return cs.answer_question(question, now=NOW, path=db, log=False, **kw)


# ------------------------------------------------------------------------------------- classification
@pytest.mark.parametrize('question,intent', [
    ('help', 'help'), ('Help', 'help'), ('help me', 'help'), ('I need help', 'help'), ('menu', 'help'),
    ('What can you do?', 'help'), ('help with classes', 'help'), ('help with reminders', 'help'),
    ('how do I add a class', 'help'), ('how can I snooze a reminder', 'help'), ('how do I undo', 'help'),
    ('help me with my assignment', 'help'), ('Give me some example questions', 'help'),
    ('hi', 'small_talk'), ('hello there', 'small_talk'), ('thanks!', 'small_talk'), ('tq bro', 'small_talk'),
    ('good morning', 'small_talk'), ('bye', 'small_talk'),
    ('Help me plan my day', 'today_plan'), ('help me prioritise', 'priority'),
    ('hi, what is due this week', 'deadlines'), ('What classes do I have tomorrow?', 'classes'),
])
def test_help_and_greetings_are_recognised(question, intent):
    assert cs.adjust_intent(cs.classify_intent(question), question, NOW) == intent


@pytest.mark.parametrize('question,topic', [
    ('help', None), ('help with tasks', 'tasks'), ('help me with my assignment', 'tasks'),
    ('how do I add a class', 'classes'), ('help with fixed schedule', 'classes'),
    ('help with planning', 'plan'), ('help with academic tasks', 'plan'), ('how do I save the plan', 'plan'),
    ('how can I snooze a reminder', 'reminders'), ('help with priorities', 'priority'),
    ('help with settings', 'preferences'), ('how do I change my study hours', 'preferences'),
    ('how do I undo', 'undo'),
])
def test_help_topic(question, topic):
    assert cs.help_topic(question) == topic


# ------------------------------------------------------------------------------------------ answers
def test_plain_help_uses_the_students_own_data(db_path):
    add(db_path, 'Essay draft', 2)
    add(db_path, 'Old worksheet', -1)
    text = ask('help', db_path)['text']
    assert '2 unfinished tasks' in text and '1 overdue' in text and 'Essay draft' in text
    assert 'I have AI tutorial every Tuesday 2-4pm' in text                   # the change examples are kept
    assert 'help with classes' in text                                         # points to the topic guides
    assert 'Offline assistant (not an LLM):** Ask about upcoming deadlines' not in text   # the old fixed paragraph


def test_help_changes_with_the_data(db_path):
    first = ask('help', db_path)['text']
    add(db_path, 'Lab report', 3)
    assert ask('help', db_path)['text'] != first


def test_each_topic_gets_its_own_guide(db_path):
    add(db_path, 'Essay draft', 2)
    create_event(title='AI tutorial', event_type='Class', start_at=NOW + timedelta(days=1),
                 end_at=NOW + timedelta(days=1, hours=2), path=db_path)
    answers = {q: ask(q, db_path)['text'] for q in (
        'help', 'help with tasks', 'help with classes', 'help with planning', 'help with reminders',
        'help with priorities', 'help with settings', 'how do I undo')}
    assert len(set(answers.values())) == len(answers)                        # never the same text twice
    assert answers['help with tasks'].startswith('**✅ Help with tasks**')
    classes = answers['help with classes']
    assert classes.startswith('**📅 Help with classes') and 'AI tutorial' in classes and '1 class' in classes
    assert 'Manage Timetable › 📅 Fixed schedule' in classes
    assert 'free study time' in answers['help with planning']
    assert 'Snooze' in answers['help with reminders']
    assert '#1 Essay draft' in answers['help with priorities']
    assert '08:00' in answers['help with settings'] or 'study hours are' in answers['help with settings']
    assert 'undo' in answers['how do I undo'].lower()


def test_help_follow_ups_follow_the_topic(db_path):
    assert ask('help with classes', db_path)['follow_ups'][0] == 'When am I busy this week?'
    assert ask('help', db_path)['follow_ups'] == ['What is due this week?', 'Help me plan my day', 'Help with classes']
    assert 'Help' in ask('hi', db_path)['follow_ups']


def test_greetings_get_a_fitting_reply(db_path):
    add(db_path, 'Essay draft', 2)
    hello = ask('hello', db_path)
    assert hello['intent'] == 'small_talk' and hello['text'].startswith('Hi!') and 'Essay draft' in hello['text']
    assert ask('thank you', db_path)['text'].startswith("You're welcome")
    assert ask('bye', db_path)['text'].startswith('Bye')
    assert ask('ok', db_path)['text'].startswith('👍')
    assert 'outside what I can help with' not in ask('hey', db_path)['text']


def test_help_me_add_a_complete_task_is_still_a_change(db_path):
    result = ask('help me add Accounting quiz due Friday 5pm', db_path)
    assert result['mode'] == 'confirmation' and result['proposal']['action'] == 'create_task'
    guide = ask('help me add a task', db_path)                     # no title or date: the guide answers instead
    assert guide['intent'] == 'help' and guide['proposal'] is None and 'Add task Lab report' in guide['text']


def test_the_model_does_not_override_a_help_request(db_path, monkeypatch):
    monkeypatch.setattr(cs, 'nlu_understand', lambda text: {
        'intent': 'create_task', 'confidence': 0.9, 'used': True, 'slots': [], 'tokens': text.split()})
    result = ask('how do I add a task', db_path)
    assert result['intent'] == 'help' and result['mode'] == 'offline' and result['proposal'] is None


# -------------------------------------------------------------------------------------- big title
def test_home_title_is_the_system_name(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'title.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    init_db(db)
    app = st_testing.AppTest.from_file(str(APP), default_timeout=90)
    app.run()
    assert not app.exception
    heading = 'AI-Powered Student Productivity and Schedule Management System'
    big = next(m for m in app.markdown if heading in m.value)
    assert big.value.startswith("<h1 class='home-heading'>")                # a page title, not a sub-heading
    assert app.title[0].value == '🏠 Home'
    source = APP.read_text(encoding='utf-8')
    assert "key='home_title'" in source
    big_size = float(source.split('h1.home-heading {')[1].split('font-size:')[1].split('rem')[0])
    home_size = float(source.split('.st-key-home_title h1 {')[1].split('font-size:')[1].split('rem')[0])
    assert big_size >= 2.5 > home_size                                     # the system name is clearly bigger
