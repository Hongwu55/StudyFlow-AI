from pathlib import Path
import pytest
from src.storage import init_db

@pytest.fixture
def db_path(tmp_path: Path):
    path=tmp_path/'stage1_test.sqlite3'
    init_db(path)
    return path
