from datetime import datetime
import sqlite3
from src.storage import init_db, db_connection
from src.scheduling_service import list_study_blocks


def test_old_stage2_sqlite_schema_is_extended_without_losing_task(tmp_path):
    """An older DB without study_blocks is upgraded in place by init_db."""
    db=tmp_path/'old_stage2.sqlite3'
    with sqlite3.connect(db) as conn:
        conn.executescript('''
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, description TEXT NOT NULL, category TEXT NOT NULL,
            deadline TEXT NOT NULL, estimated_minutes INTEGER NOT NULL,
            importance INTEGER NOT NULL, difficulty INTEGER NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
            completed_at TEXT);
        CREATE TABLE fixed_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,event_type TEXT NOT NULL,
            start_at TEXT NOT NULL,end_at TEXT NOT NULL);
        CREATE TABLE preferences (
            id INTEGER PRIMARY KEY, study_start TEXT NOT NULL,
            study_end TEXT NOT NULL, break_minutes INTEGER NOT NULL);
        INSERT INTO preferences VALUES(1,'08:00','22:00',15);
        INSERT INTO tasks(title,description,category,deadline,estimated_minutes,importance,
            difficulty,status,created_at,updated_at,completed_at)
        VALUES('Old task','','Assignment','2026-12-20T23:00',60,4,3,'Not started','2026-11-20','2026-11-20',NULL);
        ''')
    init_db(db)
    with db_connection(db) as conn:
        assert conn.execute('SELECT title FROM tasks').fetchone()['title']=='Old task'
        assert conn.execute("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='study_blocks'").fetchone()['n']==1
    assert list_study_blocks(path=db)==[]
