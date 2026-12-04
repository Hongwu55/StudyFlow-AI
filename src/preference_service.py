"""Single-user local study time preferences, used by later scheduling features."""
from datetime import time
from pathlib import Path
from src.storage import db_connection


def get_preferences(*, path: str | Path | None = None) -> dict:
    with db_connection(path) as conn:
        return dict(conn.execute('SELECT * FROM preferences WHERE id=1').fetchone())


def set_preferences(*, study_start: time, study_end: time,
                    break_minutes: int, path: str | Path | None = None) -> None:
    if not isinstance(study_start,time) or not isinstance(study_end,time) or study_end <= study_start:
        raise ValueError('Study end time must be after the start time.')
    if isinstance(break_minutes,bool) or not isinstance(break_minutes,int) or not 0 <= break_minutes <= 120:
        raise ValueError('Break duration must be between 0 and 120 minutes.')
    with db_connection(path) as conn:
        conn.execute('UPDATE preferences SET study_start=?,study_end=?,break_minutes=? WHERE id=1',
                     (study_start.strftime('%H:%M'),study_end.strftime('%H:%M'),break_minutes))
