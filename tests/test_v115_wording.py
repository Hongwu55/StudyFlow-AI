"""Version 1.15: wording.

- The day chart caption says "The orange line represents the current time." (was "The orange line is now.").
- The 🛠️ Technical section is now called 🛠️ Explainability (menu bar, page title, breadcrumb).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.ui_pages import MENU_KEYS, SECTIONS, current_section, open_section
from src.storage import init_db

APP = Path(__file__).resolve().parents[1] / 'app.py'


def test_orange_line_caption():
    source = APP.read_text(encoding='utf-8')
    assert 'The orange line represents the current time.' in source
    assert 'The orange line is now.' not in source


def test_technical_is_now_explainability(tmp_path, monkeypatch):
    import app as studyflow
    assert studyflow.TECHNICAL == '🛠️ Explainability' and SECTIONS[-1] == studyflow.TECHNICAL
    st_testing = pytest.importorskip('streamlit.testing.v1')
    db = tmp_path / 'wording.sqlite3'
    monkeypatch.setenv('STUDYFLOW_DB', str(db))
    monkeypatch.delenv('STUDYFLOW_PASSCODE', raising=False)
    init_db(db)
    app = st_testing.AppTest.from_file(str(APP), default_timeout=90)
    app.run()
    assert app.menu_button(key=MENU_KEYS['🛠️ Explainability']).label == '🛠️ Explainability'
    open_section(app, '🛠️ Explainability')
    assert not app.exception and current_section(app) == '🛠️ Explainability'
    assert app.title[0].value == '🛠️ Explainability'
    assert any(c.value == 'Home › 🛠️ Explainability' for c in app.caption)
    labels = [w.label for w in app.main.get('button') + app.main.get('menu_button')]
    assert not any('Technical' in label for label in labels)
