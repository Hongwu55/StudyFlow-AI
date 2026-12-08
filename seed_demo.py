"""Optional demo data for presentations and usability sessions. Existing data is never erased.

Run: python seed_demo.py   (or use "Load sample demo records" in the app's 🛠️ Explainability section)
All records are fictional and contain no personal information.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path

from src.event_service import create_event, list_events
from src.storage import init_db, local_now
from src.task_service import create_task, list_tasks


def seed(path: str | Path | None = None, now: datetime | None = None) -> str:
    init_db(path)
    if list_tasks(path=path) or list_events(path=path):
        return 'Existing data detected; sample data was not added.'
    now = now or local_now()

    def due(days: int, hour: int = 23, minute: int = 0) -> datetime:
        return datetime.combine((now + timedelta(days=days)).date(), time(hour, minute))

    tasks = [
        dict(title='Software Engineering assignment', category='Assignment', deadline=due(2),
             description='Requirements specification and UML diagrams', importance=5, difficulty=4,
             estimated_minutes=240),
        dict(title='Artificial Intelligence quiz revision', category='Exam', deadline=due(4, 10),
             importance=4, difficulty=3, estimated_minutes=120),
        dict(title='Capstone report chapter 4', category='Project', deadline=due(6, 17),
             importance=5, difficulty=5, estimated_minutes=300),
        dict(title='Database lab exercise', category='Assignment', deadline=due(3, 18),
             importance=3, difficulty=2, estimated_minutes=60),
        dict(title='Read research paper on scheduling', category='Study', deadline=due(9),
             importance=2, difficulty=3, estimated_minutes=45),
        dict(title='Statistics tutorial questions', category='Assignment', deadline=due(-1, 17),
             importance=3, difficulty=3, estimated_minutes=60),
        dict(title='Complete introductory reading', category='Study', deadline=due(1, 9),   # finished early
             importance=2, difficulty=2, estimated_minutes=45, status='Completed'),
    ]
    for task in tasks:
        create_task(**task, now=now, path=path)
    for offset in range(7):
        day = (now + timedelta(days=offset)).date()
        if day.weekday() in (0, 2, 4):
            create_event(title='Software Engineering lecture', event_type='Class',
                         start_at=datetime.combine(day, time(9)), end_at=datetime.combine(day, time(11)),
                         path=path)
        if day.weekday() in (1, 3):
            create_event(title='Artificial Intelligence tutorial', event_type='Class',
                         start_at=datetime.combine(day, time(14)), end_at=datetime.combine(day, time(16)),
                         path=path)
    work_day = (now + timedelta(days=1)).date()
    create_event(title='Part-time work', event_type='Personal', start_at=datetime.combine(work_day, time(18)),
                 end_at=datetime.combine(work_day, time(21)), path=path)
    return 'Added seven example tasks, a week of example classes and one personal commitment.'


if __name__ == '__main__':
    print(seed())
