"""Public test deployment: per-visitor databases, token checks, clean-up and settings."""
from __future__ import annotations

import os
import time

import pytest

from src import public_mode
from src.storage import database_path, init_db, set_database_resolver
from src.task_service import list_tasks
from seed_demo import seed


def test_enabled_only_for_explicit_true_values():
    assert public_mode.enabled({'STUDYFLOW_PUBLIC_DEMO': '1'})
    assert public_mode.enabled({'STUDYFLOW_PUBLIC_DEMO': ' TRUE '})
    assert not public_mode.enabled({'STUDYFLOW_PUBLIC_DEMO': '0'})
    assert not public_mode.enabled({})


def test_tokens_are_random_hex_and_validated():
    a, b = public_mode.new_token(), public_mode.new_token()
    assert a != b and public_mode.valid_token(a) and len(a) == 32
    for bad in ('', 'abc', '../' + a[:29], a.upper(), a + '0', None, 12):
        assert not public_mode.valid_token(bad)


def test_session_db_stays_inside_the_sessions_folder(tmp_path):
    token = public_mode.new_token()
    assert public_mode.session_db(token, tmp_path) == tmp_path / f'{token}.sqlite3'
    with pytest.raises(ValueError):
        public_mode.session_db('../../etc/passwd', tmp_path)


def test_feedback_url_must_be_https():
    assert public_mode.feedback_url({'STUDYFLOW_FEEDBACK_URL': 'https://forms.gle/abc'}) == 'https://forms.gle/abc'
    assert public_mode.feedback_url({'STUDYFLOW_FEEDBACK_URL': 'http://forms.gle/abc'}) == ''
    assert public_mode.feedback_url({'STUDYFLOW_FEEDBACK_URL': 'javascript:alert(1)'}) == ''
    assert public_mode.feedback_url({}) == ''


def test_purge_removes_only_old_visitor_databases(tmp_path):
    old, fresh = public_mode.new_token(), public_mode.new_token()
    for name in (f'{old}.sqlite3', f'{old}.sqlite3-journal', f'{fresh}.sqlite3', 'keep-me.sqlite3'):
        (tmp_path / name).write_text('x')
    past = time.time() - 30 * 3600
    for name in (f'{old}.sqlite3', f'{old}.sqlite3-journal', 'keep-me.sqlite3'):
        os.utime(tmp_path / name, (past, past))
    assert public_mode.purge_expired(tmp_path) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([f'{fresh}.sqlite3', 'keep-me.sqlite3'])
    assert public_mode.purge_expired(tmp_path / 'missing') == 0


def test_resolver_gives_each_visitor_separate_data(tmp_path):
    current = {'token': public_mode.new_token()}
    first, second = current['token'], public_mode.new_token()
    set_database_resolver(lambda: public_mode.session_db(current['token'], tmp_path))
    try:
        assert database_path() == tmp_path / f'{first}.sqlite3'
        init_db()
        seed()
        assert len(list_tasks()) == 7
        current['token'] = second
        init_db()
        assert list_tasks() == []          # the second visitor cannot see the first visitor's tasks
        current['token'] = first
        assert len(list_tasks()) == 7
    finally:
        set_database_resolver(None)
    assert database_path().name != f'{first}.sqlite3'


def test_evaluation_tasks_match_the_guide():
    codes = [code for code, _ in public_mode.EVALUATION_TASKS]
    assert codes == [f'T{i}' for i in range(1, 9)]


def test_cloud_entry_point_is_public_and_local_app_stays_localhost_only():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    assert 'address = "localhost"' in (root / '.streamlit' / 'config.toml').read_text(encoding='utf-8')
    assert 'address = "0.0.0.0"' in (root / 'deploy' / '.streamlit' / 'config.toml').read_text(encoding='utf-8')
    entry = (root / 'deploy' / 'streamlit_app.py').read_text(encoding='utf-8')
    assert "setdefault('STUDYFLOW_PUBLIC_DEMO', '1')" in entry and 'app.main()' in entry
