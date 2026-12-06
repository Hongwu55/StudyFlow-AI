"""Single-user local study time preferences, used by later scheduling features."""
from datetime import time
from pathlib import Path
from src.storage import db_connection

WEEKDAY_NAMES = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
# Version 1.3: quick presets for students who study best in the morning, during the day, in the evening
# or late at night. They only fill the two time fields; the student can still adjust them.
STUDY_PRESETS = {
    'Morning person (07:00–13:00)': (time(7, 0), time(13, 0)),
    'Daytime (09:00–18:00)': (time(9, 0), time(18, 0)),
    'Evening (14:00–22:00)': (time(14, 0), time(22, 0)),
    'Night owl (18:00–23:59)': (time(18, 0), time(23, 59)),
}


def get_preferences(*, path: str | Path | None = None) -> dict:
    with db_connection(path) as conn:
        prefs = dict(conn.execute('SELECT * FROM preferences WHERE id=1').fetchone())
    prefs.setdefault('study_days', '0123456')
    return prefs


def set_preferences(*, study_start: time, study_end: time,
                    break_minutes: int, study_days: str | None = None,
                    path: str | Path | None = None) -> None:
    """``study_days`` lists weekday digits (0 = Monday); None keeps the saved days."""
    if not isinstance(study_start,time) or not isinstance(study_end,time) or study_end <= study_start:
        raise ValueError('Study end time must be after the start time.')
    if isinstance(break_minutes,bool) or not isinstance(break_minutes,int) or not 0 <= break_minutes <= 120:
        raise ValueError('Break duration must be between 0 and 120 minutes.')
    if study_days is not None:
        if (not isinstance(study_days, str) or not study_days or any(c not in '0123456' for c in study_days)
                or len(set(study_days)) != len(study_days)):
            raise ValueError('Choose at least one study day.')
        study_days = ''.join(sorted(study_days))
    with db_connection(path) as conn:
        conn.execute('UPDATE preferences SET study_start=?,study_end=?,break_minutes=? WHERE id=1',
                     (study_start.strftime('%H:%M'),study_end.strftime('%H:%M'),break_minutes))
        if study_days is not None:
            conn.execute('UPDATE preferences SET study_days=? WHERE id=1', (study_days,))
