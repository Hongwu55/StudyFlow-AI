from pathlib import Path
import pytest
from src.storage import init_db

@pytest.fixture
def db_path(tmp_path: Path):
    path=tmp_path/'stage1_test.sqlite3'
    init_db(path)
    return path


@pytest.fixture(autouse=True)
def rules_only_chatbot(monkeypatch):
    """Version 1.7: tests check the rule-based chatbot unless a test switches the language model on itself."""
    monkeypatch.setenv('STUDYFLOW_NLU', 'off')
