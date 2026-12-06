"""Browser copy of a public visitor's data: data survives a server restart (reboot, new push or sleep).

Before this change a restart wiped the visitor databases, so the visitor's link opened a new database with the
demo records again: deleted records came back and new records were lost.
"""
from __future__ import annotations

import base64
import gzip
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from src import browser_backup, public_mode
from src.event_service import create_event, list_events
from src.storage import init_db, set_database_resolver
from src.task_service import create_task, delete_tasks, list_tasks

NOW = datetime(2026, 12, 7, 9, 0)


def visitor_db(base: Path) -> tuple[str, Path]:
    token = public_mode.new_token()
    path = public_mode.session_db(token, base)
    init_db(path)
    return token, path


def add_task(path, title):
    return create_task(title=title, description='', category='Assignment', deadline=NOW + timedelta(days=3),
                       estimated_minutes=60, importance=3, difficulty=3, now=NOW, path=path)


def test_restart_keeps_deletions_and_new_records(tmp_path):
    token, path = visitor_db(tmp_path / 'server')
    keep, gone = add_task(path, 'Keep me'), add_task(path, 'Delete me')
    delete_tasks([gone], path=path)
    create_event(title='Lecture', event_type='Class', start_at=NOW + timedelta(hours=2),
                 end_at=NOW + timedelta(hours=3), path=path)
    copy = browser_backup.snapshot(path, token)

    restarted = public_mode.session_db(token, tmp_path / 'new_server')      # the server folder is empty again
    restarted.parent.mkdir()
    assert browser_backup.restore(copy, token, restarted)
    assert [t['title'] for t in list_tasks(path=restarted)] == ['Keep me']
    assert [e['title'] for e in list_events(path=restarted)] == ['Lecture']
    assert not list(restarted.parent.glob('*.restore'))                      # no temporary file left behind


def test_copy_is_small_and_snapshot_leaves_no_files(tmp_path):
    token, path = visitor_db(tmp_path)
    for n in range(30):
        add_task(path, f'Task {n}')
    copy = browser_backup.snapshot(path, token)
    assert copy['format'] == 1 and copy['token'] == token
    assert len(copy['database']) < 60_000                                    # browsers keep about 5 MB per site
    assert sorted(p.name for p in tmp_path.iterdir()) == [path.name]


def test_fingerprint_changes_only_when_data_changes(tmp_path):
    _, path = visitor_db(tmp_path)
    first = browser_backup.fingerprint(path)
    assert browser_backup.fingerprint(path) == first
    add_task(path, 'New')
    assert browser_backup.fingerprint(path) != first
    assert browser_backup.fingerprint(tmp_path / 'missing.sqlite3') is None


def test_copy_of_another_visitor_is_not_restored(tmp_path):
    token, path = visitor_db(tmp_path / 'a')
    copy = browser_backup.snapshot(path, token)
    other = public_mode.new_token()
    target = public_mode.session_db(other, tmp_path)
    assert not browser_backup.restore(copy, other, target) and not target.exists()


def packed(raw: bytes) -> str:
    return base64.b64encode(gzip.compress(raw)).decode()


@pytest.mark.parametrize('change', ['format', 'not_base64', 'not_gzip', 'not_sqlite', 'too_big', 'missing'])
def test_damaged_or_wrong_copies_are_ignored(tmp_path, change):
    token, path = visitor_db(tmp_path / 'a')
    copy = browser_backup.snapshot(path, token)
    if change == 'format':
        copy['format'] = 99
    elif change == 'not_base64':
        copy['database'] = '***'
    elif change == 'not_gzip':
        copy['database'] = base64.b64encode(b'plain text').decode()
    elif change == 'not_sqlite':
        copy['database'] = packed(b'hello world' * 100)
    elif change == 'too_big':                                               # a "zip bomb" is stopped early
        copy['database'] = packed(browser_backup.SQLITE_HEADER + bytes(browser_backup.MAX_DATABASE_BYTES + 10))
    else:
        del copy['database']
    target = public_mode.session_db(token, tmp_path)
    assert not browser_backup.restore(copy, token, target) and not target.exists()
    assert not browser_backup.restore('not a dict', token, target)


def test_database_with_a_trigger_or_missing_tables_is_refused(tmp_path):
    token, path = visitor_db(tmp_path / 'a')
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TRIGGER sneaky AFTER INSERT ON tasks BEGIN DELETE FROM tasks; END')
    conn.close()
    target = public_mode.session_db(token, tmp_path)
    assert not browser_backup.restore(browser_backup.snapshot(path, token), token, target)

    other = tmp_path / 'other.sqlite3'
    with sqlite3.connect(other) as conn:
        conn.execute('CREATE TABLE notes (text TEXT)')
    conn.close()
    assert not browser_backup.restore(browser_backup.snapshot(other, token), token, target)
    assert not target.exists()


def test_public_app_waits_for_the_browser_then_can_start_without_it(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    monkeypatch.setenv('STUDYFLOW_PUBLIC_DEMO', '1')
    monkeypatch.setenv('STUDYFLOW_PUBLIC_DIR', str(tmp_path / 'sessions'))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    try:
        app = st_testing.AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=90)
        app.run()
        assert not app.exception, [e.value for e in app.exception]
        assert any('Loading your saved data' in i.value for i in app.info)      # asks the browser first
        next(b for b in app.button if b.label == 'Start without saved data').click().run()
        assert not app.exception and app.title[0].value == '🏠 Home'
        assert len(list((tmp_path / 'sessions').glob('*.sqlite3'))) == 1        # new database with the demo records
    finally:
        set_database_resolver(None)                                          # do not affect later tests
