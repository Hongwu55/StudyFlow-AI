"""Version 1.15.1: on the public website, each visitor's database belongs to their own browser.

Until version 1.15 the key of a visitor's database was in the page address (``?s=<key>``). A student who copied the
address and sent it to someone shared their data: everyone who opened that link saw and changed the same tasks.
The key is now kept only in the visitor's browser, a key in the address is ignored, and copies saved by version 1.15
or earlier are moved to a new key that only that browser knows.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

import app
from src import browser_backup, public_mode
from src.storage import init_db, set_database_resolver
from src.task_service import create_task, list_tasks

NOW = datetime(2026, 12, 9, 9, 0)
ROOT = Path(__file__).resolve().parents[1]


def visitor(base: Path, *titles: str) -> tuple[str, Path]:
    """A visitor database on the server with the given task titles."""
    token = public_mode.new_token()
    path = public_mode.session_db(token, base)
    init_db(path)
    for title in titles:
        create_task(title=title, description='', category='Assignment', deadline=NOW + timedelta(days=3),
                    estimated_minutes=60, importance=3, difficulty=3, now=NOW, path=path)
    return token, path


def titles(path: Path) -> list[str]:
    return [task['title'] for task in list_tasks(path=path)]


# ----------------------------------------------------------------------------- choosing the visitor's database
def test_browser_token_with_a_database_on_the_server_is_kept(tmp_path):
    token, _ = visitor(tmp_path, 'My lab report')
    assert public_mode.choose_database({'found': True, 'token': token, 'payload': None}, tmp_path) == (token, 'kept')


def test_browser_copy_is_restored_after_a_server_restart(tmp_path):
    token, path = visitor(tmp_path / 'old_server', 'My lab report')
    copy = browser_backup.snapshot(path, token)
    chosen, how = public_mode.choose_database({'found': True, 'token': token, 'payload': copy}, tmp_path / 'new')
    assert (chosen, how) == (token, 'restored')
    assert titles(public_mode.session_db(token, tmp_path / 'new')) == ['My lab report']


def test_copy_from_version_1_15_moves_to_a_new_key_and_never_opens_the_shared_database(tmp_path):
    shared, path = visitor(tmp_path, 'Owner task')
    copy = browser_backup.snapshot(path, shared)                     # this browser's own copy, saved by 1.15
    create_task(title='Added by someone with the link', description='', category='Assignment',
                deadline=NOW + timedelta(days=2), estimated_minutes=60, importance=3, difficulty=3, now=NOW,
                path=path)
    chosen, how = public_mode.choose_database({'found': True, 'legacy': True, 'token': shared, 'payload': copy},
                                              tmp_path)
    assert how == 'moved' and public_mode.valid_token(chosen) and chosen != shared
    assert titles(public_mode.session_db(chosen, tmp_path)) == ['Owner task']      # its own copy, not the shared one
    assert sorted(titles(path)) == ['Added by someone with the link', 'Owner task']  # shared database untouched


@pytest.mark.parametrize('answer', [
    None, 'text', {'found': False}, {'found': True, 'token': '../../etc/passwd'},
    {'found': True, 'token': 'ABC'}, {'found': True, 'legacy': True, 'token': None},
])
def test_unusable_answers_start_a_new_database(tmp_path, answer):
    assert public_mode.choose_database(answer, tmp_path) == (None, 'new')


def test_token_without_a_database_or_valid_copy_starts_a_new_database(tmp_path):
    token = public_mode.new_token()
    assert public_mode.choose_database({'found': True, 'token': token, 'payload': None}, tmp_path) == (None, 'new')
    other, path = visitor(tmp_path / 'elsewhere', 'Someone else')
    stolen = browser_backup.snapshot(path, other)                      # a copy that belongs to another key
    assert public_mode.choose_database({'found': True, 'token': token, 'payload': stolen}, tmp_path) == (None, 'new')
    legacy = {'found': True, 'legacy': True, 'token': token, 'payload': stolen}
    assert public_mode.choose_database(legacy, tmp_path) == (None, 'new')


# ----------------------------------------------------------------------------- the website itself
def public_app(tmp_path, monkeypatch):
    st_testing = pytest.importorskip('streamlit.testing.v1')
    monkeypatch.setenv('STUDYFLOW_PUBLIC_DEMO', '1')
    monkeypatch.setenv('STUDYFLOW_PUBLIC_DIR', str(tmp_path / 'sessions'))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    for name in ('STUDYFLOW_LLM_API_KEY', 'OPENAI_API_KEY', 'STUDYFLOW_LLM_BASE_URL'):
        monkeypatch.delenv(name, raising=False)
    return st_testing.AppTest.from_file(str(ROOT / 'app.py'), default_timeout=90)


def test_shared_link_with_another_visitors_key_does_not_open_their_data(tmp_path, monkeypatch):
    sessions = tmp_path / 'sessions'
    owner, owner_db = visitor(sessions, 'Owner private task')
    page = public_app(tmp_path, monkeypatch)
    page.query_params['s'] = owner                     # the owner's copied address, opened in another browser
    try:
        page.run()
        assert not page.exception, [e.value for e in page.exception]
        assert any('Loading your saved data' in i.value for i in page.info)    # asks this browser, not the link
        next(b for b in page.button if b.label == 'Start without saved data').click().run()
        assert not page.exception and page.title[0].value == '🏠 Home'
        mine = page.session_state['public_token']
        assert mine != owner and 's' not in page.query_params                    # key removed from the address
        mine_db = public_mode.session_db(mine, sessions)
        assert mine_db.exists() and 'Owner private task' not in titles(mine_db)    # demo records only
        assert titles(owner_db) == ['Owner private task']                         # the owner's data is unchanged
        assert len(list(sessions.glob('*.sqlite3'))) == 2
    finally:
        set_database_resolver(None)


def test_address_never_shows_the_key(tmp_path, monkeypatch):
    page = public_app(tmp_path, monkeypatch)
    try:
        page.run()
        next(b for b in page.button if b.label == 'Start without saved data').click().run()
        assert not page.exception and 's' not in page.query_params
        assert public_mode.valid_token(page.session_state['public_token'])
    finally:
        set_database_resolver(None)


def test_browser_script_keeps_the_key_in_the_browser_and_replaces_old_copies():
    js = app.BROWSER_STORE_JS
    assert 'data.token ||' not in js                                    # the page address can no longer choose
    assert "'studyflow_ai_backup_v2:'" in js and "'studyflow_ai_backup_v1:'" in js
    assert 'found.legacy = true' in js and 'removeOldCopies()' in js
    assert js.index('localStorage.setItem(LAST') < js.index('localStorage.setItem(PREFIX')


def test_public_wording_says_private_to_this_browser():
    source = (ROOT / 'app.py').read_text(encoding='utf-8')
    assert 'private to this page link' not in source
    assert 'private to this browser' in source
    assert "st.query_params['s'] =" not in source
